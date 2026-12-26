"""Tests for bin/agy, the shim that raises Antigravity's OOM score to 700 and
then runs the real agy.

Each test builds a temporary PATH with a copy of the shim and a fake agy. The
fake is a Python script that prints its PID, its oom_score_adj and its
arguments. Raising a score needs no privileges, so the tests run as a normal
user.

    python3 -m unittest -v tests.test_agy_shim
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
SHIM = REPO / "bin" / "agy"

FAKE = f"""#!{sys.executable} -I
import json, os, sys
with open(f"/proc/{{os.getpid()}}/oom_score_adj") as fh:
    score = int(fh.read())
print(json.dumps({{"pid": os.getpid(), "score": score, "argv": sys.argv[1:]}}))
"""


def own_score():
    return int(pathlib.Path("/proc/self/oom_score_adj").read_text())


def set_own_score(value):
    def preexec():
        with open("/proc/self/oom_score_adj", "w") as fh:
            fh.write(str(value))
    return preexec


@unittest.skipUnless(sys.platform.startswith("linux"), "oom_score_adj exists only on Linux")
class AgyShim(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.shim_dir = self.root / "dotbin"
        self.real_dir = self.root / "local-bin"
        self.shim_dir.mkdir()
        self.real_dir.mkdir()
        self.shim = self.shim_dir / "agy"
        shutil.copy2(SHIM, self.shim)
        self.fake = self.real_dir / "agy"
        self.fake.write_text(FAKE)
        self.fake.chmod(0o755)

    def run_shim(self, path, args=(), argv0=None, preexec_fn=None, cwd=None):
        proc = subprocess.Popen(
            [str(argv0 or self.shim), *args],
            env={"PATH": path},
            cwd=cwd or self.root,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            preexec_fn=preexec_fn,
        )
        out, err = proc.communicate(timeout=30)
        return proc.pid, proc.returncode, out, err

    def test_raises_to_700_and_execs_the_real_agy_in_the_same_process(self):
        if own_score() >= 700:
            self.skipTest("this process already scores 700 or more, so nothing can be raised")
        pid, code, out, err = self.run_shim(f"{self.shim_dir}:{self.real_dir}", ["acp"])
        self.assertEqual((code, err), (0, ""))
        got = json.loads(out)
        self.assertEqual(got["score"], 700)
        self.assertEqual(got["pid"], pid)
        self.assertEqual(got["argv"], ["acp"])

    def test_passes_arguments_through_unchanged(self):
        args = ["acp", "--add-dir", "/tmp/a b", "*", "", "--x=$HOME"]
        _, code, out, err = self.run_shim(f"{self.shim_dir}:{self.real_dir}", args)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["argv"], args)

    def test_never_lowers_a_higher_score(self):
        if own_score() > 900:
            self.skipTest("this process scores above 900 and cannot lower itself to 900")
        _, code, out, err = self.run_shim(
            f"{self.shim_dir}:{self.real_dir}", preexec_fn=set_own_score(900))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["score"], 900)

    def test_skips_itself_through_a_symlinked_directory(self):
        # ~/bin/dotbin is a symlink to ~/.dotfiles/bin, and both are on PATH.
        link_dir = self.root / "bin-dotbin"
        link_dir.symlink_to(self.shim_dir)
        path = f"{link_dir}:{self.shim_dir}:{self.real_dir}"
        _, code, out, err = self.run_shim(path, ["--version"], argv0=link_dir / "agy")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["argv"], ["--version"])

    def test_fails_with_127_when_no_real_agy_is_on_path(self):
        _, code, out, err = self.run_shim(str(self.shim_dir))
        self.assertEqual((code, out), (127, ""))
        self.assertIn("no agy found on PATH", err)

    def test_ignores_an_agy_in_the_current_directory(self):
        # An empty PATH entry means the current directory; the shim skips it.
        _, code, out, err = self.run_shim(f":{self.shim_dir}:", cwd=self.real_dir)
        self.assertEqual((code, out), (127, ""))

    def test_silent_without_the_proc_file(self):
        # Stands in for macOS, where /proc does not exist.
        text = self.shim.read_text()
        self.assertIn("/proc/", text)
        self.shim.write_text(text.replace("/proc/", "/nonexistent-proc/"))
        before = own_score()
        _, code, out, err = self.run_shim(f"{self.shim_dir}:{self.real_dir}")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["score"], before)


if __name__ == "__main__":
    unittest.main()
