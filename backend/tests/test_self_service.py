"""Student self-service tests: registration, card requests and self-payment.

Seams under test are the public HTTP contracts of /api/students/*, the admin
card-request queue and the librarian payment history. Each test runs against a
freshly seeded temporary SQLite database, so no application data is touched.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import CARD_VALID_DAYS
from app.models.entities import ChiTietPhieuMuon, PhieuMuon, SinhVien, ThongBao

from test_approvals import api_client, auth_header, seeded_engine

STUDENT_EMAIL = "sv01@student.edu.vn"
EXPIRED_STUDENT_EMAIL = "sv02@student.edu.vn"
STAFF_EMAIL = "thuthu@library.edu.vn"
ADMIN_EMAIL = "admin@library.edu.vn"


# ********************************************************************
# Purpose: Plant a loan whose copy is already back and still carries an unpaid
#          fine, the only state in which money may be collected.
# Inputs: engine: Engine used to insert the fixture.
#         ma_phieu: Loan id to assign.
#         ma_sv: Owning student id.
#         ma_ban_sao: Copy barcode that was borrowed.
#         fine: Unpaid fine amount in VND.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_fined_loan(engine, ma_phieu, ma_sv, ma_ban_sao, fine=50000):
    with Session(engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu=ma_phieu,
                NgayYeuCau=datetime.now(),
                NgayMuon=date.today() - timedelta(days=20),
                HanTra=date.today() - timedelta(days=6),
                MaSV=ma_sv,
                MaTT="TT001",
                TrangThai="DaTraHet",
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu=ma_phieu,
                MaBanSao=ma_ban_sao,
                TrangThaiTra="DaTra",
                NgayTra=date.today(),
                TinhTrangKhiTra="NguyenVen",
                TienPhat=fine,
                TrangThaiPhat="ChuaThanhToan",
                LyDoPhat="Quá hạn",
            )
        )
        session.commit()


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify self-registration creates a usable account whose card starts
#          expired, forcing the student through the card-request flow.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to inspect the new row.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_register_creates_account_with_expired_card(api_client, seeded_engine):
    payload = {
        "ma_sv": "SV900",
        "ten_sv": "Nguyễn Văn Mới",
        "email": "sv900@student.edu.vn",
        "password": "123456",
    }
    response = api_client.post("/api/students/register", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["MaSV"] == "SV900"
    assert "password_hash" not in body

    with Session(seeded_engine) as session:
        student = session.get(SinhVien, "SV900")
        assert student.NgayHetHanThe == date.today() - timedelta(days=1)
        assert student.is_active is True

    login = api_client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    card = api_client.get("/api/students/me/card", headers=headers)
    assert card.json()["IsExpired"] is True
    assert card.json()["PendingRequestId"] is None


# ********************************************************************
# Purpose: Verify registration refuses an existing student id or email and a
#          too-short password.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_register_rejects_duplicates_and_weak_password(api_client):
    base = {
        "ma_sv": "SV901",
        "ten_sv": "Trùng",
        "email": "sv901@student.edu.vn",
        "password": "123456",
    }
    assert api_client.post("/api/students/register", json=base).status_code == 201

    same_id = {**base, "email": "khac@student.edu.vn"}
    dup_id = api_client.post("/api/students/register", json=same_id)
    assert dup_id.status_code == 400
    assert dup_id.json()["detail"]["code"] == "DUPLICATE"

    same_email = {**base, "ma_sv": "SV902"}
    dup_email = api_client.post("/api/students/register", json=same_email)
    assert dup_email.status_code == 400

    weak = {**base, "ma_sv": "SV903", "email": "sv903@student.edu.vn", "password": "123"}
    assert api_client.post("/api/students/register", json=weak).status_code == 422


# ---------------------------------------------------------------------------
# Card requests
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a card request needs a phone number, saves it on the profile
#          and blocks a second open request.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to inspect the student row.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_card_request_needs_phone_and_blocks_duplicates(api_client, seeded_engine):
    headers = auth_header(api_client, EXPIRED_STUDENT_EMAIL)

    missing = api_client.post(
        "/api/students/me/card-request", json={"sdt": "  "}, headers=headers
    )
    assert missing.status_code == 400
    assert missing.json()["detail"]["code"] == "SDT_REQUIRED"

    created = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0901234567"},
        headers=headers,
    )
    assert created.status_code == 200
    assert created.json()["TrangThai"] == "ChoDuyet"
    assert created.json()["SDT"] == "0901234567"

    with Session(seeded_engine) as session:
        assert session.get(SinhVien, "SV002").SDT == "0901234567"

    again = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0901234567"},
        headers=headers,
    )
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "REQUEST_PENDING"


# ********************************************************************
# Purpose: Verify a student whose card is still valid cannot request a new one.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_card_request_refused_while_card_is_valid(api_client):
    headers = auth_header(api_client, STUDENT_EMAIL)
    response = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0901234567"},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "CARD_NOT_EXPIRED"


# ********************************************************************
# Purpose: Verify an admin approval issues a new card for the configured period,
#          stamps the request and notifies the student.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to inspect card and notification rows.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_admin_approval_issues_card_and_notifies(api_client, seeded_engine):
    student_headers = auth_header(api_client, EXPIRED_STUDENT_EMAIL)
    created = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0901234567"},
        headers=student_headers,
    )
    ma_yeu_cau = created.json()["MaYeuCau"]

    admin = auth_header(api_client, ADMIN_EMAIL)
    queue = api_client.get(
        "/api/admin/card-requests", params={"status": "ChoDuyet"}, headers=admin
    )
    assert queue.status_code == 200
    assert any(item["MaYeuCau"] == ma_yeu_cau for item in queue.json())

    approved = api_client.post(
        f"/api/admin/card-requests/{ma_yeu_cau}/approve", headers=admin
    )
    assert approved.status_code == 200
    assert approved.json()["TrangThai"] == "DaDuyet"
    assert approved.json()["MaTT"] == "AD001"

    with Session(seeded_engine) as session:
        student = session.get(SinhVien, "SV002")
        assert student.NgayHetHanThe == date.today() + timedelta(days=CARD_VALID_DAYS)
        assert (
            session.scalar(
                select(ThongBao).where(ThongBao.MaSV == "SV002")
            )
            is not None
        )


# ********************************************************************
# Purpose: Verify a rejected request frees the student to submit a corrected one
#          instead of being blocked by an open request forever.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_rejection_allows_a_new_request(api_client):
    student = auth_header(api_client, EXPIRED_STUDENT_EMAIL)
    first = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0901234567"},
        headers=student,
    )
    ma_yeu_cau = first.json()["MaYeuCau"]

    admin = auth_header(api_client, ADMIN_EMAIL)
    rejected = api_client.post(
        f"/api/admin/card-requests/{ma_yeu_cau}/reject", headers=admin
    )
    assert rejected.status_code == 200
    assert rejected.json()["TrangThai"] == "TuChoi"

    again = api_client.post(
        "/api/students/me/card-request",
        json={"sdt": "0907654321"},
        headers=student,
    )
    assert again.status_code == 200
    assert again.json()["MaYeuCau"] != ma_yeu_cau


# ********************************************************************
# Purpose: Verify only administrators may read or decide card requests.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_card_request_queue_requires_admin(api_client):
    assert api_client.get("/api/admin/card-requests").status_code == 401
    student = auth_header(api_client, EXPIRED_STUDENT_EMAIL)
    assert (
        api_client.get("/api/admin/card-requests", headers=student).status_code == 403
    )
    staff = auth_header(api_client, STAFF_EMAIL)
    assert api_client.get("/api/admin/card-requests", headers=staff).status_code == 403


# ---------------------------------------------------------------------------
# Self-payment
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a student can settle their own fine through the simulated
#          transfer, recording the method and leaving the collector empty.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_student_self_payment_records_transfer(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-SELF-PAY", "SV001", "BS-VN000001-01")
    headers = auth_header(api_client, STUDENT_EMAIL)

    fines = api_client.get("/api/students/me/fines", headers=headers)
    assert fines.status_code == 200
    assert [row["MaPhieu"] for row in fines.json()] == ["PM-SELF-PAY"]

    paid = api_client.post(
        "/api/students/me/fines/PM-SELF-PAY/BS-VN000001-01/pay", headers=headers
    )
    assert paid.status_code == 200
    body = paid.json()
    assert body["TrangThaiPhat"] == "DaThanhToan"
    assert body["PhuongThuc"] == "ChuyenKhoan"
    assert body["MaTTThu"] is None
    assert body["TienPhat"] == 50000

    history = api_client.get("/api/students/me/payments", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["PhuongThuc"] == "ChuyenKhoan"


# ********************************************************************
# Purpose: Verify a student cannot pay another student's fine, and cannot pay the
#          same one twice.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_self_payment_ownership_and_double_pay(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-OTHER", "SV002", "BS-VN000001-01", fine=30000)
    headers = auth_header(api_client, STUDENT_EMAIL)

    foreign = api_client.post(
        "/api/students/me/fines/PM-OTHER/BS-VN000001-01/pay", headers=headers
    )
    assert foreign.status_code in (403, 404)

    make_fined_loan(seeded_engine, "PM-MINE", "SV001", "BS-VN000001-02", fine=20000)
    url = "/api/students/me/fines/PM-MINE/BS-VN000001-02/pay"
    assert api_client.post(url, headers=headers).status_code == 200
    second = api_client.post(url, headers=headers)
    assert second.status_code == 400
    assert second.json()["detail"]["code"] == "ALREADY_PAID"


# ********************************************************************
# Purpose: Verify a student cannot pay a fine for a book that has not come back,
#          because the amount is still growing.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_self_payment_refused_before_return(api_client, seeded_engine):
    with Session(seeded_engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu="PM-STILL-OUT",
                NgayYeuCau=datetime.now(),
                NgayMuon=date.today() - timedelta(days=20),
                HanTra=date.today() - timedelta(days=6),
                MaSV="SV001",
                MaTT="TT001",
                TrangThai="DaNhan",
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu="PM-STILL-OUT",
                MaBanSao="BS-VN000001-01",
                TrangThaiTra="ChuaTra",
                TienPhat=30000,
                TrangThaiPhat="ChuaThanhToan",
            )
        )
        session.commit()

    headers = auth_header(api_client, STUDENT_EMAIL)
    response = api_client.post(
        "/api/students/me/fines/PM-STILL-OUT/BS-VN000001-01/pay", headers=headers
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "FINE_BEFORE_RETURN"


# ---------------------------------------------------------------------------
# Payment history window
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the payment history only returns settled fines from the recent
#          window, for the student and for the librarian.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the paid rows.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_payment_history_covers_only_the_recent_window(api_client, seeded_engine):
    with Session(seeded_engine) as session:
        for ma_phieu, days_ago in (("PM-PAY-NEW", 2), ("PM-PAY-OLD", 40)):
            session.add(
                PhieuMuon(
                    MaPhieu=ma_phieu,
                    NgayYeuCau=datetime.now() - timedelta(days=days_ago + 20),
                    MaSV="SV001",
                    MaTT="TT001",
                    TrangThai="DaTraHet",
                )
            )
            session.flush()
            session.add(
                ChiTietPhieuMuon(
                    MaPhieu=ma_phieu,
                    MaBanSao=(
                        "BS-VN000001-01"
                        if ma_phieu == "PM-PAY-NEW"
                        else "BS-VN000001-02"
                    ),
                    TrangThaiTra="DaTra",
                    NgayTra=date.today() - timedelta(days=days_ago),
                    TinhTrangKhiTra="NguyenVen",
                    TienPhat=15000,
                    TrangThaiPhat="DaThanhToan",
                    NgayThanhToan=datetime.now() - timedelta(days=days_ago),
                    MaTTThu="TT001",
                    PhuongThuc="TienMat",
                )
            )
        session.commit()

    student = auth_header(api_client, STUDENT_EMAIL)
    mine = api_client.get("/api/students/me/payments", headers=student)
    assert mine.status_code == 200
    assert {row["MaPhieu"] for row in mine.json()} == {"PM-PAY-NEW"}

    staff = auth_header(api_client, STAFF_EMAIL)
    counter = api_client.get("/api/loans/fines/history", headers=staff)
    assert counter.status_code == 200
    assert {row["MaPhieu"] for row in counter.json()} == {"PM-PAY-NEW"}


# ********************************************************************
# Purpose: Verify payment history is scoped to the authenticated student and
#          unavailable to staff callers on the student route.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_payment_history_requires_student(api_client):
    assert api_client.get("/api/students/me/payments").status_code == 401
    assert api_client.get("/api/students/me/fines").status_code == 401
    staff = auth_header(api_client, STAFF_EMAIL)
    assert (
        api_client.get("/api/students/me/payments", headers=staff).status_code == 403
    )
    assert api_client.get("/api/students/me/fines", headers=staff).status_code == 403
