#!/usr/bin/env bash
# Bring new upstream Agent Reach commits into autoresearch.
#
# History layout: main grows from a line of "upstream, rebranded" commits
# (subject `chore(sync): upstream <sha>, rebranded`). Each one is upstream's tree
# with scripts/rebrand.py applied and has two parents: the previous rebranded
# commit and the upstream commit it mirrors. Because the previous rebranded
# commit is already in main's history, merging the next one shows only real
# upstream changes, already rebranded; conflicts appear only where our own
# edits overlap them.
#
# Steps: build the next rebranded commit on branch `upstream-rebranded`, then
# merge it into a new `sync/<date>` branch cut from main. Open a PR from that
# branch and merge it with a merge commit (never squash or rebase), or the
# rebranded line drops out of main's history.
#
# Env overrides (for testing): UPSTREAM_REF (default upstream/main),
# BASE_REF (default origin/main), SYNC_BRANCH (default sync/<date>).
set -euo pipefail

UPSTREAM_URL="https://github.com/Panniantong/Agent-Reach.git"
SUBJECT_RE='^chore\(sync\): upstream [0-9a-f]+, rebranded$'
cd "$(git rev-parse --show-toplevel)"

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Working tree has uncommitted changes; commit or stash them first." >&2
  exit 1
fi

if [ -z "${UPSTREAM_REF:-}" ]; then
  git remote get-url upstream >/dev/null 2>&1 || git remote add upstream "$UPSTREAM_URL"
  git fetch upstream main
fi
if [ -z "${BASE_REF:-}" ]; then
  git fetch origin main
fi
upstream_ref="${UPSTREAM_REF:-upstream/main}"
base_ref="${BASE_REF:-origin/main}"

prev="$(git log "$base_ref" -E --grep="$SUBJECT_RE" --format=%H -1)"
if [ -z "$prev" ]; then
  echo "No 'chore(sync): upstream <sha>, rebranded' commit in $base_ref history." >&2
  exit 1
fi
if git merge-base --is-ancestor "$upstream_ref" "$prev"; then
  echo "Already up to date with $upstream_ref."
  exit 0
fi

upstream_sha="$(git rev-parse --short "$upstream_ref")"
work="$(mktemp -d)"
trap 'git worktree remove --force "$work/tree" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
git show "$base_ref:scripts/rebrand.py" > "$work/rebrand.py"
git worktree add --quiet --detach "$work/tree" "$upstream_ref"
(
  cd "$work/tree"
  mkdir -p scripts
  cp "$work/rebrand.py" scripts/rebrand.py
  python3 scripts/rebrand.py
  git add -A
)
tree="$(git -C "$work/tree" write-tree)"
next="$(git commit-tree "$tree" -p "$prev" -p "$upstream_ref" \
  -m "chore(sync): upstream ${upstream_sha}, rebranded")"
git branch -f upstream-rebranded "$next"

branch="${SYNC_BRANCH:-sync/$(date +%Y-%m-%d)}"
if git show-ref --verify --quiet "refs/heads/$branch"; then
  echo "Branch $branch already exists (it may hold resolved conflicts); finish it or delete it, or set SYNC_BRANCH." >&2
  exit 1
fi
git checkout -b "$branch" "$base_ref"
if git merge --no-ff upstream-rebranded -m "merge: sync upstream Agent Reach ${upstream_sha}"; then
  echo "Merged cleanly into ${branch}. Run the tests, then open a PR (merge commit)."
else
  echo "Conflicts in ${branch}; resolve them, run the tests, commit, then open a PR." >&2
  exit 1
fi
