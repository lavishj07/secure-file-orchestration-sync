from __future__ import annotations

import pytest

from shared.utils.paths import PathValidationError, canonicalize_logical_path, sanitize_filename


def test_canonicalize_root():
    assert canonicalize_logical_path("/") == "/"
    assert canonicalize_logical_path("docs/a") == "/docs/a"


def test_rejects_traversal():
    with pytest.raises(PathValidationError):
        canonicalize_logical_path("/foo/../../etc/passwd")
    with pytest.raises(PathValidationError):
        sanitize_filename("..")
    with pytest.raises(PathValidationError):
        sanitize_filename("a/b")
