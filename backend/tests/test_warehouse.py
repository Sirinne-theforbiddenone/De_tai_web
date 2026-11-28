"""Ticket 10 tests: warehouse book/copy CRUD, audit log and inventory report.

Seams under test (public interfaces only):
  * POST/PUT/DELETE /api/books/... -- role enforcement, state guards and audit rows.
  * GET /api/books/inventory/report -- aggregated stock summary shape.
  * GET /api/books/inventory/items -- paginated, searchable warehouse table.

The database is an isolated seeded SQLite engine injected through get_db, so
these tests exercise the real routers without touching the application DB.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import (
    BanSaoSach,
    ChiTietPhieuMuon,
    DauSach,
    PhieuMuon,
    QuanLyKho,
)
from seed import seed_database

from test_business_logic import make_test_engine


# ********************************************************************
# Purpose: Build a TestClient whose requests run against a freshly seeded
#          temporary SQLite database, then restore global overrides.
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
#         email: Demo account email (ThuThu or Admin).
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
# Purpose: Verify ThuThu is forbidden from deleting a book while Admin succeeds
#          and the deletion is recorded in QuanLyKho.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_thuthu_cannot_delete_book_admin_can(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")
    admin = auth_headers(client, "admin@library.edu.vn")

    denied = client.delete("/api/books/DS-GBC2M0828", headers=staff)
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "FORBIDDEN"

    allowed = client.delete("/api/books/DS-GBC2M0828", headers=admin)
    assert allowed.status_code == 200

    with Session(engine) as session:
        assert session.get(DauSach, "DS-GBC2M0828") is None
        log = session.scalar(
            select(QuanLyKho).where(QuanLyKho.LoaiThaoTac == "Xoa")
        )
        assert log is not None
        assert "DS-GBC2M0828" in log.GhiChu


# ********************************************************************
# Purpose: Verify ThuThu is also forbidden from deleting a single copy.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_thuthu_cannot_delete_copy(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    response = client.delete("/api/books/copies/BS-VN000001-01", headers=staff)
    assert response.status_code == 403

    with Session(engine) as session:
        assert session.get(BanSaoSach, "BS-VN000001-01") is not None


# ********************************************************************
# Purpose: Verify a book with a borrowed copy cannot be deleted, even by Admin.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_delete_book_blocked_when_copy_is_borrowed(api_client):
    client, engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")

    response = client.delete("/api/books/DS-GBC315766", headers=admin)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "DELETE_BLOCKED"

    with Session(engine) as session:
        assert session.get(DauSach, "DS-GBC315766") is not None


# ********************************************************************
# Purpose: Verify a copy referenced by an unpaid fine cannot be deleted.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_delete_copy_blocked_by_unpaid_loan(api_client):
    client, engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")
    copy_id = "BS-GBC2M0828-01"

    with Session(engine) as session:
        session.add(
            PhieuMuon(
                MaPhieu="PM-TEST-UNPAID",
                MaSV="SV001",
                MaTT="TT001",
                TrangThai="DaTraHet",
            )
        )
        session.flush()
        session.add(
            ChiTietPhieuMuon(
                MaPhieu="PM-TEST-UNPAID",
                MaBanSao=copy_id,
                TrangThaiTra="DaTra",
                TrangThaiPhat="ChuaThanhToan",
                TienPhat=10000,
            )
        )
        session.commit()

    response = client.delete(f"/api/books/copies/{copy_id}", headers=admin)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "DELETE_BLOCKED"

    with Session(engine) as session:
        assert session.get(BanSaoSach, copy_id) is not None


# ********************************************************************
# Purpose: Verify book creation derives its id, search columns and audit rows.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_create_book_generates_copies_and_audit_rows(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    response = client.post(
        "/api/books",
        headers=staff,
        json={
            "bnb_id": "TEST000001",
            "ten_sach": "Kỹ Thuật Mới",
            "ten_tac_gia": "Nguyễn Văn Mới",
            "nam_xuat_ban": 2025,
            "so_luong_ban_sao": 2,
            "vi_tri_ke": "A1-01",
        },
    )
    assert response.status_code in (200, 201)
    assert response.json()["MaDauSach"] == "DS-TEST000001"

    with Session(engine) as session:
        book = session.get(DauSach, "DS-TEST000001")
        assert book.TenSach_norm == "ky thuat moi"
        assert book.TenSach_abbr == "ktm"
        assert book.TenTacGia_norm == "nguyen van moi"
        assert book.TenTacGia_abbr == "nvm"
        copies = session.scalars(
            select(BanSaoSach).where(BanSaoSach.MaDauSach == book.MaDauSach)
        ).all()
        assert {copy.MaBanSao for copy in copies} == {
            "BS-TEST000001-01",
            "BS-TEST000001-02",
        }
        assert all(copy.ViTriKe == "A1-01" for copy in copies)
        logs = session.scalars(
            select(QuanLyKho).where(QuanLyKho.LoaiThaoTac == "NhapMoi")
        ).all()
        assert any("DS-TEST000001" in (log.GhiChu or "") for log in logs)
        assert any(log.MaBanSao == "BS-TEST000001-01" for log in logs)


# ********************************************************************
# Purpose: Verify editing a title recomputes normalized/abbreviated columns and
#          writes a CapNhat audit row.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_update_book_recomputes_search_fields_and_audits(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    response = client.put(
        "/api/books/DS-VN000001",
        headers=staff,
        json={"ten_sach": "Cơ Sở Dữ Liệu Mới", "ten_tac_gia": "Trần Mới"},
    )
    assert response.status_code == 200

    with Session(engine) as session:
        book = session.get(DauSach, "DS-VN000001")
        assert book.TenSach_norm == "co so du lieu moi"
        assert book.TenSach_abbr == "csdlm"
        assert book.TenTacGia_norm == "tran moi"
        assert book.TenTacGia_abbr == "tm"
        log = session.scalar(
            select(QuanLyKho).where(QuanLyKho.LoaiThaoTac == "CapNhat")
        )
        assert log is not None
        assert "DS-VN000001" in log.GhiChu


# ********************************************************************
# Purpose: Verify adding and maintaining a copy writes the correct audit action
#          and that shelf/status updates are persisted.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_add_and_update_copy_writes_audit_rows(api_client):
    client, engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    created = client.post(
        "/api/books/DS-VN000001/copies",
        headers=staff,
        json={"vi_tri_ke": "B2-05", "tinh_trang": "BaoTri"},
    )
    assert created.status_code in (200, 201)
    copy_id = created.json()["MaBanSao"]

    updated = client.put(
        f"/api/books/copies/{copy_id}",
        headers=staff,
        json={"vi_tri_ke": "C3-01", "tinh_trang": "CoTheMuon"},
    )
    assert updated.status_code == 200
    assert updated.json()["ViTriKe"] == "C3-01"
    assert updated.json()["TinhTrang"] == "CoTheMuon"

    with Session(engine) as session:
        assert session.get(BanSaoSach, copy_id).ViTriKe == "C3-01"
        maintenance = session.scalar(
            select(QuanLyKho).where(
                QuanLyKho.LoaiThaoTac == "BaoTri", QuanLyKho.MaBanSao == copy_id
            )
        )
        assert maintenance is not None
        assert "C3-01" in maintenance.GhiChu


# ********************************************************************
# Purpose: Verify the inventory report aggregates every copy by status and shelf.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_inventory_report_aggregates_status_and_shelf(api_client):
    client, _engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")

    response = client.get("/api/books/inventory/report", headers=staff)
    assert response.status_code == 200
    report = response.json()
    assert report["total_titles"] == 12
    assert report["total_copies"] == 23
    assert sum(report["by_status"].values()) == 23
    assert sum(report["by_shelf"].values()) == 23
    assert report["by_status"]["DangMuon"] == 2
    assert report["by_status"]["BaoTri"] == 1


# ********************************************************************
# Purpose: Verify the warehouse table is paginated and searches accented text
#          and abbreviations through the same normalized columns.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_inventory_items_are_paginated_and_searchable(api_client):
    client, _engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")

    first_page = client.get(
        "/api/books/inventory/items?page=1&page_size=5", headers=admin
    ).json()
    assert first_page["total"] == 12
    assert first_page["page"] == 1
    assert first_page["page_size"] == 5
    assert first_page["total_pages"] == 3
    assert len(first_page["items"]) == 5
    assert first_page["items"][0]["copies"]

    by_text = client.get(
        "/api/books/inventory/items?search=ky thuat", headers=admin
    ).json()
    assert by_text["total"] == 1
    assert by_text["items"][0]["TenSach"] == "Kỹ Thuật Lập Trình"

    by_abbr = client.get(
        "/api/books/inventory/items?search=ktlt", headers=admin
    ).json()
    assert by_abbr["total"] == 1


# ********************************************************************
# Purpose: Verify delete endpoints refuse unauthenticated callers.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_delete_endpoints_require_authentication(api_client):
    client, _engine = api_client
    assert client.delete("/api/books/DS-VN000001").status_code == 401
    assert client.delete("/api/books/copies/BS-VN000001-01").status_code == 401
