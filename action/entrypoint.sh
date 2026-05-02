#!/usr/bin/env bash
# GitHub Action entrypoint. Computes the PR's before/after snapshots and
# invokes `healdocs check --apply` (or dry-run if HEALDOCS_APPLY=false).
set -euo pipefail

cd "$GITHUB_WORKSPACE"

if [ "${GITHUB_EVENT_NAME:-}" = "pull_request" ]; then
  BASE_SHA="${GITHUB_BASE_REF:-main}"
  HEAD_SHA="${GITHUB_SHA:-HEAD}"
else
  BASE_SHA="${HEALDOCS_BASE_BRANCH:-main}"
  HEAD_SHA="HEAD"
fi

mkdir -p /tmp/healdocs-before
git fetch --depth=2 origin "$BASE_SHA" 2>/dev/null || true
git diff --name-only "origin/$BASE_SHA" "$HEAD_SHA" -- '*.py' > /tmp/healdocs-changed.txt || true
CHANGED_FILES=$(paste -sd "," /tmp/healdocs-changed.txt || true)

# Materialize the BEFORE snapshot for each changed file.
while read -r f; do
  [ -z "$f" ] && continue
  mkdir -p "/tmp/healdocs-before/$(dirname "$f")"
  git show "origin/$BASE_SHA:$f" > "/tmp/healdocs-before/$f" 2>/dev/null || true
done < /tmp/healdocs-changed.txt

EXTRA_FLAGS=()
if [ "${HEALDOCS_APPLY:-true}" = "true" ]; then
  EXTRA_FLAGS+=("--apply")
fi

healdocs check \
  --before-dir /tmp/healdocs-before \
  --after-dir "$GITHUB_WORKSPACE" \
  --changed-files "$CHANGED_FILES" \
  "${EXTRA_FLAGS[@]}"
