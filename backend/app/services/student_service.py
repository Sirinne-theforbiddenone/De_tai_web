"""Student self-service: public registration and library-card requests."""

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models.entities import SinhVien, YeuCauCapThe
from ..utils.security import hash_password
from .notification_service import create_notification

DUPLICATE = "DUPLICATE"
NOT_FOUND = "NOT_FOUND"
SDT_REQUIRED = "SDT_REQUIRED"
CARD_NOT_EXPIRED = "CARD_NOT_EXPIRED"
REQUEST_PENDING = "REQUEST_PENDING"
INVALID_STATE = "INVALID_STATE"

PENDING = "ChoDuyet"
APPROVED = "DaDuyet"
REJECTED = "TuChoi"


# ******************************************************************
# Purpose: Signal a failed student self-service action without depending on
#          FastAPI, carrying a machine-readable code and a Vietnamese message.
# Inputs: code: Machine-readable failure code from the constants above.
#         message: Vietnamese message shown directly to the caller.
# Returns: An exception exposing both fields for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class StudentServiceError(Exception):
    # ******************************************************************
    # Purpose: Store the failure code and message on the exception.
    # Inputs: code: Machine-readable failure code.
    #         message: Vietnamese message for the API response.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ******************************************************************
# Purpose: Create a student account from the public registration form. The card
#          starts expired so the student must go through the card-request flow.
# Inputs: db: Database session used for writes.
#         payload: Dictionary with ma_sv, ten_sv, email and plaintext password.
# Returns: The persisted SinhVien row.
#          Raises StudentServiceError(DUPLICATE) for an existing id or email.
# Author: Sirinne
# last modified:
# ******************************************************************
def register(db: Session, payload: dict[str, Any]) -> SinhVien:
    # shortcut: registration is open with no email or student-identity
    # verification, add school-issued codes before a real deployment.
    ma_sv = payload["ma_sv"].strip()
    email = payload["email"].strip().lower()
    if db.get(SinhVien, ma_sv) is not None:
        raise StudentServiceError(DUPLICATE, "Mã sinh viên đã tồn tại.")
    if db.scalar(select(SinhVien).where(SinhVien.Email == email)) is not None:
        raise StudentServiceError(DUPLICATE, "Email đã được sử dụng.")

    student = SinhVien(
        MaSV=ma_sv,
        TenSV=payload["ten_sv"].strip(),
        Email=email,
        SDT=None,
        password_hash=hash_password(payload["password"]),
        is_active=True,
        # Deliberately expired: a new account has no card until one is issued.
        # Yesterday, because a card expiring today still counts as valid.
        NgayHetHanThe=date.today() - timedelta(days=1),
    )
    db.add(student)
    db.commit()
    db.refresh(student)
    return student


# ******************************************************************
# Purpose: Report a student's card state together with any request already in
#          flight, so the UI knows whether to show the request button.
# Inputs: db: Database session used for the query.
#         ma_sv: Student id derived from the authenticated JWT.
# Returns: Dictionary matching CardStatusDTO.
#          Raises StudentServiceError(NOT_FOUND) when the account is missing.
# Author: Sirinne
# last modified:
# ******************************************************************
def card_status(db: Session, ma_sv: str) -> dict[str, Any]:
    student = db.get(SinhVien, ma_sv)
    if student is None:
        raise StudentServiceError(NOT_FOUND, "Không tìm thấy tài khoản.")
    pending = db.scalar(
        select(YeuCauCapThe)
        .where(YeuCauCapThe.MaSV == ma_sv, YeuCauCapThe.TrangThai == PENDING)
        .order_by(YeuCauCapThe.MaYeuCau.desc())
    )
    return {
        "MaSV": student.MaSV,
        "TenSV": student.TenSV,
        "Email": student.Email,
        "SDT": student.SDT,
        "NgayHetHanThe": student.NgayHetHanThe,
        "IsExpired": student.NgayHetHanThe < date.today(),
        "PendingRequestId": pending.MaYeuCau if pending else None,
    }


# ******************************************************************
# Purpose: Submit a card request for an expired card, saving the phone number
#          that belongs to the card. One open request at a time is enough.
# Inputs: db: Database session used for writes.
#         ma_sv: Student id derived from the authenticated JWT.
#         sdt: Phone number supplied in the request form.
# Returns: Dictionary matching CardRequestDTO.
#          Raises StudentServiceError for a missing account, a missing phone
#          number, a still-valid card or an existing pending request.
# Author: Sirinne
# last modified:
# ******************************************************************
def request_card(db: Session, ma_sv: str, sdt: str) -> dict[str, Any]:
    student = db.get(SinhVien, ma_sv)
    if student is None:
        raise StudentServiceError(NOT_FOUND, "Không tìm thấy tài khoản.")
    phone = (sdt or "").strip()
    if not phone:
        raise StudentServiceError(
            SDT_REQUIRED, "Vui lòng nhập số điện thoại để tạo thẻ."
        )
    if student.NgayHetHanThe >= date.today():
        raise StudentServiceError(
            CARD_NOT_EXPIRED, "Thẻ thư viện vẫn còn hạn, chưa thể yêu cầu cấp mới."
        )
    pending = db.scalar(
        select(YeuCauCapThe).where(
            YeuCauCapThe.MaSV == ma_sv, YeuCauCapThe.TrangThai == PENDING
        )
    )
    if pending is not None:
        raise StudentServiceError(
            REQUEST_PENDING, "Bạn đã có yêu cầu cấp thẻ đang chờ duyệt."
        )

    student.SDT = phone
    request = YeuCauCapThe(
        MaSV=ma_sv,
        TrangThai=PENDING,
        NgayYeuCau=datetime.now(),
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    return _card_request_dict(request, student)


# ******************************************************************
# Purpose: Build the card-request response with the student fields the admin
#          needs to actually issue a card.
# Inputs: request: YeuCauCapThe row being serialized.
#         student: Owning SinhVien row.
# Returns: Dictionary matching CardRequestDTO.
# Author: Sirinne
# last modified:
# ******************************************************************
def _card_request_dict(
    request: YeuCauCapThe, student: SinhVien
) -> dict[str, Any]:
    return {
        "MaYeuCau": request.MaYeuCau,
        "MaSV": request.MaSV,
        "TenSV": student.TenSV,
        "Email": student.Email,
        "SDT": student.SDT,
        "TrangThai": request.TrangThai,
        "NgayYeuCau": request.NgayYeuCau,
        "NgayDuyet": request.NgayDuyet,
        "MaTT": request.MaTT,
        "NgayHetHanThe": student.NgayHetHanThe,
    }


# ******************************************************************
# Purpose: List card requests for the admin queue, newest first.
# Inputs: db: Database session used for the query.
#         status: Optional status filter; empty means every status.
# Returns: List of dictionaries matching CardRequestDTO.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_card_requests(db: Session, status: str | None) -> list[dict[str, Any]]:
    filters = []
    if status:
        filters.append(YeuCauCapThe.TrangThai == status)
    rows = db.execute(
        select(YeuCauCapThe, SinhVien)
        .join(SinhVien, SinhVien.MaSV == YeuCauCapThe.MaSV)
        .where(*filters)
        .order_by(YeuCauCapThe.NgayYeuCau.desc())
    ).all()
    return [_card_request_dict(request, student) for request, student in rows]


# ******************************************************************
# Purpose: Approve a pending request, issuing a card valid for the configured
#          period, and notify the student.
# Inputs: db: Database session used for the transition.
#         ma_yeu_cau: Request id from the path.
#         ma_tt: Admin id derived from the authenticated JWT.
# Returns: Dictionary matching CardRequestDTO with the new expiry date.
#          Raises StudentServiceError for an unknown or already-decided request.
# Author: Sirinne
# last modified:
# ******************************************************************
def approve_card_request(
    db: Session, ma_yeu_cau: int, ma_tt: str
) -> dict[str, Any]:
    request = _get_request(db, ma_yeu_cau)
    if request.TrangThai != PENDING:
        raise StudentServiceError(
            INVALID_STATE, "Yêu cầu này đã được xử lý."
        )
    student = db.get(SinhVien, request.MaSV)
    new_expiry = date.today() + timedelta(days=config.CARD_VALID_DAYS)
    student.NgayHetHanThe = new_expiry
    request.TrangThai = APPROVED
    request.NgayDuyet = datetime.now()
    request.MaTT = ma_tt
    create_notification(
        db,
        student.MaSV,
        "Yêu cầu cấp thẻ đã được duyệt",
        f"Thẻ thư viện của bạn đã được cấp mới, hạn sử dụng đến {new_expiry}.",
    )
    db.commit()
    db.refresh(request)
    return _card_request_dict(request, student)


# ******************************************************************
# Purpose: Reject a pending request so the student can submit a corrected one
#          instead of being blocked forever by an open request.
# Inputs: db: Database session used for the transition.
#         ma_yeu_cau: Request id from the path.
#         ma_tt: Admin id derived from the authenticated JWT.
# Returns: Dictionary matching CardRequestDTO.
#          Raises StudentServiceError for an unknown or already-decided request.
# Author: Sirinne
# last modified:
# ******************************************************************
def reject_card_request(
    db: Session, ma_yeu_cau: int, ma_tt: str
) -> dict[str, Any]:
    request = _get_request(db, ma_yeu_cau)
    if request.TrangThai != PENDING:
        raise StudentServiceError(
            INVALID_STATE, "Yêu cầu này đã được xử lý."
        )
    student = db.get(SinhVien, request.MaSV)
    request.TrangThai = REJECTED
    request.NgayDuyet = datetime.now()
    request.MaTT = ma_tt
    create_notification(
        db,
        student.MaSV,
        "Yêu cầu cấp thẻ bị từ chối",
        "Yêu cầu cấp thẻ thư viện của bạn đã bị từ chối. Vui lòng kiểm tra lại "
        "thông tin và gửi yêu cầu mới.",
    )
    db.commit()
    db.refresh(request)
    return _card_request_dict(request, student)


# ******************************************************************
# Purpose: Load one card request or fail with NOT_FOUND.
# Inputs: db: Database session used for the lookup.
#         ma_yeu_cau: Request id to load.
# Returns: The YeuCauCapThe row.
#          Raises StudentServiceError(NOT_FOUND) when the id is unknown.
# Author: Sirinne
# last modified:
# ******************************************************************
def _get_request(db: Session, ma_yeu_cau: int) -> YeuCauCapThe:
    request = db.get(YeuCauCapThe, ma_yeu_cau)
    if request is None:
        raise StudentServiceError(NOT_FOUND, "Không tìm thấy yêu cầu cấp thẻ.")
    return request
