"""Shared test setup: every test runs against a throwaway data folder, never the real `data/`.

DATA_DIR is read when `app.config` is imported, so it is set here, before any test module imports the app. Nothing
in the suite calls Claude, the network, HyperFrames or a browser: those parts are replaced with fakes.
"""
import os
import shutil
import tempfile
from pathlib import Path

import pytest

_DATA = Path(tempfile.mkdtemp(prefix="autoclip-tests-"))
os.environ["DATA_DIR"] = str(_DATA)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def _data_dir():
    from app import db

    db.init()
    yield _DATA
    shutil.rmtree(_DATA, ignore_errors=True)


@pytest.fixture
def motion_project(tmp_path) -> Path:
    """A copy of a small Claude Motion (HyperFrames) project: 1080×1920, two scenes, captions, a slide transition."""
    root = tmp_path / "motion"
    shutil.copytree(FIXTURES / "motion", root)
    return root
