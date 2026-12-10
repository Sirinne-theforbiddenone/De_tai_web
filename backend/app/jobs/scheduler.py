"""Daily overdue reminders and 90-day history cleanup (spec §5.8)."""

from datetime import date, datetime, time, timedelta
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import Session

from .. import config
from ..database import SessionLocal
from ..models.entities import ChiTietPhieuMuon, PhieuMuon, ThongBao
from ..services.notification_service import create_notification

REMINDER_TITLE = "Nhắc nhở sách quá hạn"
ESCALATION_WARNING = "[CẢNH BÁO NGHIÊM TRỌNG - QUÁ HẠN > 30 NGÀY]"
FINISHED_STATUSES = ("DaTraHet", "DaHuy")
UNRETURNED_STATUS = "ChuaTra"
UNPAID_STATUS = "ChuaThanhToan"
PAID_STATUS = "DaThanhToan"

_scheduler: BackgroundScheduler | None = None


# ******************************************************************
# Purpose: Write one Vietnamese reminder per overdue loan, deduplicated by
#          loan id and calendar day. Loans more than ESCALATION_OVERDUE_DAYS
#          late additionally carry the escalation warning.
# Inputs: db: Database session holding the job's transaction.
#         today: Reference date; defaults to the current local date.
# Returns: Number of reminders newly inserted (committed).
# Author: Sirinne
# last modified:
# ******************************************************************
def send_overdue_reminders(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    unreturned = exists(
        select(1).where(
            ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu,
            ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
        )
    )
    loans = db.scalars(
        select(PhieuMuon)
        .where(
            PhieuMuon.TrangThai == "DaNhan",
            PhieuMuon.HanTra < today,
            unreturned,
        )
        .order_by(PhieuMuon.MaPhieu)
    ).all()

    created = 0
    for loan in loans:
        days_late = (today - loan.HanTra).days
        title = f"{REMINDER_TITLE} - {loan.MaPhieu}"
        already_sent = db.scalar(
            select(func.count())
            .select_from(ThongBao)
            .where(
                ThongBao.MaSV == loan.MaSV,
                ThongBao.TieuDe == title,
                func.date(ThongBao.ThoiGian) == today.isoformat(),
            )
        )
        if already_sent:
            continue

        warning = (
            f"{ESCALATION_WARNING} "
            if days_late > config.ESCALATION_OVERDUE_DAYS
            else ""
        )
        body = (
            f"{warning}Phiếu {loan.MaPhieu} đã quá hạn {days_late} ngày "
            f"(hạn trả {loan.HanTra}). Vui lòng trả sách sớm."
        )
        notification = create_notification(db, loan.MaSV, title, body)
        # Pin ThoiGian to the job's date so dedup never depends on the server clock.
        notification.ThoiGian = datetime.combine(today, time.min)
        created += 1
    if created:
        db.commit()
    return created


# ******************************************************************
# Purpose: Create the overdue fine record for a loan that has passed its due
#          date without being returned. Every late loan is fined, so the amount
#          is days * OVERDUE_FINE_PER_DAY and grows with each day the book stays
#          out. Runs idempotently: an item already carrying an unpaid fine is
#          updated in place instead of being duplicated.
# Inputs: db: Database session holding the job's transaction.
#         today: Reference date; defaults to the current local date.
# Returns: Number of fine records created or refreshed (committed).
# Author: Sirinne
# last modified:
# ******************************************************************
def create_overdue_fines(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    overdue_items = db.execute(
        select(ChiTietPhieuMuon, PhieuMuon)
        .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
        .where(
            PhieuMuon.TrangThai == "DaNhan",
            PhieuMuon.HanTra < today,
            ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
        )
        .order_by(ChiTietPhieuMuon.MaPhieu, ChiTietPhieuMuon.MaBanSao)
    ).all()

    touched = 0
    for item, loan in overdue_items:
        # Never reopen a fine that was already collected: paying it again is the
        # worst bug this job could cause.
        if item.TrangThaiPhat == PAID_STATUS:
            continue
        days_late = (today - loan.HanTra).days
        fine = days_late * config.OVERDUE_FINE_PER_DAY
        # A lost/damaged fee already recorded on this item must not be overwritten.
        if item.TienPhat == fine and item.TrangThaiPhat == UNPAID_STATUS:
            continue
        item.TienPhat = max(item.TienPhat or 0, fine)
        item.TrangThaiPhat = UNPAID_STATUS
        reason = (
            f"Quá hạn {days_late} ngày × {config.OVERDUE_FINE_PER_DAY}đ = {fine}đ"
        )
        item.LyDoPhat = f"{item.LyDoPhat}; {reason}" if item.LyDoPhat else reason
        touched += 1
    if touched:
        db.commit()
    return touched


# ******************************************************************
# Purpose: Reclaim SQLite free space after a cleanup. AUTOCOMMIT is required
#          because SQLite refuses VACUUM inside an open transaction.
# Inputs: engine: Engine whose SQLite database should be vacuumed.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _vacuum(engine: Any) -> None:
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("VACUUM")


# ******************************************************************
# Purpose: Delete finished loans whose latest activity predates the retention
#          cutoff, but never one with an unpaid fine. VACUUM only when rows
#          were actually removed.
# Inputs: db: Database session holding the job's transaction.
#         today: Reference date; defaults to the current local date.
# Returns: Dictionary with the number of deleted loans and a vacuumed flag.
# Author: Sirinne
# last modified:
# ******************************************************************
def cleanup_history(db: Session, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    cutoff = today - timedelta(days=config.HISTORY_RETENTION_DAYS)
    candidates = db.scalars(
        select(PhieuMuon).where(PhieuMuon.TrangThai.in_(FINISHED_STATUSES))
    ).all()

    to_delete: list[str] = []
    for loan in candidates:
        if loan.NgayYeuCau is not None and loan.NgayYeuCau.date() >= cutoff:
            continue
        items = db.scalars(
            select(ChiTietPhieuMuon).where(ChiTietPhieuMuon.MaPhieu == loan.MaPhieu)
        ).all()
        if any(item.NgayTra is not None and item.NgayTra >= cutoff for item in items):
            continue
        if any(item.TrangThaiPhat == UNPAID_STATUS for item in items):
            continue
        to_delete.append(loan.MaPhieu)

    deleted = 0
    if to_delete:
        deleted = db.execute(
            delete(PhieuMuon).where(PhieuMuon.MaPhieu.in_(to_delete))
        ).rowcount
        db.commit()
    vacuumed = False
    if deleted:
        _vacuum(db.get_bind())
        vacuumed = True
    return {"deleted": deleted, "vacuumed": vacuumed}


# ******************************************************************
# Purpose: Run both daily jobs in order, using the caller's session when given
#          or a fresh one for the scheduler. Shared by the cron job and the
#          Admin-only manual trigger endpoint.
# Inputs: db: Optional database session; a new SessionLocal is used when None.
# Returns: Dictionary with reminders_created, loans_deleted and vacuumed.
# Author: Sirinne
# last modified:
# ******************************************************************
def run_daily_jobs(db: Session | None = None) -> dict[str, Any]:
    own_session = db is None
    session = db if db is not None else SessionLocal()
    try:
        reminders = send_overdue_reminders(session)
        fines = create_overdue_fines(session)
        cleanup = cleanup_history(session)
        return {
            "reminders_created": reminders,
            "fines_created": fines,
            "loans_deleted": cleanup["deleted"],
            "vacuumed": cleanup["vacuumed"],
        }
    finally:
        if own_session:
            session.close()


# ******************************************************************
# Purpose: Start the in-process APScheduler with one midnight cron job. The
#          guard keeps repeated lifespan starts from registering duplicate jobs.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        run_daily_jobs,
        trigger=CronTrigger(hour=0, minute=0),
        id="lms_daily_jobs",
        replace_existing=True,
    )
    _scheduler.start()


# ******************************************************************
# Purpose: Stop the background scheduler during application shutdown.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None
