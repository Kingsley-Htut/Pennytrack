"""Check that the web dependencies are installed and importable."""

import importlib

import pytest


@pytest.mark.parametrize("module", ["flask", "flask_wtf", "waitress"])
def test_web_dependency_is_importable(module: str) -> None:
    assert importlib.import_module(module) is not None
