"""SQLite engine, mandatory connection pragmas, session dependency and schema init."""

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from .config import DATABASE_URL

Base = declarative_base()


# ******************************************************************
# Purpose: Build a SQLite engine that enforces the four mandatory PRAGMAs on
#          every physical connection (foreign keys, WAL, busy timeout and
#          synchronous=NORMAL).
# Inputs: db_url: SQLAlchemy database URL; defaults to config.DATABASE_URL.
# Returns: A configured SQLAlchemy Engine with a "connect" event listener.
# Author: Sirinne
# last modified:
# ******************************************************************
def create_lms_engine(db_url: str = DATABASE_URL):
    engine = create_engine(
        db_url, connect_args={"check_same_thread": False}, future=True
    )

    # ******************************************************************
    # Purpose: Apply the mandatory SQLite PRAGMAs whenever a DBAPI connection
    #          is checked out, including connections created by bulk inserts.
    # Inputs: dbapi_connection: Raw sqlite3 connection being opened.
    #         connection_record: SQLAlchemy connection record (unused).
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ******************************************************************
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        for pragma in (
            "PRAGMA foreign_keys = ON",
            "PRAGMA journal_mode = WAL",
            "PRAGMA busy_timeout = 5000",
            "PRAGMA synchronous = NORMAL",
        ):
            cursor.execute(pragma)
        cursor.close()

    return engine


engine = create_lms_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# ******************************************************************
# Purpose: Yield a database session per request and always close it.
# Inputs: None.
# Returns: Generator yielding a SQLAlchemy Session.
# Author: Sirinne
# last modified:
# ******************************************************************
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ******************************************************************
# Purpose: Create all LMS tables on the target engine if they do not exist.
# Inputs: eng: Engine to initialize; defaults to the application engine.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def init_db(eng=None) -> None:
    Base.metadata.create_all(bind=eng or engine)
    _ensure_columns(eng or engine)


# ******************************************************************
# Purpose: Add columns that were introduced after a database file was already
#          created. create_all never alters an existing table, so without this an
#          older library.db would fail every query that touches the new columns.
# Inputs: eng: Engine whose ChiTietPhieuMuon table is inspected.
# Returns: None.
# Author: Sirinne
# last modified:
# ******************************************************************
def _ensure_columns(eng) -> None:
    # shortcut: hand-rolled additive migration instead of Alembic. It only adds
    # columns; switch to a real migration tool when a change must rename, drop or
    # backfill data.
    with eng.begin() as conn:
        existing = {
            row[1]
            for row in conn.exec_driver_sql(
                "PRAGMA table_info(ChiTietPhieuMuon)"
            ).fetchall()
        }
        if "NgayThanhToan" not in existing:
            conn.exec_driver_sql(
                "ALTER TABLE ChiTietPhieuMuon ADD COLUMN NgayThanhToan DATETIME"
            )
        if "MaTTThu" not in existing:
            conn.exec_driver_sql(
                "ALTER TABLE ChiTietPhieuMuon ADD COLUMN MaTTThu VARCHAR(30) "
                "REFERENCES ThuThu(MaTT)"
            )
        if "PhuongThuc" not in existing:
            conn.exec_driver_sql(
                "ALTER TABLE ChiTietPhieuMuon ADD COLUMN PhuongThuc VARCHAR(20)"
            )
