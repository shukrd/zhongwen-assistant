"""Lightweight check: PWA manifest exists and is linked (no browser e2e)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"


def test_manifest_file_exists() -> None:
    path = WEB / "public" / "manifest.webmanifest"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert '"name"' in text
    assert "icon-192.png" in text
    assert "icon-512.png" in text
    # Online-only: no service worker registration implied by this file.
    assert "serviceworker" not in text.casefold()


def test_index_links_manifest() -> None:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'rel="manifest"' in html
    assert "manifest.webmanifest" in html


def test_icon_files_exist() -> None:
    assert (WEB / "public" / "icon-192.png").is_file()
    assert (WEB / "public" / "icon-512.png").is_file()
