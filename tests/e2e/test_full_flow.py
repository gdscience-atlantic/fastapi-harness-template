"""End-to-end test: CSV upload → training → prediction batch → SHAP results.

Runs against real Docker services (PostgreSQL + Redis + Celery worker).
Skip gracefully if the API is not reachable.

Run with:
    docker compose up --build -d
    uv run pytest tests/e2e/ -v -s
"""

from __future__ import annotations

import os
import time

import httpx
import pytest

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_BASE_URL = os.getenv("E2E_BASE_URL", "http://localhost:8000/api/v1")
_HEALTH_URL = os.getenv("E2E_HEALTH_URL", "http://localhost:8000/health")
_ADMIN_EMAIL = os.getenv("E2E_ADMIN_EMAIL", "admin@e2e.test")
_ADMIN_PASSWORD = os.getenv("E2E_ADMIN_PASSWORD", "AdminPass123!")
_ANALYST_EMAIL = os.getenv("E2E_ANALYST_EMAIL", "analyst@e2e.test")
_ANALYST_PASSWORD = os.getenv("E2E_ANALYST_PASSWORD", "AnalystPass123!")
_CSV_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "gdc_customer_billing_sample.csv"
)
_POLL_INTERVAL = int(os.getenv("E2E_POLL_INTERVAL", "5"))
_TRAIN_TIMEOUT = int(os.getenv("E2E_TRAIN_TIMEOUT", "300"))
_SCORE_TIMEOUT = int(os.getenv("E2E_SCORE_TIMEOUT", "120"))

# 100 unique customer IDs verified to exist in data/gdc_customer_billing_sample.csv
_CUSTOMER_IDS_100 = [
    "33324",
    "72830",
    "27991",
    "45781",
    "76903",
    "11251",
    "92440",
    "23313",
    "30668",
    "86445",
    "12156",
    "16112",
    "80053",
    "64532",
    "22620",
    "19552",
    "84218",
    "80226",
    "11311",
    "62299",
    "10477",
    "87180",
    "62270",
    "91496",
    "73464",
    "80445",
    "17604",
    "95394",
    "18183",
    "66503",
    "77205",
    "98217",
    "93822",
    "17893",
    "30107",
    "62142",
    "82370",
    "81610",
    "19696",
    "28211",
    "44905",
    "69835",
    "94664",
    "99312",
    "18406",
    "65966",
    "97242",
    "93407",
    "41906",
    "68485",
    "40027",
    "15229",
    "38433",
    "46574",
    "54117",
    "37895",
    "32165",
    "45234",
    "76302",
    "77210",
    "19771",
    "69571",
    "33502",
    "18750",
    "40085",
    "57669",
    "27517",
    "17278",
    "71263",
    "93989",
    "27979",
    "37355",
    "35021",
    "54800",
    "60804",
    "17594",
    "54605",
    "59190",
    "92233",
    "98203",
    "57826",
    "50231",
    "10492",
    "51301",
    "56439",
    "13749",
    "78086",
    "72708",
    "88165",
    "67560",
    "83490",
    "22630",
    "24491",
    "94312",
    "55326",
    "95725",
    "61966",
    "18254",
    "95838",
    "52398",
]
_INVENTED_CUSTOMER_ID = "INVENTED_CUSTOMER_DOES_NOT_EXIST_9999"


# ---------------------------------------------------------------------------
# Skip if API is not running
# ---------------------------------------------------------------------------


def _api_is_up() -> bool:
    try:
        resp = httpx.get(_HEALTH_URL, timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _api_is_up(),
    reason="API not reachable — run 'docker compose up --build -d' first",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _login(client: httpx.Client, email: str, password: str) -> str:
    resp = client.post(f"{_BASE_URL}/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed: {resp.text}"
    return resp.json()["access_token"]


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _poll_until(
    client: httpx.Client,
    url: str,
    headers: dict,
    completed_status: str,
    timeout: int,
    status_field: str = "status",
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(url, headers=headers)
        assert resp.status_code == 200, f"Polling failed: {resp.text}"
        body = resp.json()
        status = body[status_field]
        if status == completed_status:
            return body
        if status == "failed":
            pytest.fail(f"Task failed: {body}")
        time.sleep(_POLL_INTERVAL)
    pytest.fail(f"Timeout ({timeout}s) waiting for {completed_status} at {url}")


# ---------------------------------------------------------------------------
# E2E: full flow
# ---------------------------------------------------------------------------


def _create_users_via_db() -> None:
    """Create admin+analyst users directly in DB if they don't already exist.

    Uses sync SQLAlchemy to avoid asyncio complexity in a sync test setup.
    DATABASE_URL is read from the environment.
    """
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url:
        return

    # Convert asyncpg URL to psycopg2 for sync access
    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    try:
        import sqlalchemy as sa
        from sqlalchemy.pool import NullPool
        from src.auth.constants import Role
        from src.auth.security import hash_password

        engine = sa.create_engine(sync_url, poolclass=NullPool)
        with engine.connect() as conn:
            for email, password, role in [
                (_ADMIN_EMAIL, _ADMIN_PASSWORD, Role.ADMIN),
                (_ANALYST_EMAIL, _ANALYST_PASSWORD, Role.ANALYST),
            ]:
                existing = conn.execute(
                    sa.text('SELECT id FROM "user" WHERE email = :email'),
                    {"email": email},
                ).fetchone()
                if existing is None:
                    conn.execute(
                        sa.text(
                            'INSERT INTO "user" (email, hashed_password, role, is_active) '
                            "VALUES (:email, :pwd, :role, TRUE)"
                        ),
                        {"email": email, "pwd": hash_password(password), "role": role},
                    )
            conn.commit()
        engine.dispose()
    except Exception as exc:
        pytest.skip(f"Cannot create e2e users: {exc}")


class TestFullFlow:
    def test_csv_upload_train_predict(self) -> None:
        _create_users_via_db()

        with httpx.Client(timeout=60) as client:
            # Step 1: Admin login
            admin_token = _login(client, _ADMIN_EMAIL, _ADMIN_PASSWORD)
            admin_hdrs = _auth_headers(admin_token)

            # Step 2: Upload CSV
            with open(_CSV_PATH, "rb") as f:
                resp = client.post(
                    f"{_BASE_URL}/data/uploads",
                    files={"file": ("gdc_customer_billing_sample.csv", f, "text/csv")},
                    headers=admin_hdrs,
                )
            assert resp.status_code == 200, f"Upload failed: {resp.text}"
            upload_body = resp.json()
            assert upload_body["accepted"] >= 1100, f"Expected >=1100 accepted rows: {upload_body}"

            # Step 3: Start training
            resp = client.post(f"{_BASE_URL}/training/jobs", headers=admin_hdrs)
            assert resp.status_code == 202, f"Training start failed: {resp.text}"
            job_id = resp.json()["job_id"]

            # Step 3b: Poll until completed
            job_status = _poll_until(
                client,
                f"{_BASE_URL}/training/jobs/{job_id}",
                admin_hdrs,
                completed_status="completed",
                timeout=_TRAIN_TIMEOUT,
            )
            assert job_status["trained_model_version"] is not None

            # Step 4: Create prediction batch (100 known + 1 invented)
            batch_ids = [*_CUSTOMER_IDS_100[:99], _INVENTED_CUSTOMER_ID]
            resp = client.post(
                f"{_BASE_URL}/predictions/batches",
                json={"customer_ids": batch_ids},
                headers=admin_hdrs,
            )
            assert resp.status_code == 202, f"Batch creation failed: {resp.text}"
            batch_id = resp.json()["batch_id"]

            # Step 5: Poll until batch is completed
            _poll_until(
                client,
                f"{_BASE_URL}/predictions/batches/{batch_id}",
                admin_hdrs,
                completed_status="completed",
                timeout=_SCORE_TIMEOUT,
            )

            # Step 6: Fetch results
            resp = client.get(
                f"{_BASE_URL}/predictions/batches/{batch_id}/results",
                params={"per_page": 200},
                headers=admin_hdrs,
            )
            assert resp.status_code == 200, f"Results failed: {resp.text}"
            results_body = resp.json()
            assert results_body["total"] == 100
            items = results_body["items"]
            assert len(items) == 100

            # Step 6a: Verify scored items (all 99 real customer_ids must be scored)
            scored = [i for i in items if i["status"] == "scored"]
            assert len(scored) >= 99, f"Expected >=99 scored items, got {len(scored)}"
            for item in scored:
                prob = item["default_probability"]
                assert prob is not None
                assert 0.0 <= float(prob) <= 1.0, f"Probability out of range: {prob}"
                assert item["recommendation"] in ("approve", "reject")
                contribs = item["top_contributions"]
                assert len(contribs) >= 3, f"Expected >= 3 SHAP contributions: {contribs}"
                for c in contribs:
                    assert c["direction"] in ("increases_risk", "decreases_risk")

            # Step 7: Verify invented customer has no_history
            invented = next((i for i in items if i["customer_id"] == _INVENTED_CUSTOMER_ID), None)
            assert invented is not None, "Invented customer_id not found in results"
            assert invented["status"] == "no_history"
            assert invented["recommendation"] is None
            assert invented["default_probability"] is None

            # Step 8: Analyst auth — can read own batch, cannot read admin's
            analyst_token = _login(client, _ANALYST_EMAIL, _ANALYST_PASSWORD)
            analyst_hdrs = _auth_headers(analyst_token)

            # Analyst batch
            resp = client.post(
                f"{_BASE_URL}/predictions/batches",
                json={"customer_ids": [_CUSTOMER_IDS_100[0]]},
                headers=analyst_hdrs,
            )
            assert resp.status_code == 202
            analyst_batch_id = resp.json()["batch_id"]

            # Analyst can read own batch
            resp = client.get(
                f"{_BASE_URL}/predictions/batches/{analyst_batch_id}",
                headers=analyst_hdrs,
            )
            assert resp.status_code == 200

            # Analyst cannot read admin's batch
            resp = client.get(
                f"{_BASE_URL}/predictions/batches/{batch_id}",
                headers=analyst_hdrs,
            )
            assert resp.status_code == 403
            assert resp.json()["code"] == "BATCH_NOT_OWNED"
