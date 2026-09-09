import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.build_snapshot import load_config, load_roster  # noqa: E402

TODAY = dt.date(2026, 9, 3)


@pytest.fixture(scope="session")
def today() -> dt.date:
    return TODAY


@pytest.fixture(scope="session")
def roster() -> dict:
    return load_roster(ROOT / "data" / "sample_roster.json")


@pytest.fixture(scope="session")
def config_a() -> dict:
    return load_config(ROOT / "config" / "venue-a.yaml")


@pytest.fixture(scope="session")
def config_b() -> dict:
    return load_config(ROOT / "config" / "venue-b.yaml")
