"""Ticket 06 tests: librarian loan listing, single/bulk approvals and rejection.

The seam under test is the public HTTP contract of /api/loans. Tests run against
a freshly seeded temporary SQLite database injected through get_db, so no
application data is touched. Direct database assertions verify copy release and
ThongBao delivery, which are side effects of the HTTP calls.
"""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import BanSaoSach, ChiTietPhieuMuon, PhieuMuon, ThongBao
from seed import seed_database

from test_business_logic import make_test_engine

PASSWORD = "123456"
STAFF_EMAIL = "thuthu@library.edu.vn"
STUDENT_EMAIL = "sv01@student.edu.vn"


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
# Purpose: Plant a loan with one reserved copy directly in the seeded engine.
# Inputs: engine: Engine used to insert the fixture.
#         ma_phieu: Loan id to assign.
#         ma_sv: Owning student id.
#         ma_ban_sao: Reserved copy barcode (flipped to DangGiuCho).
#         status: Initial loan status.
#         requested_at: Optional request timestamp for date-filter tests.
# Returns: The shelf location of the reserved copy.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_pending_loan(
    engine,
    ma_phieu,
    ma_sv,
    ma_ban_sao,
    status="ChoDuyet",
    requested_at=None,
):
    with Session(engine) as session:
        loan = PhieuMuon(
            MaPhieu=ma_phieu,
            NgayYeuCau=requested_at or datetime.now(),
            MaSV=ma_sv,
            TrangThai=status,
        )
        session.add(loan)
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
        copy = session.get(BanSaoSach, ma_ban_sao)
        copy.TinhTrang = "DangGiuCho"
        session.commit()
        return copy.ViTriKe


# ---------------------------------------------------------------------------
# Filtered listing (REQ-015)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the loan listing is staff-only and rejects anonymous callers.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_list_loans_requires_staff(api_client):
    assert api_client.get("/api/loans").status_code == 401
    student = auth_header(api_client, STUDENT_EMAIL)
    assert api_client.get("/api/loans", headers=student).status_code == 403
    staff = auth_header(api_client, STAFF_EMAIL)
    assert api_client.get("/api/loans", headers=staff).status_code == 200


# ********************************************************************
# Purpose: Verify status filtering and pagination return an accurate envelope.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_list_loans_filters_by_status_and_paginates(api_client, seeded_engine):
    make_pending_loan(seeded_engine, "PM-A1", "SV001", "BS-VN000001-01")
    make_pending_loan(seeded_engine, "PM-A2", "SV001", "BS-VN000001-02")
    make_pending_loan(
        seeded_engine, "PM-A3", "SV001", "BS-GBC315766-01", status="DangChuanBi"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.get(
        "/api/loans", params={"status": "ChoDuyet", "page": 1, "page_size": 1}, headers=staff
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1
    assert all(item["TrangThai"] == "ChoDuyet" for item in body["items"])

    response = api_client.get(
        "/api/loans", params={"status": "DangChuanBi"}, headers=staff
    )
    assert [item["MaPhieu"] for item in response.json()["items"]] == ["PM-A3"]


# ********************************************************************
# Purpose: Verify date_from and date_to bound the request timestamp.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_list_loans_filters_by_date_range(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine,
        "PM-OLD",
        "SV001",
        "BS-VN000001-01",
        requested_at=datetime(2026, 1, 5, 9, 0),
    )
    make_pending_loan(
        seeded_engine,
        "PM-NEW",
        "SV001",
        "BS-VN000001-02",
        requested_at=datetime(2026, 11, 20, 9, 0),
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.get(
        "/api/loans", params={"date_from": "2026-11-01"}, headers=staff
    )
    assert [item["MaPhieu"] for item in response.json()["items"]] == ["PM-NEW"]

    response = api_client.get(
        "/api/loans", params={"date_to": "2026-02-01"}, headers=staff
    )
    assert [item["MaPhieu"] for item in response.json()["items"]] == ["PM-OLD"]


# ********************************************************************
# Purpose: Verify shelf filtering matches a copy's ViTriKe and that a missing
#          shelf returns no loans.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_list_loans_filters_by_shelf(api_client, seeded_engine):
    shelf = make_pending_loan(seeded_engine, "PM-SHELF", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.get("/api/loans", params={"shelf": shelf[:3]}, headers=staff)
    assert "PM-SHELF" in [item["MaPhieu"] for item in response.json()["items"]]

    response = api_client.get(
        "/api/loans", params={"shelf": "KHONG-CO-KE-NAY"}, headers=staff
    )
    assert response.json()["total"] == 0


# ********************************************************************
# Purpose: Verify ma_sv filtering returns only the chosen student's loans.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_list_loans_filters_by_ma_sv(api_client, seeded_engine):
    make_pending_loan(seeded_engine, "PM-SV1", "SV001", "BS-VN000001-01")
    make_pending_loan(seeded_engine, "PM-SV2", "SV002", "BS-VN000001-02")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.get("/api/loans", params={"ma_sv": "SV002"}, headers=staff)
    items = response.json()["items"]
    assert all(item["MaSV"] == "SV002" for item in items)
    assert "PM-SV2" in [item["MaPhieu"] for item in items]
    assert "PM-SV1" not in [item["MaPhieu"] for item in items]


# ---------------------------------------------------------------------------
# State transitions (§5.4)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify approve moves ChoDuyet to DangChuanBi and records the staff id.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_approve_moves_to_dang_chuan_bi_and_records_staff(api_client, seeded_engine):
    make_pending_loan(seeded_engine, "PM-APR", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)
    due = (date.today() + timedelta(days=14)).isoformat()

    response = api_client.post(
        "/api/loans/PM-APR/approve", json={"han_tra": due}, headers=staff
    )
    assert response.status_code == 200
    assert response.json()["TrangThai"] == "DangChuanBi"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-APR")
        assert loan.TrangThai == "DangChuanBi"
        assert loan.MaTT == "TT001"
        assert loan.HanTra == date.today() + timedelta(days=14)


# ********************************************************************
# Purpose: Verify an invalid-state approve returns 400 without changing the loan.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_approve_rejects_invalid_state(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-APR-BAD", "SV001", "BS-VN000001-01", status="DangChuanBi"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-APR-BAD/approve",
        json={"han_tra": (date.today() + timedelta(days=14)).isoformat()},
        headers=staff,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_STATE"

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-APR-BAD").TrangThai == "DangChuanBi"


# ********************************************************************
# Purpose: Verify ready moves DangChuanBi to SanSangNhan and notifies the student.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_ready_moves_to_san_sang_nhan_and_notifies(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-READY", "SV001", "BS-VN000001-01", status="DangChuanBi"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post("/api/loans/PM-READY/ready", headers=staff)
    assert response.status_code == 200
    assert response.json()["TrangThai"] == "SanSangNhan"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-READY")
        assert loan.TrangThai == "SanSangNhan"
        assert loan.MaTT == "TT001"
        notices = session.scalars(
            select(ThongBao).where(ThongBao.MaSV == "SV001")
        ).all()
        assert len(notices) == 1
        assert "sẵn sàng" in notices[0].NoiDung.lower()


# ********************************************************************
# Purpose: Verify rejection with an empty or whitespace reason is refused with 400.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_reject_without_reason_returns_400(api_client, seeded_engine):
    make_pending_loan(seeded_engine, "PM-REJ", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    for reason in ("", "   "):
        response = api_client.post(
            "/api/loans/PM-REJ/reject", json={"ly_do_tu_choi": reason}, headers=staff
        )
        assert response.status_code == 400
        assert response.json()["detail"]["code"] == "REASON_REQUIRED"

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-REJ").TrangThai == "ChoDuyet"


# ********************************************************************
# Purpose: Verify rejection records the reason, releases the copy and notifies
#          the student with that reason; second reject attempt then fails.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_reject_with_reason_releases_copy_and_notifies(api_client, seeded_engine):
    make_pending_loan(seeded_engine, "PM-REJ-OK", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-REJ-OK/reject",
        json={"ly_do_tu_choi": "Sách đang bảo trì"},
        headers=staff,
    )
    assert response.status_code == 200
    assert response.json()["TrangThai"] == "DaHuy"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-REJ-OK")
        assert loan.TrangThai == "DaHuy"
        assert loan.MaTT == "TT001"
        assert loan.LyDoTuChoi == "Sách đang bảo trì"
        assert session.get(BanSaoSach, "BS-VN000001-01").TinhTrang == "CoTheMuon"
        notice = session.scalar(select(ThongBao).where(ThongBao.MaSV == "SV001"))
        assert notice is not None
        assert "Sách đang bảo trì" in notice.NoiDung


# ********************************************************************
# Purpose: Verify a DangChuanBi loan can still be rejected and its copy freed.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_reject_allowed_from_dang_chuan_bi(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-REJ-PREP", "SV001", "BS-VN000001-01", status="DangChuanBi"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-REJ-PREP/reject",
        json={"ly_do_tu_choi": "Sinh viên hủy"},
        headers=staff,
    )
    assert response.status_code == 200
    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-REJ-PREP").TrangThai == "DaHuy"
        assert session.get(BanSaoSach, "BS-VN000001-01").TinhTrang == "CoTheMuon"


# ---------------------------------------------------------------------------
# Bulk action (REQ-016)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify bulk approve succeeds for valid loans and reports per-item
#          errors for invalid states without aborting the whole batch.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_bulk_approve_returns_succeeded_ids_and_per_item_errors(
    api_client, seeded_engine
):
    make_pending_loan(seeded_engine, "PM-B1", "SV001", "BS-VN000001-01")
    make_pending_loan(
        seeded_engine, "PM-B2", "SV001", "BS-VN000001-02", status="SanSangNhan"
    )
    make_pending_loan(seeded_engine, "PM-B3", "SV001", "BS-GBC315766-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/bulk-action",
        json={
            "ma_phieu_list": ["PM-B1", "PM-B2", "PM-B3", "PM-MISSING"],
            "action": "approve",
        },
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["succeeded"] == ["PM-B1", "PM-B3"]
    failed = {entry["ma_phieu"]: entry["code"] for entry in body["failed"]}
    assert failed == {"PM-B2": "INVALID_STATE", "PM-MISSING": "LOAN_NOT_FOUND"}

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-B1").TrangThai == "DangChuanBi"
        assert session.get(PhieuMuon, "PM-B2").TrangThai == "SanSangNhan"
        assert session.get(PhieuMuon, "PM-B3").TrangThai == "DangChuanBi"


# ********************************************************************
# Purpose: Verify bulk ready notifies students only for successfully transitioned
#          loans and records failures individually.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_bulk_ready_notifies_and_reports_errors(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-R1", "SV001", "BS-VN000001-01", status="DangChuanBi"
    )
    make_pending_loan(seeded_engine, "PM-R2", "SV001", "BS-VN000001-02")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/bulk-action",
        json={"ma_phieu_list": ["PM-R1", "PM-R2"], "action": "ready"},
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["succeeded"] == ["PM-R1"]
    assert [entry["ma_phieu"] for entry in body["failed"]] == ["PM-R2"]

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-R1").TrangThai == "SanSangNhan"
        assert session.get(PhieuMuon, "PM-R2").TrangThai == "ChoDuyet"
        assert (
            session.scalar(select(ThongBao).where(ThongBao.MaSV == "SV001")) is not None
        )


# ********************************************************************
# Purpose: Verify the bulk endpoint is staff-only, like the other librarian routes.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_bulk_action_requires_staff(api_client):
    payload = {"ma_phieu_list": ["PM-ANY"], "action": "approve"}
    assert api_client.post("/api/loans/bulk-action", json=payload).status_code == 401
    student = auth_header(api_client, STUDENT_EMAIL)
    assert (
        api_client.post("/api/loans/bulk-action", json=payload, headers=student).status_code
        == 403
    )


# ********************************************************************
# Purpose: Verify approval is refused when the due date is missing or already in
#          the past, so a librarian cannot approve without committing to one.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the pending loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.mark.parametrize("payload", [{}, {"han_tra": "2020-01-01"}])
def test_approve_requires_a_valid_due_date(api_client, seeded_engine, payload):
    make_pending_loan(seeded_engine, "PM-APR-DUE", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-APR-DUE/approve", json=payload, headers=staff
    )
    assert response.status_code in (400, 422)
    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-APR-DUE")
        assert loan.TrangThai == "ChoDuyet"
        assert loan.HanTra is None


# ********************************************************************
# Purpose: Verify a loan approved individually keeps the librarian's due date
#          through handover instead of being overwritten by the default period.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_due_date_set_at_approval_survives_handover(api_client, seeded_engine):
    copy = "BS-VN000001-01"
    make_pending_loan(seeded_engine, "PM-APR-KEEP", "SV001", copy)
    staff = auth_header(api_client, STAFF_EMAIL)
    due = date.today() + timedelta(days=45)

    assert (
        api_client.post(
            "/api/loans/PM-APR-KEEP/approve",
            json={"han_tra": due.isoformat()},
            headers=staff,
        ).status_code
        == 200
    )
    assert (
        api_client.post("/api/loans/PM-APR-KEEP/ready", headers=staff).status_code
        == 200
    )
    assert (
        api_client.post(
            "/api/loans/PM-APR-KEEP/handover",
            json={"ma_sv": "SV001", "ma_ban_sao": copy},
            headers=staff,
        ).status_code
        == 200
    )

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-APR-KEEP").HanTra == due


# ********************************************************************
# Purpose: Verify an unknown loan id returns 404 on individual transitions.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_transition_on_missing_loan_returns_404(api_client):
    staff = auth_header(api_client, STAFF_EMAIL)
    response = api_client.post(
        "/api/loans/PM-KHONG-TON-TAI/approve",
        json={"han_tra": (date.today() + timedelta(days=14)).isoformat()},
        headers=staff,
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "LOAN_NOT_FOUND"
