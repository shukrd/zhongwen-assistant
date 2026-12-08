"""DATA_DIR from env (Amvera /data) without touching default layout."""

from __future__ import annotations

import os

from app import db


def test_data_dir_from_zh_data_dir_env(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ZH_DATA_DIR", str(tmp_path / "persist"))
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert db.resolve_data_dir() == tmp_path / "persist"