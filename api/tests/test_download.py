"""Tests for validation/download.py (importable through pytest.ini's pythonpath).
No network: every "download" reads a local file through a file:// URL, which urllib handles like any other URL."""

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path

import download as dl
import pytest

NOW = datetime(2026, 12, 10, 22, 0, 0, tzinfo=UTC)


def file_url(path: Path) -> str:
    return path.resolve().as_uri()


def write_sources(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "filename", "url", "group"])
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def remote(tmp_path):
    """Two 'remote' files standing in for a court website."""
    site = tmp_path / "site"
    site.mkdir()
    (site / "a.pdf").write_bytes(b"first file")
    (site / "b.zip").write_bytes(b"x" * 3_000_000)  # bigger than one 1 MB chunk
    return site


def make_sources(site: Path) -> list[dl.Source]:
    return [
        dl.Source("jpml", "a.pdf", file_url(site / "a.pdf"), "default"),
        dl.Source("fjc_idb", "b.zip", file_url(site / "b.zip"), "default"),
    ]


def test_committed_sources_file_is_valid():
    sources = dl.read_sources()
    assert len(sources) >= 20
    assert {s.source for s in sources} == {"fjc_idb", "uscourts", "jpml"}
    assert all(s.url.startswith("https://") for s in sources)
    # The big cumulative file is opt-in only.
    assert [s.filename for s in sources if s.group == "full"] == ["cv88on_0.zip"]


def test_read_sources_rejects_duplicates_and_bad_groups(tmp_path):
    dup = write_sources(tmp_path / "dup.csv", [
        {"source": "jpml", "filename": "x.pdf", "url": "https://a", "group": "default"},
        {"source": "jpml", "filename": "x.pdf", "url": "https://b", "group": "default"},
    ])
    with pytest.raises(ValueError, match="duplicate"):
        dl.read_sources(dup)
    bad = write_sources(tmp_path / "bad.csv", [
        {"source": "jpml", "filename": "x.pdf", "url": "https://a", "group": "sometimes"},
    ])
    with pytest.raises(ValueError, match="group"):
        dl.read_sources(bad)
    folder = write_sources(tmp_path / "folder.csv", [
        {"source": "jpml", "filename": "../x.pdf", "url": "https://a", "group": "default"},
    ])
    with pytest.raises(ValueError, match="folder"):
        dl.read_sources(folder)


def test_select_keeps_full_group_out_unless_asked():
    sources = [
        dl.Source("fjc_idb", "small.zip", "https://a", "default"),
        dl.Source("fjc_idb", "big.zip", "https://b", "full"),
    ]
    assert [s.filename for s in dl.select(sources, full=False)] == ["small.zip"]
    assert [s.filename for s in dl.select(sources, full=True)] == ["small.zip", "big.zip"]


def test_run_downloads_files_and_writes_manifest(tmp_path, remote):
    raw, manifest = tmp_path / "raw", tmp_path / "manifest.csv"
    failed = dl.run(make_sources(remote), raw=raw, manifest=manifest, now=NOW)

    assert failed == []
    assert (raw / "a.pdf").read_bytes() == b"first file"
    assert (raw / "b.zip").stat().st_size == 3_000_000
    assert not list(raw.glob("*.part"))  # no leftover temporary files

    rows = list(csv.DictReader(manifest.open()))
    assert [r["filename"] for r in rows] == ["b.zip", "a.pdf"]  # sorted: fjc_idb before jpml
    a = rows[1]
    assert a["bytes"] == "10"
    assert a["sha256"] == hashlib.sha256(b"first file").hexdigest()
    assert a["downloaded_at"] == "2026-12-10T22:00:00Z"
    assert a["url"] == file_url(remote / "a.pdf")


def test_run_skips_existing_files_unless_forced(tmp_path, remote):
    raw, manifest = tmp_path / "raw", tmp_path / "manifest.csv"
    dl.run(make_sources(remote), raw=raw, manifest=manifest, now=NOW)
    (remote / "a.pdf").write_bytes(b"changed on the server")

    later = datetime(2027, 1, 1, tzinfo=UTC)
    dl.run(make_sources(remote), raw=raw, manifest=manifest, now=later)
    assert (raw / "a.pdf").read_bytes() == b"first file"  # skipped
    row = dl.read_manifest(manifest)["a.pdf"]
    assert row["downloaded_at"] == "2026-12-10T22:00:00Z"  # original record kept

    dl.run(make_sources(remote), raw=raw, manifest=manifest, force=True, now=later)
    assert (raw / "a.pdf").read_bytes() == b"changed on the server"
    row = dl.read_manifest(manifest)["a.pdf"]
    assert row["downloaded_at"] == "2027-01-01T00:00:00Z"
    assert row["sha256"] == hashlib.sha256(b"changed on the server").hexdigest()


def test_failed_download_is_reported_and_leaves_nothing_behind(tmp_path, remote):
    raw, manifest = tmp_path / "raw", tmp_path / "manifest.csv"
    sources = make_sources(remote) + [
        dl.Source("uscourts", "missing.pdf", file_url(remote / "missing.pdf"), "default"),
    ]
    failed = dl.run(sources, raw=raw, manifest=manifest, now=NOW)

    assert failed == ["missing.pdf"]
    assert not (raw / "missing.pdf").exists()
    assert not (raw / "missing.pdf.part").exists()
    assert set(dl.read_manifest(manifest)) == {"a.pdf", "b.zip"}  # the others still recorded


def test_empty_download_counts_as_failure(tmp_path, remote):
    (remote / "empty.pdf").write_bytes(b"")
    source = dl.Source("jpml", "empty.pdf", file_url(remote / "empty.pdf"), "default")
    failed = dl.run([source], raw=tmp_path / "raw", manifest=tmp_path / "m.csv", now=NOW)
    assert failed == ["empty.pdf"]
    assert not (tmp_path / "raw" / "empty.pdf").exists()


def test_file_placed_by_hand_is_recorded(tmp_path, remote):
    raw, manifest = tmp_path / "raw", tmp_path / "manifest.csv"
    raw.mkdir()
    (raw / "a.pdf").write_bytes(b"saved from a browser")
    dl.run(make_sources(remote)[:1], raw=raw, manifest=manifest, now=NOW)
    row = dl.read_manifest(manifest)["a.pdf"]
    assert row["sha256"] == hashlib.sha256(b"saved from a browser").hexdigest()


def test_main_exit_status(monkeypatch, tmp_path):
    monkeypatch.setattr(dl, "read_sources", lambda: [])
    monkeypatch.setattr(dl, "run", lambda sources, force: [])
    assert dl.main([]) == 0
    monkeypatch.setattr(dl, "run", lambda sources, force: ["x.pdf"])
    assert dl.main(["--full"]) == 1
