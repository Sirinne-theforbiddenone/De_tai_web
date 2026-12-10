"""Password hashing, JWT creation/validation and role-based access dependencies."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET
from ..database import get_db
from ..models.entities import SinhVien, ThuThu

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


# ******************************************************************
# Purpose: Build the standard 401 response for missing or invalid credentials.
# Inputs: None.
# Returns: An HTTPException carrying the consistent UNAUTHORIZED error code.
# Author: Sirinne
# last modified:
# ******************************************************************
def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "UNAUTHORIZED", "message": "Không hợp lệ hoặc hết hạn đăng nhập."},
        headers={"WWW-Authenticate": "Bearer"},
    )


# ******************************************************************
# Purpose: Hash a plaintext password with bcrypt using a random salt.
# Inputs: plain_password: Password supplied by the user.
# Returns: Bcrypt hash string safe to store in the database.
# Author: Sirinne
# last modified:
# ******************************************************************
def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


# ******************************************************************
# Purpose: Verify a plaintext password against a stored bcrypt hash.
# Inputs: plain_password: Password supplied by the user.
#         hashed_password: Stored bcrypt hash string.
# Returns: True when the password matches, False otherwise.
# Author: Sirinne
# last modified:
# ******************************************************************
def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"), hashed_password.encode("utf-8")
        )
    except (ValueError, TypeError):
        return False


# ******************************************************************
# Purpose: Create a signed JWT access token carrying the user id and role.
# Inputs: user_id: Primary key of the authenticated SinhVien or ThuThu.
#         role: User role, e.g. "SinhVien", "ThuThu" or "Admin".
# Returns: Encoded JWT string expiring after JWT_EXPIRE_MINUTES.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_access_token(user_id: str, role: str) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": user_id, "role": role, "exp": expires_at}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


# ******************************************************************
# Purpose: Decode and validate a JWT access token.
# Inputs: token: Encoded bearer token.
# Returns: Decoded payload dictionary containing at least sub and role.
# Author: Sirinne
# last modified:
# ******************************************************************
def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc


# ******************************************************************
# Purpose: Resolve the authenticated, active user from a bearer token; the
#          central dependency for every protected route.
# Inputs: token: Bearer token supplied through OAuth2PasswordBearer.
#         db: Database session supplied by get_db.
# Returns: Dictionary with user_id, role and email of the active user.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> dict[str, Any]:
    payload = decode_access_token(token)
    user_id = payload.get("sub")
    role = payload.get("role")
    if not user_id or not role:
        raise _unauthorized()
    entity = SinhVien if role == "SinhVien" else ThuThu
    user = db.get(entity, user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    return {"user_id": user_id, "role": role, "email": user.Email}


# ******************************************************************
# Purpose: Build a FastAPI dependency that restricts a route to the given roles.
# Inputs: allowed_roles: Role names permitted to call the route.
# Returns: A dependency callable returning the authenticated user when allowed.
# Author: Sirinne
# last modified:
# ******************************************************************
def require_role(*allowed_roles: str) -> Callable[..., dict[str, Any]]:
    # ******************************************************************
    # Purpose: Enforce that the current user's role is in allowed_roles.
    # Inputs: current_user: Authenticated user dictionary from get_current_user.
    # Returns: The same user dictionary when the role is permitted.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def role_checker(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if current_user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN", "message": "Không có quyền truy cập."},
            )
        return current_user

    return role_checker


get_current_student = require_role("SinhVien")
get_current_staff = require_role("ThuThu", "Admin")
get_current_admin = require_role("Admin")
# Collecting a fine is a counter duty: only the librarian role may do it.
get_current_librarian = require_role("ThuThu")
