"""Isolated repositories on disk, with no git or build tool required."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from dep_layer_gate import cli, config
from dep_layer_gate.checks import Analysis


def entry(kind, source="a", target="b", **overrides):
    item = dict(id="B-1", kind=kind, recorded="2026-12-22", link="#17")
    if kind == "cycle":
        item["modules"] = [target, source]
    else:
        item.update(source=source, target=target)
    return item | overrides


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.manifest = self.base / config.MANIFEST
        self.baseline = self.base / config.BASELINE
        self.report = self.base / "reports"
        self.init()

    def init(self, adapter="python", names="abc"):
        self.adapter = adapter
        self.ext = {"python": "py", "jsts": "ts", "gdscript": "gd"}[adapter]
        root = dict(path="src", adapter=adapter)
        if adapter == "python":
            root["package"] = "pkg"
        self.doc = dict(schema="dep-layer-gate/manifest/v1", repo="org/app", roots=[root],
                        layers=[dict(name="stable", rank=0), dict(name="ui", rank=1)],
                        modules=[], fan_in_cap=dict(default=10))
        self.policy = dict(schema="dep-layer-gate/baseline/v1", entries=[])
        for name in names:
            self.module(name, self.path(name))
        self.save()

    def module(self, name, file, content=""):
        self.doc["modules"].append(dict(name=name, match=[file], layer="stable"))
        self.write(file, content)

    def write(self, file, content):
        path = self.base / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def path(self, name):
        return f"src/{name}.{self.ext}"

    def source(self, name, code):
        return self.write(self.path(name), code)

    def imports(self, name, *targets, dynamic=False):
        template, call = {
            "python": ("import pkg.{}", "__import__(variable)"),
            "jsts": ("import './{}';", "require(variable)"),
            "gdscript": ('load("res://src/{}.gd")', "preload(variable)"),
        }[self.adapter]
        lines = [template.format(t) for t in targets]
        if dynamic:
            lines.append(call)
        self.source(name, "\n".join(lines))

    def save(self):
        self.write(config.MANIFEST, json.dumps(self.doc))
        self.write(config.BASELINE, json.dumps(self.policy))

    def analyze(self):
        self.save()
        doc = config.manifest(self.manifest)
        return Analysis(doc, config.baseline(self.baseline, doc["repo"])).run(self.base)

    def call(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                actual = cli.main([*map(str, args), "--manifest", str(self.manifest)])
            except SystemExit as exc:
                actual = exc.code
        self.assertEqual(code, actual, (out.getvalue(), err.getvalue()))
        return out.getvalue() + err.getvalue()

    def check(self, code=0):
        self.save()
        return json.loads(self.call("check", "--format", "json", code=code))
