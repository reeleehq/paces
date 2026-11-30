"""Shared test helpers: the guard that keeps optional-tool tests from rotting.

``PACES_REQUIRE_PDF=1`` is set by the CI job that installs the PDF converter
(``.github/workflows/pdf.yml``). Under it, a missing converter or PDF reader is a
test *failure*, never a skip, so the card's PDF happy path cannot silently stop
being tested (issue #89).
"""

from __future__ import annotations

import importlib
import os
import shutil

import pytest

#: Environment flag: when set to a truthy value, PDF prerequisites must exist.
REQUIRE_PDF_ENV = "PACES_REQUIRE_PDF"


#: Environment: the print engine the PDF tests use (unset = pdfdol's default).
PDF_ENGINE_ENV = "PACES_PDF_ENGINE"


def pdf_engine() -> str | None:
    return os.environ.get(PDF_ENGINE_ENV) or None


def pdf_engine_available() -> bool:
    """Is the chosen print engine usable here?"""
    if pdf_engine() == "chromium":
        try:
            import playwright  # noqa: F401
        except ImportError:
            return False
        return True
    return shutil.which("wkhtmltopdf") is not None


def pdf_required() -> bool:
    return os.environ.get(REQUIRE_PDF_ENV, "").strip().lower() not in {"", "0", "false"}


def importorskip_pdf(module: str):
    """``pytest.importorskip`` that fails instead of skipping under the flag."""
    if pdf_required():
        return importlib.import_module(module)
    return pytest.importorskip(module)


def pytest_collection_modifyitems(config, items):
    """Under the flag, the chosen print engine must be usable: fail loudly."""
    if pdf_required() and not pdf_engine_available():
        raise pytest.UsageError(
            f"{REQUIRE_PDF_ENV} is set but the print engine "
            f"{pdf_engine() or 'wkhtmltopdf'!r} is not available"
        )
