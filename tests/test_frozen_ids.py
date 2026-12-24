"""Identifiers that outlive the repository's address.

Both are spelled as URLs under the repository's first owner, so a sweep that
updates links after a move would change them too. Neither is a link.
"""

from uuid import UUID

import pytest


def test_the_annotation_namespace_never_changes():
    """Every stored annotation id derives from it: another value would make a
    re-derivation add rows beside the ones a store already holds."""
    pytest.importorskip("lacing")
    from paces.evidence import PACES_NAMESPACE

    assert PACES_NAMESPACE == UUID("2e9b6bef-bc49-561f-9da8-da4bee150119")


def test_the_schema_id_keeps_its_published_host():
    from paces.schema import SCHEMA_ID

    assert SCHEMA_ID.startswith("https://thorwhalen.github.io/paces/schema/")
