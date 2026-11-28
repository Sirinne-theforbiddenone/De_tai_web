"""Locust load-test scenarios for the LMS backend.

Goal: simulate 300 students reading data at the same time (login, catalog
search, book detail, loan history and notifications). Every HTTP request uses
the same public API as the frontend, so the result reflects real pressure on
FastAPI + SQLite. This file does NOT change application logic.

Run (from the backend directory, after seeding and starting uvicorn):
    locust -f locustfile.py --headless -u 300 -r 30 -t 30s \
        --host http://127.0.0.1:8000 --html locust-report.html
"""

import itertools

from locust import HttpUser, between, task


# ********************************************************************
# Purpose: Cycle demo student accounts so the load is spread across distinct
#          JWT sessions, matching how 300 real students would log in.
# Inputs: None.
# Returns: Infinite iterator of demo student email addresses.
# Author: Sirinne
# last modified:
# ********************************************************************
def demo_student_emails():
    return itertools.cycle(
        [
            "sv01@student.edu.vn",
            "sv02@student.edu.vn",
            "sv03@student.edu.vn",
        ]
    )


# Shared iterator for every virtual user spawned in this Locust process.
STUDENT_ACCOUNTS = demo_student_emails()


# ********************************************************************
# Purpose: Model one logged-in student browsing the catalog and their loans.
# Inputs: None (Locust supplies the host and runtime configuration).
# Returns: None.
# Author: Sirinne
# last modified:
# ********************************************************************
class StudentUser(HttpUser):
    # Random 0.5-2s pause between requests avoids a robotic access pattern.
    wait_time = between(0.5, 2)

    # ********************************************************************
    # Purpose: Log in once per virtual user and cache the bearer token plus a
    #          known book id for the detail scenario.
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    def on_start(self):
        self.book_id = None
        email = next(STUDENT_ACCOUNTS)
        response = self.client.post(
            "/api/auth/login", json={"email": email, "password": "123456"}
        )
        if response.status_code == 200:
            token = response.json().get("access_token")
            if token:
                # Locust's client is a requests.Session, so this header is
                # reused by every later task of the same virtual user.
                self.client.headers.update({"Authorization": f"Bearer {token}"})

    # ********************************************************************
    # Purpose: Exercise the paginated, accent-insensitive book search -- the
    #          heaviest read path because it runs two filters in SQLite.
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @task(5)
    def search_books(self):
        response = self.client.get(
            "/api/books",
            params={"title": "", "author": "", "page": 1, "page_size": 20},
        )
        if response.status_code == 200:
            items = response.json().get("items", [])
            if items:
                # Cache a real title id so the detail task never guesses a code.
                self.book_id = items[0].get("MaDauSach")

    # ********************************************************************
    # Purpose: Exercise the book-detail read (metadata + physical copies).
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @task(2)
    def book_detail(self):
        if not self.book_id:
            return
        self.client.get(f"/api/books/{self.book_id}")

    # ********************************************************************
    # Purpose: Exercise the JWT-scoped "my loans" endpoint (active + history).
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @task(2)
    def my_loans(self):
        self.client.get("/api/loans/my")

    # ********************************************************************
    # Purpose: Exercise the unread-notification inbox used by the navbar bell.
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @task(1)
    def notifications(self):
        self.client.get("/api/notifications/my")

    # ********************************************************************
    # Purpose: Exercise the cheap authenticated profile lookup on every user.
    # Inputs: None.
    # Returns: None.
    # Author: Sirinne
    # last modified:
    # ********************************************************************
    @task(1)
    def me(self):
        self.client.get("/api/auth/me")
