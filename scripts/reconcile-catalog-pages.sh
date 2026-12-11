#!/usr/bin/env bash
# Re-run deployment when catalog files on main differ from the last successful Pages build.
set -euo pipefail

if [[ "${GITHUB_REF:-}" != refs/heads/main ]]; then
  echo 'Pages catalog reconciliation only runs on main.'
  exit 0
fi
: "${GITHUB_REPOSITORY:?Missing repository}"
: "${GH_TOKEN:?Missing Actions token}"

runs="repos/$GITHUB_REPOSITORY/actions/workflows/pages.yml/runs"
catalog_files=(catalog-data.js feeds/meta-catalog.csv)

# Use remote main, not stale workflow checkout, when another writer has advanced main.
git fetch --no-tags --depth=1 origin refs/heads/main
head_sha="$(git rev-parse FETCH_HEAD)"
published_sha="$(gh api --method GET "$runs" -f branch=main -f status=success -F per_page=1 \
  --jq '.workflow_runs[0].head_sha // empty')"

if [[ ! "$published_sha" =~ ^[[:xdigit:]]{40}$ ]]; then
  echo 'No valid successful Pages revision found. Review Pages and perform the initial release manually.' >&2
  exit 1
fi
if ! git cat-file -e "$published_sha^{commit}" 2>/dev/null; then
  git fetch --no-tags --depth=1 origin "$published_sha"
fi
if git diff --quiet --no-ext-diff "$published_sha" "$head_sha" -- "${catalog_files[@]}"; then
  echo 'Catalog files are already in the last successful Pages release.'
  exit 0
else
  diff_status=$?
  if ((diff_status != 1)); then
    echo "Catalog comparison failed: git exited $diff_status." >&2
    exit "$diff_status"
  fi
fi

active="$(gh api --method GET "$runs" -f branch=main -f head_sha="$head_sha" -F per_page=30 \
  --jq '[.workflow_runs[] | select(.status != "completed")] | length')"
if [[ ! "$active" =~ ^[0-9]+$ ]]; then
  echo 'Cannot verify the current Pages run state.' >&2
  exit 1
fi
if ((active > 0)); then
  echo "Pages is already building $head_sha."
  exit 0
fi

echo "Catalog files differ from $published_sha; requesting Pages for main ($head_sha)."
gh workflow run pages.yml --repo "$GITHUB_REPOSITORY" --ref main
