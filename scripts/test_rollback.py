from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("rollback.sh")
STATE = Path("deploy/rosa/release-state.yaml")


class RollbackTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.git("init", "-q", "-b", "rollback")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        (self.repo / STATE).parent.mkdir(parents=True)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def release(self, revision):
        (self.repo / STATE).write_text(f"sourceCommit: {revision}\nfixture: false\n")
        (self.repo / "image.txt").write_text(f"{revision}\n")
        self.git("add", ".")
        self.git("commit", "-qm", f"Release {revision}")
        return self.git("rev-parse", "HEAD")

    def rollback(self, commit):
        return subprocess.run([str(SCRIPT), commit], cwd=self.repo, text=True, capture_output=True)

    def test_rolls_back_release_but_preserves_detect_base(self):
        self.release("good")
        failed = self.release("bad")
        (self.repo / "unrelated.txt").write_text("keep\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Unrelated change")
        result = self.rollback(failed)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("show", "HEAD:image.txt"), "good")
        self.assertEqual(self.git("show", f"HEAD:{STATE}"), self.git("show", f"{failed}:{STATE}"))
        self.assertEqual(self.git("show", "HEAD:unrelated.txt"), "keep")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_rejects_stale_release_and_dirty_worktree(self):
        failed = self.release("bad")
        current = self.release("new")
        self.assertNotEqual(self.rollback(failed).returncode, 0)
        (self.repo / "dirty.txt").touch()
        self.assertNotEqual(self.rollback(current).returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), current)
