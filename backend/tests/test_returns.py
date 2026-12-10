"""Ticket 08 tests: counter returns, overdue fines and payment (spec §5.6).

The seam under test is the public HTTP contract of the three counter endpoints.
Tests run against a freshly seeded temporary SQLite database; direct database
assertions verify copy status, fine status and loan completion side effects.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEFAULT_COVER_PRICE, OVERDUE_FINE_PER_DAY
from app.models.entities import BanSaoSach, ChiTietPhieuMuon, PhieuMuon

from test_approvals import api_client, auth_header, seeded_engine

STAFF_EMAIL = "thuthu@library.edu.vn"
STUDENT_EMAIL = "sv01@student.edu.vn"

EXPIRED_CARD_STUDENT = "SV002"
VALID_CARD_STUDENT = "SV003"
EXPIRED_LOAN = "PM-SEED-SV002"
EXPIRED_COPY = "BS-GBC315766-01"
VALID_LOAN = "PM-SEED-SV003"
VALID_COPY = "BS-GBC397766-01"


# ********************************************************************
# Purpose: Plant a DaNhan loan with an overdue due date and arbitrary copies.
# Inputs: engine: Engine used to insert the fixture.
#         ma_phieu: Loan id to assign.
#         ma_sv: Owning student id.
#         ma_ban_sao_list: Copy barcodes to borrow (flipped to DangMuon).
#         days_overdue: Days from today used as the due date.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_overdue_loan(engine, ma_phieu, ma_sv, ma_ban_sao_list, days_overdue=5):
    with Session(engine) as session:
        loan = PhieuMuon(
            MaPhieu=ma_phieu,
            NgayYeuCau=datetime.now(),
            NgayMuon=date.today() - timedelta(days=days_overdue + 14),
            HanTra=date.today() - timedelta(days=days_overdue),
            MaSV=ma_sv,
            MaTT="TT001",
            TrangThai="DaNhan",
        )
        session.add(loan)
        session.flush()
        for ma_ban_sao in ma_ban_sao_list:
            session.add(
                ChiTietPhieuMuon(
                    MaPhieu=ma_phieu,
                    MaBanSao=ma_ban_sao,
                    TrangThaiTra="ChuaTra",
                    TienPhat=0,
                    TrangThaiPhat="KhongPhat",
                )
            )
            session.get(BanSaoSach, ma_ban_sao).TinhTrang = "DangMuon"
        session.commit()


# ********************************************************************
# Purpose: Read one loan line item directly from the test database.
# Inputs: engine: Engine holding the loan.
#         ma_phieu: Loan id whose item is read.
# Returns: The ChiTietPhieuMuon row.
# Author: Sirinne
# last modified:
# ********************************************************************
def first_item(engine, ma_phieu):
    with Session(engine) as session:
        return session.scalar(
            select(ChiTietPhieuMuon).where(ChiTietPhieuMuon.MaPhieu == ma_phieu)
        )


# ---------------------------------------------------------------------------
# Counter lookup (§5.6, REQ-008)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify lookup returns loan details, card expiry, cover price and a
#          live fine preview for the expired-card demo loan.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine holding the seeded demo loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_lookup_returns_details_and_expired_card_preview(api_client, seeded_engine):
    staff = auth_header(api_client, STAFF_EMAIL)
    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, EXPIRED_LOAN)
        expected_days = (date.today() - loan.HanTra).days

    response = api_client.get(
        "/api/loans/counter/lookup",
        params={"ma_sv": EXPIRED_CARD_STUDENT, "ma_ban_sao": EXPIRED_COPY},
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["MaPhieu"] == EXPIRED_LOAN
    assert body["MaSV"] == EXPIRED_CARD_STUDENT
    assert body["MaBanSao"] == EXPIRED_COPY
    assert body["MaDauSach"] == "DS-GBC315766"
    assert body["HanTra"] == loan.HanTra.isoformat()
    assert body["GiaBia"] == DEFAULT_COVER_PRICE
    assert body["OverdueDays"] == expected_days > 0
    assert body["IsCardExpired"] is True
    assert body["OverdueFine"] == expected_days * OVERDUE_FINE_PER_DAY


# ********************************************************************
# Purpose: Verify a valid card still reports overdue days but no fine preview.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine holding the seeded demo loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_lookup_valid_card_previews_zero_fine(api_client, seeded_engine):
    staff = auth_header(api_client, STAFF_EMAIL)
    response = api_client.get(
        "/api/loans/counter/lookup",
        params={"ma_sv": VALID_CARD_STUDENT, "ma_ban_sao": VALID_COPY},
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["MaPhieu"] == VALID_LOAN
    assert body["OverdueDays"] > 0
    assert body["IsCardExpired"] is False
    # Lateness is fined regardless of card validity under the current rule.
    assert body["OverdueFine"] == body["OverdueDays"] * OVERDUE_FINE_PER_DAY


# ********************************************************************
# Purpose: Verify lookup of a loan/copy that is not out returns 404.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_lookup_missing_open_loan_returns_404(api_client):
    staff = auth_header(api_client, STAFF_EMAIL)
    response = api_client.get(
        "/api/loans/counter/lookup",
        params={"ma_sv": VALID_CARD_STUDENT, "ma_ban_sao": "BS-KHONG-TON-TAI"},
        headers=staff,
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "LOAN_NOT_FOUND"


# ********************************************************************
# Purpose: Verify lookup is staff-only, rejecting anonymous and student callers.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_lookup_requires_staff(api_client):
    params = {"ma_sv": VALID_CARD_STUDENT, "ma_ban_sao": VALID_COPY}
    assert api_client.get("/api/loans/counter/lookup", params=params).status_code == 401
    student = auth_header(api_client, STUDENT_EMAIL)
    assert (
        api_client.get(
            "/api/loans/counter/lookup", params=params, headers=student
        ).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# Return processing (§5.6, REQ-008, REQ-017)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a late return with a valid card charges nothing and completes
#          the loan while restoring the copy to borrowable.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine holding the seeded demo loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_late_return_with_valid_card_charges_fine(api_client, seeded_engine):
    staff = auth_header(api_client, STAFF_EMAIL)
    with Session(seeded_engine) as session:
        expected_days = (date.today() - session.get(PhieuMuon, VALID_LOAN).HanTra).days

    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": VALID_LOAN,
            "ma_ban_sao": VALID_COPY,
            "condition": "NguyenVen",
        },
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["OverdueDays"] == expected_days
    assert body["OverdueFine"] == expected_days * OVERDUE_FINE_PER_DAY
    assert body["TienPhat"] == expected_days * OVERDUE_FINE_PER_DAY
    assert body["TrangThaiPhat"] == "ChuaThanhToan"
    assert body["TrangThaiTra"] == "DaTra"
    assert body["LoanTrangThai"] == "DaTraHet"
    assert body["NgayTra"] == date.today().isoformat()

    item = first_item(seeded_engine, VALID_LOAN)
    assert item.TrangThaiTra == "DaTra"
    assert item.NgayTra == date.today()
    assert item.TienPhat == expected_days * OVERDUE_FINE_PER_DAY
    assert item.TrangThaiPhat == "ChuaThanhToan"
    with Session(seeded_engine) as session:
        assert session.get(BanSaoSach, VALID_COPY).TinhTrang == "CoTheMuon"
        assert session.get(PhieuMuon, VALID_LOAN).TrangThai == "DaTraHet"


# ********************************************************************
# Purpose: Verify a late return with an expired card charges days x 5000 and
#          creates an unpaid fine with a descriptive reason.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine holding the seeded demo loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_late_return_with_expired_card_charges_fine(api_client, seeded_engine):
    staff = auth_header(api_client, STAFF_EMAIL)
    with Session(seeded_engine) as session:
        expected_days = (
            date.today() - session.get(PhieuMuon, EXPIRED_LOAN).HanTra
        ).days

    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": EXPIRED_LOAN,
            "ma_ban_sao": EXPIRED_COPY,
            "condition": "NguyenVen",
        },
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["OverdueDays"] == expected_days
    assert body["OverdueFine"] == expected_days * OVERDUE_FINE_PER_DAY
    assert body["ConditionFee"] == 0
    assert body["TienPhat"] == expected_days * OVERDUE_FINE_PER_DAY
    assert body["TrangThaiPhat"] == "ChuaThanhToan"
    assert "Quá hạn" in body["LyDoPhat"]

    item = first_item(seeded_engine, EXPIRED_LOAN)
    assert item.TienPhat == expected_days * OVERDUE_FINE_PER_DAY
    assert item.TrangThaiPhat == "ChuaThanhToan"
    with Session(seeded_engine) as session:
        assert session.get(BanSaoSach, EXPIRED_COPY).TinhTrang == "CoTheMuon"


# ********************************************************************
# Purpose: Verify a damaged return charges half the cover price and marks the
#          copy BiHong while keeping the item returned.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_damaged_return_charges_half_cover(api_client, seeded_engine):
    copy = "BS-VN000001-01"
    make_overdue_loan(seeded_engine, "PM-R-DAMAGE", "SV001", [copy])
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": "PM-R-DAMAGE",
            "ma_ban_sao": copy,
            "condition": "HuHong",
            "note": "Gáy sách bị rách",
        },
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    # The fixture is 5 days overdue, so the condition fee carries that on top.
    overdue = body["OverdueDays"] * OVERDUE_FINE_PER_DAY
    assert body["ConditionFee"] == int(DEFAULT_COVER_PRICE * 0.5)
    assert body["TienPhat"] == int(DEFAULT_COVER_PRICE * 0.5) + overdue
    assert body["TrangThaiTra"] == "DaTra"
    assert body["TinhTrangKhiTra"] == "HuHong"
    assert body["TrangThaiPhat"] == "ChuaThanhToan"
    assert "Gáy sách bị rách" in body["LyDoPhat"]

    with Session(seeded_engine) as session:
        assert session.get(BanSaoSach, copy).TinhTrang == "BiHong"
        assert session.get(PhieuMuon, "PM-R-DAMAGE").TrangThai == "DaTraHet"


# ********************************************************************
# Purpose: Verify a lost return keeps the item status Mat (not DaTra), leaves
#          NgayTra empty, marks the copy Mat and charges the full cover price.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_lost_return_marks_item_mat_and_charges_full_cover(api_client, seeded_engine):
    copy = "BS-VN000001-02"
    make_overdue_loan(seeded_engine, "PM-R-LOST", "SV001", [copy])
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": "PM-R-LOST",
            "ma_ban_sao": copy,
            "condition": "Mat",
        },
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    overdue = body["OverdueDays"] * OVERDUE_FINE_PER_DAY
    assert body["ConditionFee"] == DEFAULT_COVER_PRICE
    assert body["TienPhat"] == DEFAULT_COVER_PRICE + overdue
    assert body["TrangThaiTra"] == "Mat"
    assert body["TinhTrangKhiTra"] == "Mat"
    assert body["NgayTra"] is None
    assert body["TrangThaiPhat"] == "ChuaThanhToan"

    with Session(seeded_engine) as session:
        assert session.get(BanSaoSach, copy).TinhTrang == "Mat"
        assert session.get(PhieuMuon, "PM-R-LOST").TrangThai == "DaTraHet"
    item = first_item(seeded_engine, "PM-R-LOST")
    assert item.NgayTra is None


# ********************************************************************
# Purpose: Verify an unsupported condition is rejected before any write.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_return_rejects_unknown_condition(api_client):
    staff = auth_header(api_client, STAFF_EMAIL)
    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": VALID_LOAN,
            "ma_ban_sao": VALID_COPY,
            "condition": "KhongCo",
        },
        headers=staff,
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Payment confirmation and loan completion (§5.6, REQ-017)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify paying a fine sets DaThanhToan without altering the return
#          status of the item.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to inspect the fine status.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_payment_marks_fine_paid_without_touching_return_status(
    api_client, seeded_engine
):
    make_overdue_loan(seeded_engine, "PM-R-PAY", "SV001", ["BS-VN000001-01"])
    staff = auth_header(api_client, STAFF_EMAIL)
    assert (
        api_client.post(
            "/api/loans/counter/return",
            json={
                "ma_phieu": "PM-R-PAY",
                "ma_ban_sao": "BS-VN000001-01",
                "condition": "HuHong",
            },
            headers=staff,
        ).status_code
        == 200
    )

    response = api_client.post(
        "/api/loans/PM-R-PAY/items/BS-VN000001-01/pay", headers=staff
    )
    assert response.status_code == 200
    body = response.json()
    assert body["TrangThaiPhat"] == "DaThanhToan"
    assert body["TrangThaiTra"] == "DaTra"

    item = first_item(seeded_engine, "PM-R-PAY")
    assert item.TrangThaiPhat == "DaThanhToan"
    assert item.TrangThaiTra == "DaTra"
    # Damaged fee plus the 5 overdue days of the fixture.
    assert item.TienPhat == int(DEFAULT_COVER_PRICE * 0.5) + 5 * OVERDUE_FINE_PER_DAY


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
                LyDoPhat="Quá hạn 6 ngày",
            )
        )
        session.commit()


# ********************************************************************
# Purpose: Verify collecting a fine records the amount, the collecting librarian
#          and the payment time while leaving the return status untouched.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_pay_fine_records_staff_and_timestamp(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-PAY-OK", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-PAY-OK/items/BS-VN000001-01/pay", headers=staff
    )
    assert response.status_code == 200
    body = response.json()
    assert body["TrangThaiPhat"] == "DaThanhToan"
    assert body["TrangThaiTra"] == "DaTra"
    assert body["TienPhat"] == 50000
    assert body["MaTTThu"] == "TT001"
    assert body["NgayThanhToan"] is not None

    item = first_item(seeded_engine, "PM-PAY-OK")
    assert item.TrangThaiPhat == "DaThanhToan"
    assert item.MaTTThu == "TT001"
    assert item.NgayThanhToan is not None


# ********************************************************************
# Purpose: Verify a second collection on the same item is refused so nobody can
#          take the money twice.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_pay_fine_twice_returns_400(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-PAY-TWICE", "SV001", "BS-VN000001-01")
    staff = auth_header(api_client, STAFF_EMAIL)
    url = "/api/loans/PM-PAY-TWICE/items/BS-VN000001-01/pay"

    assert api_client.post(url, headers=staff).status_code == 200
    second = api_client.post(url, headers=staff)
    assert second.status_code == 400
    assert second.json()["detail"]["code"] == "ALREADY_PAID"


# ********************************************************************
# Purpose: Verify money cannot be collected while the copy is still out, because
#          the overdue fine keeps growing until the book comes back.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_pay_fine_before_return_returns_400(api_client, seeded_engine):
    copy = "BS-VN000001-01"
    make_overdue_loan(seeded_engine, "PM-PAY-EARLY", "SV001", [copy])
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        f"/api/loans/PM-PAY-EARLY/items/{copy}/pay", headers=staff
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "FINE_BEFORE_RETURN"
    assert first_item(seeded_engine, "PM-PAY-EARLY").TrangThaiPhat == "KhongPhat"


# ********************************************************************
# Purpose: Verify an item with no charge cannot be marked paid, which would hide
#          the absence of a fine behind a false receipt.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_pay_fine_without_fine_returns_400(api_client, seeded_engine):
    make_fined_loan(
        seeded_engine, "PM-PAY-ZERO", "SV001", "BS-VN000001-01", fine=0
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-PAY-ZERO/items/BS-VN000001-01/pay", headers=staff
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "NO_FINE"


# ********************************************************************
# Purpose: Verify only the librarian role may collect a fine: students and admins
#          are refused, as are anonymous callers.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_pay_fine_requires_librarian(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-PAY-ROLE", "SV001", "BS-VN000001-01")
    url = "/api/loans/PM-PAY-ROLE/items/BS-VN000001-01/pay"

    assert api_client.post(url).status_code == 401
    student = auth_header(api_client, STUDENT_EMAIL)
    assert api_client.post(url, headers=student).status_code == 403
    admin = auth_header(api_client, "admin@library.edu.vn")
    assert api_client.post(url, headers=admin).status_code == 403

    assert first_item(seeded_engine, "PM-PAY-ROLE").TrangThaiPhat == "ChuaThanhToan"


# ********************************************************************
# Purpose: Verify the fines list shows only unpaid items, filters by student and
#          reports the summed debt of the whole filter.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant the loans.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_fines_list_filters_by_student_and_sums_debt(api_client, seeded_engine):
    make_fined_loan(seeded_engine, "PM-FINE-SV1", "SV001", "BS-VN000001-01", fine=30000)
    make_fined_loan(seeded_engine, "PM-FINE-SV1B", "SV001", "BS-VN000001-02", fine=20000)
    make_fined_loan(seeded_engine, "PM-FINE-SV3", "SV003", "BS-GBC397766-01", fine=7000)
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.get(
        "/api/loans/fines", params={"ma_sv": "SV001"}, headers=staff
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["tong_tien"] == 50000
    assert {row["MaPhieu"] for row in body["items"]} == {
        "PM-FINE-SV1",
        "PM-FINE-SV1B",
    }
    assert all(row["TenSV"] for row in body["items"])

    # A paid fine must disappear from the list.
    assert (
        api_client.post(
            "/api/loans/PM-FINE-SV1/items/BS-VN000001-01/pay", headers=staff
        ).status_code
        == 200
    )
    after = api_client.get("/api/loans/fines", params={"ma_sv": "SV001"}, headers=staff)
    assert after.json()["total"] == 1
    assert after.json()["tong_tien"] == 20000


# ********************************************************************
# Purpose: Verify the fines list is librarian-only and rejects the student role.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_fines_list_requires_librarian(api_client):
    assert api_client.get("/api/loans/fines").status_code == 401
    student = auth_header(api_client, STUDENT_EMAIL)
    assert api_client.get("/api/loans/fines", headers=student).status_code == 403
    admin = auth_header(api_client, "admin@library.edu.vn")
    assert api_client.get("/api/loans/fines", headers=admin).status_code == 403


# ********************************************************************
# Purpose: Verify multi-item loans stay DaNhan until every item is DaTra or Mat.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_loan_completes_only_when_all_items_returned(api_client, seeded_engine):
    first_copy = "BS-VN000001-01"
    second_copy = "BS-VN000001-02"
    make_overdue_loan(
        seeded_engine, "PM-R-MULTI", "SV001", [first_copy, second_copy]
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    for ma_ban_sao, condition in ((first_copy, "NguyenVen"), (second_copy, "Mat")):
        response = api_client.post(
            "/api/loans/counter/return",
            json={
                "ma_phieu": "PM-R-MULTI",
                "ma_ban_sao": ma_ban_sao,
                "condition": condition,
            },
            headers=staff,
        )
        assert response.status_code == 200

    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-R-MULTI").TrangThai == "DaTraHet"


# ********************************************************************
# Purpose: Verify a loan with one item still out is not marked DaTraHet.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_loan_stays_open_while_one_item_is_unreturned(api_client, seeded_engine):
    first_copy = "BS-VN000001-01"
    second_copy = "BS-VN000001-02"
    make_overdue_loan(
        seeded_engine, "PM-R-PARTIAL", "SV001", [first_copy, second_copy]
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/counter/return",
        json={
            "ma_phieu": "PM-R-PARTIAL",
            "ma_ban_sao": first_copy,
            "condition": "NguyenVen",
        },
        headers=staff,
    )
    assert response.status_code == 200
    assert response.json()["LoanTrangThai"] == "DaNhan"
    with Session(seeded_engine) as session:
        assert session.get(PhieuMuon, "PM-R-PARTIAL").TrangThai == "DaNhan"
