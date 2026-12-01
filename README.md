# Library Management System (LMS)

A full-stack library management system with three roles: Student (`SinhVien`),
Librarian (`ThuThu`) and Administrator (`Admin`). Students search the catalog,
request borrows and track loans; librarians handle approvals, counter handover,
returns and inventory; admins manage accounts and audit logs. The backend is a
FastAPI + SQLAlchemy application backed by SQLite; the frontend is a React/Vite
single-page app. See [spec.md](spec.md) for the full specification.

## Backend

```bash
cd backend
pip install -r requirements.txt
python seed.py --limit 1000   # initialize library.db (idempotent)
python -m pytest tests -q     # run the test suite
```

Run the API locally with `uvicorn app.main:app --reload` from `backend/`.

## Frontend

```bash
cd frontend
npm install
npm run build
```

Use `npm run dev` to start the development server.

## Demo accounts

All accounts use password `123456`.

| Email | Role |
| --- | --- |
| `sv01@student.edu.vn` | Student (valid card) |
| `sv02@student.edu.vn` | Student (expired card, overdue loan) |
| `sv03@student.edu.vn` | Student (valid card, overdue loan) |
| `thuthu@library.edu.vn` | Librarian |
| `admin@library.edu.vn` | Administrator |

## Load testing (Locust)

`backend/locustfile.py` models one logged-in student: login, paginated catalog
search (weight 5), book detail (2), `/api/loans/my` (2), notifications (1) and
`/api/auth/me` (1), with a 0.5–2 s think time. Demo accounts rotate so each
virtual user gets its own JWT session.

```bash
cd backend
python seed.py --limit 1000
uvicorn app.main:app --host 127.0.0.1 --port 8000

# In a second terminal:
locust -f locustfile.py --headless -u 300 -r 30 -t 30s \
  --host http://127.0.0.1:8000 --html locust-report.html
```

### Measured run (2026-11-28)

| Metric | Result |
| --- | --- |
| Target users | 300, reached after ~10 s and held until the end of the 30 s run |
| Completed requests | 252 (0 failures reported by Locust) |
| Aggregated average / p95 | 259 ms / 600 ms |
| Peak RPS | ~28.5 |
| `POST /api/auth/login` | 119 requests, avg 413 ms, p95 670 ms |
| `GET /api/books` | 75 requests, avg 144 ms, p95 530 ms |
| `GET /api/loans/my` | 22 requests, avg 100 ms, p95 250 ms |
| `GET /api/auth/me` | 18 requests, avg 95 ms, p95 410 ms |
| `GET /api/notifications/my` | 14 requests, avg 100 ms, p95 250 ms |
| `GET /api/books/{id}` | 4 requests, avg 25 ms, p95 70 ms |

The HTML report is saved as `backend/locust-report.html`. The 300-user target
was reached, but throughput was limited by two bottlenecks: 300 concurrent
bcrypt logins on a single uvicorn worker, and SQLAlchemy's default connection
pool (size 5 + overflow 10). The uvicorn log recorded `QueuePool` connection
timeout errors during/after shutdown, even though Locust saw no failed
responses. For a production deployment, run multiple workers, tune the pool,
and consider caching frequently-read catalog data.

## Security testing (pytest)

`backend/tests/test_security.py` adds 20 tests over the public HTTP API:

- anonymous, malformed, tampered and expired tokens are rejected;
- bad credentials never issue a token, and no password hash appears in login
  or profile responses;
- students cannot reach librarian/admin routes, and librarians cannot reach
  admin routes or delete books;
- anti-IDOR: a student cannot cancel another student's loan or mark another
  student's notification as read;
- SQL-looking search input is bound safely and oversized `page_size` is
  rejected with 422 before querying the database.

```bash
cd backend
python -m pytest tests/test_security.py -q   # 20 passed
```

# Cách chạy bằng docker:
Chạy các lệnh sau ở terminal thư mục gốc dự án:
docker compose up -d --build
docker compose ps
Sau đó truy cập http://0.0.0.0:8000 qua bất kì trình duyệt nào.
Lưu ý: Cách trên cần có docker.

# Cách chạy bằng uvicorn thuần:
Cài đủ thư viện trong requirements.txt
Terminal bash ở thư mục backend: uvicorn app.main:app --host 127.0.0.1 --port 8000
Terminal bash ở frontend: npm run dev
Log sẽ trả về 1 cái link ở port 8000 (hoặc là port khác không nhớ nữa). Truy cập link đó qua bất kì trình duyệt nào là được.
Ở đoạn giữa README có cấp vài tài khoản test để chạy thử, mật khẩu là 123456.