#!/usr/bin/env bash
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1

policy_options=()
for option in "$@"; do
    case "$option" in
        --strict|--allow-fixture) policy_options+=("$option") ;;
        *)
            echo "Usage: $0 [--strict] [--allow-fixture]" >&2
            exit 2
            ;;
    esac
done

cd "$(dirname "${BASH_SOURCE[0]}")/.."
missing=0
for tool in kustomize kubeconform kube-linter; do
    if ! command -v "$tool" >/dev/null; then
        echo "UNVERIFIED: $tool is missing. See docs/deploy.md." >&2
        missing=1
    fi
done
if (( missing )); then
    exit 1
fi
if [[ $(kustomize version) != v5.8.3 || $(kubeconform -v) != v0.8.0 || $(kube-linter version) != 0.8.3 ]]; then
    echo "Expected kustomize v5.8.3, kubeconform v0.8.0, and kube-linter v0.8.3." >&2
    exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
rendered="$tmp/rendered.yaml"
kustomize build deploy/rosa > "$rendered"
python3 scripts/test_network_matrix.py --rendered "$rendered"
# CRDs are checked by the repository policy checker.
schema_status=0
schema_report=$(
    {
        cat "$rendered"
        for manifest in argocd/*.yaml; do
            printf '\n---\n'
            cat "$manifest"
        done
    } | kubeconform -strict -kubernetes-version 1.35.0 \
        -skip Route,Application,AppProject -summary -
) || schema_status=$?
printf '%s\n' "$schema_report"
if (( schema_status != 0 )); then
    exit "$schema_status"
fi
if ! grep -Eq '^Summary: .* - Valid: [1-9][0-9]*,' <<< "$schema_report"; then
    echo "Schema validation failed: kubeconform did not report any valid resources." >&2
    exit 1
fi
kube-linter lint --config .kube-linter.yaml "$rendered" argocd
python3 scripts/check_policy.py "${policy_options[@]}" \
    --overlay deploy/rosa/kustomization.yaml --release-state deploy/rosa/release-state.yaml \
    "$rendered" argocd/*.yaml
