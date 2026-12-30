#!/usr/bin/env bash
set -euo pipefail

BRANCH=${1:-main}
REMOTE=origin
SERVICE_NAME=${SERVICE_NAME:-dgc-ims}
RESTART_SERVICE=${RESTART_SERVICE:-1}

# Ensure we are in a git repository.
git rev-parse --is-inside-work-tree >/dev/null

if ! git show-ref --verify --quiet "refs/heads/${BRANCH}"; then
  echo "Abort: local branch '${BRANCH}' not found."
  exit 1
fi

if ! git remote get-url "$REMOTE" >/dev/null 2>&1; then
  echo "Abort: remote '${REMOTE}' not configured."
  exit 1
fi

git fetch "$REMOTE" "$BRANCH"

LOCAL=$(git rev-parse "refs/heads/${BRANCH}")
REMOTE_SHA=$(git rev-parse "${REMOTE}/${BRANCH}")
BASE=$(git merge-base "$LOCAL" "${REMOTE}/${BRANCH}")

if [[ "$LOCAL" != "$BASE" ]]; then
  echo "Abort: local branch has commits not fully synced with ${REMOTE}/${BRANCH}."
  echo "Push or reconcile local commits first."
  exit 1
fi

if [[ "$LOCAL" == "$REMOTE_SHA" && "$(git branch --show-current)" == "$BRANCH" ]]; then
  echo "Already up to date."
  exit 0
fi

# Keep local edits recoverable, but let the merged GitHub files become the
# deployed working tree. The stash is intentionally not reapplied.
STASH_OID=""
if [[ -n "$(git status --porcelain)" ]]; then
  git stash push --include-untracked -m "pull_synced_only: saved local changes before updating ${BRANCH}"
  STASH_OID=$(git rev-parse --verify refs/stash)
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Abort: working tree is still dirty after saving local changes."
    echo "Saved changes remain in stash ${STASH_OID}."
    exit 1
  fi
  echo "Saved local changes in stash ${STASH_OID}."
fi

git checkout "$BRANCH"

if [[ "$LOCAL" == "$REMOTE_SHA" ]]; then
  echo "Already up to date."
  exit 0
fi

# Fast-forward only, never create merge commits.
git pull --ff-only "$REMOTE" "$BRANCH"

if [[ -x .venv/bin/pip ]]; then
  .venv/bin/pip install -r requirements.txt
fi

if [[ "$RESTART_SERVICE" == "1" ]]; then
  if command -v systemctl >/dev/null 2>&1; then
    sudo systemctl restart "$SERVICE_NAME"
    sudo systemctl status "$SERVICE_NAME" --no-pager
  fi
fi

echo "Update complete: pulled committed and synced changes from ${REMOTE}/${BRANCH}."
