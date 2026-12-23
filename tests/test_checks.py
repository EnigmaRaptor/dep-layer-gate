import itertools
import unittest

from dep_layer_gate import graph
from dep_layer_gate.config import RULES
from tests.support import Fixture, entry


class Checks(Fixture):
    def test_all_violation_kinds_in_each_language(self):
        for adapter in ("python", "jsts", "gdscript"):
            with self.subTest(adapter=adapter):
                self.init(adapter)
                self.imports("a", "b", "c", dynamic=True)
                self.imports("b", "a", "c")
                self.imports("c", "b")
                a, b, c = self.doc["modules"]
                a["context"] = "orders"
                b.update(context="accounts", layer="ui")
                self.doc.update(
                    contexts=[dict(name="orders", isolated_from=["accounts"])],
                    fan_in_cap=dict(default=1),
                    shared_kernels=[dict(module="c", owner="infra", consumers=["b"],
                                         rationale="common interface")])
                self.source("orphan", "")
                self.module("conflict", self.path("overlap"))
                a["match"].append(self.path("overlap"))
                self.doc["modules"].append(dict(name="ghost", match=["absent"], layer="ui"))
                self.policy["entries"] = [entry("upward_dependency", link=None),
                                          entry("cycle", id="old")]
                result = self.check(1)
                findings = result["violations"]
                self.assertEqual(set(RULES), {v["kind"] for v in findings})
                cycle, = [v for v in findings if v["kind"] == "cycle"]
                self.assertEqual(cycle["modules"], ["a", "b", "c"])
                self.assertEqual([(e["source"], e["target"], e["file"], e["line"])
                                  for e in cycle["witness"]],
                                 [("a", "b", self.path("a"), 1), ("b", "a", self.path("b"), 1)])
                self.assertEqual(2, sum(v["kind"] == "isolated_context_dependency" for v in findings))
                self.assertIn("baseline_entry_unlinked", self.call("baseline", "verify", code=1))
                self.assertIn("stale_baseline_entry", self.call("baseline", "show", code=1))

    def test_declared_dynamic_edges_in_each_language(self):
        for adapter in ("python", "jsts", "gdscript"):
            with self.subTest(adapter=adapter):
                self.init(adapter)
                self.imports("a", dynamic=True)
                self.doc["dynamic_loads"] = [
                    dict(file=self.path("a"), line=1, targets=[self.path("b"), self.path("c")],
                         reason="select implementation")]
                result = self.analyze()
                self.assertEqual(result.graph["a"], {"b", "c"})
                self.assertFalse(result.findings)
                self.doc["dynamic_loads"][0]["line"] = 2
                self.assertEqual("unresolved_dynamic_load", self.check(1)["violations"][0]["kind"])

    def test_declared_external_and_excluded_targets_are_ignored(self):
        self.imports("a", dynamic=True)
        self.source("tests/helper", "broken syntax")
        self.write("other/external.py", "broken syntax")
        self.doc["exclude"] = [dict(glob="**/tests/**", reason="test support")]
        self.doc["dynamic_loads"] = [dict(file=self.path("a"), line=1,
            targets=[self.path("b"), self.path("tests/helper"), "other/external.py"],
            reason="plugin registry")]
        self.assertEqual({"b"}, self.analyze().graph["a"])

    def test_same_layer_cycle_ratchets_and_stays_visible(self):
        self.imports("a", "b")
        self.imports("b", "a")
        self.assertEqual(1, self.check(1)["summary"]["total"])
        self.call("baseline", "verify")
        self.policy["entries"] = [entry("cycle")]
        self.assertEqual({"total": 1, "failed": 0, "baselined": 1}, self.check()["summary"])
        self.assertIn("modules=a,b witness=a -> b (src/a.py:1), b -> a (src/b.py:1)",
                      self.call("baseline", "show"))
        self.call("baseline", "verify")
        self.source("b", "")
        self.assertEqual("stale_baseline_entry", self.check(1)["violations"][0]["kind"])
        self.call("baseline", "verify", code=1)

    def test_line_drift_rename_and_duplicates(self):
        self.source("a", "\n\nimport pkg.b\nimport pkg.b")
        self.doc["modules"][1]["layer"] = "ui"
        self.policy["entries"] = [entry("upward_dependency")]
        result = self.check()
        self.assertEqual(1, result["summary"]["total"])
        self.assertEqual(3, result["violations"][0]["line"])
        self.doc["modules"][0]["name"] = "renamed"
        result = self.check(1)
        self.assertEqual(["stale_baseline_entry", "upward_dependency"],
                         [v["kind"] for v in result["violations"]])

    def test_all_c1_through_c6_identities_can_be_baselined(self):
        self.imports("a", "b", "c", dynamic=True)
        self.imports("b", "a", "c")
        self.doc["modules"][1]["layer"] = "ui"
        self.doc["fan_in_cap"]["default"] = 1
        self.source("x", "")
        original = self.check(1)["violations"]
        self.policy["entries"] = [entry(v["kind"], v["source"], v["target"], id=str(i))
                                  for i, v in enumerate(original)]
        self.assertEqual(len(original), self.check()["summary"]["baselined"])

    def test_kernel_consumer_checked_even_below_cap(self):
        self.imports("a", "c")
        self.doc["shared_kernels"] = [dict(module="c", owner="team", consumers=["b"],
                                           rationale="messaging")]
        self.assertEqual("kernel_undeclared_consumer", self.check(1)["violations"][0]["kind"])
        self.doc["fan_in_cap"]["default"] = 0
        self.doc["shared_kernels"][0]["consumers"].append("a")
        self.check()

    def test_globs_self_edges_dead_and_exclusions(self):
        self.doc["modules"][0]["match"] = ["src/a*.py"]
        self.doc["modules"][1]["match"] = ["src/**/b.py"]
        self.doc["exclude"] = [dict(glob="**/tests/**", reason="test")]
        self.source("aa", "import pkg.a")
        self.imports("a", "aa", "tests.z")
        self.source("tests/z", "syntax error")
        self.source("sub/a", "")
        self.source("sub/b", "")
        result = self.analyze()
        self.assertFalse(result.edges)
        self.assertEqual(["src/sub/a.py"], [f["source"] for f in result.findings])


class Algorithms(unittest.TestCase):
    def test_reduction_preserves_reachability_and_has_no_shortcuts(self):
        vertices = range(5)
        pairs = list(itertools.combinations(vertices, 2))
        groups = [(v,) for v in vertices]
        for bits in range(1 << len(pairs)):
            full = {v: set() for v in vertices}
            edges = {}
            for i, (a, b) in enumerate(pairs):
                if bits & (1 << i):
                    full[a].add(b)
                    edges[a, b] = dict(file="source", line=i + 1)
            reduced = {v: set() for v in vertices}
            for edge in graph.reduced(groups, edges)["edges"]:
                reduced[edge["source"]].add(edge["target"])
            for v in vertices:
                self.assertEqual(graph.reachable(full, v), graph.reachable(reduced, v))
                for w in reduced[v]:
                    self.assertTrue(graph.reachable(reduced, w).isdisjoint(reduced[v]))

    def test_tarjan_against_mutual_reachability(self):
        vertices = "abcd"
        pairs = list(itertools.permutations(vertices, 2))
        for bits in range(1 << len(pairs)):
            g = {v: set() for v in vertices}
            for i, (a, b) in enumerate(pairs):
                if bits & (1 << i):
                    g[a].add(b)
            reach = {a: graph.reachable(g, a) for a in vertices}
            expected = {tuple(b for b in vertices if a == b or b in reach[a] and a in reach[b])
                        for a in vertices}
            self.assertEqual(sorted(expected), graph.components(g))

    def test_long_cycle_without_recursion(self):
        g = {i: {(i + 1) % 2000} for i in range(2000)}
        group, = graph.components(g)
        self.assertEqual(2000, len(graph.witness(g, group)))
