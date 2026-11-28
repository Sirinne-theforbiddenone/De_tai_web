"""Notification endpoints: recipient-scoped inbox and mark-read."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas.dto import NotificationDTO, NotificationsResponseDTO
from ..services import notification_service
from ..utils.security import get_current_student

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


# ******************************************************************
# Purpose: Return the authenticated student's notifications and unread count.
# Inputs: current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: Notification items plus their unread count.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/my", response_model=NotificationsResponseDTO)
def get_my_notifications(
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return notification_service.get_my_notifications(db, current_user["user_id"])


# ******************************************************************
# Purpose: Mark one of the authenticated student's notifications as read.
# Inputs: ma_tb: Notification id from the URL path.
#         current_user: Student identity decoded from the bearer token.
#         db: Database session supplied by get_db.
# Returns: The updated notification.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.put("/{ma_tb}/read", response_model=NotificationDTO)
def mark_notification_read(
    ma_tb: int,
    current_user: dict[str, Any] = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return notification_service.mark_read(db, ma_tb, current_user["user_id"])
    except notification_service.NotificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": notification_service.NOT_FOUND,
                "message": "Không tìm thấy thông báo.",
            },
        ) from exc
