"""Ticket 11 tests: dual-format Excel/CSV import and the downloadable template.

Seams under test (public interfaces only):
  * GET /api/books/import/template -- workbook carrying the ten internal columns.
  * POST /api/books/import -- auto-detects internal/BNB layouts, cleans rows,
    skips duplicate BNB ids, reports per-row errors, generates copies and logs.
  * seed.parse_bnb_row -- pandas-float NaN cleaning ceiling fix.

The database is an isolated seeded SQLite engine injected through get_db, so
these tests exercise the real routers without touching the application DB.
"""

import csv
import io

import pytest
from openpyxl import Workbook, load_workbook
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import BanSaoSach, DauSach, QuanLyKho
from seed import parse_bnb_row, seed_database

from test_business_logic import make_test_engine

BNB_COLUMNS = [
    "book",
    "author",
    "publication date",
    "language",
    "book publisher",
    "BNB id",
]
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


# ********************************************************************
# Purpose: Build a TestClient backed by a freshly seeded temporary SQLite
#          database, restoring global dependency overrides afterwards.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: A tuple of configured TestClient and its backing Engine.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def api_client(tmp_path):
    engine = make_test_engine(tmp_path)
    init_db(engine)
    seed_database(engine, csv_path=tmp_path / "absent.csv")

    # ********************************************************************
    # Purpose: Override the application database dependency with a session bound
    #          to the isolated test engine.
    # Inputs: None.
    # Returns: Generator yielding one SQLAlchemy Session for the test database.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


# ********************************************************************
# Purpose: Log in a demo account and build an Authorization header for it.
# Inputs: client: Seeded TestClient fixture.
#         email: Demo account email (ThuThu, Admin or a student).
# Returns: Header dictionary carrying the issued bearer token.
# Author: Sirinne
# last modified:
# ********************************************************************
def auth_headers(client, email):
    response = client.post(
        "/api/auth/login", json={"email": email, "password": "123456"}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# ********************************************************************
# Purpose: Encode header/row data as an in-memory CSV using RFC-4180 quoting.
# Inputs: headers: Ordered column names for the header line.
#         rows: Dictionaries keyed by those column names.
# Returns: UTF-8 bytes suitable for multipart upload.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_csv(headers, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


# ********************************************************************
# Purpose: Encode header/row data as an in-memory .xlsx workbook.
# Inputs: headers: Ordered column names for the first sheet row.
#         rows: Dictionaries keyed by those column names.
# Returns: XLSX bytes suitable for multipart upload.
# Author: Sirinne
# last modified:
# ********************************************************************
def make_xlsx(headers, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(name) for name in headers])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ********************************************************************
# Purpose: Submit a file to the import endpoint as an authenticated staff user.
# Inputs: client: Seeded TestClient fixture.
#         headers: Authorization headers to send with the request.
#         filename: Name including the extension the endpoint validates.
#         content: Raw file bytes.
# Returns: The HTTP response returned by POST /api/books/import.
# Author: Sirinne
# last modified:
# ********************************************************************
def upload(client, headers, filename, content):
    return client.post(
        "/api/books/import",
        headers=headers,
        files={"file": (filename, content, "application/octet-stream")},
    )


# ********************************************************************
# Purpose: Verify the template endpoint returns an attachment workbook whose
#          first row lists exactly the ten internal import columns.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_template_is_downloadable_xlsx_with_ten_columns(api_client):
    client, _engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    response = client.get("/api/books/import/template", headers=staff)

    assert response.status_code == 200
    assert "spreadsheetml.sheet" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(response.content))
    assert [cell.value for cell in workbook.active[1]] == INTERNAL_COLUMNS


# ********************************************************************
# Purpose: Verify the template endpoint and the import endpoint are restricted
#          to staff roles.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_endpoints_require_staff_role(api_client):
    client, _engine = api_client
    assert client.get("/api/books/import/template").status_code == 401
    student = auth_headers(client, "sv01@student.edu.vn")
    assert client.get("/api/books/import/template", headers=student).status_code == 403
    response = upload(client, student, "books.csv", make_csv(BNB_COLUMNS, []))
    assert response.status_code == 403


# ********************************************************************
# Purpose: Verify the raw BNB CSV format is detected, quoted titles with commas
#          survive parsing, §4.2 defaults apply and copies plus Import logs are
#          generated in one pass.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_raw_bnb_csv_cleans_and_generates_copies(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")
    content = make_csv(
        BNB_COLUMNS,
        [
            {
                "book": "Albert A. Michelson and his interferometer : lord of the spinning worlds, master of light",
                "author": "A. A. Lucas",
                "publication date": "2023",
                "language": "English",
                "book publisher": "Cambridge Scholars Publishing",
                "BNB id": "IMP000001",
            },
            {
                "book": "Bristol : danger, death & dark deeds",
                "author": "Cynthia Stiles",
                "publication date": "not a year",
                "language": "",
                "book publisher": "",
                "BNB id": "IMP000002",
            },
        ],
    )

    response = upload(client, staff, "dataset.csv", content)

    assert response.status_code == 200
    result = response.json()
    assert result == {
        "imported_books": 2,
        "imported_copies": 4,
        "skipped_duplicates": 0,
        "errors": [],
    }
    with Session(engine) as session:
        first = session.get(DauSach, "DS-IMP000001")
        assert first.TenSach == (
            "Albert A. Michelson and his interferometer : "
            "lord of the spinning worlds, master of light"
        )
        assert first.NamXuatBan == 2023
        assert first.TenSach_norm.startswith("albert a. michelson")
        second = session.get(DauSach, "DS-IMP000002")
        assert second.NamXuatBan is None
        assert second.NgonNgu == "English"
        assert second.NhaXuatBan is None
        copies = session.scalars(
            select(BanSaoSach).where(BanSaoSach.MaDauSach == "DS-IMP000001")
        ).all()
        assert {copy.MaBanSao for copy in copies} == {
            "BS-IMP000001-01",
            "BS-IMP000001-02",
        }
        logs = session.scalars(
            select(QuanLyKho).where(QuanLyKho.LoaiThaoTac == "Import")
        ).all()
        assert len(logs) == 6
        assert any("DS-IMP000001" in (log.GhiChu or "") for log in logs)


# ********************************************************************
# Purpose: Verify the internal template format is auto-detected from an .xlsx
#          upload and honours the supplied id, price, shelf and copy count.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_internal_xlsx_uses_supplied_metadata_and_copy_count(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")
    content = make_xlsx(
        INTERNAL_COLUMNS,
        [
            {
                "MaDauSach": "DS-IMP000010",
                "TenSach": "Sách Nhập Kho",
                "TenTacGia": "Tác Giả Mới",
                "BNB_ID": "IMP000010",
                "NhaXuatBan": "NXB Giáo Dục",
                "NgonNgu": "Tiếng Việt",
                "NamXuatBan": 2024,
                "GiaBia": 200000,
                "ViTriKe": "C3-05",
                "SoLuongBanSao": 3,
            }
        ],
    )

    response = upload(client, staff, "template.xlsx", content)

    assert response.status_code == 200
    assert response.json()["imported_books"] == 1
    assert response.json()["imported_copies"] == 3
    with Session(engine) as session:
        book = session.get(DauSach, "DS-IMP000010")
        assert book.TenSach == "Sách Nhập Kho"
        assert book.GiaBia == 200000
        assert book.NgonNgu == "Tiếng Việt"
        assert book.TenSach_norm == "sach nhap kho"
        copies = session.scalars(
            select(BanSaoSach).where(BanSaoSach.MaDauSach == "DS-IMP000010")
        ).all()
        assert {copy.MaBanSao for copy in copies} == {
            "BS-IMP000010-01",
            "BS-IMP000010-02",
            "BS-IMP000010-03",
        }
        assert all(copy.ViTriKe == "C3-05" for copy in copies)


# ********************************************************************
# Purpose: Verify BNB ids already in the database and BNB ids repeated in the
#          same upload are both skipped and counted as duplicates.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_skips_duplicate_bnb_ids(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    # ********************************************************************
    # Purpose: Build one raw BNB row dictionary for the duplicate-detection test.
    # Inputs: title: Book title for the row.
    #         bnb_id: BNB identifier for the row.
    # Returns: Row dictionary keyed by the BNB column names.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def row(title, bnb_id):
        return {
            "book": title,
            "author": "Tác Giả",
            "publication date": "2023",
            "language": "English",
            "book publisher": "SAGE",
            "BNB id": bnb_id,
        }

    content = make_csv(
        BNB_COLUMNS,
        [
            row("Existing title", "GBC315766"),
            row("Fresh title", "IMP000020"),
            row("Repeated title", "IMP000020"),
        ],
    )

    response = upload(client, staff, "dataset.csv", content)

    assert response.status_code == 200
    assert response.json()["skipped_duplicates"] == 2
    assert response.json()["imported_books"] == 1
    assert response.json()["imported_copies"] == 2
    with Session(engine) as session:
        assert session.get(DauSach, "DS-IMP000020") is not None
        assert session.scalar(
            select(DauSach).where(DauSach.TenSach == "Existing title")
        ) is None


# ********************************************************************
# Purpose: Verify malformed rows produce per-row errors with 1-based row
#          numbers while valid rows in the same file are still imported.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_reports_per_row_errors_and_keeps_valid_rows(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    # ********************************************************************
    # Purpose: Build one raw BNB row dictionary for the per-row error test.
    # Inputs: title: Book title for the row.
    #         bnb_id: BNB identifier for the row.
    # Returns: Row dictionary keyed by the BNB column names.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def row(title, bnb_id):
        return {
            "book": title,
            "author": "Tác Giả",
            "publication date": "2023",
            "language": "English",
            "book publisher": "SAGE",
            "BNB id": bnb_id,
        }

    content = make_csv(
        BNB_COLUMNS,
        [
            row("Thiếu mã BNB", ""),
            row("", "IMP000030"),
            row("Hợp lệ", "IMP000031"),
        ],
    )

    response = upload(client, staff, "dataset.csv", content)

    assert response.status_code == 200
    result = response.json()
    assert result["imported_books"] == 1
    assert [error["row"] for error in result["errors"]] == [2, 3]
    assert all(error["reason"] for error in result["errors"])
    with Session(engine) as session:
        assert session.get(DauSach, "DS-IMP000031") is not None


# ********************************************************************
# Purpose: Verify unsupported extensions and unrecognized header layouts are
#          rejected with structured Vietnamese errors instead of being parsed.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_import_rejects_unknown_extension_and_unknown_layout(api_client):
    client, _engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    wrong_extension = upload(client, staff, "notes.txt", b"hello")
    assert wrong_extension.status_code == 400
    assert wrong_extension.json()["detail"]["code"] == "INVALID_FILE_TYPE"

    wrong_layout = upload(
        client,
        staff,
        "weird.csv",
        make_csv(["foo", "bar"], [{"foo": "x", "bar": "y"}]),
    )
    assert wrong_layout.status_code == 400
    assert wrong_layout.json()["detail"]["code"] == "INVALID_IMPORT_FORMAT"


# ********************************************************************
# Purpose: Verify parse_bnb_row treats pandas float NaN cells as blank, so an
#          uploaded spreadsheet with empty cells follows the §4.2 fallbacks.
# Inputs: None.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_parse_bnb_row_handles_pandas_nan():
    nan = float("nan")
    row = {
        "book": nan,
        "author": nan,
        "publication date": nan,
        "language": nan,
        "book publisher": nan,
        "BNB id": nan,
    }
    assert parse_bnb_row(row) is None

    row["BNB id"] = "IMP-NAN"
    row["book"] = "Sách có ô trống"
    parsed = parse_bnb_row(row)
    assert parsed["TenSach"] == "Sách có ô trống"
    assert parsed["TenTacGia"] == "Unknown"
    assert parsed["NgonNgu"] == "English"
    assert parsed["NhaXuatBan"] is None
    assert parsed["NamXuatBan"] is None
