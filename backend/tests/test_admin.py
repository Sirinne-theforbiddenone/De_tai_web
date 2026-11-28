"""Ticket 12 tests: admin-only account management and the audit-log surface.

Seams under test (public interfaces only):
  * /api/admin/students and /api/admin/staff -- Admin-only list/create/update.
  * GET /api/admin/logs -- paginated QuanLyKho view.
  * POST /api/loans -- a student locked by an admin is refused with A2_ACCOUNT_LOCKED.

The database is an isolated seeded SQLite engine injected through get_db, so
these tests exercise the real routers without touching the application DB.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.database import get_db, init_db
from app.main import app
from app.models.entities import QuanLyKho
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
#         email: Demo account email (SinhVien, ThuThu or Admin).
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
# Purpose: Verify every admin account and log route refuses a ThuThu with 403.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_thuthu_is_forbidden_from_all_admin_routes(api_client):
    client, _engine = api_client
    staff = auth_headers(client, "thuthu@library.edu.vn")
    requests = [
        ("get", "/api/admin/students", None),
        ("post", "/api/admin/students", {}),
        ("put", "/api/admin/students/SV001", {}),
        ("get", "/api/admin/staff", None),
        ("post", "/api/admin/staff", {}),
        ("put", "/api/admin/staff/TT001", {}),
        ("get", "/api/admin/logs", None),
        ("post", "/api/admin/jobs/run", None),
    ]
    for method, path, body in requests:
        response = (
            client.post(path, headers=staff, json=body)
            if method == "post"
            else client.put(path, headers=staff, json=body)
            if method == "put"
            else client.get(path, headers=staff)
        )
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "FORBIDDEN"


# ********************************************************************
# Purpose: Verify an admin can create a student with a working bcrypt password
#          and later update their card expiry, contact info and lock state.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_admin_creates_and_updates_student(api_client):
    client, _engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")

    created = client.post(
        "/api/admin/students",
        headers=admin,
        json={
            "ma_sv": "SV099",
            "ten_sv": "Nguyễn Văn Test",
            "email": "sv099@student.edu.vn",
            "sdt": "0900000999",
            "password": "matkhau123",
            "ngay_het_han_the": "2030-12-31",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["MaSV"] == "SV099"
    assert created.json()["is_active"] is True
    assert "password" not in created.json()
    login = client.post(
        "/api/auth/login",
        json={"email": "sv099@student.edu.vn", "password": "matkhau123"},
    )
    assert login.status_code == 200

    updated = client.put(
        "/api/admin/students/SV099",
        headers=admin,
        json={
            "ten_sv": "Nguyễn Văn Test 2",
            "sdt": "0911111222",
            "ngay_het_han_the": "2031-01-15",
            "is_active": False,
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["TenSV"] == "Nguyễn Văn Test 2"
    assert updated.json()["SDT"] == "0911111222"
    assert updated.json()["NgayHetHanThe"] == "2031-01-15"
    assert updated.json()["is_active"] is False

    listed = client.get("/api/admin/students", headers=admin)
    assert listed.status_code == 200
    assert any(item["MaSV"] == "SV099" for item in listed.json())


# ********************************************************************
# Purpose: Verify a locked student's next borrow request fails with the
#          A2_ACCOUNT_LOCKED code through the public student borrow route.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_locking_student_blocks_borrow(api_client):
    client, _engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")
    student = auth_headers(client, "sv01@student.edu.vn")

    locked = client.put(
        "/api/admin/students/SV001", headers=admin, json={"is_active": False}
    )
    assert locked.status_code == 200, locked.text

    borrow = client.post(
        "/api/loans", headers=student, json={"ma_dau_sach": "DS-GBC2M0828"}
    )
    assert borrow.status_code == 403
    assert borrow.json()["detail"]["code"] == "A2_ACCOUNT_LOCKED"


# ********************************************************************
# Purpose: Verify an admin can create a staff account and change its role,
#          shift, lock state and password through the staff routes.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_admin_creates_and_updates_staff(api_client):
    client, _engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")

    created = client.post(
        "/api/admin/staff",
        headers=admin,
        json={
            "ma_tt": "TT099",
            "ten_tt": "Thủ thư Test",
            "email": "tt099@library.edu.vn",
            "sdt": "0900999000",
            "ca_truc": "Sang",
            "vai_tro": "ThuThu",
            "password": "matkhau456",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["MaTT"] == "TT099"
    assert created.json()["VaiTro"] == "ThuThu"
    assert created.json()["CaTruc"] == "Sang"
    login = client.post(
        "/api/auth/login",
        json={"email": "tt099@library.edu.vn", "password": "matkhau456"},
    )
    assert login.status_code == 200

    updated = client.put(
        "/api/admin/staff/TT099",
        headers=admin,
        json={
            "vai_tro": "Admin",
            "ca_truc": "Full",
            "sdt": "0911222333",
            "is_active": False,
            "password": "matkhau789",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["VaiTro"] == "Admin"
    assert updated.json()["CaTruc"] == "Full"
    assert updated.json()["SDT"] == "0911222333"
    assert updated.json()["is_active"] is False

    old_login = client.post(
        "/api/auth/login",
        json={"email": "tt099@library.edu.vn", "password": "matkhau456"},
    )
    assert old_login.status_code == 401
    listed = client.get("/api/admin/staff", headers=admin)
    assert listed.status_code == 200
    assert any(item["MaTT"] == "TT099" for item in listed.json())


# ********************************************************************
# Purpose: Verify the audit-log endpoint returns QuanLyKho rows in stable
#          pages with accurate total and total_pages coordinates.
# Inputs: api_client: Seeded TestClient and engine fixture.
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
def test_admin_audit_logs_are_paginated(api_client):
    client, engine = api_client
    admin = auth_headers(client, "admin@library.edu.vn")
    with Session(engine) as session:
        session.execute(
            insert(QuanLyKho),
            [
                {
                    "LoaiThaoTac": "CapNhat",
                    "MaTT": "AD001",
                    "GhiChu": f"Nhật ký {index}",
                }
                for index in range(5)
            ],
        )
        session.commit()

    first = client.get("/api/admin/logs?page=1&page_size=2", headers=admin)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["total"] == 5
    assert body["total_pages"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["items"]) == 2
    assert body["items"][0]["GhiChu"] == "Nhật ký 4"

    last = client.get("/api/admin/logs?page=3&page_size=2", headers=admin)
    assert last.status_code == 200
    assert len(last.json()["items"]) == 1
    first_ids = {item["MaQuanLy"] for item in body["items"]}
    last_ids = {item["MaQuanLy"] for item in last.json()["items"]}
    assert first_ids.isdisjoint(last_ids)
