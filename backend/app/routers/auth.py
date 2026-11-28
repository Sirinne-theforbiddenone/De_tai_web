"""Authentication endpoints: public login and the protected current-profile route."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas.dto import LoginRequest, LoginResponse, UserInfoDTO
from ..services import auth_service
from ..utils.security import get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])

AUTH_ERRORS: dict[str, tuple[int, str, str]] = {
    auth_service.INVALID_CREDENTIALS: (
        status.HTTP_401_UNAUTHORIZED,
        "INVALID_CREDENTIALS",
        "Email hoặc mật khẩu không đúng.",
    ),
    auth_service.ACCOUNT_INACTIVE: (
        status.HTTP_403_FORBIDDEN,
        "ACCOUNT_INACTIVE",
        "Tài khoản đã bị khóa.",
    ),
}


# ******************************************************************
# Purpose: Translate a service-level authentication reason into a Vietnamese HTTP error.
# Inputs: reason: Machine-readable failure reason from auth_service.
# Returns: HTTPException carrying the matching status, code and message.
# Author: Sirinne
# last modified:
# ******************************************************************
def _auth_error(reason: str) -> HTTPException:
    http_status, code, message = AUTH_ERRORS[reason]
    return HTTPException(
        status_code=http_status, detail={"code": code, "message": message}
    )


# ******************************************************************
# Purpose: Authenticate credentials and hand back a JWT plus the user profile.
# Inputs: payload: Login request carrying email and password.
#         db: Database session supplied by get_db.
# Returns: Token response with access_token, token_type and user profile.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return auth_service.login(db, payload.email, payload.password)
    except auth_service.AuthenticationError as exc:
        raise _auth_error(exc.reason) from exc


# ******************************************************************
# Purpose: Return the profile of the user identified by the bearer token.
# Inputs: current_user: Authenticated user dictionary from get_current_user.
#         db: Database session supplied by get_db.
# Returns: Profile dictionary for the current user.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/me", response_model=UserInfoDTO)
def me(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return auth_service.get_profile(
            db, current_user["user_id"], current_user["role"]
        )
    except auth_service.AuthenticationError as exc:
        raise _auth_error(exc.reason) from exc
