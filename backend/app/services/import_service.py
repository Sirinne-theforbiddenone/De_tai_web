"""Pure dual-format bulk-import logic for the warehouse (ticket 11).

Reuses seed.parse_bnb_row for cleaning and seed.build_copy_values for copy
generation; this module never imports FastAPI.
"""

import io

import pandas as pd
from openpyxl import Workbook
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from ..config import DEFAULT_COPIES_PER_BOOK, SEED_CHUNK_SIZE
from ..models.entities import BanSaoSach, DauSach, QuanLyKho
from seed import build_copy_values, clean_cell, parse_bnb_row

INTERNAL_COLUMNS = [
    "MaDauSach",
    "TenSach",
    "TenTacGia",
    "BNB_ID",
    "NhaXuatBan",
    "NgonNgu",
    "NamXuatBan",
    "GiaBia",
    "ViTriKe",
    "SoLuongBanSao",
]
TEMPLATE_FILENAME = "LMS_Import_Template.xlsx"


# ******************************************************************
# Purpose: Signal an unreadable file, unrecognized header layout or a row the
#          importer cannot safely turn into a book.
# Inputs: message: Vietnamese explanation shown to the user.
# Returns: An exception carrying the explanation.
# Author: Sirinne
# last modified:
# ******************************************************************
class ImportFormatError(Exception):
    pass


# ******************************************************************
# Purpose: Build the downloadable .xlsx template containing only the ten
#          internal import column headers.
# Inputs: None.
# Returns: In-memory XLSX file bytes.
# Author: Sirinne
# last modified:
# ******************************************************************
def build_template() -> bytes:
    workbook = Workbook()
    workbook.active.append(INTERNAL_COLUMNS)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ******************************************************************
# Purpose: Read an uploaded .xlsx or .csv into plain string rows, normalizing
#          blank cells from either pandas string or float NaN representation.
# Inputs: content: Raw uploaded file bytes.
#         filename: Uploaded filename used only to pick the parser.
# Returns: List of row dictionaries keyed by stripped column names.
# Author: Sirinne
# last modified:
# ******************************************************************
def _read_rows(content: bytes, filename: str) -> list[dict]:
    try:
        if filename.lower().endswith(".csv"):
            frame = pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig")
        else:
            frame = pd.read_excel(io.BytesIO(content), dtype=str)
    except Exception as exc:
        raise ImportFormatError(
            "Không đọc được tệp. Vui lòng kiểm tra lại tệp .xlsx hoặc .csv."
        ) from exc
    frame.columns = [str(column).strip() for column in frame.columns]
    frame = frame.fillna("")
    return frame.to_dict("records")


# ******************************************************************
# Purpose: Detect which of the two documented layouts an uploaded file uses.
# Inputs: columns: Set of stripped header names from the first row.
# Returns: "internal" or "bnb"; raises ImportFormatError for unknown layouts.
# Author: Sirinne
# last modified:
# ******************************************************************
def _detect_format(columns: set[str]) -> str:
    if "BNB_ID" in columns and "TenSach" in columns:
        return "internal"
    if "book" in columns and "BNB id" in columns:
        return "bnb"
    raise ImportFormatError(
        "Định dạng tệp không hợp lệ. Cần các cột MaDauSach, TenSach, BNB_ID ... "
        "hoặc book, author, publication date, language, book publisher, BNB id."
    )


# ******************************************************************
# Purpose: Map an internal-template row to cleaned book values plus copies at
#          the supplied shelf and quantity.
# Inputs: row: One pandas row dictionary using the internal column names.
# Returns: Tuple of parsed DauSach values and BanSaoSach value dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def _parse_internal_row(row: dict) -> tuple[dict, list[dict]]:
    bnb_style_row = {
        "book": row.get("TenSach"),
        "author": row.get("TenTacGia"),
        "publication date": row.get("NamXuatBan"),
        "language": row.get("NgonNgu"),
        "book publisher": row.get("NhaXuatBan"),
        "BNB id": row.get("BNB_ID"),
    }
    parsed = parse_bnb_row(bnb_style_row)
    if parsed is None:
        raise ImportFormatError("Thiếu mã BNB hoặc tên sách.")

    ma_dau_sach = clean_cell(row.get("MaDauSach"))
    if ma_dau_sach:
        parsed["MaDauSach"] = ma_dau_sach

    price = clean_cell(row.get("GiaBia"))
    if price:
        try:
            parsed["GiaBia"] = int(float(price))
        except ValueError as exc:
            raise ImportFormatError("Giá bìa không hợp lệ.") from exc

    quantity = clean_cell(row.get("SoLuongBanSao"))
    count = DEFAULT_COPIES_PER_BOOK
    if quantity:
        try:
            count = int(float(quantity))
        except ValueError as exc:
            raise ImportFormatError("Số bản sao không hợp lệ.") from exc
        if count < 0:
            raise ImportFormatError("Số bản sao không được âm.")

    shelf = clean_cell(row.get("ViTriKe")) or "A1-01"
    return parsed, build_copy_values(parsed, count=count, shelf=shelf)


# ******************************************************************
# Purpose: Map a raw BNB dataset row to cleaned book values plus the default
#          deterministic copies described in spec §4.3.
# Inputs: row: One pandas row dictionary using the BNB column names.
# Returns: Tuple of parsed DauSach values and BanSaoSach value dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def _parse_bnb_row(row: dict) -> tuple[dict, list[dict]]:
    parsed = parse_bnb_row(row)
    if parsed is None:
        raise ImportFormatError("Thiếu mã BNB hoặc tên sách.")
    return parsed, build_copy_values(parsed)


# ******************************************************************
# Purpose: Bulk-insert one chunk of books, copies and Import audit rows inside
#          a single transaction using idempotent OR IGNORE statements.
# Inputs: db: Active SQLAlchemy session.
#         chunk: List of (parsed book, copy values) tuples.
#         ma_tt: Id of the staff member performing the import.
# Returns: Tuple of (book count, copy count) written in this chunk.
# Author: Sirinne
# last modified:
# ******************************************************************
def _commit_chunk(
    db: Session, chunk: list[tuple[dict, list[dict]]], ma_tt: str
) -> tuple[int, int]:
    books = [parsed for parsed, _ in chunk]
    copies = [copy for _, copy_specs in chunk for copy in copy_specs]
    db.execute(insert(DauSach).prefix_with("OR IGNORE"), books)
    if copies:
        db.execute(insert(BanSaoSach).prefix_with("OR IGNORE"), copies)

    audit_rows = []
    for parsed, copy_specs in chunk:
        audit_rows.append(
            {
                "LoaiThaoTac": "Import",
                "MaTT": ma_tt,
                "GhiChu": f"Nhập sách {parsed['MaDauSach']}: {parsed['TenSach']}",
            }
        )
        for copy in copy_specs:
            audit_rows.append(
                {
                    "LoaiThaoTac": "Import",
                    "MaTT": ma_tt,
                    "MaBanSao": copy["MaBanSao"],
                    "GhiChu": f"Nhập bản sao {copy['MaBanSao']} ({copy['ViTriKe']})",
                }
            )
    if audit_rows:
        db.execute(insert(QuanLyKho), audit_rows)
    db.commit()
    return len(books), len(copies)


# ******************************************************************
# Purpose: Import an uploaded catalog file, auto-detecting its layout, skipping
#          duplicate BNB ids and committing valid rows in bounded chunks.
# Inputs: db: Active SQLAlchemy session.
#         content: Raw uploaded file bytes.
#         filename: Uploaded filename deciding CSV/XLSX parsing.
#         ma_tt: Id of the staff member performing the import.
# Returns: Dict with imported_books, imported_copies, skipped_duplicates and
#          errors (each {row, reason}); raises ImportFormatError for a file
#          whose header layout cannot be recognized.
# Author: Sirinne
# last modified:
# ******************************************************************
def import_books(db: Session, content: bytes, filename: str, ma_tt: str) -> dict:
    rows = _read_rows(content, filename)
    if not rows:
        return {
            "imported_books": 0,
            "imported_copies": 0,
            "skipped_duplicates": 0,
            "errors": [],
        }

    layout = _detect_format(set(rows[0].keys()))
    existing_bnbs = {
        bnb_id for (bnb_id,) in db.execute(select(DauSach.BNB_ID)).all()
    }
    seen_bnbs: set[str] = set()
    chunk: list[tuple[dict, list[dict]]] = []
    errors: list[dict] = []
    imported_books = 0
    imported_copies = 0
    skipped_duplicates = 0

    for row_number, row in enumerate(rows, start=2):
        try:
            if layout == "internal":
                parsed, copy_specs = _parse_internal_row(row)
            else:
                parsed, copy_specs = _parse_bnb_row(row)
        except ImportFormatError as exc:
            errors.append({"row": row_number, "reason": str(exc)})
            continue

        bnb_id = parsed["BNB_ID"]
        if bnb_id in existing_bnbs or bnb_id in seen_bnbs:
            skipped_duplicates += 1
            continue
        seen_bnbs.add(bnb_id)
        chunk.append((parsed, copy_specs))

        if len(chunk) >= SEED_CHUNK_SIZE:
            added_books, added_copies = _commit_chunk(db, chunk, ma_tt)
            imported_books += added_books
            imported_copies += added_copies
            chunk = []

    if chunk:
        added_books, added_copies = _commit_chunk(db, chunk, ma_tt)
        imported_books += added_books
        imported_copies += added_copies

    return {
        "imported_books": imported_books,
        "imported_copies": imported_copies,
        "skipped_duplicates": skipped_duplicates,
        "errors": errors,
    }
