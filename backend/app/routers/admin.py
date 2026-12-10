"""Admin-only endpoints. Ticket 09: manual daily-job trigger.

Ticket 12 appends student/staff account management and audit-log routes here.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..database import get_db
from ..jobs.scheduler import run_daily_jobs
from ..schemas.dto import (
    AuditLogDTO,
    CardRequestDTO,
    JobsRunResultDTO,
    PaginatedResponse,
    StaffCreateRequest,
    StaffDTO,
    StaffUpdateRequest,
    StudentCreateRequest,
    StudentDTO,
    StudentUpdateRequest,
)
from ..services import admin_service, student_service
from ..utils.security import get_current_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


# ******************************************************************
# Purpose: Manually run both daily maintenance jobs for testing, restricted
#          to Admin users by the JWT role dependency.
# Inputs: current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: Reminder count, deleted loan count and VACUUM flag.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/jobs/run", response_model=JobsRunResultDTO)
def run_jobs_manually(
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return run_daily_jobs(db)


ERROR_RESPONSES: dict[str, tuple[int, str, str]] = {
    admin_service.NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        "NOT_FOUND",
        "Không tìm thấy tài khoản yêu cầu.",
    ),
    admin_service.DUPLICATE: (
        status.HTTP_400_BAD_REQUEST,
        "DUPLICATE",
        "Mã hoặc email đã tồn tại.",
    ),
}


# ******************************************************************
# Purpose: Translate an account-management service failure into a Vietnamese
#          HTTP error.
# Inputs: error: AdminServiceError raised by admin_service.
# Returns: HTTPException with the matching status, code and message.
# Author: Sirinne
# last modified:
# ******************************************************************
def _admin_error(error: admin_service.AdminServiceError) -> HTTPException:
    http_status, code, default_message = ERROR_RESPONSES[error.reason]
    return HTTPException(
        status_code=http_status,
        detail={"code": code, "message": error.message or default_message},
    )


# ******************************************************************
# Purpose: List all student accounts for the administrator workspace.
# Inputs: current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: List of student account DTOs.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/students", response_model=list[StudentDTO])
def list_students(
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> list[StudentDTO]:
    return admin_service.list_students(db)


# ******************************************************************
# Purpose: Create a student account with a bcrypt-hashed password.
# Inputs: payload: Validated student creation body.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The newly created student account DTO.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post(
    "/students", response_model=StudentDTO, status_code=status.HTTP_201_CREATED
)
def create_student(
    payload: StudentCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> StudentDTO:
    try:
        return admin_service.create_student(db, payload.model_dump())
    except admin_service.AdminServiceError as error:
        raise _admin_error(error) from error


# ******************************************************************
# Purpose: Update one student's card expiry, lock state, contact info or password.
# Inputs: ma_sv: Id of the student to edit.
#         payload: Validated partial student update body.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The updated student account DTO.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.put("/students/{ma_sv}", response_model=StudentDTO)
def update_student(
    ma_sv: str,
    payload: StudentUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> StudentDTO:
    try:
        return admin_service.update_student(
            db, ma_sv, payload.model_dump(exclude_unset=True)
        )
    except admin_service.AdminServiceError as error:
        raise _admin_error(error) from error


# ******************************************************************
# Purpose: List all ThuThu and Admin accounts for the administrator workspace.
# Inputs: current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: List of staff account DTOs.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/staff", response_model=list[StaffDTO])
def list_staff(
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> list[StaffDTO]:
    return admin_service.list_staff(db)


# ******************************************************************
# Purpose: Create a ThuThu or Admin account with a bcrypt-hashed password.
# Inputs: payload: Validated staff creation body.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The newly created staff account DTO.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/staff", response_model=StaffDTO, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> StaffDTO:
    try:
        return admin_service.create_staff(db, payload.model_dump())
    except admin_service.AdminServiceError as error:
        raise _admin_error(error) from error


# ******************************************************************
# Purpose: Update one staff member's role, shift, lock state, contact info or
#          password.
# Inputs: ma_tt: Id of the staff member to edit.
#         payload: Validated partial staff update body.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The updated staff account DTO.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.put("/staff/{ma_tt}", response_model=StaffDTO)
def update_staff(
    ma_tt: str,
    payload: StaffUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> StaffDTO:
    try:
        return admin_service.update_staff(
            db, ma_tt, payload.model_dump(exclude_unset=True)
        )
    except admin_service.AdminServiceError as error:
        raise _admin_error(error) from error


# ******************************************************************
# Purpose: Return a paginated, newest-first view of warehouse audit logs.
# Inputs: page: One-based page number, at least 1.
#         page_size: Page size bounded by config.MAX_PAGE_SIZE.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: Paginated envelope of QuanLyKho log rows.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/logs", response_model=PaginatedResponse[AuditLogDTO])
def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return admin_service.list_audit_logs(db, page, page_size)


# ******************************************************************
# Purpose: Translate a student-service failure into a Vietnamese HTTP error.
# Inputs: error: StudentServiceError raised while handling a card request.
# Returns: HTTPException with 404 for a missing request and 400 otherwise.
# Author: Sirinne
# last modified:
# ******************************************************************
def _card_error(error: student_service.StudentServiceError) -> HTTPException:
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
# Purpose: List library-card requests for the admin approval queue.
# Inputs: status: Optional status filter; empty returns every request.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: Card requests with the student data needed to issue the card.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/card-requests", response_model=list[CardRequestDTO])
def list_card_requests(
    status_filter: str | None = Query(None, alias="status"),
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return student_service.list_card_requests(db, status_filter)


# ******************************************************************
# Purpose: Approve a card request, issuing a new card and notifying the student.
# Inputs: ma_yeu_cau: Request id from the path.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The updated request with the new expiry date.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/card-requests/{ma_yeu_cau}/approve", response_model=CardRequestDTO)
def approve_card_request(
    ma_yeu_cau: int,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return student_service.approve_card_request(
            db, ma_yeu_cau, current_user["user_id"]
        )
    except student_service.StudentServiceError as error:
        raise _card_error(error) from error


# ******************************************************************
# Purpose: Reject a card request so the student can submit a corrected one.
# Inputs: ma_yeu_cau: Request id from the path.
#         current_user: Authenticated admin enforced by get_current_admin.
#         db: Database session supplied by get_db.
# Returns: The updated request.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/card-requests/{ma_yeu_cau}/reject", response_model=CardRequestDTO)
def reject_card_request(
    ma_yeu_cau: int,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return student_service.reject_card_request(
            db, ma_yeu_cau, current_user["user_id"]
        )
    except student_service.StudentServiceError as error:
        raise _card_error(error) from error
