#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! $1 =~ ^[0-9a-fA-F]{7,64}$ ]]; then
    echo "Usage: $0 <GitOps Commit SHA>" >&2
    exit 2
fi
if [[ $(git branch --show-current) == main || -z $(git branch --show-current) ||
      -n $(git status --porcelain) ]]; then
    echo "Run on a clean rollback branch." >&2
    exit 1
fi
cd "$(git rev-parse --show-toplevel)"
commit=$(git rev-parse --verify "$1^{commit}")
state=deploy/rosa/release-state.yaml
git merge-base --is-ancestor "$commit" HEAD
git cat-file -e "$commit:$state"
if ! git diff --quiet "$commit" HEAD -- "$state"; then
    echo "The target commit does not match the currently recorded release state." >&2
    exit 1
fi
git revert --no-commit "$commit"
git checkout "$commit" -- "$state"
git commit -m 'revert(gitops): 장애 릴리스 롤백' -m "Reverts GitOps commit $commit and preserves its release state."
