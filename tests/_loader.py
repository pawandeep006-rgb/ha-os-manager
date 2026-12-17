"""Load pure OS Manager modules without executing the Home Assistant package init."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
from typing import Any

PACKAGE_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "os_manager"
)
PACKAGE_NAME = "os_manager_under_test"
_PURE_MODULES = ("const", "fan_math", "parsers", "scripts", "util")


def _load_package() -> types.ModuleType:
    if PACKAGE_NAME in sys.modules:
        return sys.modules[PACKAGE_NAME]
    package = types.ModuleType(PACKAGE_NAME)
    package.__path__ = [str(PACKAGE_DIR)]
    sys.modules[PACKAGE_NAME] = package
    for name in _PURE_MODULES:
        spec = importlib.util.spec_from_file_location(
            f"{PACKAGE_NAME}.{name}", PACKAGE_DIR / f"{name}.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return package


def load(name: str) -> Any:
    """Return one of the pure modules loaded under a synthetic package."""
    _load_package()
    return sys.modules[f"{PACKAGE_NAME}.{name}"]