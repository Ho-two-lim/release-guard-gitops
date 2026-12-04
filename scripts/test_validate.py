import os
from pathlib import Path
import subprocess
import tempfile
import unittest


VALIDATE = Path(__file__).resolve().with_name("validate.sh")


class ValidateTests(unittest.TestCase):
    def test_requires_at_least_one_schema_valid_resource(self):
        with tempfile.TemporaryDirectory() as directory:
            bin_dir = Path(directory)
            tools = {
                "kustomize": """if [[ $1 == version ]]; then
    echo v5.8.3
else
    printf 'apiVersion: v1\\nkind: ConfigMap\\nmetadata: {name: test}\\n'
fi
""",
                "kubeconform": """if [[ $1 == -v ]]; then
    echo v0.8.0
    exit
fi
[[ ${!#} == - ]] && grep -x 'kind: ConfigMap' > /dev/null || exit 2
printf '%s\\n' "$TEST_SCHEMA_REPORT"
""",
                "kube-linter": "echo 0.8.3\n",
                "python3": "[[ $1 == scripts/test_network_matrix.py ]] && exit 0; echo 'Running policy checker'\n",
            }
            for name, body in tools.items():
                tool = bin_dir / name
                tool.write_text("#!/usr/bin/env bash\n" + body)
                tool.chmod(0o755)
            for found, valid, skipped in ((0, 0, 0), (1, 0, 1), (2, 1, 1)):
                with self.subTest(found=found, valid=valid, skipped=skipped):
                    report = (
                        f"Summary: {found} resource found parsing stdin - Valid: {valid}, "
                        f"Invalid: 0, Errors: 0, Skipped: {skipped}"
                    )
                    result = subprocess.run(
                        [str(VALIDATE)],
                        env=dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", TEST_SCHEMA_REPORT=report),
                        capture_output=True,
                        text=True,
                    )
                    self.assertIn(report, result.stdout)
                    if valid:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn("Running policy checker", result.stdout)
                    else:
                        self.assertEqual(result.returncode, 1)
                        self.assertIn("did not report any valid resources", result.stderr)
                        self.assertNotIn("Running policy checker", result.stdout)
