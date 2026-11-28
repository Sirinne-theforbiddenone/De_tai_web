"""Pure notification inbox logic: list, unread count, mark-read and creation."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.entities import ThongBao

NOT_FOUND = "NOTIFICATION_NOT_FOUND"


# ******************************************************************
# Purpose: Signal a missing or foreign notification without depending on FastAPI.
# Inputs: code: Machine-readable cause of the refusal.
# Returns: An exception exposing the code for the router to translate.
# Author: Sirinne
# last modified:
# ******************************************************************
class NotificationError(Exception):
    # ******************************************************************
    # Purpose: Store the machine-readable cause on the exception.
    # Inputs: code: Machine-readable cause of the refusal.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ******************************************************************
# Purpose: Serialize a notification row for the inbox DTO.
# Inputs: notification: ThongBao row to serialize.
# Returns: Dictionary matching NotificationDTO.
# Author: Sirinne
# last modified:
# ******************************************************************
def _notification_dict(notification: ThongBao) -> dict[str, Any]:
    return {
        "MaTB": notification.MaTB,
        "MaSV": notification.MaSV,
        "TieuDe": notification.TieuDe,
        "NoiDung": notification.NoiDung,
        "DaDoc": notification.DaDoc,
        "ThoiGian": notification.ThoiGian,
    }


# ******************************************************************
# Purpose: Return only the recipient's notifications, newest first, together
#          with the count still unread. MaSV comes exclusively from the JWT.
# Inputs: db: Database session supplied by get_db.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with "items" and "unread_count".
# Author: Sirinne
# last modified:
# ******************************************************************
def get_my_notifications(db: Session, ma_sv: str) -> dict[str, Any]:
    notifications = db.scalars(
        select(ThongBao)
        .where(ThongBao.MaSV == ma_sv)
        .order_by(ThongBao.ThoiGian.desc(), ThongBao.MaTB.desc())
    ).all()
    return {
        "items": [_notification_dict(row) for row in notifications],
        "unread_count": sum(1 for row in notifications if not row.DaDoc),
    }


# ******************************************************************
# Purpose: Mark one of the recipient's notifications as read. A notification
#          owned by another student is indistinguishable from a missing one.
# Inputs: db: Database session supplied by get_db.
#         ma_tb: Notification id from the URL path.
#         ma_sv: Student id derived exclusively from the authenticated JWT.
# Returns: Dictionary with the updated notification.
#          Raises NotificationError when the row is missing or not owned.
# Author: Sirinne
# last modified:
# ******************************************************************
def mark_read(db: Session, ma_tb: int, ma_sv: str) -> dict[str, Any]:
    notification = db.scalar(
        select(ThongBao).where(ThongBao.MaTB == ma_tb, ThongBao.MaSV == ma_sv)
    )
    if notification is None:
        raise NotificationError(NOT_FOUND)
    if not notification.DaDoc:
        notification.DaDoc = True
        db.commit()
    return _notification_dict(notification)


# ******************************************************************
# Purpose: Insert a notification for a student and flush it so the caller can
#          read the generated MaTB in the same transaction. Shared seam for
#          later tickets that need to notify a student.
# Inputs: db: Database session holding the caller's transaction.
#         ma_sv: Recipient student id.
#         tieu_de: Vietnamese notification title.
#         noi_dung: Vietnamese notification body.
# Returns: The newly created ThongBao row, flushed but not committed.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_notification(
    db: Session, ma_sv: str, tieu_de: str, noi_dung: str
) -> ThongBao:
    notification = ThongBao(MaSV=ma_sv, TieuDe=tieu_de, NoiDung=noi_dung)
    db.add(notification)
    db.flush()
    return notification
