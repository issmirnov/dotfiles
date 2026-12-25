"""bin/orca-agent-priority and its units in systemd/.

The script runs against a fake systemctl that is the only command on PATH, so a
test can never reach the real user manager.
"""
import configparser, os, pathlib, subprocess, sys, tempfile, textwrap, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bin" / "orca-agent-priority"
SYSTEMD = ROOT / "systemd"

# Answers list-units from $FAKE/slices, show -P CPUWeight from $FAKE/weight.<unit>
# ("[not set]" when absent), and records every call in $FAKE/calls. set-property
# stores the weight, like systemd, or exits 1 for a unit named in $FAKE/fail.
FAKE_SYSTEMCTL = textwrap.dedent(
    """\
    #!{python}
    import os, pathlib, sys
    fake = pathlib.Path(os.environ["FAKE"])
    args = sys.argv[1:]
    with open(fake / "calls", "a") as f:
        f.write(" ".join(args) + "\\n")
    if args[:2] == ["--user", "list-units"]:
        sys.stdout.write((fake / "slices").read_text())
    elif args[:3] == ["--user", "show", "-P"]:
        w = fake / ("weight." + args[-1])
        print(w.read_text().strip() if w.exists() else "[not set]")
    elif args[:2] == ["--user", "set-property"]:
        fail = fake / "fail"
        if fail.exists() and args[-2] in fail.read_text().split():
            sys.exit(1)
        (fake / ("weight." + args[-2])).write_text(args[-1].split("=")[1])
    """
)

# Records the call and returns at once. If $FAKE/new exists, its lines join the slice
# list: a slice Orca creates while the script runs.
FAKE_SLEEP = textwrap.dedent(
    """\
    #!{python}
    import os, pathlib, sys
    fake = pathlib.Path(os.environ["FAKE"])
    with open(fake / "calls", "a") as f:
        f.write("sleep " + " ".join(sys.argv[1:]) + "\\n")
    new = fake / "new"
    if new.exists():
        with open(fake / "slices", "a") as f:
            f.write(new.read_text())
    """
)

DAEMON = "orca_ptys_orca_daemon_3461ee00_0453_4c91_9d44_93f452d8c185.slice"
HOST = "orca_ptys_orca_terminal_host_20eba580_b974_44be_9d2b_5cb0838688c5.slice"
OLD = "orca_ptys_orca_daemon_92d3ad75_0d6a_4615_94a1_83ca4496723a.slice"


class Script(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = pathlib.Path(self.tmp.name)
        bindir = self.fake / "bin"
        bindir.mkdir()
        for name, body in (("systemctl", FAKE_SYSTEMCTL), ("sleep", FAKE_SLEEP)):
            fake = bindir / name
            fake.write_text(body.format(python=sys.executable))
            fake.chmod(0o755)
        self.env = {"PATH": str(bindir), "FAKE": str(self.fake)}
        (self.fake / "slices").write_text(
            f"{DAEMON} loaded active active Slice /x\n"
            f"{HOST} loaded active active Slice /y\n"
            f"{OLD} loaded active active Slice /z\n"
        )
        (self.fake / f"weight.{OLD}").write_text("20\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, **env):
        return subprocess.run(
            [str(SCRIPT)], env={**self.env, **env}, capture_output=True, text=True, timeout=10
        )

    def calls(self, verb):
        lines = (self.fake / "calls").read_text().splitlines()
        return [l for l in lines if l.split()[1] == verb]

    def test_lists_only_orca_ptys_slices(self):
        self.run_script()
        listed = self.calls("list-units")
        self.assertEqual(len(listed), 2)
        for l in listed:
            self.assertIn("--type=slice", l)
            self.assertTrue(l.endswith(" orca_ptys_*"), l)

    def test_a_slice_created_mid_run_gets_the_weight(self):
        # systemd drops path events while the service runs, so the second look after
        # the pause is what catches a slice Orca starts during the first.
        new = "orca_ptys_orca_daemon_aaaaaaaa_bbbb_cccc_dddd_eeeeeeeeeeee.slice"
        (self.fake / "new").write_text(f"{new} loaded active active Slice /n\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = (self.fake / "calls").read_text().splitlines()
        self.assertIn("sleep 1", lines)
        self.assertEqual(lines[-1], f"--user set-property --runtime {new} CPUWeight=20")

    def test_sets_unweighted_slices_and_skips_weighted_ones(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            self.calls("set-property"),
            [
                f"--user set-property --runtime {DAEMON} CPUWeight=20",
                f"--user set-property --runtime {HOST} CPUWeight=20",
            ],
        )

    def test_weight_override(self):
        self.run_script(ORCA_AGENT_CPU_WEIGHT="10")
        sets = self.calls("set-property")
        self.assertEqual(len(sets), 3)
        self.assertTrue(all(s.endswith(" CPUWeight=10") for s in sets), sets)

    def test_a_failed_write_is_logged_and_the_run_still_succeeds(self):
        # A slice can vanish between list-units and set-property. A nonzero exit would
        # leave the service failed, so the script logs it and goes on. The failing slice
        # comes last, where the loop's status would become the script's.
        (self.fake / "slices").write_text(
            f"{DAEMON} loaded active active Slice /x\n{HOST} loaded active active Slice /y\n"
        )
        (self.fake / "fail").write_text(HOST)
        r = self.run_script()
        self.assertEqual(r.returncode, 0)
        self.assertIn(HOST, r.stderr)
        self.assertIn(f"--user set-property --runtime {DAEMON} CPUWeight=20", self.calls("set-property"))


def unit(path):
    p = configparser.ConfigParser(strict=False, interpolation=None)
    p.optionxform = str
    p.read(path)
    return p


class Units(unittest.TestCase):
    def test_service_has_no_start_limit(self):
        # Orca starts a dozen terminal scopes in a second; each one fires the path unit.
        # systemd's default limit (5 starts in 10 s) failed both units on 2026-12-17.
        self.assertEqual(unit(SYSTEMD / "orca-agent-priority.service")["Unit"]["StartLimitIntervalSec"], "0")

    def test_path_triggers_the_service(self):
        p = unit(SYSTEMD / "orca-agent-priority.path")
        self.assertEqual(p["Path"]["PathChanged"], "%t/systemd/transient")
        self.assertEqual(p["Path"]["Unit"], "orca-agent-priority.service")
        self.assertEqual(p["Install"]["WantedBy"], "default.target")

    def test_timer_reruns_the_service(self):
        # A slice made during the script's last look gets no path event; the timer
        # bounds that wait. With no Unit=, it starts orca-agent-priority.service.
        t = unit(SYSTEMD / "orca-agent-priority.timer")
        self.assertNotIn("Unit", t["Timer"])
        self.assertEqual(t["Timer"]["OnCalendar"], "*:0/5")
        self.assertEqual(t["Install"]["WantedBy"], "timers.target")

    def test_install_links_and_enables_every_file(self):
        conf = (ROOT / "ubuntu.conf.yaml").read_text()
        shipped = [SCRIPT, *SYSTEMD.glob("orca-agent-priority.*"), SYSTEMD / "orca_agents.slice.d" / "cpu-weight.conf"]
        self.assertEqual(len(shipped), 5)
        for f in shipped:
            self.assertIn(f"path: {f.relative_to(ROOT)}\n      force: true", conf)
        self.assertIn("enable --now orca-agent-priority.path orca-agent-priority.timer", conf)

    def test_orca_agents_slice_gets_the_script_default_weight(self):
        d = unit(SYSTEMD / "orca_agents.slice.d" / "cpu-weight.conf")
        self.assertEqual(d["Slice"]["CPUWeight"], "20")
        self.assertIn("ORCA_AGENT_CPU_WEIGHT:-20}", SCRIPT.read_text())

    def test_no_home_paths_in_shipped_files(self):
        for f in [SCRIPT, *SYSTEMD.glob("orca*")]:
            files = [f] if f.is_file() else list(f.iterdir())
            for g in files:
                self.assertNotIn("/home/", g.read_text(), g)


if __name__ == "__main__":
    unittest.main()
