import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    return create_app({"DATABASE": str(tmp_path / "test.db"), "TESTING": True, "ANTHROPIC_API_KEY": ""})


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def today():
    return date(2026, 12, 15)
