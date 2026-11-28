"""Ticket 04 tests: atomic borrow submission with A1/A2/A3 guards.

The seam under test is the public HTTP contract plus the pure service seam for
the service-only account-lock guard. Tests run against a freshly seeded
temporary SQLite database injected through get_db, so no application data is
touched.

Covered behaviour:
  * POST /api/loans creates a ChoDuyet loan, reserves the copy as DangGiuCho and
    drops the available count by one inside one BEGIN IMMEDIATE transaction.
  * Every A-code returns its exact Vietnamese message, including A2_MAX_LIMIT
    on the fourth concurrent item and A3_DUPLICATE_REQUEST on a repeat title.
  * MaSV is derived only from the JWT (a forged body value is refused/ignored).
  * A commit failure rolls back both the inserts and the copy-status change.
"""

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import BanSaoSach, ChiTietPhieuMuon, PhieuMuon, SinhVien
from app.services import loan_service
from seed import seed_database

from test_business_logic import make_test_engine

PASSWORD = "123456"
AVAILABLE_BOOK = "DS-VN000001"
OUT_OF_STOCK_BOOK = "DS-VN000002"
OTHER_BOOKS = ["DS-GBC2M0828", "DS-GBC2F3287", "DS-GBC3C1738", "DS-GBC3D2676"]

MESSAGES = {
    "A1_OUT_OF_STOCK": "Sách đã hết bản khả dụng.",
    "A2_ACCOUNT_LOCKED": "Tài khoản sinh viên đang bị khóa.",
    "A2_CARD_EXPIRED": "Thẻ thư viện đã hết hạn.",
    "A2_UNPAID_FINE": "Sinh viên còn khoản phạt/đền bù chưa thanh toán.",
    "A2_OVERDUE_BOOK": "Sinh viên đang có sách quá hạn chưa trả.",
    "A2_MAX_LIMIT": "Sinh viên đã đạt giới hạn mượn tối đa 3 cuốn cùng lúc.",
    "A3_DUPLICATE_REQUEST": "Bạn đã có đơn mượn hoặc đang mượn đầu sách này.",
}


# ********************************************************************
# Purpose: Create a freshly seeded temporary engine shared by the HTTP client
#          and the direct-database assertions in this module.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: A SQLAlchemy Engine seeded with the built-in fallback dataset.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def seeded_engine(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")
    yield engine
    engine.dispose()


# ********************************************************************
# Purpose: Build a TestClient whose get_db dependency is bound to the isolated
#          seeded engine, restoring overrides afterwards.
# Inputs: seeded_engine: Seeded temporary SQLAlchemy Engine.
# Returns: Configured FastAPI TestClient.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def api_client(seeded_engine):
    # ********************************************************************
    # Purpose: Override the application database dependency with a session bound
    #          to the isolated seeded test engine.
    # Inputs: None.
    # Returns: Generator yielding one SQLAlchemy Session for the test database.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def override_get_db():
        with Session(seeded_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


# ********************************************************************
# Purpose: Log in a seeded account and return its bearer-token header.
# Inputs: api_client: Seeded TestClient fixture.
#         email: Login identifier of the seeded account.
# Returns: Authorization header dict for the account.
# Author: Sirinne
# last modified:
# ********************************************************************
def auth_header(api_client, email):
    response = api_client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# ********************************************************************
# Purpose: Assert that an error response carries one exact A-code and message.
# Inputs: response: HTTP response from a borrow request.
#         status: Expected HTTP status code.
#         code: Expected machine-readable A-code.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def assert_borrow_error(response, status, code):
    assert response.status_code == status
    assert response.json()["detail"] == {
        "code": code,
        "message": MESSAGES[code],
    }


# ---------------------------------------------------------------------------
# Happy path: one atomic transaction reserves one copy (§5.2 step 4, REQ-022)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a valid request creates a ChoDuyet loan with a line item,
#          flips the chosen copy to DangGiuCho and drops the available count.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used for direct database assertions.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_creates_pending_loan_and_reserves_one_copy(api_client, seeded_engine):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["MaSV"] == "SV001"
    assert body["MaDauSach"] == AVAILABLE_BOOK
    assert body["TrangThai"] == "ChoDuyet"

    with Session(seeded_engine) as session:
        loans = session.scalars(
            select(PhieuMuon).where(PhieuMuon.MaSV == "SV001")
        ).all()
        assert len(loans) == 1
        loan = loans[0]
        assert loan.MaPhieu == body["MaPhieu"]
        assert loan.MaSV == "SV001"
        assert loan.MaTT is None
        assert loan.NgayMuon is None
        assert loan.HanTra is None
        assert loan.TrangThai == "ChoDuyet"

        items = session.scalars(
            select(ChiTietPhieuMuon).where(ChiTietPhieuMuon.MaPhieu == loan.MaPhieu)
        ).all()
        assert len(items) == 1
        item = items[0]
        assert item.MaPhieu == loan.MaPhieu
        assert item.TrangThaiTra == "ChuaTra"
        assert item.TrangThaiPhat == "KhongPhat"
        assert item.TienPhat == 0

        reserved = session.get(BanSaoSach, item.MaBanSao)
        assert reserved.TinhTrang == "DangGiuCho"

        available = session.scalar(
            select(BanSaoSach).where(
                BanSaoSach.MaDauSach == AVAILABLE_BOOK,
                BanSaoSach.TinhTrang == "CoTheMuon",
            )
        )
        assert available is not None

    detail = api_client.get(f"/api/books/{AVAILABLE_BOOK}", headers=headers)
    assert detail.json()["available_copies"] == 1


# ---------------------------------------------------------------------------
# A1 availability
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a title whose only copy is in maintenance returns
#          A1_OUT_OF_STOCK with the exact Vietnamese message.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_out_of_stock_returns_a1(api_client):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": OUT_OF_STOCK_BOOK}, headers=headers
    )
    assert_borrow_error(response, 400, "A1_OUT_OF_STOCK")


# ---------------------------------------------------------------------------
# A2 student eligibility
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a locked student is rejected by the service's own A2 guard
#          even with an already-issued token, without any loan being created.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to lock the account after login.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_account_locked_returns_a2(api_client, seeded_engine):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    with Session(seeded_engine) as session:
        student = session.get(SinhVien, "SV001")
        student.is_active = False
        session.commit()

    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert_borrow_error(response, 403, "A2_ACCOUNT_LOCKED")


# ********************************************************************
# Purpose: Verify an expired library card returns A2_CARD_EXPIRED.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_card_expired_returns_a2(api_client):
    headers = auth_header(api_client, "sv02@student.edu.vn")
    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert_borrow_error(response, 400, "A2_CARD_EXPIRED")


# ********************************************************************
# Purpose: Verify a student holding an overdue book with an otherwise valid
#          card returns A2_OVERDUE_BOOK.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_overdue_book_returns_a2(api_client):
    headers = auth_header(api_client, "sv03@student.edu.vn")
    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert_borrow_error(response, 400, "A2_OVERDUE_BOOK")


# ********************************************************************
# Purpose: Verify an unpaid fine blocks a new request with A2_UNPAID_FINE.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant an unpaid, already-returned fine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_unpaid_fine_returns_a2(api_client, seeded_engine):
    today = date.today()
    with Session(seeded_engine) as session:
        loan = PhieuMuon(
            MaPhieu="PM-FINE-SV001",
            NgayYeuCau=today,
            NgayMuon=today - timedelta(days=20),
            HanTra=today - timedelta(days=6),
            MaSV="SV001",
            MaTT="TT001",
            TrangThai="DaNhan",
        )
        item = ChiTietPhieuMuon(
            MaPhieu=loan.MaPhieu,
            MaBanSao="BS-GBC2K1871-01",
            NgayTra=today - timedelta(days=5),
            TrangThaiTra="DaTra",
            TrangThaiPhat="ChuaThanhToan",
            TienPhat=5000,
        )
        session.add(loan)
        session.flush()
        session.add(item)
        session.commit()

    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert_borrow_error(response, 400, "A2_UNPAID_FINE")


# ********************************************************************
# Purpose: Verify the fourth concurrent active/pending item is refused with
#          A2_MAX_LIMIT while the first three succeed.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_max_limit_on_fourth_request(api_client):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    for ma_dau_sach in OTHER_BOOKS[:3]:
        response = api_client.post(
            "/api/loans", json={"ma_dau_sach": ma_dau_sach}, headers=headers
        )
        assert response.status_code == 200

    response = api_client.post(
        "/api/loans", json={"ma_dau_sach": OTHER_BOOKS[3]}, headers=headers
    )
    assert_borrow_error(response, 400, "A2_MAX_LIMIT")


# ---------------------------------------------------------------------------
# A3 duplicate request
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a second request for a title the student already has
#          pending is refused with A3_DUPLICATE_REQUEST.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_duplicate_request_returns_a3(api_client):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    first = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert first.status_code == 200

    second = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert_borrow_error(second, 400, "A3_DUPLICATE_REQUEST")


# ---------------------------------------------------------------------------
# Security, atomicity and auth (§5.9, §3.1)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the submission really opens an IMMEDIATE transaction before
#          reading stock, so the last copy cannot be double-reserved.
# Inputs: seeded_engine: Engine whose cursor events are recorded.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_uses_explicit_begin_immediate(seeded_engine):
    statements = []

    # ********************************************************************
    # Purpose: Record every SQL statement sent to the engine under test.
    # Inputs: conn: Connection executing the statement.
    #         cursor: DBAPI cursor executing the statement.
    #         statement: SQL text being executed.
    #         parameters: Bound parameters for the statement.
    #         context: SQLAlchemy execution context.
    #         executemany: Whether the statement is executed in bulk.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @event.listens_for(seeded_engine, "before_cursor_execute")
    def record_statement(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with Session(seeded_engine) as session:
        loan_service.submit_borrow_request(session, AVAILABLE_BOOK, "SV001")

    assert any("BEGIN IMMEDIATE" in sql.upper() for sql in statements)


# ********************************************************************
# Purpose: Verify the request DTO refuses a caller-supplied ma_sv so the loan
#          owner can only ever come from the authenticated JWT.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_rejects_forged_student_id_in_body(api_client):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans",
        json={"ma_dau_sach": AVAILABLE_BOOK, "ma_sv": "SV002"},
        headers=headers,
    )
    assert response.status_code == 422


# ********************************************************************
# Purpose: Verify anonymous callers are rejected and librarian tokens cannot
#          submit student borrow requests.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_requires_authenticated_student(api_client):
    assert api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}
    ).status_code == 401

    headers = auth_header(api_client, "thuthu@library.edu.vn")
    assert api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    ).status_code == 403


# ********************************************************************
# Purpose: Verify a failure at commit time rolls back the loan insert, the
#          line item and the DangGiuCho copy reservation together.
# Inputs: seeded_engine: Engine used for the direct service call and assertions.
#         monkeypatch: Pytest fixture used to force a commit failure.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_borrow_rolls_back_all_writes_on_commit_failure(seeded_engine):
    with Session(seeded_engine) as session:
        with patch.object(session, "commit", side_effect=RuntimeError("simulated")):
            with pytest.raises(RuntimeError):
                loan_service.submit_borrow_request(session, AVAILABLE_BOOK, "SV001")

    with Session(seeded_engine) as session:
        assert (
            session.scalar(
                select(PhieuMuon).where(PhieuMuon.MaSV == "SV001")
            )
            is None
        )
        assert (
            session.scalar(
                select(ChiTietPhieuMuon)
                .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
                .where(PhieuMuon.MaSV == "SV001")
            )
            is None
        )
        copy = session.scalar(
            select(BanSaoSach).where(BanSaoSach.MaBanSao == "BS-VN000001-01")
        )
        assert copy.TinhTrang == "CoTheMuon"
