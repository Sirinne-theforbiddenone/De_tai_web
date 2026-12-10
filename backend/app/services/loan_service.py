"""Pure borrow-request logic guarded by an explicit SQLite BEGIN IMMEDIATE transaction."""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import config
from ..models.entities import (
    BanSaoSach,
    ChiTietPhieuMuon,
    DauSach,
    PhieuMuon,
    SinhVien,
    ThongBao,
    ThuThu,
)

OUT_OF_STOCK = "A1_OUT_OF_STOCK"
ACCOUNT_LOCKED = "A2_ACCOUNT_LOCKED"
CARD_EXPIRED = "A2_CARD_EXPIRED"
UNPAID_FINE = "A2_UNPAID_FINE"
OVERDUE_BOOK = "A2_OVERDUE_BOOK"
MAX_LIMIT = "A2_MAX_LIMIT"
DUPLICATE_REQUEST = "A3_DUPLICATE_REQUEST"

AVAILABLE_STATUS = "CoTheMuon"
RESERVED_STATUS = "DangGiuCho"
UNRETURNED_STATUS = "ChuaTra"
UNPAID_FINE_STATUS = "ChuaThanhToan"
ACTIVE_STATUSES = ("ChoDuyet", "DangChuanBi", "SanSangNhan", "DaNhan")
PENDING_STATUS = "ChoDuyet"
CANCELLED_STATUS = "DaHuy"
COMPLETED_STATUS = "DaTraHet"
CANCEL_REASON = "Sinh viên tự hủy yêu cầu"
# A student may withdraw a request while it is still pending or already prepared
# and waiting at the counter, but never after the book has been handed over.
CANCELLABLE_STATUSES = ("ChoDuyet", "DangChuanBi", "SanSangNhan")
LOAN_NOT_FOUND = "LOAN_NOT_FOUND"
CANCEL_FORBIDDEN = "FORBIDDEN"
CANCEL_INVALID_STATE = "CANCEL_INVALID_STATE"


# ******************************************************************
# Purpose: Signal a rejected borrow request without depending on FastAPI.
# Inputs: code: Machine-readable A-code from spec §5.2.
# Returns: An exception exposing the code for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class BorrowError(Exception):
    # ******************************************************************
    # Purpose: Store the machine-readable A-code on the exception.
    # Inputs: code: Machine-readable cause of the borrow rejection.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ******************************************************************
# Purpose: Allocate a collision-free loan id for today. IMMEDIATE locks make
#          concurrent submissions serial, so a per-day sequence is sufficient.
# Inputs: db: Database session holding the active IMMEDIATE transaction.
#         today: Current local date used as the id prefix.
# Returns: A loan id of the form PM-YYYYMMDD-NNNN.
# Author: Sirinne
# last modified:
# ******************************************************************
def _next_ma_phieu(db: Session, today: date) -> str:
    prefix = f"PM-{today:%Y%m%d}-"
    used = (
        db.scalar(
            select(func.count()).where(PhieuMuon.MaPhieu.startswith(prefix))
        )
        or 0
    )
    return f"{prefix}{used + 1:04d}"


# ******************************************************************
# Purpose: Count a student's active or pending line items, optionally scoped
#          to one title; used by the A2 max-limit and A3 duplicate guards.
# Inputs: db: Database session holding the active IMMEDIATE transaction.
#         ma_sv: Student id whose items are counted.
#         ma_dau_sach: Optional title id; when given, only that title is counted.
# Returns: Number of matching unreturned line items.
# Author: Sirinne
# last modified:
# ******************************************************************
def _count_active_items(
    db: Session, ma_sv: str, ma_dau_sach: str | None = None
) -> int:
    query = (
        select(func.count())
        .select_from(PhieuMuon)
        .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu)
        .where(
            PhieuMuon.MaSV == ma_sv,
            PhieuMuon.TrangThai.in_(ACTIVE_STATUSES),
            ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
        )
    )
    if ma_dau_sach is not None:
        query = query.join(
            BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao
        ).where(BanSaoSach.MaDauSach == ma_dau_sach)
    return db.scalar(query) or 0


# ******************************************************************
# Purpose: Submit a borrow request atomically. An explicit BEGIN IMMEDIATE
#          serialises the availability check and the copy reservation so two
#          students cannot both take the last copy. A1, A2 and A3 are checked
#          before any write; any failure rolls back the whole transaction.
# Inputs: db: Database session used for the whole transaction.
#         ma_dau_sach: Title id requested by the student.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with the new loan id, owner, title, copy and status.
#          Raises BorrowError with an A-code when any guard fails.
# Author: Sirinne
# last modified:
# ******************************************************************
def submit_borrow_request(db: Session, ma_dau_sach: str, ma_sv: str) -> dict[str, Any]:
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    try:
        today = date.today()

        # A1: pick a borrowable copy before any eligibility work.
        copy = db.scalar(
            select(BanSaoSach)
            .where(
                BanSaoSach.MaDauSach == ma_dau_sach,
                BanSaoSach.TinhTrang == AVAILABLE_STATUS,
            )
            .order_by(BanSaoSach.MaBanSao)
        )
        if copy is None:
            raise BorrowError(OUT_OF_STOCK)

        # A2: account lock, card expiry, unpaid debt, overdue book, max limit.
        student = db.get(SinhVien, ma_sv)
        if student is None or not student.is_active:
            raise BorrowError(ACCOUNT_LOCKED)
        if student.NgayHetHanThe < today:
            raise BorrowError(CARD_EXPIRED)

        unpaid = db.scalar(
            select(func.count())
            .select_from(ChiTietPhieuMuon)
            .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
            .where(
                PhieuMuon.MaSV == ma_sv,
                ChiTietPhieuMuon.TrangThaiPhat == UNPAID_FINE_STATUS,
            )
        )
        if unpaid:
            raise BorrowError(UNPAID_FINE)

        overdue = db.scalar(
            select(func.count())
            .select_from(PhieuMuon)
            .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu)
            .where(
                PhieuMuon.MaSV == ma_sv,
                PhieuMuon.TrangThai == "DaNhan",
                PhieuMuon.HanTra < today,
                ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
            )
        )
        if overdue:
            raise BorrowError(OVERDUE_BOOK)

        if _count_active_items(db, ma_sv) >= config.MAX_ACTIVE_LOANS:
            raise BorrowError(MAX_LIMIT)

        # A3: no second pending/active item for the same title.
        if _count_active_items(db, ma_sv, ma_dau_sach):
            raise BorrowError(DUPLICATE_REQUEST)

        ma_phieu = _next_ma_phieu(db, today)
        loan = PhieuMuon(
            MaPhieu=ma_phieu,
            MaSV=ma_sv,
            MaTT=None,
            NgayMuon=None,
            HanTra=None,
            TrangThai=PENDING_STATUS,
        )
        item = ChiTietPhieuMuon(
            MaPhieu=ma_phieu,
            MaBanSao=copy.MaBanSao,
            TrangThaiTra=UNRETURNED_STATUS,
            TienPhat=0,
            TrangThaiPhat="KhongPhat",
        )
        # Flush the parent first so the line item's FK resolves deterministically.
        db.add(loan)
        db.flush()
        db.add(item)
        copy.TinhTrang = RESERVED_STATUS
        db.commit()

        return {
            "MaPhieu": ma_phieu,
            "MaSV": ma_sv,
            "MaDauSach": ma_dau_sach,
            "MaBanSao": copy.MaBanSao,
            "TrangThai": PENDING_STATUS,
        }
    except Exception:
        db.rollback()
        raise


# Ticket 06: librarian approval workspace (filtering, transitions, bulk actions).

INVALID_STATE = "INVALID_STATE"
REASON_REQUIRED = "REASON_REQUIRED"
INVALID_DUE_DATE = "INVALID_DUE_DATE"

APPROVED_STATUS = "DangChuanBi"
READY_STATUS = "SanSangNhan"

LOAN_ERROR_MESSAGES: dict[str, str] = {
    LOAN_NOT_FOUND: "Không tìm thấy phiếu mượn.",
    INVALID_STATE: "Trạng thái phiếu mượn không cho phép thao tác này.",
    REASON_REQUIRED: "Lý do từ chối không được để trống.",
    INVALID_DUE_DATE: "Hạn trả không hợp lệ. Vui lòng chọn ngày từ hôm nay trở đi.",
}


# ******************************************************************
# Purpose: Signal a rejected self-cancellation without depending on FastAPI.
# Inputs: code: Machine-readable cause of the cancellation refusal.
# Returns: An exception exposing the code for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class CancelError(Exception):
    # ******************************************************************
    # Purpose: Store the machine-readable cause on the exception.
    # Inputs: code: Machine-readable cause of the cancellation refusal.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ******************************************************************
# Purpose: Signal a failed librarian action without depending on FastAPI.
# Inputs: code: Machine-readable failure code from LOAN_ERROR_MESSAGES.
# Returns: An exception exposing the code for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class LoanError(Exception):
    # ******************************************************************
    # Purpose: Store the machine-readable failure code on the exception.
    # Inputs: code: Machine-readable cause of the action failure.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ******************************************************************
# Purpose: Shape one student loan and its line items for the /loans/my DTOs,
#          attaching each copy's title so the UI can label rows without a
#          second round trip.
# Inputs: loan: PhieuMuon row to serialize.
#         items_by_loan: Mapping of loan id to its ChiTietPhieuMuon rows.
#         title_by_copy: Mapping of copy id to (MaDauSach, TenSach).
# Returns: Dictionary matching MyLoanDTO.
# Author: Sirinne
# last modified:
# ******************************************************************
def _my_loan_dict(
    loan: PhieuMuon,
    items_by_loan: dict[str, list[ChiTietPhieuMuon]],
    title_by_copy: dict[str, tuple[str | None, str | None]],
) -> dict[str, Any]:
    items = []
    for item in items_by_loan.get(loan.MaPhieu, []):
        ma_dau_sach, ten_sach = title_by_copy.get(item.MaBanSao, (None, None))
        items.append(
            {
                "MaPhieu": item.MaPhieu,
                "MaBanSao": item.MaBanSao,
                "NgayTra": item.NgayTra,
                "TinhTrangKhiTra": item.TinhTrangKhiTra,
                "TrangThaiTra": item.TrangThaiTra,
                "TienPhat": item.TienPhat,
                "TrangThaiPhat": item.TrangThaiPhat,
                "LyDoPhat": item.LyDoPhat,
                "MaDauSach": ma_dau_sach,
                "TenSach": ten_sach,
            }
        )
    return {
        "MaPhieu": loan.MaPhieu,
        "NgayYeuCau": loan.NgayYeuCau,
        "NgayMuon": loan.NgayMuon,
        "HanTra": loan.HanTra,
        "MaSV": loan.MaSV,
        "MaTT": loan.MaTT,
        "TrangThai": loan.TrangThai,
        "LyDoTuChoi": loan.LyDoTuChoi,
        "items": items,
    }


# ******************************************************************
# Purpose: Load a loan by id or fail with a stable code for the router.
# Inputs: db: Database session used for the lookup.
#         ma_phieu: Primary key of the loan ticket.
# Returns: The PhieuMuon row, or raises LoanError(LOAN_NOT_FOUND).
# Author: Sirinne
# last modified:
# ******************************************************************
def _get_loan(db: Session, ma_phieu: str) -> PhieuMuon:
    loan = db.get(PhieuMuon, ma_phieu)
    if loan is None:
        raise LoanError(LOAN_NOT_FOUND)
    return loan


# ******************************************************************
# Purpose: Insert a notification row for the student who owns a loan.
# Inputs: db: Database session used for the insert.
#         ma_sv: Student id receiving the notification.
#         tieu_de: Short notification title.
#         noi_dung: Vietnamese message body shown to the student.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _notify_student(db: Session, ma_sv: str, tieu_de: str, noi_dung: str) -> None:
    db.add(ThongBao(MaSV=ma_sv, TieuDe=tieu_de, NoiDung=noi_dung, DaDoc=False))


# ******************************************************************
# Purpose: Build the compact response returned by each single-loan action.
# Inputs: loan: The transitioned loan ticket.
# Returns: Dictionary with the new state, processing staff, rejection reason and
#          the due date committed at approval.
# Author: Sirinne
# last modified:
# ******************************************************************
def _action_result(loan: PhieuMuon) -> dict[str, Any]:
    return {
        "MaPhieu": loan.MaPhieu,
        "TrangThai": loan.TrangThai,
        "MaTT": loan.MaTT,
        "LyDoTuChoi": loan.LyDoTuChoi,
        "HanTra": loan.HanTra,
    }


# ******************************************************************
# Purpose: Return a filtered, paginated slice of loan tickets for librarians.
#          All filters run in SQLite; the joins resolve student, copy and title
#          display fields in the same page query.
# Inputs: db: Database session used for the queries.
#         status: Optional loan status filter.
#         date_from: Earliest NgayYeuCau date (inclusive).
#         date_to: Latest NgayYeuCau date (inclusive).
#         shelf: ViTriKe prefix/substring of the reserved copy.
#         ma_sv: Optional owning student id.
#         page: One-based page number.
#         page_size: Number of rows per page.
# Returns: Paginated envelope with loan rows and page coordinates.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_loans(
    db: Session,
    status: str | None,
    date_from: date | None,
    date_to: date | None,
    shelf: str | None,
    ma_sv: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    filters = []
    if status:
        filters.append(PhieuMuon.TrangThai == status)
    if date_from is not None:
        filters.append(func.date(PhieuMuon.NgayYeuCau) >= date_from)
    if date_to is not None:
        filters.append(func.date(PhieuMuon.NgayYeuCau) <= date_to)
    if ma_sv:
        filters.append(PhieuMuon.MaSV == ma_sv)
    if shelf:
        filters.append(BanSaoSach.ViTriKe.startswith(shelf))

    query = (
        select(
            PhieuMuon,
            SinhVien.TenSV,
            ChiTietPhieuMuon.MaBanSao,
            BanSaoSach.ViTriKe,
            BanSaoSach.MaDauSach,
            DauSach.TenSach,
        )
        .join(SinhVien, SinhVien.MaSV == PhieuMuon.MaSV)
        .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .where(*filters)
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.order_by(PhieuMuon.NgayYeuCau.desc(), PhieuMuon.MaPhieu)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    items = []
    for loan, ten_sv, ma_ban_sao, vi_tri_ke, ma_dau_sach, ten_sach in rows:
        items.append(
            {
                "MaPhieu": loan.MaPhieu,
                "NgayYeuCau": loan.NgayYeuCau,
                "NgayMuon": loan.NgayMuon,
                "HanTra": loan.HanTra,
                "MaSV": loan.MaSV,
                "TenSV": ten_sv,
                "MaTT": loan.MaTT,
                "TrangThai": loan.TrangThai,
                "LyDoTuChoi": loan.LyDoTuChoi,
                "MaBanSao": ma_ban_sao,
                "MaDauSach": ma_dau_sach,
                "TenSach": ten_sach,
                "ViTriKe": vi_tri_ke,
            }
        )
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


# ******************************************************************
# Purpose: List only the authenticated student's in-progress loans plus
#          finished/cancelled loans requested within the retention window.
#          MaSV is taken exclusively from the JWT-derived argument; no request
#          field can widen the scope.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with "active" and "history" lists of serialized loans.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_my_loans(db: Session, ma_sv: str) -> dict[str, Any]:
    cutoff = datetime.combine(
        date.today() - timedelta(days=config.HISTORY_RETENTION_DAYS), datetime.min.time()
    )
    active = db.scalars(
        select(PhieuMuon)
        .where(PhieuMuon.MaSV == ma_sv, PhieuMuon.TrangThai.in_(ACTIVE_STATUSES))
        .order_by(PhieuMuon.NgayYeuCau.desc())
    ).all()
    history = db.scalars(
        select(PhieuMuon)
        .where(
            PhieuMuon.MaSV == ma_sv,
            PhieuMuon.TrangThai.in_((CANCELLED_STATUS, COMPLETED_STATUS)),
            PhieuMuon.NgayYeuCau >= cutoff,
        )
        .order_by(PhieuMuon.NgayYeuCau.desc())
    ).all()

    loans = list(active) + list(history)
    items_by_loan: dict[str, list[ChiTietPhieuMuon]] = {}
    ma_ban_sao_list: list[str] = []
    if loans:
        ma_phieus = [loan.MaPhieu for loan in loans]
        items = db.scalars(
            select(ChiTietPhieuMuon).where(ChiTietPhieuMuon.MaPhieu.in_(ma_phieus))
        ).all()
        for item in items:
            items_by_loan.setdefault(item.MaPhieu, []).append(item)
            ma_ban_sao_list.append(item.MaBanSao)

    title_by_copy: dict[str, tuple[str | None, str | None]] = {}
    if ma_ban_sao_list:
        pairs = db.execute(
            select(BanSaoSach.MaBanSao, DauSach.MaDauSach, DauSach.TenSach)
            .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
            .where(BanSaoSach.MaBanSao.in_(ma_ban_sao_list))
        ).all()
        title_by_copy = {row[0]: (row[1], row[2]) for row in pairs}

    return {
        "active": [_my_loan_dict(loan, items_by_loan, title_by_copy) for loan in active],
        "history": [
            _my_loan_dict(loan, items_by_loan, title_by_copy) for loan in history
        ],
        "tong_no": _total_unpaid(db, ma_sv),
    }


# ******************************************************************
# Purpose: Sum every unpaid fine of one student, including loans older than the
#          history window, so the UI can explain a blocked borrow request.
# Inputs: db: Database session used for the query.
#         ma_sv: Student id derived from the authenticated JWT.
# Returns: Total unpaid fine in VND (0 when the student owes nothing).
# Author: Sirinne
# last modified:
# ******************************************************************
def _total_unpaid(db: Session, ma_sv: str) -> int:
    return (
        db.scalar(
            select(func.coalesce(func.sum(ChiTietPhieuMuon.TienPhat), 0))
            .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
            .where(
                PhieuMuon.MaSV == ma_sv,
                ChiTietPhieuMuon.TrangThaiPhat == UNPAID_FINE_STATUS,
            )
        )
        or 0
    )


# ******************************************************************
# Purpose: Cancel a student's own pending request: set DaHuy with the fixed
#          reason and return every still-reserved linked copy to CoTheMuon.
#          Ownership comes only from the JWT-derived ma_sv argument, so a
#          forged body field cannot target another student's loan.
# Inputs: db: Database session supplied by get_db.
#         ma_phieu: Id of the loan to cancel.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with the cancelled loan id, status and reason.
#          Raises CancelError when missing, foreign or no longer ChoDuyet.
# Author: Sirinne
# last modified:
# ******************************************************************
def cancel_loan(db: Session, ma_phieu: str, ma_sv: str) -> dict[str, Any]:
    loan = db.get(PhieuMuon, ma_phieu)
    if loan is None:
        raise CancelError(LOAN_NOT_FOUND)
    if loan.MaSV != ma_sv:
        raise CancelError(CANCEL_FORBIDDEN)
    if loan.TrangThai not in CANCELLABLE_STATUSES:
        raise CancelError(CANCEL_INVALID_STATE)

    try:
        copy_ids = db.scalars(
            select(ChiTietPhieuMuon.MaBanSao).where(
                ChiTietPhieuMuon.MaPhieu == ma_phieu
            )
        ).all()
        loan.TrangThai = CANCELLED_STATUS
        loan.LyDoTuChoi = CANCEL_REASON
        if copy_ids:
            db.execute(
                update(BanSaoSach)
                .where(
                    BanSaoSach.MaBanSao.in_(copy_ids),
                    BanSaoSach.TinhTrang == RESERVED_STATUS,
                )
                .values(TinhTrang=AVAILABLE_STATUS)
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "MaPhieu": ma_phieu,
        "TrangThai": CANCELLED_STATUS,
        "LyDoTuChoi": CANCEL_REASON,
    }


# ******************************************************************
# Purpose: Move a pending loan to DangChuanBi and record the handling staff id.
#          The librarian must supply the due date here, because it is decided at
#          approval time rather than derived from the handover date.
# Inputs: db: Database session used for the transition.
#         ma_phieu: Loan id to approve.
#         ma_tt: Staff id derived from the authenticated librarian.
#         han_tra: Due date chosen by the librarian; must not precede today.
# Returns: Dictionary with the updated loan state and the stored due date.
#          Raises LoanError(INVALID_DUE_DATE) when the date is unusable.
# Author: Sirinne
# last modified:
# ******************************************************************
def approve_loan(
    db: Session, ma_phieu: str, ma_tt: str, han_tra: date | None = None
) -> dict[str, Any]:
    loan = _get_loan(db, ma_phieu)
    if loan.TrangThai != PENDING_STATUS:
        raise LoanError(INVALID_STATE)
    if han_tra is None or han_tra < date.today():
        raise LoanError(INVALID_DUE_DATE)
    loan.TrangThai = APPROVED_STATUS
    loan.MaTT = ma_tt
    loan.HanTra = han_tra
    db.commit()
    return _action_result(loan)


# ******************************************************************
# Purpose: Move a prepared loan to SanSangNhan and notify its student that the
#          book is ready at the counter.
# Inputs: db: Database session used for the transition and notification.
#         ma_phieu: Loan id to mark ready.
#         ma_tt: Staff id derived from the authenticated librarian.
# Returns: Dictionary with the updated loan state.
# Author: Sirinne
# last modified:
# ******************************************************************
def ready_loan(db: Session, ma_phieu: str, ma_tt: str) -> dict[str, Any]:
    loan = _get_loan(db, ma_phieu)
    if loan.TrangThai != APPROVED_STATUS:
        raise LoanError(INVALID_STATE)
    loan.TrangThai = READY_STATUS
    loan.MaTT = ma_tt
    _notify_student(
        db,
        loan.MaSV,
        "Sách đã sẵn sàng nhận",
        f"Phiếu {loan.MaPhieu} đã sẵn sàng tại quầy. Vui lòng đến nhận sách sớm.",
    )
    db.commit()
    return _action_result(loan)


# ******************************************************************
# Purpose: Cancel a pending or prepared loan, restore its copies to borrowable
#          and notify the student with the mandatory rejection reason.
# Inputs: db: Database session used for the transition, release and notification.
#         ma_phieu: Loan id to reject.
#         ma_tt: Staff id derived from the authenticated librarian.
#         ly_do_tu_choi: Reason supplied by the librarian; stripped of whitespace.
# Returns: Dictionary with the updated loan state and stored reason.
# Author: Sirinne
# last modified:
# ******************************************************************
def reject_loan(
    db: Session, ma_phieu: str, ma_tt: str, ly_do_tu_choi: str
) -> dict[str, Any]:
    loan = _get_loan(db, ma_phieu)
    reason = (ly_do_tu_choi or "").strip()
    if not reason:
        raise LoanError(REASON_REQUIRED)
    if loan.TrangThai not in (PENDING_STATUS, APPROVED_STATUS):
        raise LoanError(INVALID_STATE)

    loan.TrangThai = CANCELLED_STATUS
    loan.MaTT = ma_tt
    loan.LyDoTuChoi = reason
    copies = db.scalars(
        select(BanSaoSach)
        .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaBanSao == BanSaoSach.MaBanSao)
        .where(ChiTietPhieuMuon.MaPhieu == ma_phieu)
    ).all()
    for copy in copies:
        copy.TinhTrang = AVAILABLE_STATUS
    _notify_student(
        db,
        loan.MaSV,
        "Yêu cầu mượn sách bị từ chối",
        f"Phiếu {loan.MaPhieu} đã bị từ chối. Lý do: {reason}",
    )
    db.commit()
    return _action_result(loan)


# ******************************************************************
# Purpose: Apply approve or ready to every selected loan, committing each
#          success independently and collecting per-item failures so one bad
#          state never aborts the rest of the batch.
# Inputs: db: Database session used for all transitions.
#         ma_phieu_list: Loan ids selected in the librarian UI.
#         action: Either "approve" or "ready".
#         ma_tt: Staff id derived from the authenticated librarian.
# Returns: Dictionary with succeeded loan ids and per-item error dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def bulk_action(
    db: Session, ma_phieu_list: list[str], action: str, ma_tt: str
) -> dict[str, Any]:
    # Bulk approve keeps the 2-3 click flow of REQ-016, so it applies the default
    # loan period instead of asking for a due date per row.
    default_due = date.today() + timedelta(days=config.DEFAULT_LOAN_DAYS)
    handlers = {
        "approve": lambda d, p, t: approve_loan(d, p, t, default_due),
        "ready": ready_loan,
    }
    handler = handlers[action]
    succeeded: list[str] = []
    failed: list[dict[str, str]] = []
    for ma_phieu in ma_phieu_list:
        try:
            handler(db, ma_phieu, ma_tt)
            succeeded.append(ma_phieu)
        except LoanError as exc:
            db.rollback()
            failed.append(
                {
                    "ma_phieu": ma_phieu,
                    "code": exc.code,
                    "message": LOAN_ERROR_MESSAGES[exc.code],
                }
            )
    return {"succeeded": succeeded, "failed": failed}


# Ticket 07: counter handover verification (spec §5.5).

STUDENT_MISMATCH = "STUDENT_MISMATCH"
BOOK_MISMATCH = "BOOK_MISMATCH"
HANDOVER_STATUS = "DaNhan"
BORROWED_STATUS = "DangMuon"


# ********************************************************************
# Purpose: Verify the scanned student id and copy barcode against a loan that
#          is ready for pickup, then hand it over in one transaction. Every
#          guard runs before the first write, so a rejected scan changes nothing.
# Inputs: db: Database session used for the lookup and transition.
#         ma_phieu: Loan id being handed over.
#         ma_sv: Student id scanned at the counter.
#         ma_ban_sao: Copy barcode scanned at the counter.
#         ma_tt: Staff id derived from the authenticated librarian.
# Returns: Dictionary with the new state, dates, staff id and copy barcode.
#          Raises LoanError with a stable code when a guard fails.
# Author: Sirinne
# last modified:
# ********************************************************************
def handover_loan(
    db: Session, ma_phieu: str, ma_sv: str, ma_ban_sao: str, ma_tt: str
) -> dict[str, Any]:
    loan = _get_loan(db, ma_phieu)
    if loan.TrangThai != READY_STATUS:
        raise LoanError(INVALID_STATE)
    if ma_sv != loan.MaSV:
        raise LoanError(STUDENT_MISMATCH)

    # shortcut: one reserved copy per loan, upgrade when multi-copy loans are supported.
    item = db.scalar(
        select(ChiTietPhieuMuon).where(ChiTietPhieuMuon.MaPhieu == ma_phieu)
    )
    if item is None or item.MaBanSao != ma_ban_sao:
        raise LoanError(BOOK_MISMATCH)

    today = date.today()
    loan.TrangThai = HANDOVER_STATUS
    loan.NgayMuon = today
    # The due date was fixed at approval; only fall back to the default period
    # for loans approved before the due date became mandatory.
    if loan.HanTra is None:
        loan.HanTra = today + timedelta(days=config.DEFAULT_LOAN_DAYS)
    loan.MaTT = ma_tt
    copy = db.get(BanSaoSach, item.MaBanSao)
    copy.TinhTrang = BORROWED_STATUS
    db.commit()
    return {
        "MaPhieu": loan.MaPhieu,
        "TrangThai": loan.TrangThai,
        "MaTT": loan.MaTT,
        "MaBanSao": item.MaBanSao,
        "NgayMuon": loan.NgayMuon,
        "HanTra": loan.HanTra,
    }


# Ticket 08: counter returns, overdue fines and payment (spec §5.6).

RETURN_ITEM_NOT_FOUND = "RETURN_ITEM_NOT_FOUND"
INVALID_CONDITION = "INVALID_CONDITION"
FINE_BEFORE_RETURN = "FINE_BEFORE_RETURN"
ALREADY_PAID = "ALREADY_PAID"
NO_FINE = "NO_FINE"

RETURNED_STATUS = "DaTra"
LOST_STATUS = "Mat"
NO_FINE_STATUS = "KhongPhat"
PAID_STATUS = "DaThanhToan"

# condition -> (item return status, copy status, compensation rate of GiaBia).
CONDITION_HANDLING: dict[str, tuple[str, str, float]] = {
    "NguyenVen": (RETURNED_STATUS, AVAILABLE_STATUS, 0.0),
    "HuHong": (RETURNED_STATUS, "BiHong", config.DAMAGED_FEE_RATE),
    "Mat": (LOST_STATUS, "Mat", config.LOST_FEE_RATE),
}


# ********************************************************************
# Purpose: Count whole overdue days from the due date; loans without a due date
#          or returned before it have zero overdue days.
# Inputs: loan: PhieuMuon whose HanTra is inspected.
#         today: Current local date used as the reference.
# Returns: Non-negative number of days past the due date.
# Author: Sirinne
# last modified:
# ********************************************************************
def _overdue_days(loan: PhieuMuon, today: date) -> int:
    if loan.HanTra is None:
        return 0
    return max(0, (today - loan.HanTra).days)


# ********************************************************************
# Purpose: Charge the overdue fee for every late return. The expired-card
#          exemption from the original REQ-008 was replaced by the current
#          business rule: lateness is always fined, and an expired card is
#          instead blocked at borrow-request time (A2_CARD_EXPIRED).
# Inputs: overdue_days: Whole days past the due date.
#         is_card_expired: Retained for the lookup DTO; no longer exempts a fine.
# Returns: Overdue fine in VND (overdue_days * OVERDUE_FINE_PER_DAY or 0).
# Author: Sirinne
# last modified:
# ********************************************************************
def _overdue_fine(overdue_days: int, is_card_expired: bool) -> int:
    return overdue_days * config.OVERDUE_FINE_PER_DAY


# ********************************************************************
# Purpose: Find the open DaNhan loan item matching a scanned student and copy,
#          and preview the live overdue days and fine before the return is made.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Student id scanned at the counter.
#         ma_ban_sao: Copy barcode scanned at the counter.
# Returns: Dictionary with loan, student, book, card-expiry and fine-preview data.
#          Raises LoanError(LOAN_NOT_FOUND) when no open item matches.
# Author: Sirinne
# last modified:
# ********************************************************************
def lookup_return(db: Session, ma_sv: str, ma_ban_sao: str) -> dict[str, Any]:
    row = db.execute(
        select(PhieuMuon, ChiTietPhieuMuon, SinhVien, BanSaoSach, DauSach)
        .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu)
        .join(SinhVien, SinhVien.MaSV == PhieuMuon.MaSV)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .where(
            PhieuMuon.MaSV == ma_sv,
            PhieuMuon.TrangThai == HANDOVER_STATUS,
            ChiTietPhieuMuon.MaBanSao == ma_ban_sao,
            ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
        )
    ).first()
    if row is None:
        raise LoanError(LOAN_NOT_FOUND)

    loan, item, student, copy, book = row
    today = date.today()
    overdue_days = _overdue_days(loan, today)
    is_card_expired = student.NgayHetHanThe < today
    return {
        "MaPhieu": loan.MaPhieu,
        "MaSV": student.MaSV,
        "TenSV": student.TenSV,
        "MaBanSao": item.MaBanSao,
        "MaDauSach": book.MaDauSach,
        "TenSach": book.TenSach,
        "HanTra": loan.HanTra,
        "NgayHetHanThe": student.NgayHetHanThe,
        "GiaBia": book.GiaBia,
        "OverdueDays": overdue_days,
        "IsCardExpired": is_card_expired,
        "OverdueFine": _overdue_fine(overdue_days, is_card_expired),
    }


# ********************************************************************
# Purpose: Process the return of one borrowed copy, applying the overdue-fine
#          rule and the intact/damaged/lost condition fee, then mark the loan
#          DaTraHet only when no item is still out.
# Inputs: db: Database session supplied by get_db.
#         ma_phieu: Loan id being returned.
#         ma_ban_sao: Copy barcode returned at the counter.
#         condition: One of NguyenVen, HuHong or Mat.
#         note: Optional librarian note appended to the fine reason.
# Returns: Dictionary with the item's new return/fine state, fine breakdown and
#          the loan's resulting status. Raises LoanError for invalid input.
# Author: Sirinne
# last modified:
# ********************************************************************
def process_return(
    db: Session,
    ma_phieu: str,
    ma_ban_sao: str,
    condition: str,
    note: str | None = None,
) -> dict[str, Any]:
    handling = CONDITION_HANDLING.get(condition)
    if handling is None:
        raise LoanError(INVALID_CONDITION)
    loan = _get_loan(db, ma_phieu)
    if loan.TrangThai != HANDOVER_STATUS:
        raise LoanError(INVALID_STATE)
    item = db.get(ChiTietPhieuMuon, (ma_phieu, ma_ban_sao))
    if item is None or item.TrangThaiTra != UNRETURNED_STATUS:
        raise LoanError(RETURN_ITEM_NOT_FOUND)

    student = db.get(SinhVien, loan.MaSV)
    copy = db.get(BanSaoSach, ma_ban_sao)
    book = db.get(DauSach, copy.MaDauSach)
    today = date.today()
    overdue_days = _overdue_days(loan, today)
    overdue_fine = _overdue_fine(overdue_days, student.NgayHetHanThe < today)

    item_status, copy_status, fee_rate = handling
    condition_fee = int(book.GiaBia * fee_rate)
    total_fine = overdue_fine + condition_fee

    reason_parts: list[str] = []
    if overdue_fine:
        reason_parts.append(
            f"Quá hạn {overdue_days} ngày × {config.OVERDUE_FINE_PER_DAY}đ = {overdue_fine}đ"
        )
    if condition_fee:
        label = "Hư hỏng" if condition == "HuHong" else "Mất sách"
        reason_parts.append(f"{label}: {condition_fee}đ")
    if note and note.strip():
        reason_parts.append(f"Ghi chú: {note.strip()}")

    item.TrangThaiTra = item_status
    item.TinhTrangKhiTra = condition
    item.NgayTra = None if condition == LOST_STATUS else today
    item.TienPhat = total_fine
    item.TrangThaiPhat = UNPAID_FINE_STATUS if total_fine > 0 else NO_FINE_STATUS
    item.LyDoPhat = "; ".join(reason_parts) if reason_parts else None
    copy.TinhTrang = copy_status

    outstanding = db.scalar(
        select(func.count())
        .select_from(ChiTietPhieuMuon)
        .where(
            ChiTietPhieuMuon.MaPhieu == ma_phieu,
            ChiTietPhieuMuon.TrangThaiTra.notin_((RETURNED_STATUS, LOST_STATUS)),
        )
    )
    if not outstanding:
        loan.TrangThai = COMPLETED_STATUS
    db.commit()

    return {
        "MaPhieu": loan.MaPhieu,
        "MaBanSao": item.MaBanSao,
        "TrangThaiTra": item.TrangThaiTra,
        "TinhTrangKhiTra": item.TinhTrangKhiTra,
        "NgayTra": item.NgayTra,
        "TienPhat": item.TienPhat,
        "TrangThaiPhat": item.TrangThaiPhat,
        "LyDoPhat": item.LyDoPhat,
        "OverdueDays": overdue_days,
        "OverdueFine": overdue_fine,
        "ConditionFee": condition_fee,
        "LoanTrangThai": loan.TrangThai,
    }


# ********************************************************************
# Purpose: Collect a line item's unpaid fine, recording which librarian took the
#          money and when. The return status is left untouched, but the book must
#          already be back so the amount cannot grow after payment.
# Inputs: db: Database session supplied by get_db.
#         ma_phieu: Loan id carrying the fine.
#         ma_ban_sao: Copy barcode of the fined item.
#         ma_tt: Staff id derived from the authenticated librarian.
# Returns: Dictionary with the paid status, amount and payment audit fields.
#          Raises LoanError for a missing item, a fine not yet payable, a fine
#          already paid or an item with nothing to collect.
# Author: Sirinne
# last modified:
# ********************************************************************
def pay_fine(
    db: Session, ma_phieu: str, ma_ban_sao: str, ma_tt: str
) -> dict[str, Any]:
    return _collect_fine(db, ma_phieu, ma_ban_sao, ma_tt, "TienMat")


# ********************************************************************
# Purpose: Let a student settle one of their own fines through the simulated
#          bank-transfer flow. Ownership is checked against the loan so a student
#          can never pay (or read) another student's debt.
# Inputs: db: Database session supplied by get_db.
#         ma_phieu: Loan id carrying the fine.
#         ma_ban_sao: Copy barcode of the fined item.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with the paid status, amount and payment audit fields.
#          Raises LoanError(FORBIDDEN) for a foreign loan and the same payment
#          guards as the counter flow.
# Author: Sirinne
# last modified:
# ********************************************************************
def self_pay_fine(
    db: Session, ma_phieu: str, ma_ban_sao: str, ma_sv: str
) -> dict[str, Any]:
    # shortcut: the transfer is simulated, so a click settles the fine without a
    # real gateway callback; add webhook + reconciliation before real money.
    loan = db.get(PhieuMuon, ma_phieu)
    if loan is None or loan.MaSV != ma_sv:
        raise LoanError(CANCEL_FORBIDDEN)
    return _collect_fine(db, ma_phieu, ma_ban_sao, None, "ChuyenKhoan")


# ********************************************************************
# Purpose: Shared collection logic for the counter and the student self-service
#          payment: validate the fine, then flip it with a conditional UPDATE so
#          two concurrent attempts cannot both succeed.
# Inputs: db: Database session supplied by get_db.
#         ma_phieu: Loan id carrying the fine.
#         ma_ban_sao: Copy barcode of the fined item.
#         ma_tt: Collecting staff id, or None for a self-service transfer.
#         phuong_thuc: TienMat or ChuyenKhoan, stored for the payment history.
# Returns: Dictionary with the paid status, amount and payment audit fields.
#          Raises LoanError for a missing item, a fine not yet payable, a fine
#          already paid or an item with nothing to collect.
# Author: Sirinne
# last modified:
# ********************************************************************
def _collect_fine(
    db: Session,
    ma_phieu: str,
    ma_ban_sao: str,
    ma_tt: str | None,
    phuong_thuc: str,
) -> dict[str, Any]:
    item = db.get(ChiTietPhieuMuon, (ma_phieu, ma_ban_sao))
    if item is None:
        raise LoanError(RETURN_ITEM_NOT_FOUND)
    # Collect after the book is back: otherwise the daily job keeps growing the
    # fine and the student would be asked to pay a second time.
    if item.TrangThaiTra == UNRETURNED_STATUS:
        raise LoanError(FINE_BEFORE_RETURN)
    if item.TrangThaiPhat == PAID_STATUS:
        raise LoanError(ALREADY_PAID)
    if item.TienPhat <= 0:
        raise LoanError(NO_FINE)

    paid_at = datetime.now()
    result = db.execute(
        update(ChiTietPhieuMuon)
        .where(
            ChiTietPhieuMuon.MaPhieu == ma_phieu,
            ChiTietPhieuMuon.MaBanSao == ma_ban_sao,
            ChiTietPhieuMuon.TrangThaiPhat == UNPAID_FINE_STATUS,
        )
        .values(
            TrangThaiPhat=PAID_STATUS,
            NgayThanhToan=paid_at,
            MaTTThu=ma_tt,
            PhuongThuc=phuong_thuc,
        )
    )
    if result.rowcount == 0:
        db.rollback()
        raise LoanError(ALREADY_PAID)
    db.commit()
    db.refresh(item)
    return {
        "MaPhieu": item.MaPhieu,
        "MaBanSao": item.MaBanSao,
        "TrangThaiTra": item.TrangThaiTra,
        "TrangThaiPhat": item.TrangThaiPhat,
        "TienPhat": item.TienPhat,
        "NgayThanhToan": item.NgayThanhToan,
        "MaTTThu": item.MaTTThu,
        "PhuongThuc": item.PhuongThuc,
    }


# ********************************************************************
# Purpose: Build the student's own unpaid fine list for the self-payment screen.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Student id derived from the authenticated JWT.
# Returns: List of unpaid fine dictionaries with title and due date.
# Author: Sirinne
# last modified:
# ********************************************************************
def list_my_fines(db: Session, ma_sv: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ChiTietPhieuMuon, PhieuMuon, DauSach.TenSach)
        .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .where(
            PhieuMuon.MaSV == ma_sv,
            ChiTietPhieuMuon.TrangThaiPhat == UNPAID_FINE_STATUS,
        )
        .order_by(PhieuMuon.NgayYeuCau)
    ).all()
    return [
        {
            "MaPhieu": item.MaPhieu,
            "MaBanSao": item.MaBanSao,
            "MaSV": loan.MaSV,
            "TenSV": "",
            "TenSach": ten_sach,
            "TienPhat": item.TienPhat,
            "LyDoPhat": item.LyDoPhat,
            "HanTra": loan.HanTra,
        }
        for item, loan, ten_sach in rows
    ]


# ********************************************************************
# Purpose: Payment history for one student, limited to the recent window so the
#          list matches "15 ngày gần nhất" in the UI.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Student id derived from the authenticated JWT, or None for the
#                librarian-wide history.
# Returns: List of settled fine dictionaries, newest first.
# Author: Sirinne
# last modified:
# ********************************************************************
def list_payment_history(db: Session, ma_sv: str | None) -> list[dict[str, Any]]:
    cutoff = datetime.now() - timedelta(days=config.PAYMENT_HISTORY_DAYS)
    filters = [
        ChiTietPhieuMuon.TrangThaiPhat == PAID_STATUS,
        ChiTietPhieuMuon.NgayThanhToan >= cutoff,
    ]
    if ma_sv:
        filters.append(PhieuMuon.MaSV == ma_sv)

    rows = db.execute(
        select(ChiTietPhieuMuon, PhieuMuon, SinhVien.TenSV, DauSach.TenSach, ThuThu.TenTT)
        .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
        .join(SinhVien, SinhVien.MaSV == PhieuMuon.MaSV)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .outerjoin(ThuThu, ThuThu.MaTT == ChiTietPhieuMuon.MaTTThu)
        .where(*filters)
        .order_by(ChiTietPhieuMuon.NgayThanhToan.desc())
    ).all()
    return [
        {
            "MaPhieu": item.MaPhieu,
            "MaBanSao": item.MaBanSao,
            "MaSV": loan.MaSV,
            "TenSV": ten_sv,
            "TenSach": ten_sach,
            "TienPhat": item.TienPhat,
            "NgayThanhToan": item.NgayThanhToan,
            "PhuongThuc": item.PhuongThuc,
            "MaTTThu": item.MaTTThu,
            "TenTT": ten_tt,
        }
        for item, loan, ten_sv, ten_sach, ten_tt in rows
    ]


# ********************************************************************
# Purpose: List unpaid fines for the counter, optionally scoped to one student,
#          together with the total debt of the whole filter so the librarian can
#          see the full amount before collecting.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Optional student id filter.
#         page: One-based page number.
#         page_size: Rows per page.
# Returns: Paginated fine rows plus the summed debt of all matching rows.
# Author: Sirinne
# last modified:
# ********************************************************************
def list_fines(
    db: Session,
    ma_sv: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    filters = [ChiTietPhieuMuon.TrangThaiPhat == UNPAID_FINE_STATUS]
    if ma_sv:
        filters.append(PhieuMuon.MaSV == ma_sv)

    base = (
        select(ChiTietPhieuMuon, PhieuMuon, SinhVien.TenSV, DauSach.TenSach)
        .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
        .join(SinhVien, SinhVien.MaSV == PhieuMuon.MaSV)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .where(*filters)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    tong_tien = (
        db.scalar(
            select(func.coalesce(func.sum(ChiTietPhieuMuon.TienPhat), 0))
            .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
            .where(*filters)
        )
        or 0
    )
    rows = db.execute(
        base.order_by(PhieuMuon.NgayYeuCau, ChiTietPhieuMuon.MaPhieu)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    items = [
        {
            "MaPhieu": item.MaPhieu,
            "MaBanSao": item.MaBanSao,
            "MaSV": loan.MaSV,
            "TenSV": ten_sv,
            "TenSach": ten_sach,
            "TienPhat": item.TienPhat,
            "LyDoPhat": item.LyDoPhat,
            "HanTra": loan.HanTra,
        }
        for item, loan, ten_sv, ten_sach in rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "tong_tien": tong_tien,
    }


# Ticket 09: librarian overdue tracking (spec §5.8).


# ******************************************************************
# Purpose: List open overdue loans with the student's contact details, card
#          expiry status and days late. min_days and escalated_only are applied
#          after the SQL query because both depend on the current date.
# Inputs: db: Database session supplied by get_db.
#         min_days: Minimum whole days late; zero includes every overdue loan.
#         escalated_only: Keep only loans more than ESCALATION_OVERDUE_DAYS late.
# Returns: List of dictionaries matching OverdueLoanDTO, oldest due date first.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_overdue_loans(
    db: Session, min_days: int = 0, escalated_only: bool = False
) -> list[dict[str, Any]]:
    today = date.today()
    rows = db.execute(
        select(PhieuMuon, SinhVien, ChiTietPhieuMuon, BanSaoSach, DauSach)
        .join(SinhVien, SinhVien.MaSV == PhieuMuon.MaSV)
        .join(ChiTietPhieuMuon, ChiTietPhieuMuon.MaPhieu == PhieuMuon.MaPhieu)
        .join(BanSaoSach, BanSaoSach.MaBanSao == ChiTietPhieuMuon.MaBanSao)
        .join(DauSach, DauSach.MaDauSach == BanSaoSach.MaDauSach)
        .where(
            PhieuMuon.TrangThai == HANDOVER_STATUS,
            PhieuMuon.HanTra < today,
            ChiTietPhieuMuon.TrangThaiTra == UNRETURNED_STATUS,
        )
        .order_by(PhieuMuon.HanTra, PhieuMuon.MaPhieu)
    ).all()

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for loan, student, item, copy, book in rows:
        if loan.MaPhieu in seen:
            continue
        seen.add(loan.MaPhieu)
        days_late = _overdue_days(loan, today)
        if days_late < min_days:
            continue
        is_escalated = days_late > config.ESCALATION_OVERDUE_DAYS
        if escalated_only and not is_escalated:
            continue
        items.append(
            {
                "MaPhieu": loan.MaPhieu,
                "MaSV": student.MaSV,
                "TenSV": student.TenSV,
                "Email": student.Email,
                "SDT": student.SDT,
                "MaBanSao": item.MaBanSao,
                "TenSach": book.TenSach,
                "HanTra": loan.HanTra,
                "OverdueDays": days_late,
                "IsCardExpired": student.NgayHetHanThe < today,
                "NgayHetHanThe": student.NgayHetHanThe,
                "IsEscalated": is_escalated,
            }
        )
    return items
