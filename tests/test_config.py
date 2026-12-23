import copy

from tests.support import Fixture, entry


class ConfigTests(Fixture):
    def setUp(self):
        super().setUp()
        self.doc.update(
            contexts=[dict(name="one", isolated_from=["two"]), dict(name="two")],
            shared_kernels=[dict(module="a", consumers=["b"], owner="team", rationale="IO")],
            exclude=[dict(glob="src/tests/**", reason="tests")],
            dynamic_loads=[dict(file=self.path("b"), line=1, targets=[self.path("a")],
                                reason="plugin")],
        )

    def test_unknown_keys_everywhere_and_notes(self):
        objects = [self.doc, self.doc["fan_in_cap"], self.policy]
        objects += [v[0] for v in self.doc.values() if isinstance(v, list)]
        for obj in objects:
            with self.subTest(keys=list(obj)):
                obj["note"] = "optional"
                self.check()
                obj["typo"] = True
                self.save()
                self.assertIn("unknown keys", self.call("check", code=2))
                del obj["typo"]
        self.policy["entries"] = [entry("cycle", typo="error")]
        self.save()
        self.call("baseline", "verify", code=2)

    def test_missing_malformed_duplicate_and_nonstandard_json(self):
        for path in (self.baseline, self.manifest):
            path.unlink()
            self.call("graph", "--out-dir", self.report, code=2)
            for content in ("{", "[]", "null", '{"n":NaN}', '{"a":1,"a":2}'):
                path.write_text(content)
                self.call("check", code=2)
            self.save()

    def test_manifest_schema(self):
        original = self.doc
        for keys, value in [
            (["roots", 0, "path"], "missing"),
            (["roots", 0, "path"], "../"),
            (["roots", 0, "package"], ""),
            (["roots", 0, "adapter"], "rust"),
            (["layers", 1, "rank"], 0),
            (["layers", 0, "rank"], True),
            (["layers", 0, "name"], "ui"),
            (["modules", 0, "name"], "b"),
            (["modules", 0, "layer"], "unknown"),
            (["modules", 0, "match"], []),
            (["modules", 0, "match"], [None]),
            (["modules", 0, "context"], {}),
            (["contexts", 0, "isolated_from"], ["unknown"]),
            (["schema"], "dep-layer-gate/manifest/v2"),
            (["fan_in_cap"], {}),
            (["fan_in_cap", "default"], -1),
            (["fan_in_cap", "counts"], "files"),
            (["exclude", 0, "reason"], "  "),
            (["aliases"], []),
            (["aliases"], {"@/*": False}),
            (["shared_kernels", 0, "consumers"], ["other"]),
            (["shared_kernels", 0, "module"], "other"),
            (["dynamic_loads", 0, "targets"], []),
            (["dynamic_loads", 0, "targets"], ["src/absent.py"]),
            (["dynamic_loads", 0, "line"], 0),
            (["dynamic_loads", 0, "reason"], None),
        ]:
            with self.subTest(keys=keys, value=value):
                obj = self.doc = copy.deepcopy(original)
                for part in keys[:-1]:
                    obj = obj[part]
                obj[keys[-1]] = value
                self.save()
                self.call("check", code=2)

    def test_kernel_required_fields(self):
        kernel = self.doc["shared_kernels"][0]
        for field in ("owner", "consumers", "rationale"):
            value = kernel.pop(field)
            self.save()
            self.call("check", code=2)
            kernel[field] = value

    def test_baseline_types_links_and_dates(self):
        self.imports("a", "b")
        self.doc["modules"][1]["layer"] = "ui"
        for link in [1, "123", "#5", "https://github.com/org/app/issues/7",
                     "docs/decisions/DR-0001.md"]:
            self.policy["entries"] = [entry("upward_dependency", link=link)]
            self.check()
        for entries in [
            [entry("cycle"), entry("cycle")],
            [entry("other")],
            [entry("cycle", modules=["a", "a"])],
            [entry("cycle") | {"source": "a"}],
            [entry("cycle", recorded="2026-02-30")],
            [entry("cycle", recorded="20260202")],
            [entry("cycle", link="docs/decisions/../escape")],
            [entry("cycle", link="https://github.com/other/repo/issues/2")],
            [entry("cycle", link=False)],
            [entry("cycle", link="no")],
            [entry("cycle", id="")],
            [entry("upward_dependency", target="")],
            [entry("uncovered_file", target="nonempty")],
        ]:
            with self.subTest(entries=entries):
                self.policy["entries"] = entries
                self.save()
                self.call("check", code=2)

    def test_missing_link_cannot_ratchet(self):
        self.imports("a", "b")
        self.imports("b", "a")
        item = entry("cycle")
        del item["link"]
        self.policy["entries"] = [item]
        findings = self.check(1)["violations"]
        self.assertEqual(["baseline_entry_unlinked", "cycle"], [v["kind"] for v in findings])
        self.call("baseline", "verify", code=1)
