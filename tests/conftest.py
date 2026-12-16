"""Pytest isolation harness for Medilo Test Kit.

Ensures:
1. All SQLite reads/writes go to a temporary test DB (never polluting .session_store.db).
2. Uploads go to a temporary folder.
3. In-memory rate-limit buckets and report contexts do not leak between tests.
"""

import pytest

import app as medilo_app
from config import Config
import utils.auth_helper as auth_helper
import utils.session_store as session_store


def pytest_addoption(parser):
    parser.addoption(
        "--live-cloud",
        action="store_true",
        default=False,
        help="Allow optional live cloud API smoke assertions when keys exist.",
    )


@pytest.fixture(scope="session", autouse=True)
def _isolated_test_environment(tmp_path_factory):
    test_root = tmp_path_factory.mktemp("medilo_test_env")
    test_db = str(test_root / "test_session_store.db")
    test_uploads = str(test_root / "uploads")

    orig_ss_db = session_store.DB_PATH
    orig_auth_db = auth_helper.DB_PATH
    orig_cfg_db = Config.DB_PATH
    orig_upload_dir = Config.UPLOAD_FOLDER

    session_store.DB_PATH = test_db
    auth_helper.DB_PATH = test_db
    Config.DB_PATH = test_db
    Config.UPLOAD_FOLDER = test_uploads
    session_store.init_db()

    yield

    session_store.DB_PATH = orig_ss_db
    auth_helper.DB_PATH = orig_auth_db
    Config.DB_PATH = orig_cfg_db
    Config.UPLOAD_FOLDER = orig_upload_dir


@pytest.fixture(autouse=True)
def _reset_in_memory_state():
    with medilo_app.RATE_LIMIT_LOCK:
        medilo_app.RATE_LIMIT_STATE["report_asks"].clear()
        medilo_app.RATE_LIMIT_STATE["global_asks"].clear()
        medilo_app.RATE_LIMIT_STATE["uploads"].clear()
        medilo_app.RATE_LIMIT_STATE["voice"].clear()
    medilo_app.REPORT_CONTEXTS.clear()
    yield
    medilo_app.REPORT_CONTEXTS.clear()
