"""Ticket 05 tests: JWT-scoped loan list, self-cancel and notification inbox.

The seam under test is the public HTTP contract for /api/loans/my,
/api/loans/{ma_phieu}/cancel, /api/notifications/my and
/api/notifications/{ma_tb}/read. Every request runs against a freshly seeded
temporary SQLite database injected through get_db, so no application data is
touched.

Covered behaviour:
  * A student sees only own active loans plus non-expired history; MaSV comes
    exclusively from the JWT.
  * Self-cancel works while the request is ChoDuyet, DangChuanBi or SanSangNhan
    (any state before handover), sets the fixed reason and releases every linked
    copy; another student's loan returns 403 regardless of the body.
  * Notifications are scoped to the recipient, expose an unread count and can
    be marked read only by their owner.
"""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import HISTORY_RETENTION_DAYS
from app.database import get_db, init_db
from app.main import app
from app.models.entities import BanSaoSach, ChiTietPhieuMuon, PhieuMuon, ThongBao
from seed import seed_database

from test_business_logic import make_test_engine

PASSWORD = "123456"
AVAILABLE_BOOK = "DS-VN000001"
CANCEL_REASON = "Sinh viên tự hủy yêu cầu"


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
# Purpose: Plant a loan with one line item and a matching copy status directly
#          in the test database to set up historical or foreign-owned states.
# Inputs: engine: Engine targeting the seeded test database.
#         ma_phieu: Primary key of the loan to insert.
#         ma_sv: Owner student id.
#         ma_ban_sao: Copy reserved/borrowed by the loan.
#         trang_thai: Loan status to plant.
#         ngay_yeu_cau: Request timestamp used by the history window.
#         tinh_trang_copy: Status to assign to the linked copy.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def plant_loan(
    engine,
    ma_phieu,
    ma_sv,
    ma_ban_sao,
    trang_thai,
    ngay_yeu_cau,
    tinh_trang_copy,
):
    with Session(engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu=ma_phieu,
                NgayYeuCau=ngay_yeu_cau,
                MaSV=ma_sv,
                MaTT="TT001",
                TrangThai=trang_thai,
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu=ma_phieu,
                MaBanSao=ma_ban_sao,
                TrangThaiTra="ChuaTra",
                TienPhat=0,
                TrangThaiPhat="KhongPhat",
            )
        )
        session.get(BanSaoSach, ma_ban_sao).TinhTrang = tinh_trang_copy
        session.commit()


# ********************************************************************
# Purpose: Plant a notification for a given recipient with a fixed read state.
# Inputs: engine: Engine targeting the seeded test database.
#         ma_tb: Primary key of the notification to insert.
#         ma_sv: Recipient student id.
#         da_doc: Initial read flag.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def plant_notification(engine, ma_tb, ma_sv, da_doc=False):
    with Session(engine) as session:
        session.add(
            ThongBao(
                MaTB=ma_tb,
                MaSV=ma_sv,
                TieuDe="Thông báo thử nghiệm",
                NoiDung="Nội dung thử nghiệm",
                DaDoc=da_doc,
                ThoiGian=datetime.now(),
            )
        )
        session.commit()


# ---------------------------------------------------------------------------
# GET /api/loans/my
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the loan list is JWT-scoped, separates active loans from
#          history and excludes history older than the retention window.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant additional loan states.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_my_loans_is_jwt_scoped_and_limits_history_to_three_months(
    api_client, seeded_engine
):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    borrow = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    )
    assert borrow.status_code == 200

    plant_loan(
        seeded_engine,
        "PM-HIST-RECENT",
        "SV001",
        "BS-GBC2M0828-01",
        "DaTraHet",
        date.today() - timedelta(days=10),
        "CoTheMuon",
    )
    plant_loan(
        seeded_engine,
        "PM-HIST-OLD",
        "SV001",
        "BS-GBC2M0828-02",
        "DaHuy",
        date.today() - timedelta(days=HISTORY_RETENTION_DAYS + 5),
        "CoTheMuon",
    )
    plant_loan(
        seeded_engine,
        "PM-OTHER-SV",
        "SV002",
        "BS-GBC2F3287-01",
        "ChoDuyet",
        date.today(),
        "DangGiuCho",
    )

    response = api_client.get("/api/loans/my", headers=headers)
    assert response.status_code == 200
    body = response.json()
    active_ids = {loan["MaPhieu"] for loan in body["active"]}
    history_ids = {loan["MaPhieu"] for loan in body["history"]}
    assert borrow.json()["MaPhieu"] in active_ids
    assert "PM-HIST-RECENT" in history_ids
    assert "PM-HIST-OLD" not in history_ids
    assert "PM-OTHER-SV" not in active_ids | history_ids

    pending = next(
        loan for loan in body["active"] if loan["MaPhieu"] == borrow.json()["MaPhieu"]
    )
    assert pending["TrangThai"] == "ChoDuyet"
    assert pending["items"][0]["TenSach"] == "Kỹ Thuật Lập Trình"

    other_headers = auth_header(api_client, "sv02@student.edu.vn")
    other_body = api_client.get("/api/loans/my", headers=other_headers).json()
    other_active = {loan["MaPhieu"] for loan in other_body["active"]}
    assert "PM-OTHER-SV" in other_active
    assert borrow.json()["MaPhieu"] not in other_active


# ********************************************************************
# Purpose: Verify anonymous callers and staff tokens cannot read a student's
#          loan list.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_my_loans_requires_authenticated_student(api_client):
    assert api_client.get("/api/loans/my").status_code == 401
    headers = auth_header(api_client, "thuthu@library.edu.vn")
    assert api_client.get("/api/loans/my", headers=headers).status_code == 403


# ---------------------------------------------------------------------------
# POST /api/loans/{ma_phieu}/cancel
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify cancelling a pending loan sets DaHuy with the fixed reason
#          and returns every linked copy to the available pool.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used for direct database assertions.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cancel_pending_loan_sets_da_huy_and_releases_copy(api_client, seeded_engine):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    borrow = api_client.post(
        "/api/loans", json={"ma_dau_sach": AVAILABLE_BOOK}, headers=headers
    ).json()

    with Session(seeded_engine) as session:
        item = session.scalar(
            select(ChiTietPhieuMuon).where(
                ChiTietPhieuMuon.MaPhieu == borrow["MaPhieu"]
            )
        )
        ma_ban_sao = item.MaBanSao
        assert session.get(BanSaoSach, ma_ban_sao).TinhTrang == "DangGiuCho"

    response = api_client.post(
        f"/api/loans/{borrow['MaPhieu']}/cancel", headers=headers
    )
    assert response.status_code == 200
    assert response.json()["TrangThai"] == "DaHuy"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, borrow["MaPhieu"])
        assert loan.TrangThai == "DaHuy"
        assert loan.LyDoTuChoi == CANCEL_REASON
        assert session.get(BanSaoSach, ma_ban_sao).TinhTrang == "CoTheMuon"

    detail = api_client.get(f"/api/books/{AVAILABLE_BOOK}", headers=headers)
    assert detail.json()["available_copies"] == 2


# ********************************************************************
# Purpose: Verify a student may withdraw a request that is still pending, in
#          preparation, or already waiting at the counter, and that the reserved
#          copy returns to CoTheMuon in every case.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan and assert state.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize("status", ["ChoDuyet", "DangChuanBi", "SanSangNhan"])
def test_cancel_is_allowed_until_handover(api_client, seeded_engine, status):
    copy = "BS-VN000001-01"
    with Session(seeded_engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu="PM-CXL",
                NgayYeuCau=datetime.now(),
                MaSV="SV001",
                TrangThai=status,
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu="PM-CXL",
                MaBanSao=copy,
                TrangThaiTra="ChuaTra",
                TienPhat=0,
                TrangThaiPhat="KhongPhat",
            )
        )
        session.get(BanSaoSach, copy).TinhTrang = "DangGiuCho"
        session.commit()

    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post("/api/loans/PM-CXL/cancel", headers=headers)
    assert response.status_code == 200
    assert response.json()["TrangThai"] == "DaHuy"

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-CXL").TrangThai == "DaHuy"
        assert session.get(BanSaoSach, copy).TinhTrang == "CoTheMuon"


# ********************************************************************
# Purpose: Verify a student cannot cancel another student's loan, even with a
#          forged owner id in the request body, and the loan stays untouched.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the foreign loan and assert state.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cancel_another_students_loan_returns_403(api_client, seeded_engine):
    plant_loan(
        seeded_engine,
        "PM-SV002-PENDING",
        "SV002",
        "BS-GBC2M0828-01",
        "ChoDuyet",
        date.today(),
        "DangGiuCho",
    )
    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans/PM-SV002-PENDING/cancel",
        json={"ma_sv": "SV001", "MaSV": "SV001"},
        headers=headers,
    )
    assert response.status_code == 403

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-SV002-PENDING")
        assert loan.TrangThai == "ChoDuyet"
        assert loan.LyDoTuChoi is None
        assert session.get(BanSaoSach, "BS-GBC2M0828-01").TinhTrang == "DangGiuCho"


# ********************************************************************
# Purpose: Verify a loan past ChoDuyet cannot be self-cancelled and no copy is
#          released by the refused attempt.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the handed-over loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cancel_non_pending_loan_returns_400(api_client, seeded_engine):
    plant_loan(
        seeded_engine,
        "PM-SV001-HANDOVER",
        "SV001",
        "BS-GBC2M0828-01",
        "DaNhan",
        date.today(),
        "DangMuon",
    )
    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.post(
        "/api/loans/PM-SV001-HANDOVER/cancel", headers=headers
    )
    assert response.status_code == 400

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-SV001-HANDOVER").TrangThai == "DaNhan"
        assert session.get(BanSaoSach, "BS-GBC2M0828-01").TinhTrang == "DangMuon"


# ********************************************************************
# Purpose: Verify cancelling a loan id that does not exist returns 404.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cancel_unknown_loan_returns_404(api_client):
    headers = auth_header(api_client, "sv01@student.edu.vn")
    assert (
        api_client.post("/api/loans/PM-DOES-NOT-EXIST/cancel", headers=headers).status_code
        == 404
    )


# ********************************************************************
# Purpose: Verify anonymous callers and staff tokens cannot cancel student loans.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cancel_requires_authenticated_student(api_client):
    assert (
        api_client.post("/api/loans/PM-ANY/cancel").status_code == 401
    )
    headers = auth_header(api_client, "thuthu@library.edu.vn")
    assert api_client.post("/api/loans/PM-ANY/cancel", headers=headers).status_code == 403


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify notifications are scoped to the JWT recipient and the unread
#          count counts only that student's unread rows.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant notifications.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_notifications_are_scoped_with_unread_count(api_client, seeded_engine):
    plant_notification(seeded_engine, 1, "SV001")
    plant_notification(seeded_engine, 2, "SV001", da_doc=True)
    plant_notification(seeded_engine, 3, "SV001")
    plant_notification(seeded_engine, 4, "SV002")

    headers = auth_header(api_client, "sv01@student.edu.vn")
    response = api_client.get("/api/notifications/my", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["unread_count"] == 2
    assert len(body["items"]) == 3
    assert {item["MaTB"] for item in body["items"]} == {1, 2, 3}
    assert all(item["MaSV"] == "SV001" for item in body["items"])


# ********************************************************************
# Purpose: Verify marking a notification read flips DaDoc and lowers the unread
#          count without affecting other notifications.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant notifications.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_mark_notification_read_updates_flag_and_count(api_client, seeded_engine):
    plant_notification(seeded_engine, 1, "SV001")
    plant_notification(seeded_engine, 2, "SV001")
    headers = auth_header(api_client, "sv01@student.edu.vn")

    response = api_client.put("/api/notifications/1/read", headers=headers)
    assert response.status_code == 200
    assert response.json()["DaDoc"] is True

    body = api_client.get("/api/notifications/my", headers=headers).json()
    assert body["unread_count"] == 1
    assert next(item for item in body["items"] if item["MaTB"] == 1)["DaDoc"] is True


# ********************************************************************
# Purpose: Verify a student cannot mark another student's notification read.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the foreign notification.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_mark_other_students_notification_returns_404(api_client, seeded_engine):
    plant_notification(seeded_engine, 4, "SV002")
    headers = auth_header(api_client, "sv01@student.edu.vn")
    assert (
        api_client.put("/api/notifications/4/read", headers=headers).status_code == 404
    )

    with Session(seeded_engine) as session:
        assert session.get(ThongBao, 4).DaDoc is False


# ********************************************************************
# Purpose: Verify anonymous callers and staff tokens cannot use notifications.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_notifications_require_authenticated_student(api_client):
    assert api_client.get("/api/notifications/my").status_code == 401
    assert api_client.put("/api/notifications/1/read").status_code == 401
    headers = auth_header(api_client, "thuthu@library.edu.vn")
    assert api_client.get("/api/notifications/my", headers=headers).status_code == 403
    assert api_client.put("/api/notifications/1/read", headers=headers).status_code == 403


# ********************************************************************
# Purpose: Verify /loans/my reports the student's total unpaid fine, so the UI
#          can explain why borrowing is blocked. The total must include a loan
#          that sits outside the 90-day history window.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_my_loans_reports_total_unpaid_including_old_loans(api_client, seeded_engine):
    old = datetime.combine(
        date.today() - timedelta(days=HISTORY_RETENTION_DAYS + 30), datetime.min.time()
    )
    with Session(seeded_engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu="PM-DEBT-OLD",
                NgayYeuCau=old,
                MaSV="SV001",
                MaTT="TT001",
                TrangThai="DaTraHet",
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu="PM-DEBT-OLD",
                MaBanSao="BS-VN000001-01",
                TrangThaiTra="DaTra",
                NgayTra=date.today() - timedelta(days=HISTORY_RETENTION_DAYS + 20),
                TinhTrangKhiTra="NguyenVen",
                TienPhat=40000,
                TrangThaiPhat="ChuaThanhToan",
            )
        )
        # A paid fine must not be counted.
        session.add(
            PhieuMuon(
                MaPhieu="PM-DEBT-PAID",
                NgayYeuCau=datetime.now(),
                MaSV="SV001",
                MaTT="TT001",
                TrangThai="DaTraHet",
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu="PM-DEBT-PAID",
                MaBanSao="BS-VN000001-02",
                TrangThaiTra="DaTra",
                NgayTra=date.today(),
                TinhTrangKhiTra="NguyenVen",
                TienPhat=99000,
                TrangThaiPhat="DaThanhToan",
            )
        )
        session.commit()

    response = api_client.get(
        "/api/loans/my", headers=auth_header(api_client, "sv01@student.edu.vn")
    )
    assert response.status_code == 200
    assert response.json()["tong_no"] == 40000
    # The old loan stays outside the visible history window but still owes money.
    visible = {loan["MaPhieu"] for loan in response.json()["history"]}
    assert "PM-DEBT-OLD" not in visible
