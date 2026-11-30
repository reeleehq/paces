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


def pdf_required() -> bool:
    return os.environ.get(REQUIRE_PDF_ENV, "").strip().lower() not in {"", "0", "false"}


def importorskip_pdf(module: str):
    """``pytest.importorskip`` that fails instead of skipping under the flag."""
    if pdf_required():
        return importlib.import_module(module)
    return pytest.importorskip(module)


def pytest_collection_modifyitems(config, items):
    """Under the flag, the wkhtmltopdf program must be on PATH: fail loudly."""
    if pdf_required() and shutil.which("wkhtmltopdf") is None:
        raise pytest.UsageError(
            f"{REQUIRE_PDF_ENV} is set but the wkhtmltopdf program is not on PATH"
        )
