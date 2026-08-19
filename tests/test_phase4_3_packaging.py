"""Phase 4.3: packaging metadata smoke tests (no behavior change)."""

from __future__ import annotations

from pathlib import Path

import uab


def test_version_present():
    assert hasattr(uab, "__version__")
    assert uab.__version__


def test_package_import_surface():
    from uab.server import create_app
    from uab.browser.managed import ManagedBrowserMode
    from uab.browser.existing import ExistingBrowserMode
    assert create_app is not None
    assert ManagedBrowserMode is not None
    assert ExistingBrowserMode is not None


def test_default_config_ships():
    root = Path(__file__).resolve().parents[1]
    assert (root / "config" / "default.yaml").is_file()


def test_dockerfile_exists():
    root = Path(__file__).resolve().parents[1]
    assert (root / "Dockerfile").is_file()
    assert (root / "docs" / "PACKAGING.md").is_file()
