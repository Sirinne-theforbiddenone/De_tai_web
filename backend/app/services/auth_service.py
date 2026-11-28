"""Pure authentication logic: credential verification, token issuance and profile lookup."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.entities import SinhVien, ThuThu
from ..utils.security import create_access_token, verify_password

INVALID_CREDENTIALS = "invalid_credentials"
ACCOUNT_INACTIVE = "account_inactive"

STUDENT_ROLE = "SinhVien"


# ******************************************************************
# Purpose: Signal an authentication failure without depending on FastAPI.
# Inputs: reason: Machine-readable cause (INVALID_CREDENTIALS / ACCOUNT_INACTIVE).
# Returns: An exception exposing the reason for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class AuthenticationError(Exception):
    # ******************************************************************
    # Purpose: Store the machine-readable failure reason on the exception.
    # Inputs: reason: Machine-readable cause of the authentication failure.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ******************************************************************
# Purpose: Locate an account by email across both student and staff tables and
#          return a normalized profile with the resolved role.
# Inputs: db: Database session used for the lookup.
#         email: Login identifier shared by both account tables.
# Returns: (entity, role, profile) or (None, None, None) when email is unknown.
# Author: Sirinne
# last modified:
# ******************************************************************
def _find_account(
    db: Session, email: str
) -> tuple[Any, str, dict[str, Any]] | tuple[None, None, None]:
    student = db.scalar(select(SinhVien).where(SinhVien.Email == email))
    if student is not None:
        return (
            student,
            STUDENT_ROLE,
            {
                "user_id": student.MaSV,
                "role": STUDENT_ROLE,
                "email": student.Email,
                "full_name": student.TenSV,
            },
        )
    staff = db.scalar(select(ThuThu).where(ThuThu.Email == email))
    if staff is not None:
        return (
            staff,
            staff.VaiTro,
            {
                "user_id": staff.MaTT,
                "role": staff.VaiTro,
                "email": staff.Email,
                "full_name": staff.TenTT,
            },
        )
    return None, None, None


# ******************************************************************
# Purpose: Verify credentials and return the normalized profile of the user.
# Inputs: db: Database session used for the account lookup.
#         email: Login identifier supplied by the user.
#         password: Plaintext password to verify against the stored bcrypt hash.
# Returns: Profile dictionary for the authenticated user.
#          Raises AuthenticationError when credentials are invalid or the account is locked.
# Author: Sirinne
# last modified:
# ******************************************************************
def authenticate(db: Session, email: str, password: str) -> dict[str, Any]:
    entity, _role, profile = _find_account(db, email)
    if entity is None or not verify_password(password, entity.password_hash):
        raise AuthenticationError(INVALID_CREDENTIALS)
    if not entity.is_active:
        raise AuthenticationError(ACCOUNT_INACTIVE)
    return profile


# ******************************************************************
# Purpose: Authenticate a user and issue a signed JWT access token for them.
# Inputs: db: Database session used for the account lookup.
#         email: Login identifier supplied by the user.
#         password: Plaintext password to verify against the stored bcrypt hash.
# Returns: Dictionary with access_token, token_type and the user profile.
# Author: Sirinne
# last modified:
# ******************************************************************
def login(db: Session, email: str, password: str) -> dict[str, Any]:
    profile = authenticate(db, email, password)
    token = create_access_token(profile["user_id"], profile["role"])
    return {"access_token": token, "token_type": "bearer", "user": profile}


# ******************************************************************
# Purpose: Rebuild the current profile for an already authenticated request.
# Inputs: db: Database session used for the account lookup.
#         user_id: Primary key decoded from the JWT subject.
#         role: Role decoded from the JWT, selecting the account table.
# Returns: Profile dictionary for the still-existing user.
#          Raises AuthenticationError when the account no longer exists.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_profile(db: Session, user_id: str, role: str) -> dict[str, Any]:
    entity = db.get(SinhVien if role == STUDENT_ROLE else ThuThu, user_id)
    if entity is None:
        raise AuthenticationError(INVALID_CREDENTIALS)
    full_name = entity.TenSV if role == STUDENT_ROLE else entity.TenTT
    return {
        "user_id": user_id,
        "role": role,
        "email": entity.Email,
        "full_name": full_name,
    }
