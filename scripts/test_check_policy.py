import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

from check_policy import PLACEHOLDER, application_issue, check, declared_placeholders, fixture_issue


SCRIPT = Path(__file__).resolve().with_name("check_policy.py")
IMAGE_NAME = "example.org/a-new-component"
OWN_IMAGE_NAMES = ("release-guard-frontend", "release-guard-backend", "release-guard-new-component")


def workload(image):
    return {
        "kind": "Deployment",
        "spec": {"template": {"spec": {"containers": [{"image": image}]}}},
    }


class PolicyTests(unittest.TestCase):
    def test_backend_image_env_must_not_overwrite_pull_secret(self):
        image = "ghcr.io/ho-two-lim/release-guard-backend@sha256:" + "a" * 64
        good = workload(image)
        good["spec"]["template"]["spec"]["containers"][0]["env"] = [
            {"name": "RG_IMAGE", "value": image},
            {"name": "RG_IMAGE_PULL_SECRET", "value": "ghcr-pull"},
        ]
        self.assertEqual([], list(check(good, set(), True)))
        bad = workload(image)
        bad["spec"]["template"]["spec"]["containers"][0]["env"] = [
            {"name": "RG_IMAGE", "value": image},
            {"name": "RG_IMAGE_PULL_SECRET", "value": image},
        ]
        messages = [message for _, message in check(bad, set(), True)]
        self.assertTrue(any("RG_IMAGE_PULL_SECRET" in message for message in messages))

    def test_validation_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            overlay, state, manifest = (
                Path(directory) / name for name in ("overlay.yaml", "state.yaml", "manifest.yaml")
            )
            for placeholder, fixture in ((True, False), (False, True), (True, True), (False, False)):
                digest = PLACEHOLDER if placeholder else "sha256:" + "a" * 64
                images = [{"name": name, "newName": f"ghcr.io/ho-two-lim/{name}" + ("-fixture" if fixture else "")}
                          for name in OWN_IMAGE_NAMES]
                images.append({"name": IMAGE_NAME, "digest": digest})
                overlay.write_text(yaml.safe_dump({"images": images}))
                state.write_text(yaml.safe_dump({"fixture": fixture}))
                manifest.write_text(yaml.safe_dump(workload(f"{IMAGE_NAME}@{digest}")))
                for strict in (False, True):
                    for allow_fixture in (False, True):
                        with self.subTest(placeholder=placeholder, fixture=fixture,
                                          strict=strict, allow_fixture=allow_fixture):
                            command = [sys.executable, str(SCRIPT), "--overlay", str(overlay),
                                       "--release-state", str(state), str(manifest)]
                            if strict:
                                command.append("--strict")
                            if allow_fixture:
                                command.append("--allow-fixture")
                            result = subprocess.run(command, capture_output=True, text=True,
                                                    env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
                            expected_failure = (strict and placeholder) or (fixture and not allow_fixture)
                            self.assertEqual(result.returncode, int(expected_failure), result.stderr)
                            if placeholder and not strict:
                                self.assertIn("warning: placeholder image digest", result.stderr)

    def test_image_requires_digest_and_declared_placeholder(self):
        overlay = {"images": [{"name": "alias", "newName": IMAGE_NAME, "digest": PLACEHOLDER}]}
        placeholders = declared_placeholders(overlay)
        for image in (f"{IMAGE_NAME}:stable", f"other.example/image@{PLACEHOLDER}"):
            self.assertEqual(next(check(workload(image), placeholders, False))[0], "error")
        self.assertEqual(next(check(workload(f"{IMAGE_NAME}@{PLACEHOLDER}"), placeholders, False))[0],
                         "warning")

    def test_fixture_packages_must_match_release_state_even_if_allowed(self):
        for fixture in (False, True):
            for flags in ((False, False, False), (False, False, True),
                          (True, True, False), (True, True, True)):
                overlay = {"images": [
                    {"name": name, "newName": f"ghcr.io/ho-two-lim/{name}" + ("-fixture" if flag else "")}
                    for name, flag in zip(OWN_IMAGE_NAMES, flags)
                ]}
                with self.subTest(fixture=fixture, image_flags=flags):
                    issue = fixture_issue({"fixture": fixture}, overlay, allow_fixture=True)
                    self.assertEqual(issue is None, flags == (fixture,) * len(OWN_IMAGE_NAMES))

    def test_fixture_patch_may_change_only_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            base_path = Path(directory) / "application.yaml"
            fixture_path = base_path.with_name("application-fixture.patch.yaml")
            base = {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
                    "metadata": {"name": "release-guard", "namespace": "team4"},
                    "spec": {"source": {"targetRevision": "main"}}}
            base_path.write_text(yaml.safe_dump(base))
            patch = dict(base, spec={"source": {"targetRevision": "release-fixture"}})
            self.assertIsNone(application_issue(base, base_path))
            self.assertIsNone(application_issue(patch, fixture_path))
            self.assertIsNotNone(application_issue(patch, base_path))
            patch["spec"]["source"]["path"] = "somewhere-else"
            self.assertIsNotNone(application_issue(patch, fixture_path))

    def test_route_requires_tls_redirect(self):
        route = {"kind": "Route", "spec": {"tls": {"termination": "edge"}}}
        self.assertTrue(list(check(route, set(), False)))
        route["spec"]["tls"]["insecureEdgeTerminationPolicy"] = "Redirect"
        self.assertFalse(list(check(route, set(), False)))

    def test_appproject_requires_empty_cluster_allowlist_and_explicit_scopes(self):
        spec = {"clusterResourceWhitelist": [], "sourceRepos": ["https://example.org/team/repo.git"],
                "destinations": [{"server": "https://kubernetes.default.svc", "namespace": "team4"}]}
        self.assertFalse(list(check({"kind": "AppProject", "spec": spec}, set(), False)))
        for field, value in (
            ("clusterResourceWhitelist", [{"kind": "Namespace"}]),
            ("sourceRepos", ["https://example.org/*"]),
            ("sourceNamespaces", ["team?"]),
            ("destinations", [{"namespace": "tenant-*"}]),
            ("destinations", [{"server": "*"}]),
        ):
            with self.subTest(field=field, value=value):
                project = {"kind": "AppProject", "spec": dict(spec, **{field: value})}
                self.assertTrue(list(check(project, set(), False)))

    def test_application_prune_must_not_be_enabled(self):
        for prune in (True, False):
            resource = {"kind": "Application", "spec": {"syncPolicy": {"automated": {"prune": prune}}}}
            self.assertEqual(bool(list(check(resource, set(), False))), prune)


if __name__ == "__main__":
    unittest.main()
