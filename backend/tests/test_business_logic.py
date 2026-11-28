"""Foundation tests for the LMS: text normalization, dataset ingestion, seed fixtures,
connection pragmas and shared DTOs.

Seams under test (public interfaces only):
  * app.utils.text.normalize_vi / make_abbr -- pure functions.
  * seed.parse_bnb_row -- CSV-row -> DauSach value mapping.
  * seed.seed_database -- observable database state after seeding an injected engine.
  * app.database.create_lms_engine -- SQLite PRAGMA behaviour on every connection.
  * app.schemas.dto.PaginatedResponse -- serialized paginated envelope.
Later tickets add feature-endpoint tests to this same file.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine as sa_create_engine, select, text
from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_COPIES_PER_BOOK,
    DEFAULT_COVER_PRICE,
    DEFAULT_LOAN_DAYS,
    MAX_ACTIVE_LOANS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    JWT_EXPIRE_MINUTES,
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
from app.schemas.dto import BookDTO, PaginatedResponse
from app.utils.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.utils.text import make_abbr, normalize_vi
from seed import parse_bnb_row, seed_database


# ********************************************************************
# Purpose: Create an isolated SQLite engine backed by a pytest temporary directory.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: A SQLAlchemy Engine with the mandatory LMS pragmas enabled.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_test_engine(tmp_path):
    """Create an isolated SQLite engine for a single test."""
    db_path = tmp_path / "library.db"
    return create_lms_engine(f"sqlite:///{db_path.resolve().as_posix()}")


# ---------------------------------------------------------------------------
# Config constants (§2.4)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify config constants match the documented business rules in spec §2.4.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_config_exposes_documented_business_constants():
    assert DEFAULT_COVER_PRICE == 150000
    assert DEFAULT_COPIES_PER_BOOK == 2
    assert MAX_ACTIVE_LOANS == 3
    assert DEFAULT_LOAN_DAYS == 14
    assert DEFAULT_PAGE_SIZE == 20
    assert MAX_PAGE_SIZE == 100
    assert JWT_EXPIRE_MINUTES == 480


# ---------------------------------------------------------------------------
# Normalization helpers (§5.1)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify normalize_vi lowercases, strips Vietnamese marks including đ and collapses whitespace.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_normalize_vi_lowercases_strips_diacritics_and_collapses_spaces():
    assert normalize_vi("  Kỹ Thuật   Lập Trình  ") == "ky thuat lap trinh"
    assert normalize_vi("Đông Đây") == "dong day"
    assert normalize_vi("Nguyễn Văn An") == "nguyen van an"
    assert normalize_vi(None) == ""


# ********************************************************************
# Purpose: Verify make_abbr produces compact initials for Vietnamese and English inputs.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_make_abbr_builds_initials_from_normalized_text():
    assert make_abbr("Kỹ Thuật Lập Trình") == "ktlt"
    assert make_abbr("World music : a global journey") == "wmagj"
    assert make_abbr("Jeffrey Haynes") == "jh"
    assert make_abbr(None) == ""


# ---------------------------------------------------------------------------
# Row mapping (§4.2)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify parse_bnb_row maps a BNB row including comma titles, year extraction and blank-field fallbacks.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_parse_bnb_row_handles_quoted_title_year_and_blank_fields():
    row = {
        "book": "  Bristol : danger, death & dark deeds  ",
        "author": "   ",
        "publication date": "Published 2023",
        "language": "",
        "book publisher": "  Amberley Publishing ",
        "BNB id": " GBC327600 ",
    }
    parsed = parse_bnb_row(row)
    assert parsed["MaDauSach"] == "DS-GBC327600"
    assert parsed["BNB_ID"] == "GBC327600"
    assert parsed["TenSach"] == "Bristol : danger, death & dark deeds"
    assert parsed["TenTacGia"] == "Unknown"
    assert parsed["NamXuatBan"] == 2023
    assert parsed["NgonNgu"] == "English"
    assert parsed["NhaXuatBan"] == "Amberley Publishing"
    assert parsed["GiaBia"] == DEFAULT_COVER_PRICE
    assert parsed["TenSach_norm"] == "bristol : danger, death & dark deeds"
    assert parsed["TenTacGia_abbr"] == "u"


# ********************************************************************
# Purpose: Verify parse_bnb_row skips rows without BNB id or title and tolerates an unparseable year.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_parse_bnb_row_skips_missing_bnb_or_book_and_unparseable_year():
    assert parse_bnb_row({"book": "Title", "BNB id": "  "}) is None
    assert parse_bnb_row({"book": "", "BNB id": "GBC1"}) is None
    parsed = parse_bnb_row({"book": "No year", "BNB id": "GBC1", "publication date": "n/a"})
    assert parsed["NamXuatBan"] is None


# ---------------------------------------------------------------------------
# SQLite connection pragmas (§3.1)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a fresh connection reports foreign keys, WAL, busy timeout and synchronous=NORMAL.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_every_connection_enforces_sqlite_pragmas(tmp_path):
    engine = make_test_engine(tmp_path)
    with engine.connect() as connection:
        pragmas = {
            "foreign_keys": connection.execute(text("PRAGMA foreign_keys")).scalar(),
            "journal_mode": connection.execute(text("PRAGMA journal_mode")).scalar(),
            "busy_timeout": connection.execute(text("PRAGMA busy_timeout")).scalar(),
            "synchronous": connection.execute(text("PRAGMA synchronous")).scalar(),
        }
    assert pragmas == {
        "foreign_keys": 1,
        "journal_mode": "wal",
        "busy_timeout": 5000,
        "synchronous": 1,
    }


# ---------------------------------------------------------------------------
# Ingestion + idempotency (§4.3, ticket checklist)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify built-in fallback seeding, copy generation, demo loans and idempotent re-runs.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_seed_fallback_ingests_ten_rows_with_copies_and_is_idempotent(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    missing_csv = tmp_path / "does-not-exist.csv"

    first = seed_database(engine, csv_path=missing_csv)
    assert first["source"] == "builtin"
    assert first["books_inserted"] == 12  # 10 representative + 2 fixtures

    with Session(engine) as session:
        titles = session.scalars(select(DauSach)).all()
        assert len(titles) == 12
        bnb_ids = {row.BNB_ID for row in titles}
        assert "GBC315766" in bnb_ids
        assert "GBC327600" in bnb_ids
        assert "VN000001" in bnb_ids
        assert "VN000002" in bnb_ids

        copies = session.scalars(select(BanSaoSach)).all()
        assert len(copies) == 23  # 10*2 + 2 + 1
        statuses = {}
        for copy in copies:
            statuses[copy.TinhTrang] = statuses.get(copy.TinhTrang, 0) + 1
        # 20 seeded copies available, 2 reserved by demo loans, 1 in maintenance.
        assert statuses == {"CoTheMuon": 20, "DangMuon": 2, "BaoTri": 1}
        assert all(copy.ViTriKe for copy in copies)

        michelson = session.scalar(
            select(DauSach).where(DauSach.BNB_ID == "GBC3D8074")
        )
        assert michelson.TenSach == (
            "Albert A. Michelson and his interferometer : "
            "lord of the spinning worlds, master of light"
        )
        assert michelson.NamXuatBan == 2023
        assert michelson.TenSach_abbr == "aamahilotswmol"

        bristol_copies = session.scalars(
            select(BanSaoSach).where(
                BanSaoSach.MaDauSach == michelson.MaDauSach
            )
        ).all()
        assert len(bristol_copies) == DEFAULT_COPIES_PER_BOOK

    second = seed_database(engine, csv_path=missing_csv)
    assert second["books_inserted"] == 0
    assert second["copies_inserted"] == 0
    with Session(engine) as session:
        assert len(session.scalars(select(DauSach)).all()) == 12
        assert len(session.scalars(select(BanSaoSach)).all()) == 23


# ********************************************************************
# Purpose: Verify CSV override, row limit, BNB id deduplication and quoted-title parsing.
# Inputs: tmp_path: Pytest fixture providing a directory for the database and CSV files.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_seed_csv_override_limit_and_bnb_deduplication(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    csv_path = tmp_path / "custom.csv"
    csv_path.write_text(
        "book,author,publication date,language,book publisher,BNB id\n"
        "First title,Author One,2019,Tiếng Việt,NXB A,GBC000001\n"
        "Duplicate title,Author Two,2020,English,NXB B,GBC000001\n"
        '"Title, with comma",,2021,English,,GBC000002\n',
        encoding="utf-8",
    )
    summary = seed_database(engine, csv_path=csv_path, limit=3)
    assert summary["source"] == "csv"
    assert summary["books_inserted"] == 4  # 2 unique CSV rows + 2 fixtures
    with Session(engine) as session:
        titles = session.scalars(select(DauSach)).all()
        assert len(titles) == 4
        comma_title = session.scalar(select(DauSach).where(DauSach.BNB_ID == "GBC000002"))
        assert comma_title.TenSach == "Title, with comma"
        assert comma_title.TenTacGia == "Unknown"
        assert comma_title.NhaXuatBan is None


# ********************************************************************
# Purpose: Verify the Vietnamese search fixture and the maintenance-only zero-availability fixture exist.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_vietnamese_and_zero_availability_fixtures_are_searchable(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")

    with Session(engine) as session:
        vietnamese = session.scalar(
            select(DauSach).where(DauSach.TenSach_norm.contains("ky thuat"))
        )
        assert vietnamese.TenSach == "Kỹ Thuật Lập Trình"
        assert vietnamese.TenTacGia == "Nguyễn Văn An"
        assert vietnamese.TenSach_abbr == "ktlt"

        by_abbr = session.scalar(
            select(DauSach).where(DauSach.TenSach_abbr.contains("ktlt"))
        )
        assert by_abbr.MaDauSach == vietnamese.MaDauSach

        out_of_stock = session.scalar(
            select(DauSach).where(DauSach.BNB_ID == "VN000002")
        )
        copies = session.scalars(
            select(BanSaoSach).where(BanSaoSach.MaDauSach == out_of_stock.MaDauSach)
        ).all()
        assert len(copies) == 1
        assert copies[0].TinhTrang == "BaoTri"


# ---------------------------------------------------------------------------
# Demo accounts (§8)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify demo students, staff, passwords, card expiry states and overdue demo loans.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_demo_accounts_have_password_and_card_states(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")

    with Session(engine) as session:
        students = {
            row.MaSV: row for row in session.scalars(select(SinhVien)).all()
        }
        assert set(students) == {"SV001", "SV002", "SV003"}
        assert all(verify_password("123456", row.password_hash) for row in students.values())
        today = date.today()
        assert students["SV001"].NgayHetHanThe == today + timedelta(days=180)
        assert students["SV002"].NgayHetHanThe == today - timedelta(days=10)
        assert students["SV003"].NgayHetHanThe == today + timedelta(days=180)

        staff = {row.MaTT: row for row in session.scalars(select(ThuThu)).all()}
        assert set(staff) == {"TT001", "AD001"}
        assert staff["TT001"].VaiTro == "ThuThu"
        assert staff["AD001"].VaiTro == "Admin"
        assert all(verify_password("123456", row.password_hash) for row in staff.values())

        # SV002 has an overdue loan of DS-GBC315766 (expired card).
        sv002_loan = session.scalar(
            select(PhieuMuon).where(PhieuMuon.MaSV == "SV002")
        )
        assert sv002_loan.TrangThai == "DaNhan"
        assert sv002_loan.HanTra < today
        items = session.scalars(
            select(ChiTietPhieuMuon).where(
                ChiTietPhieuMuon.MaPhieu == sv002_loan.MaPhieu
            )
        ).all()
        assert items[0].TrangThaiTra == "ChuaTra"
        copy = session.get(BanSaoSach, items[0].MaBanSao)
        assert copy.TinhTrang == "DangMuon"
        assert copy.MaDauSach == "DS-GBC315766"


# ---------------------------------------------------------------------------
# Shared DTOs and security helpers
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify PaginatedResponse serializes the standard items/total/page envelope.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_paginated_dto_serializes_envelope():
    payload = PaginatedResponse[BookDTO](
        items=[
            BookDTO(
                MaDauSach="DS-GBC315766",
                TenSach="World politics",
                TenTacGia="Jeffrey Haynes",
                BNB_ID="GBC315766",
                NhaXuatBan="SAGE",
                NgonNgu="English",
                NamXuatBan=2023,
                GiaBia=DEFAULT_COVER_PRICE,
            )
        ],
        total=1,
        page=1,
        page_size=DEFAULT_PAGE_SIZE,
        total_pages=1,
    ).model_dump()
    assert payload["total"] == 1
    assert payload["items"][0]["TenSach"] == "World politics"


# ********************************************************************
# Purpose: Verify bcrypt hashing produces distinct salted hashes that verify correctly.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_bcrypt_hash_is_salted_and_verifiable():
    first = hash_password("123456")
    second = hash_password("123456")
    assert first != second
    assert verify_password("123456", first)
    assert not verify_password("wrong", first)


# ********************************************************************
# Purpose: Verify JWT access tokens round-trip the user id and role.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_jwt_access_token_round_trips_user_and_role():
    token = create_access_token("SV001", "SinhVien")
    payload = decode_access_token(token)
    assert payload["sub"] == "SV001"
    assert payload["role"] == "SinhVien"
    assert "exp" in payload
