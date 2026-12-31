"""scripts/paper_store.sh against a fake `gh` whose --clobber deletes first, like the real one."""
import gzip
import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "paper_store.sh"
FAKE_GH = r'''#!/usr/bin/env bash
R="$FAKE_RELEASE"
case "$2" in
  view) ls "$R" ;;
  download) cp "$R/$5" "$7/" ;;
  upload)
    name=$(basename "$4"); rm -f "$R/$name"
    n=$(cat "$FAKE_FAILS"); if [ "$n" -gt 0 ]; then echo $((n - 1)) > "$FAKE_FAILS"; echo "HTTP 500" >&2; exit 1; fi
    cp "$4" "$R/$name" ;;
esac
'''


def setup(tmp_path, fails=0):
    for d in ("bin", "release", "data"):
        (tmp_path / d).mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    (tmp_path / "fails").write_text(str(fails))
    return {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "RETRY_WAIT": "0",
            "FAKE_RELEASE": str(tmp_path / "release"), "FAKE_FAILS": str(tmp_path / "fails"),
            "PAPER_DIR": str(tmp_path / "data")}


def run(env, cmd):
    return subprocess.run(["bash", str(SCRIPT), cmd], env=env, capture_output=True, text=True)


def stored(tmp_path, name):
    return gzip.decompress((tmp_path / "release" / name).read_bytes())


def test_save_survives_a_server_error_after_the_delete(tmp_path):
    env = setup(tmp_path, fails=1)
    (tmp_path / "data" / "paper.sqlite").write_bytes(b"new")
    assert run(env, "put").returncode == 0
    assert stored(tmp_path, "paper.sqlite.gz") == b"new"
    assert stored(tmp_path, "paper-backup.sqlite.gz") == b"new"


def test_failed_save_keeps_local_copy_and_backup(tmp_path):
    env = setup(tmp_path)
    db = tmp_path / "data" / "paper.sqlite"
    db.write_bytes(b"old")
    assert run(env, "put").returncode == 0
    db.write_bytes(b"new")
    (tmp_path / "fails").write_text("99")
    assert run(env, "put").returncode != 0
    assert not (tmp_path / "release" / "paper.sqlite.gz").exists()
    assert run(env, "get").returncode == 0 and db.read_bytes() == b"new"   # same run: own copy
    db.unlink()
    assert run(env, "get").returncode == 0 and db.read_bytes() == b"old"   # next run: the backup


def test_missing_account_is_an_error_not_a_new_account(tmp_path):
    env = setup(tmp_path)
    assert run(env, "get").returncode != 0
    assert not (tmp_path / "data" / "paper.sqlite").exists()
