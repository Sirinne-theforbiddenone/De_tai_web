"""Student self-service endpoints: registration, card requests and self-payment."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas.dto import (
    CardRequestCreateDTO,
    CardRequestDTO,
    CardStatusDTO,
    FineItemDTO,
    PayResponseDTO,
    PaymentHistoryItemDTO,
    RegisterRequestDTO,
    StudentDTO,
)
from ..services import loan_service, student_service
from ..utils.security import get_current_student

router = APIRouter(prefix="/api/students", tags=["students"])

LOAN_ERRORS: dict[str, tuple[int, str, str]] = {
    loan_service.CANCEL_FORBIDDEN: (
        status.HTTP_403_FORBIDDEN,
        "FORBIDDEN",
        "Không có quyền truy cập.",
    ),
    loan_service.RETURN_ITEM_NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        loan_service.RETURN_ITEM_NOT_FOUND,
        "Không tìm thấy khoản phạt cần thanh toán.",
    ),
    loan_service.FINE_BEFORE_RETURN: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.FINE_BEFORE_RETURN,
        "Sách chưa được trả. Vui lòng trả sách trước khi thanh toán.",
    ),
    loan_service.ALREADY_PAID: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.ALREADY_PAID,
        "Khoản phạt này đã được thanh toán.",
    ),
    loan_service.NO_FINE: (
        status.HTTP_400_BAD_REQUEST,
        loan_service.NO_FINE,
        "Bản sao này không có khoản phạt nào cần thanh toán.",
    ),
}


# ******************************************************************
# Purpose: Translate a student-service failure into a Vietnamese HTTP error.
# Inputs: error: StudentServiceError raised by student_service.
# Returns: HTTPException with 404 for a missing entity and 400 otherwise.
# Author: Sirinne
# last modified:
# ******************************************************************
def _student_error(error: student_service.StudentServiceError) -> HTTPException:
    http_status = (
        status.HTTP_404_NOT_FOUND
        if error.code == student_service.NOT_FOUND
        else status.HTTP_400_BAD_REQUEST
    )
    return HTTPException(
        status_code=http_status,
        detail={"code": error.code, "message": error.message},
    )


# ******************************************************************
# Purpose: Translate a self-payment failure into a Vietnamese HTTP error.
# Inputs: error: LoanError raised by loan_service during collection.
# Returns: HTTPException with the mapped status, code and message.
# Author: Sirinne
# last modified:
# ******************************************************************
def _loan_error(error: loan_service.LoanError) -> HTTPException:
    http_status, code, message = LOAN_ERRORS[error.code]
    return HTTPException(
        status_code=http_status, detail={"code": code, "message": message}
    )


# ******************************************************************
# Purpose: Create a student account from the public registration form. The card
#          starts expired, so the student then requests a card from their page.
# Inputs: payload: Validated registration body.
#         db: Database session supplied by get_db.
# Returns: The created student account without any password data.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post(
    "/register", response_model=StudentDTO, status_code=status.HTTP_201_CREATED
)
def register(payload: RegisterRequestDTO, db: Session = Depends(get_db)) -> Any:
    try:
        return student_service.register(db, payload.model_dump())
    except student_service.StudentServiceError as error:
        raise _student_error(error) from error


# ******************************************************************
# Purpose: Report the authenticated student's card state and any request already
#          waiting for approval.
# Inputs: current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: Card status DTO.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/me/card", response_model=CardStatusDTO)
def get_my_card(
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return student_service.card_status(db, current_user["user_id"])
    except student_service.StudentServiceError as error:
        raise _student_error(error) from error


# ******************************************************************
# Purpose: Submit a card request for an expired card, including the phone number
#          that belongs on the card.
# Inputs: payload: Validated body carrying sdt.
#         current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: The created card request.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/me/card-request", response_model=CardRequestDTO)
def request_card(
    payload: CardRequestCreateDTO,
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return student_service.request_card(
            db, current_user["user_id"], payload.sdt
        )
    except student_service.StudentServiceError as error:
        raise _student_error(error) from error


# ******************************************************************
# Purpose: List the authenticated student's own unpaid fines for self-payment.
# Inputs: current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: List of unpaid fine rows owned by that student.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/me/fines", response_model=list[FineItemDTO])
def list_my_fines(
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return loan_service.list_my_fines(db, current_user["user_id"])


# ******************************************************************
# Purpose: Let the student settle one of their own fines through the simulated
#          bank-transfer flow; ownership comes only from the JWT.
# Inputs: ma_phieu: Loan id from the path.
#         ma_ban_sao: Copy barcode from the path.
#         current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: The paid fine with amount, method and payment time.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/me/fines/{ma_phieu}/{ma_ban_sao}/pay", response_model=PayResponseDTO)
def pay_my_fine(
    ma_phieu: str,
    ma_ban_sao: str,
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return loan_service.self_pay_fine(
            db, ma_phieu, ma_ban_sao, current_user["user_id"]
        )
    except loan_service.LoanError as error:
        raise _loan_error(error) from error


# ******************************************************************
# Purpose: Payment history of the authenticated student for the recent window.
# Inputs: current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: Settled fines from the last PAYMENT_HISTORY_DAYS days.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/me/payments", response_model=list[PaymentHistoryItemDTO])
def list_my_payments(
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return loan_service.list_payment_history(db, current_user["user_id"])
