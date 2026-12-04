#!/usr/bin/env bash
set -euo pipefail

fail() { echo "$*" >&2; exit 1; }
if [[ $# -ne 1 || ! $1 =~ ^[0-9a-fA-F]{7,64}$ ]]; then
    echo "Usage: $0 <GitOps Commit SHA>" >&2
    exit 2
fi
branch=$(git branch --show-current)
[[ -n $branch && $branch != main && -z $(git status --porcelain) ]] ||
    fail 'Run on a clean rollback branch.'
cd "$(git rev-parse --show-toplevel)"
git fetch origin main
git merge-base --is-ancestor origin/main HEAD || fail 'The rollback branch must include current origin/main.'
commit=$(git rev-parse --verify "$1^{commit}")
state=deploy/rosa/release-state.yaml
git merge-base --is-ancestor "$commit" HEAD || fail 'The release commit must be an ancestor of HEAD.'
[[ $(git diff-tree --root --no-commit-id --name-only -r "$commit" -- "$state") == "$state" ]] ||
    fail 'The target commit must change release-state.yaml.'
git cat-file -e "$commit:$state"
git diff --quiet "$commit" HEAD -- "$state" || fail 'The target commit does not match the currently recorded release state.'
git revert --no-commit "$commit"
git checkout "$commit" -- "$state"
git commit -m 'revert(gitops): 장애 릴리스 롤백' -m "Reverts GitOps commit $commit and preserves its release state."
