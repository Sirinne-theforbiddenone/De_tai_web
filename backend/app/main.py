"""FastAPI application: CORS, lifespan with schema init and daily scheduler."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import CORS_ORIGINS
from .database import init_db
from .jobs.scheduler import shutdown_scheduler, start_scheduler
from .routers import admin, auth, books, loans, notifications, students


# ******************************************************************
# Purpose: Initialize the database and start the midnight jobs on startup, then
#          stop the scheduler on shutdown so no background thread is leaked.
# Inputs: app: FastAPI application being started.
# Returns: AsyncIterator yielding control to the running application.
# Author: Sirinne
# last modified:
# ******************************************************************
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    start_scheduler()
    try:
        yield
    finally:
        shutdown_scheduler()


app = FastAPI(title="Library Management System", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(books.router)
app.include_router(loans.router)
app.include_router(notifications.router)
app.include_router(admin.router)
app.include_router(students.router)


# ******************************************************************
# Purpose: Lightweight readiness probe for the API process.
# Inputs: None.
# Returns: Dictionary with a static OK status.
# Author: Sirinne
# last modified:
# ******************************************************************
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
