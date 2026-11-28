"""Basic LMS security checks exercised through the public HTTP contracts.

Coverage:
  * Reject anonymous requests and invalid/expired JWTs on protected routes.
  * Never expose bcrypt hashes in login or profile responses.
  * RBAC: students cannot reach staff/admin routes; librarians cannot use
    admin routes or delete books.
  * Anti-IDOR: a student cannot cancel another student's loan or mark another
    student's notification as read.
  * SQL-looking search input is parameterised and page size is capped.

Each test uses a temporary seeded SQLite database injected through get_db, so
the real library.db is never touched. Every function carries the project's
standardized comment block.
"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import JWT_ALGORITHM, JWT_SECRET, MAX_PAGE_SIZE
from app.database import get_db, init_db
from app.main import app
from app.models.entities import DauSach, PhieuMuon, SinhVien, ThongBao
from seed import seed_database

from test_business_logic import make_test_engine

DEMO_PASSWORD = "123456"


# ********************************************************************
# Purpose: Build an isolated seeded TestClient and expose its engine so a test
#          can create fixtures such as a foreign loan or notification.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: Tuple of (TestClient, SQLAlchemy Engine) for one test.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def security_client(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")

    # ********************************************************************
    # Purpose: Bind every request to the temporary seeded database instead of
    #          the application database.
    # Inputs: None.
    # Returns: Generator yielding one SQLAlchemy Session per request.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


# ********************************************************************
# Purpose: Log in and build the Authorization header used by later requests.
# Inputs: client: Seeded TestClient.
#         email: Demo account email address.
# Returns: Dictionary containing a Bearer Authorization header.
# Author: Sirinne
# last modified:
# ********************************************************************
def auth_headers(client, email):
    response = client.post(
        "/api/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# ********************************************************************
# Purpose: Prove that protected endpoints refuse requests without credentials.
# Inputs: security_client: Seeded TestClient and engine fixture.
#         path: Protected endpoint to probe.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize(
    "path",
    [
        "/api/auth/me",
        "/api/books",
        "/api/loans/my",
        "/api/notifications/my",
        "/api/admin/students",
    ],
)
def test_protected_routes_reject_anonymous_callers(security_client, path):
    client, _ = security_client
    response = client.get(path)
    assert response.status_code in (401, 403)
    assert response.json()["detail"]


# ********************************************************************
# Purpose: Prove that garbage and tampered JWT values cannot authenticate.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_invalid_and_tampered_tokens_are_rejected(security_client):
    client, _ = security_client
    valid = auth_headers(client, "sv01@student.edu.vn")["Authorization"]

    garbage = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert garbage.status_code == 401

    # Flip the last character of the token so the signature no longer matches.
    tampered = valid[:-1] + ("A" if valid[-1] != "A" else "B")
    bad_signature = client.get("/api/auth/me", headers={"Authorization": tampered})
    assert bad_signature.status_code == 401


# ********************************************************************
# Purpose: Prove that an expired but correctly signed JWT is refused.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_expired_token_is_rejected(security_client):
    client, _ = security_client
    expired_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    expired_token = jwt.encode(
        {"sub": "SV001", "role": "SinhVien", "exp": expired_at},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )
    response = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert response.status_code == 401


# ********************************************************************
# Purpose: Prove that bad credentials never produce a usable access token.
# Inputs: security_client: Seeded TestClient and engine fixture.
#         email: Account email used in the attempt.
#         password: Wrong password used in the attempt.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize(
    "email,password",
    [
        ("sv01@student.edu.vn", "wrong-password"),
        ("khong-ton-tai@student.edu.vn", DEMO_PASSWORD),
    ],
)
def test_bad_credentials_do_not_issue_token(security_client, email, password):
    client, _ = security_client
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401
    assert "access_token" not in response.json()


# ********************************************************************
# Purpose: Prove that login and profile responses never leak password hashes.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_auth_responses_never_expose_password_hash(security_client):
    client, engine = security_client
    with Session(engine) as session:
        student = session.get(SinhVien, "SV001")
        stored_hash = student.password_hash

    headers = auth_headers(client, "sv01@student.edu.vn")
    login_body = client.post(
        "/api/auth/login",
        json={"email": "sv01@student.edu.vn", "password": DEMO_PASSWORD},
    ).text
    profile_body = client.get("/api/auth/me", headers=headers).text

    for body in (login_body, profile_body):
        assert stored_hash not in body
        assert "password_hash" not in body
        assert "password" not in body.lower()


# ********************************************************************
# Purpose: Prove that a student cannot reach librarian or administrator routes.
# Inputs: security_client: Seeded TestClient and engine fixture.
#         path: Staff-only endpoint to probe.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize(
    "path",
    [
        "/api/loans",
        "/api/loans/overdue",
        "/api/books/inventory/report",
        "/api/admin/logs",
    ],
)
def test_student_cannot_reach_staff_routes(security_client, path):
    client, _ = security_client
    headers = auth_headers(client, "sv01@student.edu.vn")
    response = client.get(path, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"


# ********************************************************************
# Purpose: Prove that a librarian cannot use Admin routes or delete books.
# Inputs: security_client: Seeded TestClient and engine fixture.
#         path: Admin-only endpoint to probe.
#         method: HTTP method matching that endpoint.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize(
    "path,method",
    [
        ("/api/admin/students", "get"),
        ("/api/admin/staff", "get"),
    ],
)
def test_librarian_cannot_reach_admin_routes(security_client, path, method):
    client, _ = security_client
    headers = auth_headers(client, "thuthu@library.edu.vn")
    response = getattr(client, method)(path, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"


# ********************************************************************
# Purpose: Prove that ThuThu receives 403 on the Admin-only book delete route.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_librarian_cannot_delete_book(security_client):
    client, engine = security_client
    with Session(engine) as session:
        book_id = session.scalar(select(DauSach.MaDauSach).limit(1))

    headers = auth_headers(client, "thuthu@library.edu.vn")
    response = client.delete(f"/api/books/{book_id}", headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"


# ********************************************************************
# Purpose: Prove anti-IDOR on cancellation: SV001 cannot cancel an SV002 loan.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_student_cannot_cancel_another_students_loan(security_client):
    client, engine = security_client
    with Session(engine) as session:
        foreign_loan = session.scalar(
            select(PhieuMuon).where(PhieuMuon.MaSV == "SV002").limit(1)
        )
        foreign_id = foreign_loan.MaPhieu
        state_before = foreign_loan.TrangThai

    headers = auth_headers(client, "sv01@student.edu.vn")
    response = client.post(f"/api/loans/{foreign_id}/cancel", headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "FORBIDDEN"

    with Session(engine) as session:
        assert session.get(PhieuMuon, foreign_id).TrangThai == state_before


# ********************************************************************
# Purpose: Prove anti-IDOR on notifications: SV001 cannot mark SV002's notice.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_student_cannot_mark_another_students_notification_read(security_client):
    client, engine = security_client
    with Session(engine) as session:
        notice = ThongBao(
            MaSV="SV002",
            TieuDe="Thông báo của SV002",
            NoiDung="Chỉ SV002 được đọc.",
            DaDoc=False,
        )
        session.add(notice)
        session.commit()
        notice_id = notice.MaTB

    headers = auth_headers(client, "sv01@student.edu.vn")
    response = client.put(f"/api/notifications/{notice_id}/read", headers=headers)
    assert response.status_code == 404

    with Session(engine) as session:
        assert session.get(ThongBao, notice_id).DaDoc is False


# ********************************************************************
# Purpose: Prove that SQL-looking search input is parameterised and page size
#          is capped, so a hostile query cannot dump rows or overload the API.
# Inputs: security_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_with_sql_like_payload_is_safe_and_page_size_capped(security_client):
    client, _ = security_client
    headers = auth_headers(client, "sv01@student.edu.vn")
    # The single quote in this string is bound as a value by SQLAlchemy.
    response = client.get(
        "/api/books",
        params={"title": "' OR 1=1 --", "page": 1, "page_size": MAX_PAGE_SIZE},
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["items"]) <= MAX_PAGE_SIZE

    # An oversized page_size is rejected by the DTO before touching the DB.
    oversized = client.get(
        "/api/books",
        params={"title": "", "page": 1, "page_size": 100000},
        headers=headers,
    )
    assert oversized.status_code == 422
