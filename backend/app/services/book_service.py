"""Pure warehouse business logic: book/copy mutations, audit rows and stock reports.

Ticket 10. Routers translate WarehouseError reasons into Vietnamese HTTP errors;
this module never imports FastAPI.
"""

from typing import Any

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.orm import Session

from ..config import DEFAULT_COVER_PRICE
from ..models.entities import (
    BanSaoSach,
    ChiTietPhieuMuon,
    DauSach,
    PhieuMuon,
    QuanLyKho,
)
from ..utils.text import make_abbr, normalize_vi

NOT_FOUND = "not_found"
DUPLICATE = "duplicate"
DELETE_BLOCKED = "delete_blocked"
INVALID_STATUS = "invalid_status"

STATUS_AVAILABLE = "CoTheMuon"
BLOCKED_COPY_STATUSES = ("DangGiuCho", "DangMuon")
COPY_STATUSES = (
    "CoTheMuon",
    "DangGiuCho",
    "DangMuon",
    "BaoTri",
    "BiHong",
    "Mat",
)
ACTIVE_LOAN_STATUSES = ("ChoDuyet", "DangChuanBi", "SanSangNhan", "DaNhan")
AVAILABLE_STATUS = STATUS_AVAILABLE


# ******************************************************************
# Purpose: Signal a warehouse rule violation without depending on FastAPI.
# Inputs: reason: Machine-readable cause for the router to map to a status code.
#         message: Vietnamese explanation shown to the user.
# Returns: An exception carrying reason and message.
# Author: Sirinne
# last modified:
# ******************************************************************
class WarehouseError(Exception):
    # ******************************************************************
    # Purpose: Store the failure reason and Vietnamese message on the exception.
    # Inputs: reason: Machine-readable cause of the warehouse failure.
    #         message: Vietnamese explanation shown to the user.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


# ******************************************************************
# Purpose: Append a QuanLyKho row describing a warehouse mutation.
# Inputs: db: Active database session.
#         ma_tt: Id of the staff member performing the action.
#         action: LoaiThaoTac value (NhapMoi, CapNhat, BaoTri or Xoa).
#         note: Vietnamese summary of the change.
#         ma_ban_sao: Affected copy id, if any.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _audit(
    db: Session,
    ma_tt: str,
    action: str,
    note: str,
    ma_ban_sao: str | None = None,
) -> None:
    db.add(
        QuanLyKho(
            LoaiThaoTac=action,
            MaTT=ma_tt,
            MaBanSao=ma_ban_sao,
            GhiChu=note,
        )
    )


# ******************************************************************
# Purpose: Allocate the next free physical copy barcode for a BNB id.
# Inputs: db: Active database session.
#         bnb_id: BNB identifier used as the barcode prefix.
# Returns: First unused MaBanSao of the form BS-<bnb_id>-<NN>.
# Author: Sirinne
# last modified:
# ******************************************************************
def _next_copy_id(db: Session, bnb_id: str) -> str:
    # shortcut: sequential scan races if two staff add copies to one title at once; add a DB retry on IntegrityError when concurrent edits are expected.
    index = 1
    while db.get(BanSaoSach, f"BS-{bnb_id}-{index:02d}") is not None:
        index += 1
    return f"BS-{bnb_id}-{index:02d}"


# ******************************************************************
# Purpose: Decide whether a copy is reserved, borrowed or tied to an active or
#          unpaid loan and therefore may not be deleted.
# Inputs: db: Active database session.
#         ma_ban_sao: Copy barcode to inspect.
# Returns: True when deletion must be blocked; raises WarehouseError if missing.
# Author: Sirinne
# last modified:
# ******************************************************************
def _copy_is_locked(db: Session, ma_ban_sao: str) -> bool:
    copy = db.get(BanSaoSach, ma_ban_sao)
    if copy is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy bản sao sách.")
    if copy.TinhTrang in BLOCKED_COPY_STATUSES:
        return True
    linked_loan = db.scalar(
        select(ChiTietPhieuMuon.MaBanSao)
        .join(PhieuMuon, PhieuMuon.MaPhieu == ChiTietPhieuMuon.MaPhieu)
        .where(
            ChiTietPhieuMuon.MaBanSao == ma_ban_sao,
            or_(
                PhieuMuon.TrangThai.in_(ACTIVE_LOAN_STATUSES),
                ChiTietPhieuMuon.TrangThaiPhat == "ChuaThanhToan",
            ),
        )
        .limit(1)
    )
    return linked_loan is not None


# ******************************************************************
# Purpose: Build a warehouse table row with copy counts and copy details.
# Inputs: db: Active database session.
#         book: DauSach ORM object to serialize.
# Returns: Dictionary matching WarehouseBookItemDTO.
# Author: Sirinne
# last modified:
# ******************************************************************
def _book_item(db: Session, book: DauSach) -> dict:
    copies = db.scalars(
        select(BanSaoSach)
        .where(BanSaoSach.MaDauSach == book.MaDauSach)
        .order_by(BanSaoSach.MaBanSao)
    ).all()
    return {
        "MaDauSach": book.MaDauSach,
        "TenSach": book.TenSach,
        "TenTacGia": book.TenTacGia,
        "BNB_ID": book.BNB_ID,
        "NhaXuatBan": book.NhaXuatBan,
        "NgonNgu": book.NgonNgu,
        "NamXuatBan": book.NamXuatBan,
        "GiaBia": book.GiaBia,
        "total_copies": len(copies),
        "available_copies": sum(
            1 for copy in copies if copy.TinhTrang == STATUS_AVAILABLE
        ),
        "copies": [
            {
                "MaBanSao": copy.MaBanSao,
                "MaDauSach": copy.MaDauSach,
                "ViTriKe": copy.ViTriKe,
                "TinhTrang": copy.TinhTrang,
            }
            for copy in copies
        ],
    }


# ******************************************************************
# Purpose: Validate a copy status against the documented status enum.
# Inputs: status: Candidate TinhTrang value.
# Returns: None; raises WarehouseError for an unsupported status.
# Author: Sirinne
# last modified:
# ******************************************************************
def _validate_status(status: str) -> None:
    if status not in COPY_STATUSES:
        raise WarehouseError(INVALID_STATUS, "Trạng thái bản sao không hợp lệ.")


# ******************************************************************
# Purpose: Create a book title and its initial copies with audit rows.
# Inputs: db: Active database session.
#         payload: Validated create fields keyed by snake_case names.
#         ma_tt: Id of the acting staff member.
# Returns: Warehouse table row for the new title.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_book(db: Session, payload: dict, ma_tt: str) -> dict:
    bnb_id = payload["bnb_id"].strip()
    ma_dau_sach = f"DS-{bnb_id}"
    if (
        db.get(DauSach, ma_dau_sach) is not None
        or db.scalar(select(DauSach).where(DauSach.BNB_ID == bnb_id)) is not None
    ):
        raise WarehouseError(DUPLICATE, "Mã BNB hoặc đầu sách này đã tồn tại.")

    title = payload["ten_sach"].strip()
    author = payload["ten_tac_gia"].strip() or "Unknown"
    book = DauSach(
        MaDauSach=ma_dau_sach,
        TenSach=title,
        TenTacGia=author,
        BNB_ID=bnb_id,
        NhaXuatBan=payload.get("nha_xuat_ban"),
        NgonNgu=payload.get("ngon_ngu") or "English",
        NamXuatBan=payload.get("nam_xuat_ban"),
        GiaBia=payload.get("gia_bia")
        if payload.get("gia_bia") is not None
        else DEFAULT_COVER_PRICE,
        TenSach_norm=normalize_vi(title),
        TenTacGia_norm=normalize_vi(author),
        TenSach_abbr=make_abbr(title)[:100],
        TenTacGia_abbr=make_abbr(author)[:100],
    )
    db.add(book)
    db.flush()
    _audit(db, ma_tt, "NhapMoi", f"Thêm đầu sách {ma_dau_sach}: {title}")

    shelf = payload.get("vi_tri_ke") or "A1-01"
    for _ in range(payload.get("so_luong_ban_sao") or 0):
        ma_ban_sao = _next_copy_id(db, bnb_id)
        db.add(
            BanSaoSach(
                MaBanSao=ma_ban_sao,
                MaDauSach=ma_dau_sach,
                ViTriKe=shelf,
                TinhTrang=STATUS_AVAILABLE,
            )
        )
        db.flush()
        _audit(db, ma_tt, "NhapMoi", f"Thêm bản sao {ma_ban_sao} ({shelf})", ma_ban_sao)

    db.commit()
    return _book_item(db, book)


# ******************************************************************
# Purpose: Update book metadata and recompute normalized and abbreviated columns.
# Inputs: db: Active database session.
#         ma_dau_sach: Title id to update.
#         payload: Only the fields that were explicitly supplied.
#         ma_tt: Id of the acting staff member.
# Returns: Warehouse table row for the updated title.
# Author: Sirinne
# last modified:
# ******************************************************************
def update_book(db: Session, ma_dau_sach: str, payload: dict, ma_tt: str) -> dict:
    book = db.get(DauSach, ma_dau_sach)
    if book is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy đầu sách.")

    columns = {
        "ten_sach": "TenSach",
        "ten_tac_gia": "TenTacGia",
        "nha_xuat_ban": "NhaXuatBan",
        "ngon_ngu": "NgonNgu",
        "nam_xuat_ban": "NamXuatBan",
        "gia_bia": "GiaBia",
    }
    changed = []
    for field, column in columns.items():
        if field not in payload or payload[field] is None:
            continue
        value = str(payload[field]).strip() if isinstance(payload[field], str) else payload[field]
        setattr(book, column, value)
        if field == "ten_sach":
            book.TenSach_norm = normalize_vi(value)
            book.TenSach_abbr = make_abbr(value)[:100]
        elif field == "ten_tac_gia":
            book.TenTacGia_norm = normalize_vi(value)
            book.TenTacGia_abbr = make_abbr(value)[:100]
        changed.append(field)

    if changed:
        _audit(
            db,
            ma_tt,
            "CapNhat",
            f"Cập nhật {ma_dau_sach}: {', '.join(changed)}",
        )
    db.commit()
    return _book_item(db, book)


# ******************************************************************
# Purpose: Add one physical copy beneath an existing title.
# Inputs: db: Active database session.
#         ma_dau_sach: Parent title id.
#         payload: Shelf location and initial status.
#         ma_tt: Id of the acting staff member.
# Returns: BookCopyDTO-shaped dictionary for the new copy.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_copy(db: Session, ma_dau_sach: str, payload: dict, ma_tt: str) -> dict:
    book = db.get(DauSach, ma_dau_sach)
    if book is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy đầu sách.")
    status = payload.get("tinh_trang") or STATUS_AVAILABLE
    _validate_status(status)
    ma_ban_sao = _next_copy_id(db, book.BNB_ID)
    shelf = payload["vi_tri_ke"].strip()
    copy = BanSaoSach(
        MaBanSao=ma_ban_sao,
        MaDauSach=ma_dau_sach,
        ViTriKe=shelf,
        TinhTrang=status,
    )
    db.add(copy)
    _audit(db, ma_tt, "NhapMoi", f"Thêm bản sao {ma_ban_sao} ({shelf}, {status})", ma_ban_sao)
    db.commit()
    return {
        "MaBanSao": copy.MaBanSao,
        "MaDauSach": copy.MaDauSach,
        "ViTriKe": copy.ViTriKe,
        "TinhTrang": copy.TinhTrang,
    }


# ******************************************************************
# Purpose: Change a copy's shelf location or status and log the maintenance.
# Inputs: db: Active database session.
#         ma_ban_sao: Copy barcode to update.
#         payload: Only the fields that were explicitly supplied.
#         ma_tt: Id of the acting staff member.
# Returns: BookCopyDTO-shaped dictionary for the updated copy.
# Author: Sirinne
# last modified:
# ******************************************************************
def update_copy(db: Session, ma_ban_sao: str, payload: dict, ma_tt: str) -> dict:
    copy = db.get(BanSaoSach, ma_ban_sao)
    if copy is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy bản sao sách.")
    changed = []
    if payload.get("vi_tri_ke"):
        copy.ViTriKe = payload["vi_tri_ke"].strip()
        changed.append(f"ViTriKe={copy.ViTriKe}")
    if payload.get("tinh_trang"):
        _validate_status(payload["tinh_trang"])
        copy.TinhTrang = payload["tinh_trang"]
        changed.append(f"TinhTrang={copy.TinhTrang}")
    if changed:
        _audit(db, ma_tt, "BaoTri", f"Bảo trì {ma_ban_sao}: {', '.join(changed)}", ma_ban_sao)
    db.commit()
    return {
        "MaBanSao": copy.MaBanSao,
        "MaDauSach": copy.MaDauSach,
        "ViTriKe": copy.ViTriKe,
        "TinhTrang": copy.TinhTrang,
    }


# ******************************************************************
# Purpose: Delete a copy after guarding against reserved/borrowed/loan-linked stock.
# Inputs: db: Active database session.
#         ma_ban_sao: Copy barcode to delete.
#         ma_tt: Id of the acting staff member.
# Returns: Dictionary with a Vietnamese confirmation message.
# Author: Sirinne
# last modified:
# ******************************************************************
def delete_copy(db: Session, ma_ban_sao: str, ma_tt: str) -> dict:
    copy = db.get(BanSaoSach, ma_ban_sao)
    if copy is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy bản sao sách.")
    if _copy_is_locked(db, ma_ban_sao):
        raise WarehouseError(
            DELETE_BLOCKED,
            "Không thể xóa bản sao đang giữ chỗ, đang mượn hoặc có phiếu mượn liên quan.",
        )
    _audit(db, ma_tt, "Xoa", f"Xóa bản sao {ma_ban_sao} ({copy.ViTriKe})", ma_ban_sao)
    db.delete(copy)
    db.commit()
    return {"message": "Đã xóa bản sao sách."}


# ******************************************************************
# Purpose: Delete a title and its copies after checking every copy is deletable.
# Inputs: db: Active database session.
#         ma_dau_sach: Title id to delete.
#         ma_tt: Id of the acting staff member.
# Returns: Dictionary with a Vietnamese confirmation message.
# Author: Sirinne
# last modified:
# ******************************************************************
def delete_book(db: Session, ma_dau_sach: str, ma_tt: str) -> dict:
    book = db.get(DauSach, ma_dau_sach)
    if book is None:
        raise WarehouseError(NOT_FOUND, "Không tìm thấy đầu sách.")
    copies = db.scalars(
        select(BanSaoSach).where(BanSaoSach.MaDauSach == ma_dau_sach)
    ).all()
    for copy in copies:
        if _copy_is_locked(db, copy.MaBanSao):
            raise WarehouseError(
                DELETE_BLOCKED,
                "Không thể xóa đầu sách có bản sao đang giữ chỗ, đang mượn hoặc có phiếu mượn liên quan.",
            )
    _audit(
        db,
        ma_tt,
        "Xoa",
        f"Xóa đầu sách {ma_dau_sach}: {book.TenSach} ({len(copies)} bản sao)",
    )
    db.delete(book)
    db.commit()
    return {"message": "Đã xóa đầu sách."}


# ******************************************************************
# Purpose: Aggregate all copies by status and by shelf location.
# Inputs: db: Active database session.
# Returns: Dictionary with total_titles, total_copies, by_status and by_shelf.
# Author: Sirinne
# last modified:
# ******************************************************************
def inventory_report(db: Session) -> dict:
    by_status = {
        status: count
        for status, count in db.execute(
            select(BanSaoSach.TinhTrang, func.count()).group_by(BanSaoSach.TinhTrang)
        ).all()
    }
    by_shelf = {
        shelf: count
        for shelf, count in db.execute(
            select(BanSaoSach.ViTriKe, func.count()).group_by(BanSaoSach.ViTriKe)
        ).all()
    }
    return {
        "total_titles": db.scalar(select(func.count()).select_from(DauSach)),
        "total_copies": sum(by_status.values()),
        "by_status": by_status,
        "by_shelf": by_shelf,
    }


# ******************************************************************
# Purpose: List warehouse rows with SQLite-side search and pagination.
# Inputs: db: Active database session.
#         search: Free text matched against normalized/abbreviated title and author.
#         page: One-based page number.
#         page_size: Maximum number of rows per page.
# Returns: Paginated envelope of WarehouseBookItemDTO-shaped dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def list_inventory_items(
    db: Session, search: str, page: int, page_size: int
) -> dict:
    filters = []
    if search and search.strip():
        query = normalize_vi(search)
        compact = query.replace(" ", "")
        filters = [
            DauSach.TenSach_norm.contains(query),
            DauSach.TenTacGia_norm.contains(query),
            DauSach.TenSach_abbr.contains(compact),
            DauSach.TenTacGia_abbr.contains(compact),
        ]
    condition = or_(*filters) if filters else True
    total = db.scalar(
        select(func.count()).select_from(DauSach).where(condition)
    )
    books = db.scalars(
        select(DauSach)
        .where(condition)
        .order_by(DauSach.MaDauSach)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_book_item(db, book) for book in books],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


# Ticket 03: catalog search and book-detail logic.


# ******************************************************************
# Purpose: Project a DauSach ORM row onto the public book DTO fields.
# Inputs: book: Book title row returned by a SQLAlchemy query.
# Returns: Dictionary containing the eight public metadata fields.
# Author: Sirinne
# last modified:
# ******************************************************************
def _book_fields(book: DauSach) -> dict[str, Any]:
    return {
        "MaDauSach": book.MaDauSach,
        "TenSach": book.TenSach,
        "TenTacGia": book.TenTacGia,
        "BNB_ID": book.BNB_ID,
        "NhaXuatBan": book.NhaXuatBan,
        "NgonNgu": book.NgonNgu,
        "NamXuatBan": book.NamXuatBan,
        "GiaBia": book.GiaBia,
    }


# ******************************************************************
# Purpose: Count total and borrowable copies for a page of book ids using a
#          single grouped SQL query, so counts never trigger one query per row.
# Inputs: db: Database session used for the grouped query.
#         book_ids: MaDauSach values belonging to the current result page.
# Returns: Mapping of MaDauSach to (total_copies, available_copies) tuples.
# Author: Sirinne
# last modified:
# ******************************************************************
def _copy_counts(db: Session, book_ids: list[str]) -> dict[str, tuple[int, int]]:
    if not book_ids:
        return {}
    rows = db.execute(
        select(
            BanSaoSach.MaDauSach,
            func.count(BanSaoSach.MaBanSao),
            func.sum(case((BanSaoSach.TinhTrang == AVAILABLE_STATUS, 1), else_=0)),
        )
        .where(BanSaoSach.MaDauSach.in_(book_ids))
        .group_by(BanSaoSach.MaDauSach)
    ).all()
    return {
        ma_dau_sach: (int(total), int(available or 0))
        for ma_dau_sach, total, available in rows
    }


# ******************************************************************
# Purpose: Search the catalog with two independent filters and SQLite-side
#          pagination; copy counts are fetched only for the returned page.
# Inputs: db: Database session used for all queries.
#         title: Optional raw title text, matched accent-insensitively or by abbreviation.
#         author: Optional raw author text, matched accent-insensitively or by abbreviation.
#         available_only: When True, keep only titles with at least one borrowable copy.
#         page: One-based page number.
#         page_size: Maximum number of titles on a page.
# Returns: Paginated envelope with items, total, page, page_size and total_pages.
# Author: Sirinne
# last modified:
# ******************************************************************
def search_books(
    db: Session,
    title: str | None,
    author: str | None,
    available_only: bool,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    query = select(DauSach)

    title_query = normalize_vi(title)
    if title_query:
        query = query.where(
            or_(
                DauSach.TenSach_norm.contains(title_query),
                DauSach.TenSach_abbr.contains(title_query.replace(" ", "")),
            )
        )

    author_query = normalize_vi(author)
    if author_query:
        query = query.where(
            or_(
                DauSach.TenTacGia_norm.contains(author_query),
                DauSach.TenTacGia_abbr.contains(author_query.replace(" ", "")),
            )
        )

    if available_only:
        query = query.where(
            exists(
                select(1).where(
                    BanSaoSach.MaDauSach == DauSach.MaDauSach,
                    BanSaoSach.TinhTrang == AVAILABLE_STATUS,
                )
            )
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    books = db.scalars(
        query.order_by(DauSach.MaDauSach)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    counts = _copy_counts(db, [book.MaDauSach for book in books])

    items: list[dict[str, Any]] = []
    for book in books:
        item = _book_fields(book)
        total_copies, available_copies = counts.get(book.MaDauSach, (0, 0))
        item["total_copies"] = total_copies
        item["available_copies"] = available_copies
        items.append(item)

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


# ******************************************************************
# Purpose: Load a single book title together with its physical copies, shelf
#          locations and statuses for the book-detail screen.
# Inputs: db: Database session used for the lookups.
#         ma_dau_sach: Primary key of the requested title.
# Returns: Book detail dictionary with copies and copy counts, or None when the
#          title does not exist.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_book_detail(db: Session, ma_dau_sach: str) -> dict[str, Any] | None:
    book = db.get(DauSach, ma_dau_sach)
    if book is None:
        return None

    copies = db.scalars(
        select(BanSaoSach)
        .where(BanSaoSach.MaDauSach == ma_dau_sach)
        .order_by(BanSaoSach.MaBanSao)
    ).all()
    detail = _book_fields(book)
    detail["copies"] = [
        {
            "MaBanSao": copy.MaBanSao,
            "MaDauSach": copy.MaDauSach,
            "ViTriKe": copy.ViTriKe,
            "TinhTrang": copy.TinhTrang,
        }
        for copy in copies
    ]
    detail["total_copies"] = len(copies)
    detail["available_copies"] = sum(
        1 for copy in copies if copy.TinhTrang == AVAILABLE_STATUS
    )
    return detail
