"""Ticket 03 tests: paginated catalog search and book detail.

The seam under test is the public HTTP contract exercised through a TestClient
backed by a freshly seeded temporary SQLite database:

  * GET /api/books -- pagination totals, independent title/author filters,
    accent-insensitive and abbreviation matching, available-only filtering and
    copy counts scoped to the returned page.
  * GET /api/books/{ma_dau_sach} -- metadata plus the physical copies of a title.
  * Both routes -- JWT requirement and a Vietnamese 404 for unknown titles.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from seed import seed_database

from test_business_logic import make_test_engine

STUDENT_EMAIL = "sv01@student.edu.vn"
PASSWORD = "123456"


# ********************************************************************
# Purpose: Build a TestClient whose requests run against a freshly seeded
#          temporary SQLite database, then restore global overrides.
# Inputs: tmp_path: Pytest fixture providing a directory for the database file.
# Returns: A factory that yields configured TestClient instances.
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
    yield client
    app.dependency_overrides.clear()
    engine.dispose()


# ********************************************************************
# Purpose: Obtain a bearer-token header for the seeded student account.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: Authorization header dict usable on protected book routes.
# Author: Sirinne
# last modified:
# ********************************************************************
@pytest.fixture
def auth_headers(api_client):
    response = api_client.post(
        "/api/auth/login", json={"email": STUDENT_EMAIL, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# ---------------------------------------------------------------------------
# Pagination (REQ-001)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the first catalog page reports accurate totals and returns
#          exactly the requested number of items with correct page coordinates.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_returns_accurate_pagination_envelope(api_client, auth_headers):
    response = api_client.get(
        "/api/books", params={"page": 1, "page_size": 5}, headers=auth_headers
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 12
    assert payload["page"] == 1
    assert payload["page_size"] == 5
    assert payload["total_pages"] == 3
    assert len(payload["items"]) == 5


# ---------------------------------------------------------------------------
# Accent-insensitive and abbreviation matching (REQ-002 / REQ-015)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify a Vietnamese title is found both by diacritic-free text and
#          by its precomputed abbreviation.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_finds_vietnamese_title_by_text_and_abbreviation(api_client, auth_headers):
    for query in ("ky thuat", "ktlt"):
        response = api_client.get(
            "/api/books", params={"title": query}, headers=auth_headers
        )
        assert response.status_code == 200
        titles = [item["TenSach"] for item in response.json()["items"]]
        assert titles == ["Kỹ Thuật Lập Trình"]


# ********************************************************************
# Purpose: Verify English title, author and abbreviation searches find the
#          matching BNB dataset books.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_finds_english_title_author_and_abbreviation(api_client, auth_headers):
    expectations = [
        ({"title": "world politics"}, "DS-GBC315766"),
        ({"author": "haynes"}, "DS-GBC315766"),
        ({"title": "wmagj"}, "DS-GBC397766"),
    ]
    for params, expected_id in expectations:
        response = api_client.get("/api/books", params=params, headers=auth_headers)
        assert response.status_code == 200
        ids = [item["MaDauSach"] for item in response.json()["items"]]
        assert expected_id in ids


# ********************************************************************
# Purpose: Verify title and author filters are independent and combine with
#          AND when both are supplied.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_combines_independent_title_and_author_filters(api_client, auth_headers):
    response = api_client.get(
        "/api/books",
        params={"title": "world", "author": "haynes"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["MaDauSach"] == "DS-GBC315766"

    response = api_client.get(
        "/api/books",
        params={"title": "world", "author": "miller"},
        headers=auth_headers,
    )
    assert response.json()["items"][0]["MaDauSach"] == "DS-GBC397766"


# ---------------------------------------------------------------------------
# Availability counts and available_only (§5.1)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify availability counts come from the grouped copy query and
#          available_only excludes titles with no borrowable copies.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_exposes_copy_counts_and_available_only_filter(api_client, auth_headers):
    response = api_client.get(
        "/api/books", params={"title": "ky thuat"}, headers=auth_headers
    )
    item = response.json()["items"][0]
    assert item["total_copies"] == 2
    assert item["available_copies"] == 2

    response = api_client.get(
        "/api/books", params={"title": "co so du lieu"}, headers=auth_headers
    )
    unavailable = response.json()["items"][0]
    assert unavailable["MaDauSach"] == "DS-VN000002"
    assert unavailable["total_copies"] == 1
    assert unavailable["available_copies"] == 0

    response = api_client.get(
        "/api/books",
        params={"title": "co so du lieu", "available_only": True},
        headers=auth_headers,
    )
    assert response.json()["total"] == 0
    assert response.json()["items"] == []


# ********************************************************************
# Purpose: Verify a later page still carries counts for its own slice only and
#          page coordinates advance correctly.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_second_page_has_page_scoped_counts(api_client, auth_headers):
    response = api_client.get(
        "/api/books", params={"page": 2, "page_size": 5}, headers=auth_headers
    )
    payload = response.json()
    assert payload["page"] == 2
    assert payload["total_pages"] == 3
    assert len(payload["items"]) == 5
    for item in payload["items"]:
        assert item["total_copies"] >= 1
        assert 0 <= item["available_copies"] <= item["total_copies"]


# ********************************************************************
# Purpose: Verify the empty-result message driver: no matches yields an empty
#          envelope rather than an error.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_search_with_no_matches_returns_empty_items(api_client, auth_headers):
    response = api_client.get(
        "/api/books", params={"title": "khong ton tai"}, headers=auth_headers
    )
    payload = response.json()
    assert payload["total"] == 0
    assert payload["items"] == []
    assert payload["total_pages"] == 0


# ---------------------------------------------------------------------------
# Detail (SCR-02)
# ---------------------------------------------------------------------------


# ********************************************************************
# Purpose: Verify the detail endpoint returns full metadata and the physical
#          copies with barcode, shelf location and status.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_detail_lists_copies_with_shelf_and_status(api_client, auth_headers):
    response = api_client.get("/api/books/DS-GBC315766", headers=auth_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["BNB_ID"] == "GBC315766"
    assert payload["NhaXuatBan"] == "SAGE"
    assert payload["NamXuatBan"] == 2023
    assert payload["NgonNgu"] == "English"
    assert payload["GiaBia"] == 150000

    copies = payload["copies"]
    assert len(copies) == 2
    assert {copy["MaBanSao"] for copy in copies} == {
        "BS-GBC315766-01",
        "BS-GBC315766-02",
    }
    for copy in copies:
        assert set(("MaBanSao", "ViTriKe", "TinhTrang")).issubset(copy)
        assert copy["ViTriKe"]
    assert payload["total_copies"] == 2
    assert payload["available_copies"] == 1


# ********************************************************************
# Purpose: Verify an unknown title id returns a Vietnamese 404 error.
# Inputs: api_client: Seeded TestClient fixture.
#         auth_headers: Bearer-token header for the student account.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_detail_for_unknown_book_returns_vietnamese_404(api_client, auth_headers):
    response = api_client.get("/api/books/DS-KHONG-CO", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"]["message"] == "Không tìm thấy sách."


# ********************************************************************
# Purpose: Verify catalog search and detail both reject unauthenticated calls.
# Inputs: api_client: Seeded TestClient fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_book_routes_require_authentication(api_client):
    assert api_client.get("/api/books").status_code == 401
    assert api_client.get("/api/books/DS-GBC315766").status_code == 401
