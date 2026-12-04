"""Check that the configured kube-linter rules catch individual regressions."""
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml


CONFIG = Path(__file__).resolve().parents[1] / ".kube-linter.yaml"
SAMPLE = """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: sample
  namespace: team4
spec:
  selector:
    matchLabels: {app: sample}
  strategy:
    type: RollingUpdate
    rollingUpdate: {maxUnavailable: 0}
  template:
    metadata:
      labels: {app: sample}
    spec:
      containers:
        - name: sample
          image: example.org/sample:v1
          ports: [{containerPort: 8080}]
          readinessProbe:
            httpGet: {path: /ready, port: 8080}
          resources:
            requests: {cpu: 100m, memory: 64Mi}
            limits: {cpu: 500m, memory: 128Mi}
          securityContext:
            runAsNonRoot: true
            allowPrivilegeEscalation: false
            capabilities: {drop: [ALL]}
            seccompProfile: {type: RuntimeDefault}
"""


class KubeLinterTests(unittest.TestCase):
    def test_policy_accepts_valid_and_rejects_invalid_deployments(self):
        executable = shutil.which("kube-linter")
        self.assertIsNotNone(executable, "UNVERIFIED: kube-linter is required for policy tests")
        sample = yaml.safe_load(SAMPLE)
        cases = (
            ("limits only", ("resources", "requests"), None,
             ("unset-cpu-requirements", "memory-request-required")),
            ("requests only", ("resources", "limits"), None,
             ("cpu-limit-required", "unset-memory-requirements")),
            ("fixed UID", ("securityContext", "runAsUser"), 1001, ("arbitrary-uid",)),
            ("no drop ALL", ("securityContext", "capabilities", "drop"), ["NET_RAW"],
             ("drop-all-capabilities",)),
            ("latest tag", ("image",), "example.org/sample:latest", ("latest-tag",)),
            ("digest with latest tag", ("image",), "example.org/sample:latest@sha256:" + "a" * 64,
             ("no-latest-with-digest",)),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.yaml"

            def lint(deployment):
                path.write_text(yaml.safe_dump(deployment), encoding="utf-8")
                return subprocess.run([executable, "lint", "--config", str(CONFIG), str(path)],
                                      capture_output=True, text=True)

            result = lint(sample)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for label, keys, value, checks in cases:
                with self.subTest(label=label):
                    invalid = deepcopy(sample)
                    field = invalid["spec"]["template"]["spec"]["containers"][0]
                    for key in keys[:-1]:
                        field = field[key]
                    if value is None:
                        field.pop(keys[-1])
                    else:
                        field[keys[-1]] = value
                    result = lint(invalid)
                    output = result.stdout + result.stderr
                    self.assertNotEqual(result.returncode, 0, output)
                    for check in checks:
                        self.assertIn(f"check: {check},", output)
            sample["spec"]["strategy"]["rollingUpdate"]["maxUnavailable"] = 1
            result = lint(sample)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("check: rolling-update-availability,", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
