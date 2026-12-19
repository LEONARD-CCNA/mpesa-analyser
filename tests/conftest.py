import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from factory import CURRENT, OLDER, render, story  # noqa: E402

PASSWORD = "40213377"


@pytest.fixture(scope="session")
def truth():
    return story(7)


@pytest.fixture(scope="session")
def statements(tmp_path_factory, truth):
    d = tmp_path_factory.mktemp("statements")
    return {
        "current": render(truth, d / "current.pdf", CURRENT, password=PASSWORD),
        "older": render(truth, d / "older.pdf", OLDER),
    }
