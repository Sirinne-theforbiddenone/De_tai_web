"""Centralized configuration for the LMS backend.

All tunable business rules, file paths and environment variables live here so
services and routers never hard-code policy values (spec §2.4).
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# Paths and connection settings
DATABASE_URL: str = os.getenv(
    "DATABASE_URL", f"sqlite:///{BACKEND_DIR.joinpath('library.db').as_posix()}"
)
DATASET_CSV_PATH: Path = PROJECT_ROOT / "data" / "large_data" / "Dataset Books.csv"

# Ingestion defaults
DEFAULT_COVER_PRICE: int = 150000
DEFAULT_COPIES_PER_BOOK: int = 2
SEED_CHUNK_SIZE: int = 2000

# Loan rules
MAX_ACTIVE_LOANS: int = 3
DEFAULT_LOAN_DAYS: int = 14
OVERDUE_FINE_PER_DAY: int = 5000
DAMAGED_FEE_RATE: float = 0.5
LOST_FEE_RATE: float = 1.0
HISTORY_RETENTION_DAYS: int = 90
ESCALATION_OVERDUE_DAYS: int = 30
# Card management
CARD_VALID_DAYS: int = 365
PAYMENT_HISTORY_DAYS: int = 15

# Pagination and JWT
DEFAULT_PAGE_SIZE: int = 20
MAX_PAGE_SIZE: int = 100
JWT_EXPIRE_MINUTES: int = 480
JWT_SECRET: str = os.getenv(
    "JWT_SECRET", "lms-development-secret-replace-in-production-12345"
)
JWT_ALGORITHM: str = "HS256"

# Frontend origins allowed by CORS
CORS_ORIGINS: list[str] = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
