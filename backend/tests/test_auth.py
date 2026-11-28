"""Ticket 02 tests: login, current-profile endpoint and protected-route rejection.

The seams under test are the public HTTP contracts:
  * POST /api/auth/login -- credential verification and role-aware user payload.
  * GET /api/auth/me -- authenticated profile lookup.
  * Both routes -- anonymous and inactive-account rejection.

The database is an isolated seeded SQLite engine injected through get_db, so
these tests exercise the real routers without touching the application DB.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import SinhVien
from seed import seed_database

from test_business_logic import make_test_engine


# ********************************************************************
# Purpose: Build a TestClient whose requests run against a freshly seeded
#          temporary SQLite database, then restore global overrides.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: A factory that yields configured TestClient instances.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def api_client(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")

    # ********************************************************************
    # Purpose: Override the application database dependency with a session bound
    #          to the isolated test engine.
    # Inputs: None.
    # Returns: Generator yielding one SQLAlchemy Session for the test database.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()
    engine.dispose()


# ********************************************************************
# Purpose: Verify every demo account can log in and receives a token plus its
#          role-aware profile (student, librarian and administrator).
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize(
    "email,user_id,role",
    [
        ("sv01@student.edu.vn", "SV001", "SinhVien"),
        ("thuthu@library.edu.vn", "TT001", "ThuThu"),
        ("admin@library.edu.vn", "AD001", "Admin"),
    ],
)
def test_login_returns_token_and_user_for_each_demo_role(api_client, email, user_id, role):
    response = api_client.post(
        "/api/auth/login", json={"email": email, "password": "123456"}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["access_token"]
    assert payload["token_type"] == "bearer"
    assert payload["user"] == {
        "user_id": user_id,
        "role": role,
        "email": email,
        "full_name": payload["user"]["full_name"],
    }
    assert payload["user"]["full_name"]


# ********************************************************************
# Purpose: Verify a wrong password produces a Vietnamese invalid-credentials error.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_login_wrong_password_returns_vietnamese_error(api_client):
    response = api_client.post(
        "/api/auth/login",
        json={"email": "sv01@student.edu.vn", "password": "sai-mat-khau"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "INVALID_CREDENTIALS"
    assert response.json()["detail"]["message"] == "Email hoặc mật khẩu không đúng."


# ********************************************************************
# Purpose: Verify an unknown email produces the same Vietnamese invalid-credentials error.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_login_unknown_email_returns_vietnamese_error(api_client):
    response = api_client.post(
        "/api/auth/login",
        json={"email": "khongtonTai@student.edu.vn", "password": "123456"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["message"] == "Email hoặc mật khẩu không đúng."


# ********************************************************************
# Purpose: Verify a locked account cannot log in and sees a Vietnamese message.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_login_inactive_account_is_rejected(api_client, tmp_path):
    engine = make_test_engine(tmp_path)
    with Session(engine) as session:
        student = session.get(SinhVien, "SV001")
        student.is_active = False
        session.commit()
    engine.dispose()

    response = api_client.post(
        "/api/auth/login", json={"email": "sv01@student.edu.vn", "password": "123456"}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ACCOUNT_INACTIVE"
    assert response.json()["detail"]["message"] == "Tài khoản đã bị khóa."


# ********************************************************************
# Purpose: Verify the authenticated profile endpoint returns the logged-in user.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_me_returns_authenticated_profile(api_client):
    login = api_client.post(
        "/api/auth/login", json={"email": "sv01@student.edu.vn", "password": "123456"}
    )
    token = login.json()["access_token"]

    response = api_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    profile = response.json()
    assert profile["user_id"] == "SV001"
    assert profile["role"] == "SinhVien"
    assert profile["email"] == "sv01@student.edu.vn"
    assert profile["full_name"] == login.json()["user"]["full_name"]


# ********************************************************************
# Purpose: Verify anonymous requests to the protected profile endpoint are rejected.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_me_requires_authentication(api_client):
    response = api_client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


# ********************************************************************
# Purpose: Verify a user deactivated after login is rejected on a protected route.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_me_rejects_account_deactivated_after_login(api_client, tmp_path):
    login = api_client.post(
        "/api/auth/login", json={"email": "sv01@student.edu.vn", "password": "123456"}
    )
    token = login.json()["access_token"]

    engine = make_test_engine(tmp_path)
    with Session(engine) as session:
        student = session.get(SinhVien, "SV001")
        student.is_active = False
        session.commit()
    engine.dispose()

    response = api_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["detail"]["message"] == "Không hợp lệ hoặc hết hạn đăng nhập."
