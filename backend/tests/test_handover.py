"""Ticket 07 tests: counter handover verification (spec §5.5).

The seam under test is the public HTTP contract of POST /api/loans/{ma_phieu}/handover.
Tests run against a freshly seeded temporary SQLite database, with direct
database assertions for the copy status and due date side effects.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.config import DEFAULT_LOAN_DAYS
from app.models.entities import BanSaoSach, PhieuMuon

from test_approvals import api_client, auth_header, make_pending_loan, seeded_engine

STAFF_EMAIL = "thuthu@library.edu.vn"
STUDENT_EMAIL = "sv01@student.edu.vn"
RESERVED_COPY = "BS-VN000001-01"
MISMATCH_MESSAGE = (
    "Cảnh báo sai sách! Mã bản sao quét được không khớp với phiếu yêu cầu."
)


# ********************************************************************
# Purpose: Verify handover is refused while the loan is not SanSangNhan.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_handover_rejects_wrong_state(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-H-STATE", "SV001", RESERVED_COPY, status="DangChuanBi"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-H-STATE/handover",
        json={"ma_sv": "SV001", "ma_ban_sao": RESERVED_COPY},
        headers=staff,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_STATE"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-H-STATE")
        assert loan.TrangThai == "DangChuanBi"
        assert loan.NgayMuon is None
        assert loan.HanTra is None
        assert session.get(BanSaoSach, RESERVED_COPY).TinhTrang == "DangGiuCho"


# ********************************************************************
# Purpose: Verify the scanned student id must own the loan.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_handover_rejects_wrong_student(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-H-STUDENT", "SV001", RESERVED_COPY, status="SanSangNhan"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-H-STUDENT/handover",
        json={"ma_sv": "SV002", "ma_ban_sao": RESERVED_COPY},
        headers=staff,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "STUDENT_MISMATCH"

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-H-STUDENT")
        assert loan.TrangThai == "SanSangNhan"
        assert loan.NgayMuon is None
        assert session.get(BanSaoSach, RESERVED_COPY).TinhTrang == "DangGiuCho"


# ********************************************************************
# Purpose: Verify a wrong scanned copy returns the exact BOOK_MISMATCH warning
#          and leaves the loan and the reserved copy untouched.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_handover_blocks_book_mismatch_without_side_effects(api_client, seeded_engine):
    make_pending_loan(
        seeded_engine, "PM-H-BOOK", "SV001", RESERVED_COPY, status="SanSangNhan"
    )
    staff = auth_header(api_client, STAFF_EMAIL)

    response = api_client.post(
        "/api/loans/PM-H-BOOK/handover",
        json={"ma_sv": "SV001", "ma_ban_sao": "BS-GBC315766-01"},
        headers=staff,
    )
    assert response.status_code == 400
    assert response.json()["detail"] == {
        "code": "BOOK_MISMATCH",
        "message": MISMATCH_MESSAGE,
    }

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-H-BOOK")
        assert loan.TrangThai == "SanSangNhan"
        assert loan.NgayMuon is None
        assert loan.HanTra is None
        assert session.get(BanSaoSach, RESERVED_COPY).TinhTrang == "DangGiuCho"


# ********************************************************************
# Purpose: Verify an exact scan moves the loan to DaNhan, stamps the due date
#          from config, records staff and marks the copy as borrowed.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Engine used to plant and inspect the fixture loan.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_handover_exact_match_stamps_due_date_and_borrows_copy(
    api_client, seeded_engine
):
    make_pending_loan(
        seeded_engine, "PM-H-OK", "SV001", RESERVED_COPY, status="SanSangNhan"
    )
    staff = auth_header(api_client, STAFF_EMAIL)
    today = date.today()

    response = api_client.post(
        "/api/loans/PM-H-OK/handover",
        json={"ma_sv": "SV001", "ma_ban_sao": RESERVED_COPY},
        headers=staff,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["MaPhieu"] == "PM-H-OK"
    assert body["TrangThai"] == "DaNhan"
    assert body["MaTT"] == "TT001"
    assert body["MaBanSao"] == RESERVED_COPY
    assert body["NgayMuon"] == today.isoformat()
    assert body["HanTra"] == (today + timedelta(days=DEFAULT_LOAN_DAYS)).isoformat()

    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-H-OK")
        assert loan.TrangThai == "DaNhan"
        assert loan.NgayMuon == today
        assert loan.HanTra == today + timedelta(days=DEFAULT_LOAN_DAYS)
        assert loan.MaTT == "TT001"
        assert session.get(BanSaoSach, RESERVED_COPY).TinhTrang == "DangMuon"


# ********************************************************************
# Purpose: Verify handover is staff-only, like the other librarian routes.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_handover_requires_staff(api_client):
    payload = {"ma_sv": "SV001", "ma_ban_sao": RESERVED_COPY}
    assert (
        api_client.post("/api/loans/PM-ANY/handover", json=payload).status_code == 401
    )
    student = auth_header(api_client, STUDENT_EMAIL)
    assert (
        api_client.post(
            "/api/loans/PM-ANY/handover", json=payload, headers=student
        ).status_code
        == 403
    )
