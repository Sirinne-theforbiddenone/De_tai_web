"""Loan endpoints: student borrow-request submission.

Static loan paths (e.g. /my, /overdue, /bulk-action, /counter/...) must be
registered above any dynamic /{ma_phieu} route added by later tickets.
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..database import get_db
from ..schemas.dto import (
    ApproveRequestDTO,
    BorrowRequestDTO,
    BorrowResponseDTO,
    BulkActionRequestDTO,
    BulkActionResultDTO,
    CancelLoanResponseDTO,
    FineListResponseDTO,
    HandoverRequestDTO,
    HandoverResponseDTO,
    LoanActionDTO,
    LoanListItemDTO,
    MyLoansResponseDTO,
    OverdueLoanDTO,
    PaginatedResponse,
    PayResponseDTO,
    PaymentHistoryItemDTO,
    RejectRequestDTO,
    ReturnLookupDTO,
    ReturnRequestDTO,
    ReturnResponseDTO,
)
from ..services import loan_service
from ..utils.security import (
    decode_access_token,
    get_current_librarian,
    get_current_staff,
    get_current_student,
    oauth2_scheme,
)

router = APIRouter(prefix="/api/loans", tags=["loans"])

STUDENT_ROLE = "SinhVien"

BORROW_ERRORS: dict[str, tuple[int, str, str]] = {
    loan_service.OUT_OF_STOCK: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.OUT_OF_STOCK,
        "Sách đã hết bản khả dụng.",
    ),
    loan_service.ACCOUNT_LOCKED: (
        status.HTTP_403_FORBIDDEN,
        loan_service.ACCOUNT_LOCKED,
        "Tài khoản sinh viên đang bị khóa.",
    ),
    loan_service.CARD_EXPIRED: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.CARD_EXPIRED,
        "Thẻ thư viện đã hết hạn.",
    ),
    loan_service.UNPAID_FINE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.UNPAID_FINE,
        "Sinh viên còn khoản phạt/đền bù chưa thanh toán.",
    ),
    loan_service.OVERDUE_BOOK: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.OVERDUE_BOOK,
        "Sinh viên đang có sách quá hạn chưa trả.",
    ),
    loan_service.MAX_LIMIT: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.MAX_LIMIT,
        "Sinh viên đã đạt giới hạn mượn tối đa 3 cuốn cùng lúc.",
    ),
    loan_service.DUPLICATE_REQUEST: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.DUPLICATE_REQUEST,
        "Bạn đã có đơn mượn hoặc đang mượn đầu sách này.",
    ),
}

CANCEL_ERRORS: dict[str, tuple[int, str, str]] = {
    loan_service.LOAN_NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        loan_service.LOAN_NOT_FOUND,
        "Không tìm thấy phiếu mượn.",
    ),
    loan_service.CANCEL_FORBIDDEN: (
        status.HTTP_403_FORBIDDEN,
        "FORBIDDEN",
        "Không có quyền hủy phiếu mượn này.",
    ),
    loan_service.CANCEL_INVALID_STATE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.CANCEL_INVALID_STATE,
        "Chỉ có thể hủy yêu cầu khi đang chờ duyệt.",
    ),
}


# ******************************************************************
# Purpose: Resolve the borrowing student id from the JWT only. Unlike
#          get_current_user, this leaves the is_active check to the loan
#          service so a locked student receives the specified A2 error.
# Inputs: token: Bearer token supplied through OAuth2PasswordBearer.
# Returns: Dictionary with the student id and role decoded from the token.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_borrower(token: str = Depends(oauth2_scheme)) -> dict[str, Any]:
    payload = decode_access_token(token)
    if payload.get("role") != STUDENT_ROLE or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Không có quyền truy cập."},
        )
    # Deliberately skip the is_active check here: the loan service applies it so
    # a locked student gets the specified A2_ACCOUNT_LOCKED 403 code; §5.9's
    # check still runs, just inside the service.
    return {"user_id": payload["sub"], "role": STUDENT_ROLE}


# ******************************************************************
# Purpose: Submit a borrow request for the authenticated student inside one
#          BEGIN IMMEDIATE transaction, translating A-codes into Vietnamese.
# Inputs: payload: Request body carrying ma_dau_sach only.
#         current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: Confirmation of the pending loan and its reserved copy.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("", response_model=BorrowResponseDTO)
def submit_borrow_request(
    payload: BorrowRequestDTO,
    current_user: dict[str, Any] = Depends(get_borrower),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.submit_borrow_request(
            db, payload.ma_dau_sach, current_user["user_id"]
        )
    except loan_service.BorrowError as exc:
        http_status, code, message = BORROW_ERRORS[exc.code]
        raise HTTPException(
            status_code=http_status, detail={"code": code, "message": message}
        ) from exc


# ******************************************************************
# Purpose: Return the authenticated student's active loans and three-month
#          history. Static path registered above later dynamic /{ma_phieu}
#          routes so it can never be captured as a loan id.
# Inputs: current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: Active and history loan lists owned by that student.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/my", response_model=MyLoansResponseDTO)
def get_my_loans(
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return loan_service.get_my_loans(db, current_user["user_id"])


# Ticket 09: static overdue path stays above the dynamic /{ma_phieu} routes.


# ********************************************************************
# Purpose: List overdue loans for librarians with optional minimum-days and
#          >30-day escalation filters.
# Inputs: min_days: Minimum whole days late (inclusive).
#         escalated_only: When true, keep only loans over the escalation threshold.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Overdue loans with days late, student contact and card status.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.get("/overdue", response_model=list[OverdueLoanDTO])
def list_overdue_loans(
    min_days: int = Query(0, ge=0),
    escalated_only: bool = False,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return loan_service.list_overdue_loans(db, min_days, escalated_only)


# ********************************************************************
# Purpose: List unpaid fines for the counter, optionally filtered to one student,
#          with the total debt of the whole filter so the librarian sees the full
#          amount before collecting.
# Inputs: ma_sv: Optional student id filter.
#         page: One-based page number.
#         page_size: Rows per page, bounded by config.MAX_PAGE_SIZE.
#         current_user: Authenticated librarian enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Paginated fine rows plus the summed debt of all matching rows.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.get("/fines", response_model=FineListResponseDTO)
def list_fines(
    ma_sv: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: dict[str, Any] = Depends(get_current_librarian),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return loan_service.list_fines(db, ma_sv, page, page_size)


# ********************************************************************
# Purpose: Payment history of the last PAYMENT_HISTORY_DAYS days for the counter,
#          covering both counter collections and student self-transfers. Static
#          path registered before the dynamic /{ma_phieu} routes.
# Inputs: current_user: Authenticated librarian enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Settled fines with collector, method and payment time.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.get("/fines/history", response_model=list[PaymentHistoryItemDTO])
def list_fine_history(
    current_user: dict[str, Any] = Depends(get_current_librarian),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return loan_service.list_payment_history(db, None)


# Ticket 08: static counter paths stay above the dynamic /{ma_phieu} routes.

RETURN_ERRORS: dict[str, tuple[int, str, str]] = {
    loan_service.LOAN_NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        loan_service.LOAN_NOT_FOUND,
        "Không tìm thấy phiếu mượn.",
    ),
    loan_service.INVALID_STATE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.INVALID_STATE,
        "Trạng thái phiếu mượn không cho phép thao tác này.",
    ),
    loan_service.RETURN_ITEM_NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        loan_service.RETURN_ITEM_NOT_FOUND,
        "Không tìm thấy bản sao cần trả trong phiếu mượn.",
    ),
    loan_service.INVALID_CONDITION: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.INVALID_CONDITION,
        "Tình trạng sách trả không hợp lệ.",
    ),
    loan_service.FINE_BEFORE_RETURN: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.FINE_BEFORE_RETURN,
        "Sách chưa được trả. Vui lòng trả sách trước khi thu tiền phạt.",
    ),
    loan_service.ALREADY_PAID: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.ALREADY_PAID,
        "Khoản phạt này đã được thanh toán.",
    ),
    loan_service.NO_FINE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.NO_FINE,
        "Bản sao này không có khoản phạt nào cần thu.",
    ),
}


# ******************************************************************
# Purpose: Translate a return-service failure into a Vietnamese HTTP error.
# Inputs: error: LoanError raised by loan_service.
# Returns: HTTPException with the matching status, code and message.
# Author: Sirinne
# last modified:
# ******************************************************************
def _return_error(error: loan_service.LoanError) -> HTTPException:
    http_status, code, message = RETURN_ERRORS[error.code]
    return HTTPException(
        status_code=http_status, detail={"code": code, "message": message}
    )


# ******************************************************************
# Purpose: Look up an open loan by scanned student id and copy barcode, with a
#          live preview of overdue days and fine eligibility.
# Inputs: ma_sv: Student id scanned at the counter.
#         ma_ban_sao: Copy barcode scanned at the counter.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Loan summary and fine preview, or a translated 400/404 error.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/counter/lookup", response_model=ReturnLookupDTO)
def lookup_return(
    ma_sv: str = Query(min_length=1),
    ma_ban_sao: str = Query(min_length=1),
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.lookup_return(db, ma_sv, ma_ban_sao)
    except loan_service.LoanError as exc:
        raise _return_error(exc) from exc


# ******************************************************************
# Purpose: Process a book return with its condition and fine calculation,
#          translating service failures into Vietnamese HTTP errors.
# Inputs: payload: Loan id, copy barcode, condition and optional note.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: The item's return/fine state and resulting loan status.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/counter/return", response_model=ReturnResponseDTO)
def process_return(
    payload: ReturnRequestDTO,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.process_return(
            db,
            payload.ma_phieu,
            payload.ma_ban_sao,
            payload.condition,
            payload.note,
        )
    except loan_service.LoanError as exc:
        raise _return_error(exc) from exc


# ******************************************************************
# Purpose: Cancel the authenticated student's own ChoDuyet loan, translating
#          service errors into the specified Vietnamese HTTP responses.
# Inputs: ma_phieu: Loan id from the URL path.
#         current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: The cancelled loan id, status and fixed reason.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/{ma_phieu}/cancel", response_model=CancelLoanResponseDTO)
def cancel_loan(
    ma_phieu: str,
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.cancel_loan(db, ma_phieu, current_user["user_id"])
    except loan_service.CancelError as exc:
        http_status, code, message = CANCEL_ERRORS[exc.code]
        raise HTTPException(
            status_code=http_status, detail={"code": code, "message": message}
        ) from exc


# Ticket 06: librarian approval workspace (static paths stay above /{ma_phieu}).

LOAN_ERRORS: dict[str, tuple[int, str, str]] = {
    loan_service.LOAN_NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        loan_service.LOAN_NOT_FOUND,
        "Không tìm thấy phiếu mượn.",
    ),
    loan_service.INVALID_STATE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.INVALID_STATE,
        "Trạng thái phiếu mượn không cho phép thao tác này.",
    ),
    loan_service.REASON_REQUIRED: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.REASON_REQUIRED,
        "Lý do từ chối không được để trống.",
    ),
    loan_service.INVALID_DUE_DATE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.INVALID_DUE_DATE,
        "Hạn trả không hợp lệ. Vui lòng chọn ngày từ hôm nay trở đi.",
    ),
}


# ********************************************************************
# Purpose: Translate a loan action failure into a Vietnamese HTTP error.
# Inputs: error: LoanError raised by loan_service.
# Returns: HTTPException with the matching status, code and message.
# Author: Sirinne
# last modified:
# ********************************************************************
def _loan_error(error: loan_service.LoanError) -> HTTPException:
    http_status, code, message = LOAN_ERRORS[error.code]
    return HTTPException(
        status_code=http_status, detail={"code": code, "message": message}
    )


# ********************************************************************
# Purpose: Return loans filtered by status, date range, shelf and student id.
# Inputs: status: Optional loan status filter.
#         date_from: Earliest request date (inclusive).
#         date_to: Latest request date (inclusive).
#         shelf: ViTriKe prefix/substring of the reserved copy.
#         ma_sv: Optional owning student id.
#         page: One-based page number.
#         page_size: Page size bounded by config.MAX_PAGE_SIZE.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Paginated envelope of loan rows with page coordinates.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.get("", response_model=PaginatedResponse[LoanListItemDTO])
def list_loans(
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    shelf: str | None = None,
    ma_sv: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return loan_service.list_loans(
        db, status, date_from, date_to, shelf, ma_sv, page, page_size
    )


# ********************************************************************
# Purpose: Approve or mark ready a batch of selected loans, reporting per-item
#          failures instead of aborting the whole request.
# Inputs: payload: Loan ids and the action to apply.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Succeeded loan ids and per-item errors.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.post("/bulk-action", response_model=BulkActionResultDTO)
def bulk_action(
    payload: BulkActionRequestDTO,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return loan_service.bulk_action(
        db, payload.ma_phieu_list, payload.action, current_user["user_id"]
    )


# ********************************************************************
# Purpose: Approve one pending loan, moving it to DangChuanBi.
# Inputs: ma_phieu: Loan id from the path.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Updated loan state, or a translated 400/404 error.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.post("/{ma_phieu}/approve", response_model=LoanActionDTO)
def approve_loan(
    ma_phieu: str,
    payload: ApproveRequestDTO,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.approve_loan(
            db, ma_phieu, current_user["user_id"], payload.han_tra
        )
    except loan_service.LoanError as exc:
        raise _loan_error(exc) from exc


# ********************************************************************
# Purpose: Mark one prepared loan ready for pickup and notify its student.
# Inputs: ma_phieu: Loan id from the path.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Updated loan state, or a translated 400/404 error.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.post("/{ma_phieu}/ready", response_model=LoanActionDTO)
def ready_loan(
    ma_phieu: str,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.ready_loan(db, ma_phieu, current_user["user_id"])
    except loan_service.LoanError as exc:
        raise _loan_error(exc) from exc


# ********************************************************************
# Purpose: Reject one pending/prepared loan with a mandatory reason, releasing
#          its copy and notifying the student.
# Inputs: ma_phieu: Loan id from the path.
#         payload: Rejection reason supplied by the librarian.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Updated loan state, or a translated 400/404 error.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.post("/{ma_phieu}/reject", response_model=LoanActionDTO)
def reject_loan(
    ma_phieu: str,
    payload: RejectRequestDTO,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.reject_loan(
            db, ma_phieu, current_user["user_id"], payload.ly_do_tu_choi
        )
    except loan_service.LoanError as exc:
        raise _loan_error(exc) from exc


# Ticket 07: counter handover (static paths remain above /{ma_phieu}).

HANDOVER_ERRORS: dict[str, tuple[int, str, str]] = {
    **LOAN_ERRORS,
    loan_service.STUDENT_MISMATCH: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.STUDENT_MISMATCH,
        "Mã sinh viên không khớp với phiếu yêu cầu.",
    ),
    loan_service.BOOK_MISMATCH: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.BOOK_MISMATCH,
        "Cảnh báo sai sách! Mã bản sao quét được không khớp với phiếu yêu cầu.",
    ),
}


# ********************************************************************
# Purpose: Hand a ready loan to the student after verifying the scanned student
#          id and copy barcode, translating service failures into Vietnamese.
# Inputs: ma_phieu: Loan id from the path.
#         payload: Scanned ma_sv and ma_ban_sao.
#         current_user: Authenticated staff user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Updated loan state, dates and copy, or a translated 400/404 error.
# Author: Sirinne
# last modified:
# ********************************************************************
@router.post("/{ma_phieu}/handover", response_model=HandoverResponseDTO)
def handover_loan(
    ma_phieu: str,
    payload: HandoverRequestDTO,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.handover_loan(
            db, ma_phieu, payload.ma_sv, payload.ma_ban_sao, current_user["user_id"]
        )
    except loan_service.LoanError as exc:
        http_status, code, message = HANDOVER_ERRORS[exc.code]
        raise HTTPException(
            status_code=http_status, detail={"code": code, "message": message}
        ) from exc


# ******************************************************************
# Purpose: Confirm payment of one line item's fine independently of its return
#          status, recording the collecting librarian, and translate service
#          failures into Vietnamese HTTP errors.
# Inputs: ma_phieu: Loan id from the path.
#         ma_ban_sao: Copy barcode from the path.
#         current_user: Authenticated librarian enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: The paid fine with its amount and payment audit, or a translated error.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/{ma_phieu}/items/{ma_ban_sao}/pay", response_model=PayResponseDTO)
def pay_fine(
    ma_phieu: str,
    ma_ban_sao: str,
    current_user: dict[str, Any] = Depends(get_current_librarian),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.pay_fine(db, ma_phieu, ma_ban_sao, current_user["user_id"])
    except loan_service.LoanError as exc:
        raise _return_error(exc) from exc
