"""Book endpoints: catalog search/detail plus ticket 10 warehouse CRUD and stock reports."""

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from ..database import get_db
from ..schemas.dto import (
    BookCopyDTO,
    BookDetailDTO,
    BookSearchItemDTO,
    ImportResultDTO,
    InventoryReportDTO,
    PaginatedResponse,
    WarehouseBookCreateRequest,
    WarehouseBookItemDTO,
    WarehouseBookUpdateRequest,
    WarehouseCopyCreateRequest,
    WarehouseCopyUpdateRequest,
)
from ..services import book_service, import_service
from ..utils.security import get_current_admin, get_current_staff, get_current_user

router = APIRouter(prefix="/api/books", tags=["books"])

ERROR_RESPONSES: dict[str, tuple[int, str, str]] = {
    book_service.NOT_FOUND: (
        status.HTTP_404_NOT_FOUND,
        "NOT_FOUND",
        "Không tìm thấy dữ liệu yêu cầu.",
    ),
    book_service.DUPLICATE: (
        status.HTTP_400_BAD_REQUEST,
        "DUPLICATE",
        "Mã đầu sách hoặc BNB đã tồn tại.",
    ),
    book_service.DELETE_BLOCKED: (
        status.HTTP_400_BAD_REQUEST,
        "DELETE_BLOCKED",
        "Không thể xóa vì bản sao đang được giữ, đang mượn hoặc có phiếu mượn liên quan.",
    ),
    book_service.INVALID_STATUS: (
        status.HTTP_400_BAD_REQUEST,
        "INVALID_STATUS",
        "Trạng thái bản sao không hợp lệ.",
    ),
}


# ******************************************************************
# Purpose: Translate a warehouse service failure into a Vietnamese HTTP error.
# Inputs: error: WarehouseError raised by book_service.
# Returns: HTTPException with the matching status, code and message.
# Author: Sirinne
# last modified:
# ******************************************************************
def _warehouse_error(error: book_service.WarehouseError) -> HTTPException:
    http_status, code, default_message = ERROR_RESPONSES[error.reason]
    return HTTPException(
        status_code=http_status,
        detail={"code": code, "message": error.message or default_message},
    )


# ******************************************************************
# Purpose: Return a filtered, paginated slice of the book catalog.
# Inputs: title: Optional title text to match.
#         author: Optional author text to match.
#         available_only: Keep only titles that have a borrowable copy.
#         page: One-based page number, at least 1.
#         page_size: Page size bounded by config.MAX_PAGE_SIZE.
#         current_user: Authenticated user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Paginated envelope of book search items with copy counts.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("", response_model=PaginatedResponse[BookSearchItemDTO])
def search_books(
    title: str | None = None,
    author: str | None = None,
    available_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return book_service.search_books(db, title, author, available_only, page, page_size)


# ******************************************************************
# Purpose: Return aggregated stock counts grouped by status and shelf.
# Inputs: current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: Inventory report with titles, copies, by_status and by_shelf.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/inventory/report", response_model=InventoryReportDTO)
def inventory_report(
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return book_service.inventory_report(db)


# ******************************************************************
# Purpose: Return a paginated, searchable list of titles with their copies.
# Inputs: search: Optional title/author search text.
#         page: One-based page number.
#         page_size: Number of rows per page.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: Paginated warehouse table envelope.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/inventory/items", response_model=PaginatedResponse[WarehouseBookItemDTO])
def inventory_items(
    search: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return book_service.list_inventory_items(db, search, page, page_size)


# ******************************************************************
# Purpose: Download the .xlsx template carrying the ten internal import columns.
# Inputs: current_user: Authenticated staff user.
# Returns: Streaming workbook attachment response.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/import/template")
def download_import_template(
    current_user: dict[str, Any] = Depends(get_current_staff),
) -> Response:
    return Response(
        content=import_service.build_template(),
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                f'attachment; filename="{import_service.TEMPLATE_FILENAME}"'
            )
        },
    )


# ******************************************************************
# Purpose: Upload an .xlsx/.csv catalog, auto-detect its layout and import the
#          valid rows with copies and audit logs.
# Inputs: file: Multipart upload containing the catalog file.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: Structured import summary, or a 400 for an unsupported file/layout.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post("/import", response_model=ImportResultDTO)
async def import_catalog(
    file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    filename = file.filename or ""
    if not filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE_TYPE",
                "message": "Chỉ hỗ trợ tệp .xlsx hoặc .csv.",
            },
        )
    content = await file.read()
    try:
        return import_service.import_books(
            db, content, filename, current_user["user_id"]
        )
    except import_service.ImportFormatError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_IMPORT_FORMAT", "message": str(exc)},
        ) from exc


# Static book routes (import, inventory report, ...) must be registered above
# the dynamic detail route so they are not captured as ma_dau_sach.
# ******************************************************************
# Purpose: Return one book title with its physical copies and shelf locations.
# Inputs: ma_dau_sach: Primary key of the requested title.
#         current_user: Authenticated user enforced by JWT dependency.
#         db: Database session supplied by get_db.
# Returns: Book detail dictionary, or a Vietnamese 404 when the title is absent.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.get("/{ma_dau_sach}", response_model=BookDetailDTO)
def get_book(
    ma_dau_sach: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    detail = book_service.get_book_detail(db, ma_dau_sach)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "BOOK_NOT_FOUND", "message": "Không tìm thấy sách."},
        )
    return detail


# ******************************************************************
# Purpose: Add a physical copy under an existing title.
# Inputs: ma_dau_sach: Parent title id from the path.
#         payload: Shelf location and initial status.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: The created copy record.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post(
    "/{ma_dau_sach}/copies",
    response_model=BookCopyDTO,
    status_code=status.HTTP_201_CREATED,
)
def add_copy(
    ma_dau_sach: str,
    payload: WarehouseCopyCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return book_service.create_copy(
            db, ma_dau_sach, payload.model_dump(), current_user["user_id"]
        )
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc


# ******************************************************************
# Purpose: Update a copy's shelf location or status.
# Inputs: ma_ban_sao: Copy barcode from the path.
#         payload: Fields explicitly supplied by the caller.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: The updated copy record.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.put("/copies/{ma_ban_sao}", response_model=BookCopyDTO)
def edit_copy(
    ma_ban_sao: str,
    payload: WarehouseCopyUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return book_service.update_copy(
            db,
            ma_ban_sao,
            payload.model_dump(exclude_unset=True),
            current_user["user_id"],
        )
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc


# ******************************************************************
# Purpose: Delete a copy; allowed only for Admin and guarded against loans.
# Inputs: ma_ban_sao: Copy barcode from the path.
#         current_user: Authenticated administrator.
#         db: Database session supplied by get_db.
# Returns: Confirmation message.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.delete("/copies/{ma_ban_sao}")
def remove_copy(
    ma_ban_sao: str,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        return book_service.delete_copy(db, ma_ban_sao, current_user["user_id"])
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc


# ******************************************************************
# Purpose: Create a new book title with optional initial copies.
# Inputs: payload: Validated book creation fields.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: Warehouse table row for the new title.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.post(
    "", response_model=WarehouseBookItemDTO, status_code=status.HTTP_201_CREATED
)
def add_book(
    payload: WarehouseBookCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return book_service.create_book(
            db, payload.model_dump(), current_user["user_id"]
        )
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc


# ******************************************************************
# Purpose: Update title metadata and recompute its search columns.
# Inputs: ma_dau_sach: Title id from the path.
#         payload: Fields explicitly supplied by the caller.
#         current_user: Authenticated staff user.
#         db: Database session supplied by get_db.
# Returns: Warehouse table row for the updated title.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.put("/{ma_dau_sach}", response_model=WarehouseBookItemDTO)
def edit_book(
    ma_dau_sach: str,
    payload: WarehouseBookUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_staff),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return book_service.update_book(
            db,
            ma_dau_sach,
            payload.model_dump(exclude_unset=True),
            current_user["user_id"],
        )
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc


# ******************************************************************
# Purpose: Delete a title and its copies; allowed only for Admin.
# Inputs: ma_dau_sach: Title id from the path.
#         current_user: Authenticated administrator.
#         db: Database session supplied by get_db.
# Returns: Confirmation message.
# Author: Sirinne
# last modified:
# ******************************************************************
@router.delete("/{ma_dau_sach}")
def remove_book(
    ma_dau_sach: str,
    current_user: dict[str, Any] = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        return book_service.delete_book(db, ma_dau_sach, current_user["user_id"])
    except book_service.WarehouseError as exc:
        raise _warehouse_error(exc) from exc
