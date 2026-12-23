import importlib.metadata
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

from dep_layer_gate import discovery
from tests.support import Fixture, entry

ROOT = Path(__file__).resolve().parents[1]


class CliTests(Fixture):
    def test_module_and_console_script(self):
        module = subprocess.run([sys.executable, "-m", "dep_layer_gate", "check",
                                 "--manifest", self.manifest], cwd=ROOT, capture_output=True)
        self.assertEqual(0, module.returncode, module.stderr)
        self.assertIn(b"0 violations", module.stdout)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
        self.assertEqual([], project["dependencies"])
        name = "dep-layer-gate"
        point = importlib.metadata.EntryPoint(name, project["scripts"][name], "console_scripts")
        with patch.object(sys, "argv", [name, "check", "--manifest", str(self.manifest)]), \
                patch("sys.stdout"):
            self.assertEqual(0, point.load()())

    def test_text_and_exit_codes(self):
        self.call("check")
        self.imports("a", "b")
        self.doc["modules"][1]["layer"] = "ui"
        self.save()
        self.assertEqual("upward_dependency a -> b (src/a.py:1) [STR-2]\n"
                         "1 violations, 1 failing, 0 baselined\n", self.call("check", code=1))
        self.source("a", "invalid(")
        self.call("check", code=3)
        self.manifest.unlink()
        self.call("check", code=2)
        for args in [("check", "--format", "xml"), ("check", "--warn-only"),
                     ("baseline", "write"), ("graph", "--ignore"), ("bad",)]:
            self.call(*args, code=4)

    def test_read_only_and_custom_paths(self):
        self.imports("a", "b")
        self.imports("b", "a")
        self.policy["entries"] = [entry("cycle")]
        self.save()
        paths = [self.manifest, self.baseline]
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        self.call("check", "--report-dir", self.report)
        self.call("baseline", "verify")
        self.call("baseline", "show")
        self.call("graph", "--out-dir", self.report)
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths])
        self.manifest = self.manifest.rename(self.base / "custom.json")
        custom = self.baseline.rename(self.base / "graph.json")
        self.call("check", "--baseline", custom)
        self.call("check", "--baseline", custom, "--report-dir", self.base, code=2)
        self.assertEqual(before[1][0], custom.read_bytes())

    def test_git_file_selection_and_walk_fallback(self):
        self.source("untracked", "invalid syntax")
        tracked = b"src/a.py\0src/b.py\0src/c.py\0"
        with patch.object(discovery.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout=tracked)) as run:
            self.call("check")
            self.assertEqual(["git", "ls-files", "-z"], run.call_args.args[0])
        with patch.object(discovery.subprocess, "run", side_effect=FileNotFoundError):
            self.call("check", code=3)
        with patch.object(discovery.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 1, stderr=b"index error")):
            self.call("check", code=3)

    def test_artifacts_are_offline_deterministic_and_use_full_graph(self):
        self.imports("a", "b", "c")
        self.imports("b", "c")
        self.doc["modules"][2].update(layer="ui", context="</script><script>bad()")
        self.policy["entries"] = [entry("upward_dependency", target="c")]
        self.save()
        output = self.call("check", "--report-dir", self.report, "--format", "json", code=1)
        first = {p.name: p.read_bytes() for p in self.report.iterdir()}
        self.assertEqual({"graph.json", "metrics.json", "graph.html"}, first.keys())
        self.call("graph", "--out-dir", self.report)
        self.assertEqual(first, {p.name: p.read_bytes() for p in self.report.iterdir()})
        self.assertEqual(output, self.call("check", "--format", "json", code=1))
        self.assertNotRegex(str(first), r"\d{4}-\d\d-\d\d|timestamp")
        html = first["graph.html"].decode()
        self.assertNotRegex(html, r"https?://|<script src|fetch\(|XMLHttpRequest|<link ")
        self.assertNotIn("<script>bad()", html)
        payload = json.loads(re.search(r'application/json">(.*?)</script>', html, re.S)[1])
        self.assertEqual(3, len(payload["edges"]))
        reduced = json.loads(first["graph.json"])
        self.assertEqual([(0, 1), (1, 2)], [(e["source"], e["target"]) for e in reduced["edges"]])
        stats = json.loads(first["metrics.json"])
        self.assertEqual(dict(modules=3, edges=3, violations_by_kind={"upward_dependency": 2},
                              baseline_size=1), stats["totals"])
        self.assertEqual({"count": 2, "upward": True}, stats["layer_matrix"]["stable"]["ui"])
        a, b, c = (stats["modules"][m] for m in "abc")
        self.assertEqual((2, 2, 1), (a["fan_out"], a["dependency_cone"], a["instability"]))
        self.assertEqual(0.5, b["instability"])
        self.assertEqual((2, 2, 0), (c["fan_in"], c["blast_radius"], c["instability"]))

    def test_cycle_group_before_reduction(self):
        self.module("d", "src/d.py")
        self.imports("a", "b", "c", "d")
        self.imports("b", "a")
        self.imports("c", "d")
        self.policy["entries"] = [entry("cycle")]
        self.save()
        self.call("check", "--report-dir", self.report)
        graph = json.loads((self.report / "graph.json").read_text())
        self.assertEqual(["a", "b"], graph["nodes"][0]["modules"])
        self.assertEqual(2, len(graph["nodes"][0]["internal_edges"]))
        self.assertEqual(2, len(graph["edges"]))
        stats = json.loads((self.report / "metrics.json").read_text())
        self.assertEqual(3, stats["modules"]["b"]["dependency_cone"])
        self.assertEqual(1, stats["modules"]["a"]["blast_radius"])
        self.assertEqual({"cycle": 1}, stats["totals"]["violations_by_kind"])
