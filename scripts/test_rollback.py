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
        self.repo = Path(temporary.name) / "work"
        self.repo.mkdir()
        self.origin = Path(temporary.name) / "origin.git"
        subprocess.run(["git", "init", "--bare", "-q", str(self.origin)], check=True)
        self.git("init", "-q", "-b", "rollback")
        self.git("remote", "add", "origin", str(self.origin))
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

    def advance_origin(self):
        subprocess.run(["git", "--git-dir", str(self.origin), "fetch", "-q",
                        str(self.repo), "refs/heads/rollback:refs/heads/main"], check=True)

    def rollback(self, commit):
        return subprocess.run([str(SCRIPT), commit], cwd=self.repo, text=True, capture_output=True)

    def test_rolls_back_release_but_preserves_detect_base(self):
        self.release("good")
        failed = self.release("bad")
        self.advance_origin()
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
        self.advance_origin()
        self.assertIn("does not match", self.rollback(failed).stderr)
        (self.repo / "dirty.txt").touch()
        self.assertNotEqual(self.rollback(current).returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), current)


    def test_rejects_branch_missing_fetched_main(self):
        self.release("good")
        failed = self.release("bad")
        self.advance_origin()
        self.git("switch", "-qc", "stale-rollback", failed)
        self.git("switch", "-q", "rollback")
        self.release("new")
        self.advance_origin()
        self.git("switch", "-q", "stale-rollback")
        result = self.rollback(failed)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must include current origin/main", result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), failed)

    def test_rejects_commit_that_did_not_change_release_state(self):
        self.release("good")
        (self.repo / "notes").write_text("unrelated\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Notes")
        unrelated = self.git("rev-parse", "HEAD")
        self.advance_origin()
        result = self.rollback(unrelated)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must change release-state.yaml", result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), unrelated)
