import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mediamgr.config import Settings  # noqa: E402
from mediamgr.service import Service  # noqa: E402


@pytest.fixture(scope="session")
def media_template(tmp_path_factory):
    """Generate the shared fake library once; each test gets its own copy."""
    root = tmp_path_factory.mktemp("template") / "tm"
    subprocess.run([sys.executable, str(ROOT / "tools/gen_test_media.py"), str(root), "--scale", "0.01"], check=True,
                   capture_output=True)
    subprocess.run([sys.executable, str(ROOT / "tools/catalog_from_expected.py"), str(root / "expected.json"),
                    str(root / "catalog.json")], check=True, capture_output=True)
    return root


@pytest.fixture
def media(media_template, tmp_path):
    dst = tmp_path / "tm"
    shutil.copytree(media_template, dst)
    return dst


@pytest.fixture
def expected(media):
    return json.loads((media / "expected.json").read_text(encoding="utf-8"))["files"]


@pytest.fixture
def service(media, tmp_path, monkeypatch):
    monkeypatch.setenv("MM_FAKE_CATALOG", str(media / "catalog.json"))
    s = Settings(source_dirs=[str(media / "source")], movies_dir=str(media / "destination/Movies"),
                 tv_dir=str(media / "destination/TV Shows"), config_dir=str(tmp_path / "config"), provider="fake")
    return Service(s)
