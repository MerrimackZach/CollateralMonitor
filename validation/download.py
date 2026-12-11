"""Download the public court data listed in validation/sources.csv.

Run from the repository root:

    python validation/download.py          # the default files
    python validation/download.py --full   # also the large 1988-onward IDB file
    python validation/download.py --force  # download again even if a file exists

Files go to validation/raw/ (ignored by Git). Each successful download is
recorded in validation/manifest.csv (committed): where it came from, when, its
size and its SHA-256 checksum, so anyone can confirm later that they analyzed
the same bytes. A failed download is reported and skipped; the script exits
with status 1 if anything failed, so a script calling it can tell.

Standard library only, so it runs in the project venv without new packages.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE / "sources.csv"
RAW = HERE / "raw"
MANIFEST = HERE / "manifest.csv"

MANIFEST_FIELDS = ["source", "filename", "url", "downloaded_at", "bytes", "sha256"]
CHUNK = 1024 * 1024  # read and hash 1 MB at a time, so big files never sit in memory
# Some government servers refuse Python's default user agent; say who we are.
USER_AGENT = "CollateralMonitor-validation/1.0 (+https://github.com/MerrimackZach/CollateralMonitor)"


@dataclass(frozen=True)
class Source:
    source: str  # fjc_idb, uscourts or jpml
    filename: str  # name to save under in raw/
    url: str
    group: str  # "default", or "full" for the optional large files


def read_sources(path: Path = SOURCES) -> list[Source]:
    """Read sources.csv, checking each row so a typo fails loudly."""
    with path.open(newline="") as f:
        rows = [Source(**row) for row in csv.DictReader(f)]
    names = [s.filename for s in rows]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"duplicate filenames in {path.name}: {duplicates}")
    for s in rows:
        if s.group not in {"default", "full"}:
            raise ValueError(f"{s.filename}: group must be default or full, got {s.group!r}")
        if "/" in s.filename or "\\" in s.filename:
            raise ValueError(f"{s.filename}: filename must not contain a folder")
    return rows


def select(sources: list[Source], full: bool) -> list[Source]:
    """The default group always; the full group only when asked."""
    return [s for s in sources if s.group == "default" or full]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path, timeout: float = 60) -> int:
    """Stream url to dest and return the number of bytes written.

    Writes to a temporary .part file first and renames it only when complete,
    so an interrupted download never leaves a half file that looks finished.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    written = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, part.open("wb") as out:
            while chunk := response.read(CHUNK):
                out.write(chunk)
                written += len(chunk)
        if written == 0:
            raise ValueError("the server sent an empty file")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
    return written


def read_manifest(path: Path = MANIFEST) -> dict[str, dict[str, str]]:
    """Existing manifest rows, keyed by filename (empty if there is no manifest yet)."""
    if not path.exists():
        return {}
    with path.open(newline="") as f:
        return {row["filename"]: row for row in csv.DictReader(f)}


def write_manifest(rows: dict[str, dict[str, str]], path: Path = MANIFEST) -> None:
    """Write the manifest sorted by source, then filename, so diffs stay small."""
    ordered = sorted(rows.values(), key=lambda r: (r["source"], r["filename"]))
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(ordered)


def run(
    sources: list[Source],
    raw: Path = RAW,
    manifest: Path = MANIFEST,
    force: bool = False,
    now: datetime | None = None,
) -> list[str]:
    """Download every source; return the filenames that failed."""
    rows = read_manifest(manifest)
    failed: list[str] = []
    for s in sources:
        dest = raw / s.filename
        if dest.exists() and not force:
            print(f"skip   {s.filename} (already downloaded)")
            if s.filename not in rows:  # a file put there by hand: record it now
                rows[s.filename] = _row(s, dest, now)
            continue
        try:
            size = download(s.url, dest)
        except (urllib.error.URLError, OSError, ValueError) as err:
            print(f"FAILED {s.filename}: {err}")
            failed.append(s.filename)
            continue
        rows[s.filename] = _row(s, dest, now)
        print(f"ok     {s.filename} ({size:,} bytes)")
    write_manifest(rows, manifest)
    return failed


def _row(s: Source, dest: Path, now: datetime | None) -> dict[str, str]:
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "source": s.source,
        "filename": s.filename,
        "url": s.url,
        "downloaded_at": stamp,
        "bytes": str(dest.stat().st_size),
        "sha256": sha256_of(dest),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--full", action="store_true", help="also download the large optional files")
    parser.add_argument("--force", action="store_true", help="download again even if a file exists")
    args = parser.parse_args(argv)

    chosen = select(read_sources(), full=args.full)
    print(f"{len(chosen)} files -> {RAW}")
    failed = run(chosen, force=args.force)
    if failed:
        print(f"\n{len(failed)} failed: {', '.join(failed)}")
        print("Check each URL in a browser; if a page moved, update validation/sources.csv.")
        return 1
    print(f"\nAll done. Manifest: {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
