#!/usr/bin/env bash
# Runs the fifth paper account (lcr.account5, simulated only) for one ~5h GitHub job; called by
# .github/workflows/account5.yml, which then starts the next job. Everything is inside main()
# so that the git pull below can't change the script while bash is reading it.
main() {
  DB=data/paper5.sqlite
  LOOP_MINUTES=290        # an hour under the job limit: the daily trader refresh can be long
  CHECK_SECONDS=900

  set -e
  mkdir -p data
  have=$(gh release view data --json assets --jq '.assets[].name')
  # Start fresh only if the account has never existed; a failed download stops the run.
  if grep -qx paper5.sqlite.gz <<<"$have"; then src=paper5.sqlite.gz
  elif grep -qx paper5-backup.sqlite.gz <<<"$have"; then src=paper5-backup.sqlite.gz
  else src=""; echo "first run: new account"; fi
  if [ -n "$src" ]; then
    for i in 1 2 3; do gh release download data -p "$src" -D data --clobber && break; sleep 10; done
    gunzip -c "data/$src" > "$DB"
    cp "data/$src" data/paper5-backup.sqlite.gz
    gh release upload data data/paper5-backup.sqlite.gz --clobber
  fi
  for i in 1 2 3; do gh release download data -p universe.sqlite.gz -D data --clobber && break; sleep 10; done
  gunzip -f data/universe.sqlite.gz
  set +e

  git config user.name "liquid-copytrade bot"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  note="vault/Data/Account 5.md"
  end=$(( $(date +%s) + LOOP_MINUTES * 60 ))
  check() {
    python -m lcr.account5 --paper-db "$DB" --note "$note" --changed-file changed.txt || { echo "check failed"; return; }
    gzip -c "$DB" > data/paper5.sqlite.gz
    for i in 1 2 3; do gh release upload data data/paper5.sqlite.gz --clobber && break; sleep 5; done
    [ "$(cat changed.txt)" = "1" ] || { git checkout -q -- "$note" 2>/dev/null || true; return; }
    git add "$note"
    git diff --cached --quiet && return
    git commit -qm "Paper: Account 5 update $(date -u '+%F %H:%M')"
    for i in 1 2 3; do git pull --rebase -q origin main && git push -q origin HEAD:main && break; sleep 5; done
  }
  while :; do
    echo "::group::check $(date -u '+%F %H:%M:%S')"; check; echo "::endgroup::"
    now=$(date +%s); next=$(( (now / CHECK_SECONDS + 1) * CHECK_SECONDS ))
    [ "$next" -lt "$end" ] || break
    sleep $(( next - now ))
  done
}
main; exit
