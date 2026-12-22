import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The main suite checks exact numbers of the generated demo sample; test_real_data.py switches to Parquet.
os.environ["DATA_SOURCE"] = "demo"

from app import create_app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    return create_app().test_client()
