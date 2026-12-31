#!/usr/bin/env bash
# Load and save the Accounts 1-4 paper file (simulated only) on the "data" release.
#   paper_store.sh get   -> data/paper.sqlite
#   paper_store.sh put   <- data/paper.sqlite
# `gh release upload --clobber` deletes the old file before sending the new one. On 2026-12-31 the
# upload after the delete got an HTTP 500 and the only copy was lost, so: retry, keep a second
# copy at most an hour old, and never treat a missing file as a new account.
set -uo pipefail
TAG=${RELEASE_TAG:-data}
DIR=${PAPER_DIR:-data}
DB=$DIR/paper.sqlite
MAIN=paper.sqlite.gz
BACKUP=paper-backup.sqlite.gz
BACKUP_EVERY=${BACKUP_EVERY:-3600}
RETRY_WAIT=${RETRY_WAIT:-5}

retry() { local i; for i in 1 2 3 4; do "$@" && return 0; sleep $(( RETRY_WAIT * i )); done; return 1; }
assets() { gh release view "$TAG" --json assets --jq '.assets[].name'; }

fetch() {   # download to a temp folder, check it, then swap it in
  local tmp; tmp=$(mktemp -d) || return 1
  if gh release download "$TAG" -p "$1" -D "$tmp" --clobber && gunzip -c "$tmp/$1" > "$tmp/db" && [ -s "$tmp/db" ]; then
    mv -f "$tmp/db" "$DB"; rm -rf "$tmp"; return 0
  fi
  rm -rf "$tmp"; return 1
}

get() {
  local have; mkdir -p "$DIR"
  have=$(retry assets) || { echo "can't list the saved files"; return 1; }
  if grep -qx "$MAIN" <<<"$have"; then retry fetch "$MAIN"; return; fi
  if [ -s "$DB" ]; then echo "::warning::$MAIN is missing; using this run's own copy"; return 0; fi
  if grep -qx "$BACKUP" <<<"$have"; then echo "::warning::$MAIN is missing; using $BACKUP"; retry fetch "$BACKUP"; return; fi
  echo "::error::no saved paper account found; not starting a new one"; return 1
}

put() {
  local last now; [ -s "$DB" ] || { echo "nothing to save"; return 1; }
  gzip -c "$DB" > "$DIR/$MAIN" || return 1
  retry gh release upload "$TAG" "$DIR/$MAIN" --clobber || return 1
  # Only after the main copy is safe, so the two are never being replaced at once.
  now=$(date +%s); last=$(cat "$DIR/.paper_backup_at" 2>/dev/null || echo 0)
  if [ $(( now - last )) -ge "$BACKUP_EVERY" ]; then
    cp "$DIR/$MAIN" "$DIR/$BACKUP"
    if retry gh release upload "$TAG" "$DIR/$BACKUP" --clobber; then echo "$now" > "$DIR/.paper_backup_at"
    else echo "::warning::backup copy not saved"; fi
  fi
  return 0
}

case "${1:-}" in get|put) "$1" ;; *) echo "usage: $0 get|put"; exit 2 ;; esac
