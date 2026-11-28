"""Idempotent, chunked LMS database seeder.

Usage:
    python seed.py
    python seed.py --limit 1000
    python seed.py --csv /custom/path.csv
"""

import argparse
import csv
import hashlib
import math
import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from app.config import (
    DATASET_CSV_PATH,
    DEFAULT_COPIES_PER_BOOK,
    DEFAULT_COVER_PRICE,
    SEED_CHUNK_SIZE,
)
from app.database import create_lms_engine, init_db
from app.models.entities import (
    BanSaoSach,
    ChiTietPhieuMuon,
    DauSach,
    PhieuMuon,
    SinhVien,
    ThuThu,
)
from app.utils.security import hash_password
from app.utils.text import make_abbr, normalize_vi

YEAR_PATTERN = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")

# The 10 representative BNB rows from spec §4.1, used when the dataset is absent.
BUILTIN_BNB_ROWS = [
    {
        "book": "World politics : international relations and globalisation in the 21st century",
        "author": "Jeffrey Haynes",
        "publication date": "2023",
        "language": "English",
        "book publisher": "SAGE",
        "BNB id": "GBC315766",
    },
    {
        "book": "World music : a global journey",
        "author": "Terry E. Miller",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Routledge",
        "BNB id": "GBC397766",
    },
    {
        "book": "Reflections of deviance",
        "author": "A. J. Cross",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Severn House",
        "BNB id": "GBC2M0828",
    },
    {
        "book": "Reduction theory and arithmetic groups",
        "author": "Joachim Schwermer",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Cambridge University Press",
        "BNB id": "GBC2F3287",
    },
    {
        "book": "Embracing technology in the early years : a practitioner's guide",
        "author": "Fiona Joines",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Routledge",
        "BNB id": "GBC3C1738",
    },
    {
        "book": "A game of secrets",
        "author": "Zuri Day",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Mills&Boon",
        "BNB id": "GBC2K1871",
    },
    {
        "book": "A day in the life of Natalie Numbat",
        "author": "D. G. Lloyd",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Austin Macauley Publishers",
        "BNB id": "GBC3D2676",
    },
    {
        "book": "Albert A. Michelson and his interferometer : lord of the spinning worlds, master of light",
        "author": "A. A. Lucas",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Cambridge Scholars Publishing",
        "BNB id": "GBC3D8074",
    },
    {
        "book": "Atalanta : the mesmerising story of the only female Argonaut",
        "author": "Jennifer Saint",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Wildfire",
        "BNB id": "GBC327754",
    },
    {
        "book": "Bristol : danger, death & dark deeds",
        "author": "Cynthia Stiles",
        "publication date": "2023",
        "language": "English",
        "book publisher": "Amberley Publishing",
        "BNB id": "GBC327600",
    },
]

# Additional deterministic fixtures required by spec §8.
EXTRA_BOOKS = [
    {
        "book": "Kỹ Thuật Lập Trình",
        "author": "Nguyễn Văn An",
        "publication date": "2023",
        "language": "Tiếng Việt",
        "book publisher": None,
        "BNB id": "VN000001",
    },
    {
        "book": "Cơ Sở Dữ Liệu Nâng Cao",
        "author": "Trần Minh Tuấn",
        "publication date": "2023",
        "language": "Tiếng Việt",
        "book publisher": None,
        "BNB id": "VN000002",
    },
]

# The second fixture is intentionally unavailable, to test A1_OUT_OF_STOCK.
FIXTURE_COPY_STATUS = {"VN000002": "BaoTri"}


# ******************************************************************
# Purpose: Convert one spreadsheet cell to trimmed text, treating blank cells
#          (None or pandas float NaN) as empty strings.
# Inputs: value: Raw cell value from csv.DictReader or a pandas DataFrame row.
# Returns: Trimmed string, or an empty string for a blank/NaN cell.
# Author: Sirinne
# last modified:
# ******************************************************************
def clean_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


# ******************************************************************
# Purpose: Map one raw BNB CSV row to a DauSach insert dictionary, applying
#          all cleaning rules from spec §4.2. Blank cells, including pandas
#          float NaN values, follow the documented fallbacks.
# Inputs: row: Mapping with keys book, author, publication date, language,
#         book publisher and BNB id.
# Returns: Dictionary of DauSach column values, or None when BNB id or title
#          is missing (the row must be skipped).
# Author: Sirinne
# last modified:
# ******************************************************************
def parse_bnb_row(row: dict) -> dict | None:
    bnb_id = clean_cell(row.get("BNB id"))
    title = clean_cell(row.get("book"))
    if not bnb_id or not title:
        return None

    author = clean_cell(row.get("author")) or "Unknown"
    language = clean_cell(row.get("language")) or "English"
    publisher = clean_cell(row.get("book publisher")) or None
    year_match = YEAR_PATTERN.search(clean_cell(row.get("publication date")))
    year = int(year_match.group(1)) if year_match else None

    return {
        "MaDauSach": f"DS-{bnb_id}",
        "TenSach": title,
        "TenTacGia": author,
        "BNB_ID": bnb_id,
        "NhaXuatBan": publisher,
        "NgonNgu": language,
        "NamXuatBan": year,
        "GiaBia": DEFAULT_COVER_PRICE,
        "TenSach_norm": normalize_vi(title),
        "TenTacGia_norm": normalize_vi(author),
        "TenSach_abbr": make_abbr(title)[:100],
        "TenTacGia_abbr": make_abbr(author)[:100],
    }


# ******************************************************************
# Purpose: Resolve the dataset path, falling back to None when the file is
#          absent so the seeder can use built-in rows.
# Inputs: csv_path: Optional explicit path overriding the configured dataset.
# Returns: Path to an existing CSV file, or None when no file is available.
# Author: Sirinne
# last modified:
# ******************************************************************
def _resolve_csv_path(csv_path: str | Path | None) -> Path | None:
    path = Path(csv_path) if csv_path else Path(DATASET_CSV_PATH)
    return path if path.is_file() else None


# ******************************************************************
# Purpose: Stream a CSV file in bounded chunks so large datasets never load
#          entirely into memory.
# Inputs: csv_path: Existing CSV file to read.
#         limit: Optional maximum number of raw rows to yield.
# Returns: Generator yielding lists of at most SEED_CHUNK_SIZE row dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def _iter_chunks(csv_path: Path, limit: int | None = None) -> Iterator[list[dict]]:
    chunk: list[dict] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for index, row in enumerate(reader):
            if limit is not None and index >= limit:
                break
            chunk.append(row)
            if len(chunk) >= SEED_CHUNK_SIZE:
                yield chunk
                chunk = []
    if chunk:
        yield chunk


# ******************************************************************
# Purpose: Build the BanSaoSach values for one parsed book, using deterministic
#          barcodes and shelf slots derived from the BNB id. Shared by the seeder
#          and the bulk-import service so copy generation has one definition.
# Inputs: parsed_row: Parsed DauSach value dictionary with MaDauSach and BNB_ID.
#         status: Initial TinhTrang for every generated copy.
#         count: Optional copy count; defaults to the status-aware seed default.
#         shelf: Optional shelf overriding the deterministic A1-01..F5-20 slot.
# Returns: List of BanSaoSach value dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def build_copy_values(
    parsed_row: dict,
    status: str = "CoTheMuon",
    count: int | None = None,
    shelf: str | None = None,
) -> list[dict]:
    if count is None:
        count = 1 if status != "CoTheMuon" else DEFAULT_COPIES_PER_BOOK
    digest = int(hashlib.md5(parsed_row["BNB_ID"].encode("utf-8")).hexdigest()[:8], 16)
    zone = "ABCDEF"[digest % 6]
    rack = (digest // 6) % 5 + 1
    base_slot = (digest // 30) % 20 + 1
    copy_values: list[dict] = []
    for index in range(count):
        slot = ((base_slot - 1 + index) % 20) + 1
        copy_values.append(
            {
                "MaBanSao": f"BS-{parsed_row['BNB_ID']}-{index + 1:02d}",
                "MaDauSach": parsed_row["MaDauSach"],
                "ViTriKe": shelf or f"{zone}{rack}-{slot:02d}",
                "TinhTrang": status,
            }
        )
    return copy_values


# ******************************************************************
# Purpose: Insert new book titles and their physical copies with idempotent
#          OR IGNORE bulk statements, skipping BNB ids already in the database.
# Inputs: session: Active SQLAlchemy session.
#         parsed_rows: Parsed DauSach value dictionaries.
#         status_by_bnb: Optional BNB id -> initial copy status overrides.
# Returns: List of the newly inserted DauSach value dictionaries.
# Author: Sirinne
# last modified:
# ******************************************************************
def _insert_books(
    session: Session,
    parsed_rows: list[dict],
    status_by_bnb: dict[str, str] | None = None,
) -> list[dict]:
    status_by_bnb = status_by_bnb or {}
    existing = {
        bnb_id
        for (bnb_id,) in session.execute(
            select(DauSach.BNB_ID).where(
                DauSach.BNB_ID.in_([row["BNB_ID"] for row in parsed_rows])
            )
        ).all()
    }
    new_rows = [row for row in parsed_rows if row["BNB_ID"] not in existing]
    if not new_rows:
        return []

    session.execute(insert(DauSach).prefix_with("OR IGNORE"), new_rows)

    copy_values: list[dict] = []
    for row in new_rows:
        status = status_by_bnb.get(row["BNB_ID"], "CoTheMuon")
        copy_values.extend(build_copy_values(row, status=status))
    if copy_values:
        session.execute(insert(BanSaoSach).prefix_with("OR IGNORE"), copy_values)
    session.commit()
    return new_rows


# ******************************************************************
# Purpose: Seed the five demo accounts and deterministic overdue demo loans
#          used to exercise card-expiry and fine rules.
# Inputs: session: Active SQLAlchemy session.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _seed_demo_accounts(session: Session) -> None:
    today = date.today()
    password_hash = hash_password("123456")
    students = [
        {
            "MaSV": "SV001",
            "TenSV": "Nguyễn Văn A",
            "Email": "sv01@student.edu.vn",
            "SDT": "0900000001",
            "password_hash": password_hash,
            "is_active": 1,
            "NgayHetHanThe": today + timedelta(days=180),
        },
        {
            "MaSV": "SV002",
            "TenSV": "Trần Thị B",
            "Email": "sv02@student.edu.vn",
            "SDT": "0900000002",
            "password_hash": password_hash,
            "is_active": 1,
            "NgayHetHanThe": today - timedelta(days=10),
        },
        {
            "MaSV": "SV003",
            "TenSV": "Lê Văn C",
            "Email": "sv03@student.edu.vn",
            "SDT": "0900000003",
            "password_hash": password_hash,
            "is_active": 1,
            "NgayHetHanThe": today + timedelta(days=180),
        },
    ]
    staff = [
        {
            "MaTT": "TT001",
            "TenTT": "Thủ thư Nguyễn",
            "Email": "thuthu@library.edu.vn",
            "SDT": "0910000001",
            "CaTruc": "Full",
            "VaiTro": "ThuThu",
            "password_hash": password_hash,
            "is_active": 1,
        },
        {
            "MaTT": "AD001",
            "TenTT": "Quản trị viên",
            "Email": "admin@library.edu.vn",
            "SDT": "0910000002",
            "CaTruc": "Sang",
            "VaiTro": "Admin",
            "password_hash": password_hash,
            "is_active": 1,
        },
    ]
    session.execute(insert(SinhVien).prefix_with("OR IGNORE"), students)
    session.execute(insert(ThuThu).prefix_with("OR IGNORE"), staff)
    session.commit()

    demo_loans = [
        ("PM-SEED-SV002", "SV002", "DS-GBC315766"),
        ("PM-SEED-SV003", "SV003", "DS-GBC397766"),
    ]
    existing_loans = {
        ma_phieu
        for (ma_phieu,) in session.execute(
            select(PhieuMuon.MaPhieu).where(
                PhieuMuon.MaPhieu.in_([loan[0] for loan in demo_loans])
            )
        ).all()
    }
    for ma_phieu, ma_sv, ma_dau_sach in demo_loans:
        if ma_phieu in existing_loans:
            continue
        copy = session.scalar(
            select(BanSaoSach)
            .where(
                BanSaoSach.MaDauSach == ma_dau_sach,
                BanSaoSach.TinhTrang == "CoTheMuon",
            )
            .order_by(BanSaoSach.MaBanSao)
        )
        if copy is None:
            continue
        borrowed_on = today - timedelta(days=40)
        session.execute(
            insert(PhieuMuon).values(
                MaPhieu=ma_phieu,
                NgayYeuCau=datetime.combine(borrowed_on, datetime.min.time()),
                NgayMuon=borrowed_on,
                HanTra=borrowed_on + timedelta(days=14),
                MaSV=ma_sv,
                MaTT="TT001",
                TrangThai="DaNhan",
            )
        )
        session.execute(
            insert(ChiTietPhieuMuon).values(
                MaPhieu=ma_phieu,
                MaBanSao=copy.MaBanSao,
                TrangThaiTra="ChuaTra",
                TienPhat=0,
                TrangThaiPhat="KhongPhat",
            )
        )
        session.execute(
            update(BanSaoSach)
            .where(BanSaoSach.MaBanSao == copy.MaBanSao)
            .values(TinhTrang="DangMuon")
        )
    session.commit()


# ******************************************************************
# Purpose: Seed the whole database idempotently: create schema, stream the
#          dataset (or built-in fallback), add fixtures and demo accounts.
# Inputs: engine: SQLAlchemy Engine targeting the database to seed.
#         csv_path: Optional CSV path override.
#         limit: Optional cap on the number of CSV rows ingested.
# Returns: Summary dict with source, books_inserted and copies_inserted.
# Author: Sirinne
# last modified:
# ******************************************************************
def seed_database(
    engine, csv_path: str | Path | None = None, limit: int | None = None
) -> dict:
    init_db(engine)
    source_path = _resolve_csv_path(csv_path)

    with Session(engine) as session:
        books_before = session.scalar(select(func.count()).select_from(DauSach))
        copies_before = session.scalar(select(func.count()).select_from(BanSaoSach))

        if source_path:
            for chunk in _iter_chunks(source_path, limit):
                parsed = [
                    value for row in chunk if (value := parse_bnb_row(row)) is not None
                ]
                _insert_books(session, parsed)
        else:
            rows = BUILTIN_BNB_ROWS[:limit] if limit is not None else BUILTIN_BNB_ROWS
            parsed = [
                value for row in rows if (value := parse_bnb_row(row)) is not None
            ]
            _insert_books(session, parsed)

        fixtures = [
            value for row in EXTRA_BOOKS if (value := parse_bnb_row(row)) is not None
        ]
        _insert_books(session, fixtures, FIXTURE_COPY_STATUS)
        _seed_demo_accounts(session)

        books_after = session.scalar(select(func.count()).select_from(DauSach))
        copies_after = session.scalar(select(func.count()).select_from(BanSaoSach))

    return {
        "source": "csv" if source_path else "builtin",
        "books_inserted": books_after - books_before,
        "copies_inserted": copies_after - copies_before,
    }


# ******************************************************************
# Purpose: Command-line entry point for seeding the LMS database.
# Inputs: None (arguments parsed from sys.argv: --csv and --limit).
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the LMS SQLite database.")
    parser.add_argument("--csv", type=str, default=None, help="Override dataset CSV path.")
    parser.add_argument("--limit", type=int, default=None, help="Cap ingested CSV rows.")
    args = parser.parse_args()

    summary = seed_database(
        create_lms_engine(), csv_path=args.csv, limit=args.limit
    )
    print(
        f"Seeded from {summary['source']}: "
        f"{summary['books_inserted']} new titles, "
        f"{summary['copies_inserted']} new copies."
    )


if __name__ == "__main__":
    main()
