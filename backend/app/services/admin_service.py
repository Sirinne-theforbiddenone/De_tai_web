"""Pure administrator logic: student/staff accounts and paginated audit logs."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.entities import QuanLyKho, SinhVien, ThuThu
from ..utils.security import hash_password

NOT_FOUND = "not_found"
DUPLICATE = "duplicate"

STUDENT_FIELDS = {
    "ten_sv": "TenSV",
    "email": "Email",
    "sdt": "SDT",
    "ngay_het_han_the": "NgayHetHanThe",
    "is_active": "is_active",
}
STAFF_FIELDS = {
    "ten_tt": "TenTT",
    "email": "Email",
    "sdt": "SDT",
    "ca_truc": "CaTruc",
    "vai_tro": "VaiTro",
    "is_active": "is_active",
}


# ******************************************************************
# Purpose: Signal an account-management failure without depending on FastAPI.
# Inputs: reason: Machine-readable cause (NOT_FOUND / DUPLICATE).
#         message: Optional Vietnamese detail overriding the router default.
# Returns: An exception exposing the reason for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class AdminServiceError(Exception):
    # ******************************************************************
    # Purpose: Store the failure reason and optional message on the exception.
    # Inputs: reason: Machine-readable cause of the failure.
    #         message: Vietnamese detail meant for the API client.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, reason: str, message: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.message = message


# ******************************************************************
# Purpose: Check an email against both account tables so login stays unambiguous.
# Inputs: db: Database session used for the lookups.
#         email: Email that must remain unique across students and staff.
#         account_id: Current account id to exclude from the duplicate check.
#         table: Account table the current id belongs to (None for a new account).
# Returns: True when another student or staff member already uses the email.
# Author: Sirinne
# last modified:
# ******************************************************************
def _email_taken(
    db: Session, email: str, account_id: str | None, table: type | None
) -> bool:
    for entity, key, current_id in (
        (SinhVien, SinhVien.MaSV, account_id if table is SinhVien else None),
        (ThuThu, ThuThu.MaTT, account_id if table is ThuThu else None),
    ):
        statement = select(entity.Email).where(entity.Email == email)
        if current_id is not None:
            statement = statement.where(key != current_id)
        if db.scalar(statement) is not None:
            return True
    return False


# ******************************************************************
# Purpose: Apply supplied update keys to matching ORM column names, ignoring
#          absent keys so partial updates leave other fields untouched.
# Inputs: account: SinhVien or ThuThu instance being edited.
#         payload: Validated update dictionary keyed by snake_case field names.
#         field_map: Mapping from payload keys to ORM attribute names.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _apply_updates(
    account: Any, payload: dict[str, Any], field_map: dict[str, str]
) -> None:
    for key, attribute in field_map.items():
        if key in payload:
            setattr(account, attribute, payload[key])


# ******************************************************************
# Purpose: Return every student account ordered by id for admin management.
# Inputs: db: Database session used for the query.
# Returns: List of SinhVien rows.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_students(db: Session) -> list[SinhVien]:
    return list(db.scalars(select(SinhVien).order_by(SinhVien.MaSV)).all())


# ******************************************************************
# Purpose: Create a student account, hashing the plaintext password with bcrypt.
# Inputs: db: Database session used for writes.
#         payload: Validated create dictionary with ids, contact and card expiry.
# Returns: The persisted SinhVien row.
#          Raises AdminServiceError(DUPLICATE) for an existing id or email.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_student(db: Session, payload: dict[str, Any]) -> SinhVien:
    if db.get(SinhVien, payload["ma_sv"]) is not None:
        raise AdminServiceError(DUPLICATE, "Mã sinh viên đã tồn tại.")
    if _email_taken(db, payload["email"], None, None):
        raise AdminServiceError(DUPLICATE, "Email đã được sử dụng.")

    student = SinhVien(
        MaSV=payload["ma_sv"],
        TenSV=payload["ten_sv"],
        Email=payload["email"],
        SDT=payload.get("sdt"),
        password_hash=hash_password(payload["password"]),
        is_active=payload["is_active"],
        NgayHetHanThe=payload["ngay_het_han_the"],
    )
    db.add(student)
    db.commit()
    db.refresh(student)
    return student


# ******************************************************************
# Purpose: Update a student's card expiry, contact info, lock state or password.
# Inputs: db: Database session used for writes.
#         ma_sv: Id of the student to edit.
#         payload: Validated partial update dictionary.
# Returns: The updated SinhVien row.
#          Raises AdminServiceError(NOT_FOUND) when the id is unknown, or
#          AdminServiceError(DUPLICATE) when the new email is already in use.
# Author: Sirinne
# last modified:
# ******************************************************************
def update_student(db: Session, ma_sv: str, payload: dict[str, Any]) -> SinhVien:
    student = db.get(SinhVien, ma_sv)
    if student is None:
        raise AdminServiceError(NOT_FOUND, "Không tìm thấy sinh viên.")
    if "email" in payload and _email_taken(db, payload["email"], ma_sv, SinhVien):
        raise AdminServiceError(DUPLICATE, "Email đã được sử dụng.")
    _apply_updates(student, payload, STUDENT_FIELDS)
    if payload.get("password"):
        student.password_hash = hash_password(payload["password"])
    db.commit()
    db.refresh(student)
    return student


# ******************************************************************
# Purpose: Return every ThuThu and Admin account ordered by id.
# Inputs: db: Database session used for the query.
# Returns: List of ThuThu rows.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_staff(db: Session) -> list[ThuThu]:
    return list(db.scalars(select(ThuThu).order_by(ThuThu.MaTT)).all())


# ******************************************************************
# Purpose: Create a staff account with the chosen role and bcrypt password hash.
# Inputs: db: Database session used for writes.
#         payload: Validated create dictionary with ids, role and shift.
# Returns: The persisted ThuThu row.
#          Raises AdminServiceError(DUPLICATE) for an existing id or email.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_staff(db: Session, payload: dict[str, Any]) -> ThuThu:
    if db.get(ThuThu, payload["ma_tt"]) is not None:
        raise AdminServiceError(DUPLICATE, "Mã nhân viên đã tồn tại.")
    if _email_taken(db, payload["email"], None, None):
        raise AdminServiceError(DUPLICATE, "Email đã được sử dụng.")

    staff = ThuThu(
        MaTT=payload["ma_tt"],
        TenTT=payload["ten_tt"],
        Email=payload["email"],
        SDT=payload.get("sdt"),
        CaTruc=payload.get("ca_truc"),
        VaiTro=payload["vai_tro"],
        password_hash=hash_password(payload["password"]),
        is_active=payload["is_active"],
    )
    db.add(staff)
    db.commit()
    db.refresh(staff)
    return staff


# ******************************************************************
# Purpose: Update a staff member's role, shift, contact info, lock state or
#          password.
# Inputs: db: Database session used for writes.
#         ma_tt: Id of the staff member to edit.
#         payload: Validated partial update dictionary.
# Returns: The updated ThuThu row.
#          Raises AdminServiceError(NOT_FOUND) when the id is unknown, or
#          AdminServiceError(DUPLICATE) when the new email is already in use.
# Author: Sirinne
# last modified:
# ******************************************************************
def update_staff(db: Session, ma_tt: str, payload: dict[str, Any]) -> ThuThu:
    staff = db.get(ThuThu, ma_tt)
    if staff is None:
        raise AdminServiceError(NOT_FOUND, "Không tìm thấy nhân viên.")
    if "email" in payload and _email_taken(db, payload["email"], ma_tt, ThuThu):
        raise AdminServiceError(DUPLICATE, "Email đã được sử dụng.")
    _apply_updates(staff, payload, STAFF_FIELDS)
    if payload.get("password"):
        staff.password_hash = hash_password(payload["password"])
    db.commit()
    db.refresh(staff)
    return staff


# ******************************************************************
# Purpose: Return a page of QuanLyKho audit rows, newest first, with paging
#          coordinates computed in SQLite rather than in the API client.
# Inputs: db: Database session used for the queries.
#         page: One-based page number.
#         page_size: Maximum number of log rows returned.
# Returns: Dictionary with items, total, page, page_size and total_pages.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_audit_logs(db: Session, page: int, page_size: int) -> dict[str, Any]:
    total = db.scalar(select(func.count()).select_from(QuanLyKho)) or 0
    items = db.scalars(
        select(QuanLyKho)
        .order_by(QuanLyKho.ThoiGian.desc(), QuanLyKho.MaQuanLy.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": list(items),
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }
