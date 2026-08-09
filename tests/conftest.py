"""Test-wide isolation.

Session state now lives under the user's state directory rather than in the
project, so without this every test run would write into the real one.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_state_dir(tmp_path_factory, monkeypatch):
    root = tmp_path_factory.mktemp("lemonake-state")
    monkeypatch.setenv("LEMONAKE_STATE_DIR", str(root))
    return root
