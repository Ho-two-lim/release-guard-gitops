#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || "$(uname -s)" != Linux ]]; then
    echo "Usage on Linux: $0 <bin-directory>" >&2
    exit 2
fi

case "$(uname -m)" in
    x86_64)
        arch=amd64
        linter_asset=kube-linter-linux.tar.gz
        linter_sha=1a6d8419b11971372971fdbc22682b684ebfb7cf1c39591662d1b6ca736c41df
        kustomize_sha=cb9e31198d3f63b44848bd0afc4c8efc56e6cfef9c93a4a39a211940e6decd61
        kubeconform_sha=9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883
        ;;
    aarch64)
        arch=arm64
        linter_asset=kube-linter-linux_arm64.tar.gz
        linter_sha=802e1b09eabd08f6f0a060a6b8ab2bf7bc7e6bf4f673bb2692303704c84b3e22
        kustomize_sha=9867b76482cfc6d25b546abc1d2b5a32bd137505aba640649b4b378f64f6d68f
        kubeconform_sha=1f53fc8e81258197a35e8603054162a5af1de8c5af13746c71ab680d9534ed87
        ;;
    *)
        echo "Unsupported architecture" >&2
        exit 2
        ;;
esac

destination=$1
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$destination"
install_tool() {
    local executable=$1 url=$2 checksum=$3
    curl --fail --silent --show-error --location --retry 2 --connect-timeout 10 \
        --output "$tmp/archive.tar.gz" "$url"
    printf '%s  %s\n' "$checksum" "$tmp/archive.tar.gz" | sha256sum --check --status
    tar -xzf "$tmp/archive.tar.gz" -C "$tmp" "$executable"
    install -m 755 "$tmp/$executable" "$destination/$executable"
}

kustomize_version=v5.8.3
kubeconform_version=v0.8.0
install_tool kustomize \
    "https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2F${kustomize_version}/kustomize_${kustomize_version}_linux_${arch}.tar.gz" \
    "$kustomize_sha"
install_tool kubeconform \
    "https://github.com/yannh/kubeconform/releases/download/${kubeconform_version}/kubeconform-linux-${arch}.tar.gz" \
    "$kubeconform_sha"
linter_version=v0.8.3
install_tool kube-linter \
    "https://github.com/stackrox/kube-linter/releases/download/${linter_version}/${linter_asset}" \
    "$linter_sha"
