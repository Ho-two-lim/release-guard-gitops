"""Verify the intended Ingress rules and Service selectors after Kustomize."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]
COMPONENT = "app.kubernetes.io/component"
# Ingress relationships from bb86a15, with the current OpenShift Router label.
EXPECTED = {
    ("frontend", "backend", 8080), ("monitoring", "backend", 8080),
    ("backend", "database", 5432), ("postgrest", "database", 5432),
    ("monitoring", "database", 5432),
    ("monitoring", "frontend", 8080), ("router", "frontend", 8080),
    ("frontend", "postgrest", 3000), ("backend", "postgrest", 3000),
    ("monitoring", "postgrest", 3000),
}
ROUTER = {"namespaceSelector": {"matchLabels": {"policy-group.network.openshift.io/ingress": ""}}}


def check(resources):
    pods = {
        resource["spec"]["template"]["metadata"]["labels"][COMPONENT]:
        resource["spec"]["template"]["metadata"]["labels"]
        for resource in resources if resource["kind"] in ("Deployment", "StatefulSet")
    }

    def selected(selector):
        return {component for component, labels in pods.items() if selector.items() <= labels.items()}

    def match_pods(selector):
        assert set(selector) == {"matchLabels"}, f"Expected explicit matchLabels: {selector}"
        matches = selected(selector["matchLabels"])
        assert matches, f"No Pod matches: {selector}"
        return matches

    actual = set()
    covered = set()
    for resource in resources:
        spec = resource.get("spec", {})
        name = resource["metadata"]["name"]
        if resource["kind"] == "Service":
            matches = selected(spec["selector"])
            assert matches == {resource["metadata"]["labels"][COMPONENT]}, f"Service {name} selects {matches}"
        if resource["kind"] != "NetworkPolicy":
            continue
        targets = match_pods(spec["podSelector"])
        assert "Ingress" in spec["policyTypes"], f"{name} must enforce Ingress"
        covered |= targets
        for rule in spec["ingress"]:
            assert rule.get("from") and rule.get("ports"), f"Unrestricted ingress in {name}"
            for peer in rule["from"]:
                if peer == ROUTER:
                    sources = {"router"}
                else:
                    assert set(peer) == {"podSelector"}, f"Unexpected ingress peer: {peer}"
                    sources = match_pods(peer["podSelector"])
                for port in rule["ports"]:
                    assert port.get("protocol", "TCP") == "TCP" and "endPort" not in port, port
                    actual.update((source, target, port["port"]) for source in sources for target in targets)
    assert covered == set(pods), f"Pods without ingress isolation: {set(pods) - covered}"
    assert actual == EXPECTED, f"Missing: {EXPECTED - actual}; unexpected: {actual - EXPECTED}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rendered", type=Path)
    args = parser.parse_args()
    if args.rendered:
        rendered = args.rendered.read_text(encoding="utf-8")
    else:
        if not shutil.which("kustomize"):
            print("UNVERIFIED: kustomize is required to check the network matrix", file=sys.stderr)
            return 1
        rendered = subprocess.check_output(["kustomize", "build", "deploy/rosa"], cwd=ROOT, text=True)
    check([resource for resource in yaml.safe_load_all(rendered) if resource])
    print("Network matrix and Service selectors passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
