#!/usr/bin/env bash
# Publish or clean up generated metrics diff SVGs on a dedicated orphan branch
# (default: metrics-diff-assets) so PR comments and CI Job Summaries can render
# them via immutable raw.githubusercontent.com/<sha>/pr-<num>/... URLs without
# touching main or the PR branch's commit history.
#
# Usage:
#   publish_assets.sh publish <pr-number> <src-svg-dir>
#   publish_assets.sh cleanup <pr-number>
#
# On `publish`, prints the published commit SHA on the last line of stdout
# (and writes `sha=<SHA>` to $GITHUB_OUTPUT if set).

set -euo pipefail

ACTION="${1:-}"
PR_NUM="${2:-}"
SRC_DIR="${3:-}"
BRANCH="${METRICS_ASSETS_BRANCH:-metrics-diff-assets}"
MAX_RETRIES=5

if [ -z "$ACTION" ] || [ -z "$PR_NUM" ]; then
  echo "Usage: $0 <publish|cleanup> <pr-number> [src-svg-dir]" >&2
  exit 2
fi

if ! [[ "$PR_NUM" =~ ^[0-9]+$ ]]; then
  echo "ERROR: pr-number must be numeric, got '$PR_NUM'" >&2
  exit 2
fi

if [ "$ACTION" = "publish" ]; then
  if [ -z "$SRC_DIR" ] || [ ! -d "$SRC_DIR" ]; then
    echo "ERROR: src-svg-dir '$SRC_DIR' does not exist" >&2
    exit 2
  fi
  SRC_DIR="$(cd "$SRC_DIR" && pwd)"
elif [ "$ACTION" != "cleanup" ]; then
  echo "ERROR: unknown action '$ACTION' (expected 'publish' or 'cleanup')" >&2
  exit 2
fi

ORIGIN_URL="$(git remote get-url origin)"
AUTH_HEADERS="$(git config --get-regexp '^http\..*\.extraheader$' || true)"

TMP_DIR="$(mktemp -d -t metrics-assets.XXXXXX)"
cleanup_tmp() {
  rm -rf "$TMP_DIR"
}
trap cleanup_tmp EXIT

WORK_REPO="$TMP_DIR/repo"
mkdir -p "$WORK_REPO"
git -C "$WORK_REPO" init --quiet
git -C "$WORK_REPO" remote add origin "$ORIGIN_URL"
git -C "$WORK_REPO" config user.name "github-actions[bot]"
git -C "$WORK_REPO" config user.email "41898282+github-actions[bot]@users.noreply.github.com"

# Preserve actions/checkout's GITHUB_TOKEN extraheader auth when present.
if [ -n "$AUTH_HEADERS" ]; then
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    key="${line%% *}"
    val="${line#* }"
    git -C "$WORK_REPO" config "$key" "$val"
  done <<< "$AUTH_HEADERS"
fi

TARGET_SUBDIR="pr-${PR_NUM}"

prepare_branch() {
  # Clear working tree before checking out/resetting.
  git -C "$WORK_REPO" rm -rf --quiet --ignore-unmatch . >/dev/null 2>&1 || true
  find "$WORK_REPO" -mindepth 1 -maxdepth 1 ! -name '.git' -exec rm -rf {} +

  if git -C "$WORK_REPO" ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    git -C "$WORK_REPO" fetch --quiet --depth=1 origin "$BRANCH"
    git -C "$WORK_REPO" checkout --quiet -B "$BRANCH" FETCH_HEAD
    return 0
  else
    git -C "$WORK_REPO" checkout --quiet --orphan "$BRANCH"
    return 1
  fi
}

for attempt in $(seq 1 "$MAX_RETRIES"); do
  branch_existed=0
  if prepare_branch; then
    branch_existed=1
  fi

  if [ "$ACTION" = "cleanup" ]; then
    if [ "$branch_existed" -eq 0 ] || [ ! -d "$WORK_REPO/$TARGET_SUBDIR" ]; then
      echo "No assets found for $TARGET_SUBDIR on $BRANCH; nothing to clean up." >&2
      exit 0
    fi
    rm -rf "${WORK_REPO:?}/$TARGET_SUBDIR"
    git -C "$WORK_REPO" add -A -- "$TARGET_SUBDIR"
    if git -C "$WORK_REPO" diff --cached --quiet; then
      echo "No changes to commit for $TARGET_SUBDIR cleanup." >&2
      exit 0
    fi
    git -C "$WORK_REPO" commit --quiet -m "Remove metrics SVGs for PR #${PR_NUM}"
  else
    rm -rf "${WORK_REPO:?}/$TARGET_SUBDIR"
    mkdir -p "$WORK_REPO/$TARGET_SUBDIR"
    cp -R "$SRC_DIR"/. "$WORK_REPO/$TARGET_SUBDIR/"
    git -C "$WORK_REPO" add -A -- "$TARGET_SUBDIR"

    if [ "$branch_existed" -eq 1 ] && git -C "$WORK_REPO" diff --cached --quiet; then
      SHA="$(git -C "$WORK_REPO" rev-parse HEAD)"
      echo "Assets for $TARGET_SUBDIR unchanged at $SHA" >&2
      if [ -n "${GITHUB_OUTPUT:-}" ]; then
        echo "sha=$SHA" >> "$GITHUB_OUTPUT"
      fi
      echo "$SHA"
      exit 0
    fi
    git -C "$WORK_REPO" commit --quiet -m "Update metrics SVGs for PR #${PR_NUM}"
  fi

  if git -C "$WORK_REPO" push --quiet origin "HEAD:refs/heads/$BRANCH" 2>/dev/null; then
    SHA="$(git -C "$WORK_REPO" rev-parse HEAD)"
    if [ "$ACTION" = "publish" ]; then
      if [ -n "${GITHUB_OUTPUT:-}" ]; then
        echo "sha=$SHA" >> "$GITHUB_OUTPUT"
      fi
      echo "$SHA"
    fi
    exit 0
  fi

  echo "Push race on $BRANCH (attempt $attempt/$MAX_RETRIES); retrying..." >&2
  sleep "$attempt"
done

echo "ERROR: Failed to push $BRANCH after $MAX_RETRIES attempts." >&2
exit 1
