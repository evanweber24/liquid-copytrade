"""Download the latest database from the repo's `data` release.

Uses the GitHub CLI (`gh`) if it's installed and logged in; otherwise a token
in the GITHUB_TOKEN environment variable.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import requests

REPO = "evanweber24/liquid-copytrade"
TAG = "data"
ASSET = "hl.sqlite.gz"


def _download_with_gh(dest_gz: Path, repo: str, asset: str = ASSET) -> bool:
    if not shutil.which("gh"):
        return False
    r = subprocess.run(["gh", "release", "download", TAG, "-R", repo, "-p", asset,
                        "-O", str(dest_gz), "--clobber"], capture_output=True, text=True)
    if r.returncode != 0:
        print("gh download failed:", r.stderr.strip())
    return r.returncode == 0


def _download_with_token(dest_gz: Path, repo: str, asset_name: str = ASSET) -> bool:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        return False
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    rel = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{TAG}", headers=h, timeout=30)
    rel.raise_for_status()
    asset = next(a for a in rel.json()["assets"] if a["name"] == asset_name)
    with requests.get(asset["url"], headers={**h, "Accept": "application/octet-stream"}, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest_gz, "wb") as fh:
            shutil.copyfileobj(r.raw, fh)
    return True


def _remote_updated(repo: str, asset: str = ASSET) -> float | None:
    """Unix time the release asset was last uploaded, if gh can tell us."""
    if not shutil.which("gh"):
        return None
    r = subprocess.run(["gh", "release", "view", TAG, "-R", repo, "--json", "assets"], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    for a in json.loads(r.stdout).get("assets", []):
        if a.get("name") == asset and a.get("updatedAt"):
            from datetime import datetime
            return datetime.fromisoformat(a["updatedAt"].replace("Z", "+00:00")).timestamp()
    return None


def fetch_latest(dest: str | Path = "data/hl.sqlite", repo: str = REPO, max_age_hours: float = 6,
                 asset: str = ASSET) -> Path:
    """Make sure `dest` holds the newest copy of the database and return its path.

    Downloads when the cloud copy is newer than the local one. If that can't be
    checked, re-downloads once the local copy is older than `max_age_hours`.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        remote = _remote_updated(repo, asset)
        local = dest.stat().st_mtime
        fresh = (remote <= local) if remote is not None else (time.time() - local < max_age_hours * 3600)
        if fresh:
            print(f"Local copy {dest} is up to date")
            return dest
    gz = dest.with_suffix(dest.suffix + ".gz")
    if not (_download_with_gh(gz, repo, asset) or _download_with_token(gz, repo, asset)):
        if dest.exists():
            print("Couldn't download; using the existing local copy.")
            return dest
        raise RuntimeError(
            "Couldn't download the database. Either run `gh auth login` once, or download "
            f"{asset} from https://github.com/{repo}/releases/tag/{TAG} into {dest.parent}/ and unzip it.")
    with gzip.open(gz, "rb") as src, open(dest, "wb") as out:
        shutil.copyfileobj(src, out)
    gz.unlink(missing_ok=True)
    print(f"Downloaded latest {asset} to {dest} ({dest.stat().st_size / 1e6:.0f} MB)")
    return dest
