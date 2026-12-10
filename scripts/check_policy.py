#!/usr/bin/env python3
import argparse
import re
import sys
from pathlib import Path

import yaml


IMAGE = re.compile(r"[^@\s]+@sha256:([a-f0-9]{64})")
PLACEHOLDER = "sha256:" + "0" * 64
OWN_IMAGE_PREFIX = "ghcr.io/ho-two-lim/release-guard-"


def declared_placeholders(overlay):
    return {
        entry.get("newName", entry["name"])
        + (f":{entry['newTag']}" if entry.get("newTag") else "")
        + f"@{PLACEHOLDER}"
        for entry in overlay.get("images", [])
        if entry.get("digest") == PLACEHOLDER
    }


def fixture_issue(state, overlay, allow_fixture):
    fixture = state.get("fixture")
    if type(fixture) is not bool:
        return "release-state fixture must be a boolean"
    own_images = [
        entry["newName"] for entry in overlay.get("images", [])
        if entry.get("newName", "").startswith(OWN_IMAGE_PREFIX)
    ]
    if not own_images:
        return "overlay must declare first-party image packages"
    if any(name.endswith("-fixture") != fixture for name in own_images):
        return "first-party fixture image packages must match release-state fixture"
    if fixture and not allow_fixture:
        return "fixture releases require --allow-fixture"
    return None


def application_issue(resource, path):
    if path.name == "application.yaml":
        if resource.get("kind") != "Application" or resource.get("spec", {}).get("source", {}).get("targetRevision") != "main":
            return "base Application must target main"
    elif path.name == "application-fixture.patch.yaml":
        base = yaml.safe_load(path.with_name("application.yaml").read_text(encoding="utf-8"))
        expected = {
            "apiVersion": base["apiVersion"],
            "kind": "Application",
            "metadata": {key: base["metadata"][key] for key in ("name", "namespace")},
            "spec": {"source": {"targetRevision": "release-fixture"}},
        }
        if resource != expected:
            return "fixture Application patch must change only targetRevision to release-fixture"
    return None


def check(resource, placeholders, strict):
    """Yield (severity, message) for repository-specific policies."""
    kind = resource["kind"]
    spec = resource.get("spec", {})
    if kind in ("Deployment", "StatefulSet"):
        pod = spec["template"]["spec"]
        for container in pod["containers"] + pod.get("initContainers", []):
            image = container.get("image", "")
            env = {item.get("name"): item.get("value") for item in container.get("env", [])}
            if "RG_IMAGE" in env and env["RG_IMAGE"] != image:
                yield "error", "RG_IMAGE must equal the container image"
            if any(mark in (env.get("RG_IMAGE_PULL_SECRET") or "") for mark in ("@", "/", ":")):
                yield "error", "RG_IMAGE_PULL_SECRET must be a Secret name, not an image reference"
            if not IMAGE.fullmatch(image):
                yield "error", "image must use a sha256 digest"
            elif image.endswith(f"@{PLACEHOLDER}"):
                if strict or image not in placeholders:
                    yield "error", "placeholder image digest is forbidden"
                else:
                    yield "warning", "placeholder image digest; replace it before deployment"
    elif kind == "Route":
        tls = spec.get("tls", {})
        if tls.get("termination") != "edge" or tls.get("insecureEdgeTerminationPolicy") != "Redirect":
            yield "error", "Route must use edge TLS and redirect HTTP"
    elif kind == "AppProject":
        if spec.get("clusterResourceWhitelist") != []:
            yield "error", "AppProject must explicitly forbid cluster-scoped resources"
        sources = spec.get("sourceRepos", []) + spec.get("sourceNamespaces", [])
        destinations = [value for destination in spec.get("destinations", [])
                        for value in destination.values()]
        if any(re.search(r"[*?\[\]]", value) for value in sources + destinations):
            yield "error", "AppProject sources and destinations must be explicit"
    elif kind == "Application":
        automated = spec.get("syncPolicy", {}).get("automated") or {}
        if automated.get("prune") is True:
            yield "error", "Application automated prune is forbidden"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--allow-fixture", action="store_true")
    parser.add_argument("--overlay", required=True, type=Path)
    parser.add_argument("--release-state", required=True, type=Path)
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()

    try:
        overlay = yaml.safe_load(args.overlay.read_text(encoding="utf-8"))
        placeholders = declared_placeholders(overlay)
        state = yaml.safe_load(args.release_state.read_text(encoding="utf-8"))
        issue = fixture_issue(state, overlay, args.allow_fixture)
    except (OSError, yaml.YAMLError, AttributeError, KeyError, TypeError):
        print("Invalid overlay or release-state manifest", file=sys.stderr)
        return 1

    failed = issue is not None
    if issue:
        print(f"{args.release_state}: error: {issue}", file=sys.stderr)
    if args.strict and placeholders:
        print(f"{args.overlay}: error: placeholder image digest is forbidden", file=sys.stderr)
        failed = True
    for path in args.manifests:
        try:
            with path.open(encoding="utf-8") as manifest:
                resources = list(yaml.safe_load_all(manifest))
                if path.name in {"application.yaml", "application-fixture.patch.yaml"}:
                    issue = (application_issue(resources[0], path) if len(resources) == 1
                             else "Application file must contain one manifest")
                    if issue:
                        print(f"{path}: error: {issue}", file=sys.stderr)
                        failed = True
                for resource in resources:
                    if resource is None:
                        continue
                    for severity, message in check(resource, placeholders, args.strict):
                        name = resource.get("metadata", {}).get("name", "<unnamed>")
                        print(f"{path}: {resource['kind']}/{name}: {severity}: {message}", file=sys.stderr)
                        failed |= severity == "error"
        except (OSError, yaml.YAMLError, AttributeError, KeyError, TypeError):
            print(f"{path}: malformed manifest", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
