"""Ticket 09 tests: scheduled jobs and overdue tracking (spec §5.8).

Seams under test: the public functions in app.jobs.scheduler, plus the HTTP
contracts of GET /api/loans/overdue and POST /api/admin/jobs/run. Tests run
against a freshly seeded temporary SQLite database; direct database reads only
verify the side effects of those public calls (notifications and deletions).
"""

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import (
    ESCALATION_OVERDUE_DAYS,
    HISTORY_RETENTION_DAYS,
    OVERDUE_FINE_PER_DAY,
)
from app.jobs import scheduler
from app.models.entities import (
    BanSaoSach,
    ChiTietPhieuMuon,
    PhieuMuon,
    ThongBao,
)

from test_approvals import api_client, auth_header, seeded_engine

ADMIN_EMAIL = "admin@library.edu.vn"
STAFF_EMAIL = "thuthu@library.edu.vn"
STUDENT_EMAIL = "sv01@student.edu.vn"

REMINDER_TITLE = "Nhắc nhở sách quá hạn"
ESCALATION_TEXT = "[CẢNH BÁO NGHIÊM TRỌNG - QUÁ HẠN > 30 NGÀY]"


# ********************************************************************
# Purpose: Count today's reminder notifications belonging to one loan.
# Inputs: engine: Engine holding the notifications.
#         ma_phieu: Loan id encoded in the notification title.
# Returns: Number of matching ThongBao rows.
# Author: Sirinne
# last modified:
# ********************************************************************
def reminder_count(engine, ma_phieu):
    with Session(engine) as session:
        return session.scalar(
            select(func.count())
            .select_from(ThongBao)
            .where(ThongBao.TieuDe.contains(ma_phieu))
        )


# ********************************************************************
# Purpose: Change a seeded overdue loan's due date to a chosen number of days
#          before today, so escalation and filter thresholds are deterministic.
# Inputs: engine: Engine holding the loan.
#         ma_phieu: Loan id to update.
#         days_overdue: Number of days before today used as HanTra.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def set_days_overdue(engine, ma_phieu, days_overdue):
    with Session(engine) as session:
        session.get(PhieuMuon, ma_phieu).HanTra = date.today() - timedelta(
            days=days_overdue
        )
        session.commit()


# ********************************************************************
# Purpose: Insert a finished loan with a single line item for cleanup tests.
# Inputs: engine: Engine used for the insert.
#         ma_phieu: Loan id to assign.
#         status: DaTraHet or DaHuy.
#         requested_days_ago: Age of NgayYeuCau in days.
#         returned_days_ago: Age of the item's NgayTra in days.
#         fine_status: TrangThaiPhat of the line item.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def plant_finished_loan(
    engine, ma_phieu, status, requested_days_ago, returned_days_ago, fine_status
):
    today = date.today()
    with Session(engine) as session:
        copy = session.scalar(select(BanSaoSach).order_by(BanSaoSach.MaBanSao))
        session.add(
            PhieuMuon(
                MaPhieu=ma_phieu,
                NgayYeuCau=datetime.combine(
                    today - timedelta(days=requested_days_ago), datetime.min.time()
                ),
                MaSV="SV001",
                MaTT="TT001",
                TrangThai=status,
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu=ma_phieu,
                MaBanSao=copy.MaBanSao,
                NgayTra=today - timedelta(days=returned_days_ago),
                TrangThaiTra="DaTra",
                TinhTrangKhiTra="NguyenVen",
                TienPhat=0,
                TrangThaiPhat=fine_status,
            )
        )
        session.commit()


# ---------------------------------------------------------------------------
# Daily overdue reminders (REQ-021, EXP-08)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the daily job sends at most one reminder per loan per calendar
#          day, even when it is triggered twice on the same day.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_daily_reminders_are_deduplicated_per_loan_per_day(seeded_engine):
    # ********************************************************************
    # Purpose: Run the daily overdue-reminder job once against a fresh session
    #          so repeated runs can verify per-day notification deduplication.
    # Inputs: None.
    # Returns: Number of reminder notifications created by this job run.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def run_once():
        with Session(seeded_engine) as session:
            return scheduler.send_overdue_reminders(session)

    first = run_once()
    assert first >= 2  # both seeded DaNhan loans are overdue
    assert reminder_count(seeded_engine, "PM-SEED-SV002") == 1
    assert reminder_count(seeded_engine, "PM-SEED-SV003") == 1

    second = run_once()
    assert second == 0
    assert reminder_count(seeded_engine, "PM-SEED-SV002") == 1
    assert reminder_count(seeded_engine, "PM-SEED-SV003") == 1


# ********************************************************************
# Purpose: Verify the daily job opens an unpaid overdue fine on every borrowed
#          copy that is past its due date, charging days x OVERDUE_FINE_PER_DAY,
#          and that a second run on the same day does not duplicate the charge.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_overdue_job_creates_unpaid_fine_once_per_day(seeded_engine):
    with Session(seeded_engine) as session:
        loan = session.get(PhieuMuon, "PM-SEED-SV003")
        days_late = (date.today() - loan.HanTra).days
        expected = days_late * OVERDUE_FINE_PER_DAY

    with Session(seeded_engine) as session:
        assert scheduler.create_overdue_fines(session) >= 2

    with Session(seeded_engine) as session:
        item = session.scalar(
            select(ChiTietPhieuMuon).where(
                ChiTietPhieuMuon.MaPhieu == "PM-SEED-SV003"
            )
        )
        assert item.TienPhat == expected
        assert item.TrangThaiPhat == "ChuaThanhToan"
        assert "Quá hạn" in item.LyDoPhat

    # Re-running on the same day must not duplicate or inflate the charge.
    with Session(seeded_engine) as session:
        assert scheduler.create_overdue_fines(session) == 0

    with Session(seeded_engine) as session:
        item = session.scalar(
            select(ChiTietPhieuMuon).where(
                ChiTietPhieuMuon.MaPhieu == "PM-SEED-SV003"
            )
        )
        assert item.TienPhat == expected


# ********************************************************************
# Purpose: Verify the fine accrues with lateness, so a copy that stays out
#          longer carries a larger charge on the next daily run.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_overdue_fine_grows_with_days_late(seeded_engine):
    with Session(seeded_engine) as session:
        scheduler.create_overdue_fines(session, date.today())

    with Session(seeded_engine) as session:
        first = session.scalar(
            select(ChiTietPhieuMuon.TienPhat).where(
                ChiTietPhieuMuon.MaPhieu == "PM-SEED-SV003"
            )
        )

    with Session(seeded_engine) as session:
        scheduler.create_overdue_fines(session, date.today() + timedelta(days=3))

    with Session(seeded_engine) as session:
        later = session.scalar(
            select(ChiTietPhieuMuon.TienPhat).where(
                ChiTietPhieuMuon.MaPhieu == "PM-SEED-SV003"
            )
        )
    assert later == first + 3 * OVERDUE_FINE_PER_DAY


# ********************************************************************
# Purpose: Verify the daily fine job never reopens a fine that was already
#          collected, even when the copy is still out. Reopening it would make the
#          student pay the same debt twice.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_overdue_job_does_not_reopen_a_paid_fine(seeded_engine):
    with Session(seeded_engine) as session:
        copy = session.scalar(
            select(BanSaoSach).where(BanSaoSach.TinhTrang == "CoTheMuon")
        )
        session.add(
            PhieuMuon(
                MaPhieu="PM-PAID-STILL-OUT",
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
                MaPhieu="PM-PAID-STILL-OUT",
                MaBanSao=copy.MaBanSao,
                TrangThaiTra="ChuaTra",
                TienPhat=30000,
                TrangThaiPhat="DaThanhToan",
            )
        )
        session.commit()

    with Session(seeded_engine) as session:
        scheduler.create_overdue_fines(session)

    with Session(seeded_engine) as session:
        item = session.scalar(
            select(ChiTietPhieuMuon).where(
                ChiTietPhieuMuon.MaPhieu == "PM-PAID-STILL-OUT"
            )
        )
        assert item.TrangThaiPhat == "DaThanhToan"
        assert item.TienPhat == 30000


# ********************************************************************
# Purpose: Verify only loans more than ESCALATION_OVERDUE_DAYS late carry the
#          escalation warning in their notification body.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_escalation_warning_only_for_loans_over_threshold(seeded_engine):
    set_days_overdue(seeded_engine, "PM-SEED-SV002", ESCALATION_OVERDUE_DAYS + 1)
    set_days_overdue(seeded_engine, "PM-SEED-SV003", ESCALATION_OVERDUE_DAYS)

    with Session(seeded_engine) as session:
        scheduler.send_overdue_reminders(session)

    with Session(seeded_engine) as session:
        bodies = {
            ma_phieu: session.scalar(
                select(ThongBao.NoiDung).where(ThongBao.TieuDe.contains(ma_phieu))
            )
            for ma_phieu in ("PM-SEED-SV002", "PM-SEED-SV003")
        }
    assert ESCALATION_TEXT in bodies["PM-SEED-SV002"]
    assert ESCALATION_TEXT not in bodies["PM-SEED-SV003"]


# ---------------------------------------------------------------------------
# 90-day retention cleanup (REQ-013)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify cleanup deletes only finished loans whose activity is older
#          than the retention cutoff and which carry no unpaid fine.
# Inputs: seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_cleanup_preserves_unpaid_recent_and_newly_returned_loans(seeded_engine):
    old = HISTORY_RETENTION_DAYS + 10
    plant_finished_loan(
        seeded_engine, "PM-OLD-PAID", "DaTraHet", old, old, "DaThanhToan"
    )
    plant_finished_loan(
        seeded_engine, "PM-OLD-UNPAID", "DaTraHet", old, old, "ChuaThanhToan"
    )
    plant_finished_loan(
        seeded_engine, "PM-RECENT", "DaHuy", 1, 1, "DaThanhToan"
    )
    plant_finished_loan(
        seeded_engine, "PM-OLD-REQUEST-NEW-RETURN", "DaTraHet", old, 1, "KhongPhat"
    )

    with Session(seeded_engine) as session:
        result = scheduler.cleanup_history(session)

    assert result["deleted"] == 1
    with Session(seeded_engine) as session:
        ids = set(session.scalars(select(PhieuMuon.MaPhieu)).all())
    assert "PM-OLD-PAID" not in ids
    assert {"PM-OLD-UNPAID", "PM-RECENT", "PM-OLD-REQUEST-NEW-RETURN"} <= ids


# ********************************************************************
# Purpose: Verify VACUUM runs only when the cleanup actually removed rows.
# Inputs: seeded_engine: Seeded temporary engine.
#         monkeypatch: Pytest fixture used to spy on the VACUUM helper.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_vacuum_runs_only_when_rows_were_deleted(seeded_engine, monkeypatch):
    calls = []
    monkeypatch.setattr(
        scheduler, "_vacuum", lambda engine: calls.append(engine)
    )
    old = HISTORY_RETENTION_DAYS + 10
    plant_finished_loan(
        seeded_engine, "PM-OLD-PAID", "DaTraHet", old, old, "DaThanhToan"
    )

    with Session(seeded_engine) as session:
        first = scheduler.cleanup_history(session)
    assert first["vacuumed"] is True
    assert len(calls) == 1

    with Session(seeded_engine) as session:
        second = scheduler.cleanup_history(session)
    assert second == {"deleted": 0, "vacuumed": False}
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# Librarian overdue listing and manual trigger
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the overdue endpoint exposes days late, student contact and
#          card status, and honours min_days and escalated_only filters.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_overdue_endpoint_reports_details_and_filters(api_client, seeded_engine):
    staff = auth_header(api_client, STAFF_EMAIL)
    set_days_overdue(seeded_engine, "PM-SEED-SV002", ESCALATION_OVERDUE_DAYS + 2)
    set_days_overdue(seeded_engine, "PM-SEED-SV003", 5)

    response = api_client.get("/api/loans/overdue", headers=staff)
    assert response.status_code == 200
    body = response.json()
    by_loan = {row["MaPhieu"]: row for row in body}
    assert set(by_loan) == {"PM-SEED-SV002", "PM-SEED-SV003"}
    expired = by_loan["PM-SEED-SV002"]
    assert expired["MaSV"] == "SV002"
    assert expired["Email"] == "sv02@student.edu.vn"
    assert expired["OverdueDays"] == ESCALATION_OVERDUE_DAYS + 2
    assert expired["IsCardExpired"] is True
    assert expired["IsEscalated"] is True
    assert by_loan["PM-SEED-SV003"]["IsCardExpired"] is False

    escalated = api_client.get(
        "/api/loans/overdue",
        params={"escalated_only": "true"},
        headers=staff,
    )
    assert [row["MaPhieu"] for row in escalated.json()] == ["PM-SEED-SV002"]

    min_days = api_client.get(
        "/api/loans/overdue", params={"min_days": 10}, headers=staff
    )
    assert [row["MaPhieu"] for row in min_days.json()] == ["PM-SEED-SV002"]

    none = api_client.get(
        "/api/loans/overdue", params={"min_days": 100}, headers=staff
    )
    assert none.json() == []

    student = auth_header(api_client, STUDENT_EMAIL)
    forbidden = api_client.get("/api/loans/overdue", headers=student)
    assert forbidden.status_code == 403


# ********************************************************************
# Purpose: Verify only an Admin can trigger both maintenance jobs manually and
#          that the trigger actually creates the day's reminders.
# Inputs: api_client: Seeded TestClient fixture.
#         seeded_engine: Seeded temporary engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_manual_job_run_is_admin_only_and_creates_reminders(
    api_client, seeded_engine
):
    staff = auth_header(api_client, STAFF_EMAIL)
    assert api_client.post("/api/admin/jobs/run", headers=staff).status_code == 403

    admin = auth_header(api_client, ADMIN_EMAIL)
    before = reminder_count(seeded_engine, "PM-SEED-SV002")
    response = api_client.post("/api/admin/jobs/run", headers=admin)
    assert response.status_code == 200
    body = response.json()
    assert body["reminders_created"] >= 2
    assert body["loans_deleted"] == 0
    assert body["vacuumed"] is False
    assert reminder_count(seeded_engine, "PM-SEED-SV002") == before + 1
