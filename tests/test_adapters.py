from dep_layer_gate.tokens import tokenize
from tests.support import Fixture


class PythonTests(Fixture):
    def test_cross_root_nested_relative_and_type_checking(self):
        self.doc["roots"].append(dict(adapter="python", path="lib/app", package="app"))
        self.module("app", "lib/app/__init__.py")
        self.module("worker", "lib/app/work.py", """
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    import pkg.a
    __import__(symbol)
else:
    from pkg import c
if typing.TYPE_CHECKING:
    from pkg import a
def work():
    from . import constant
    import pkg.b as b
""")
        self.source("a", """
from app import work
from .b import thing
import collections
""")
        self.assertEqual({"a": {"worker", "b"}, "b": set(), "c": set(), "app": set(),
                          "worker": {"app", "b", "c"}}, self.analyze().graph)

    def test_dynamic_calls(self):
        self.source("a", """
import importlib
importlib.import_module('pkg.b')
__import__(name='pkg.c')
importlib.import_module(NAME)
__import__(factory())
""")
        self.source("b", "importlib.import_module('.c', __package__)")
        result = self.analyze()
        self.assertEqual({"b", "c"}, result.graph["a"])
        self.assertEqual({"c"}, result.graph["b"])
        problem, = result.findings
        self.assertEqual([5, 6], [s["line"] for s in problem["sites"]])

    def test_bad_source_is_input_error(self):
        self.source("a", "def invalid(:")
        self.assertIn("cannot parse Python", self.call("check", code=3))
        self.call("graph", "--out-dir", self.report, code=3)


class JavascriptTests(Fixture):
    def setUp(self):
        super().setUp()
        self.init("jsts")

    def test_forms_extensions_and_aliases(self):
        self.doc["roots"].append(dict(adapter="jsts", path="scripts"))
        self.doc["aliases"] = {"@/*": "./src/*", "entry": "src/b.ts", "note": "repo"}
        self.module("script", "scripts/build.mjs")
        self.module("view", "src/view/index.tsx")
        self.module("types", "src/types.d.ts")
        self.module("mts", "src/lib.mts")
        self.module("js", "src/file.js")
        self.module("generated", "src/routeTree.gen.ts")
        self.source("a", """
import type { B } from "entry"
export type { C } from "./c.js"
import "../scripts/build.mjs";
import x = require("@/lib");
import("./view", {with: {type: "json"}})
export * as api from "./file"
import "a-package"
import type * as T from "./types"
require("./routeTree.gen")
""")
        self.assertEqual(set(self.analyze().modules) - {"a"}, self.analyze().graph["a"])

    def test_tsconfig_paths_and_base_url(self):
        self.doc["aliases"] = "tsconfig"
        self.write("tsconfig.json", """
        { // project
          "compilerOptions": {
            "baseUrl": "./src", /* keep this */
            "paths": {"@/*": ["missing/*", "./*"], "alias": ["./c.ts"],},
          },
        }""")
        self.source("a", "import '@/b'; export {C} from 'alias';")
        self.assertEqual({"b", "c"}, self.analyze().graph["a"])
        self.write("tsconfig.json", "{}")
        self.call("check", code=2)

    def test_lexical_noise_and_non_literals(self):
        self.source("a", """
// import './b'
/* export * from './b' */
const string = "require('./b')"
const pattern = /import('.\\/b')/g;
const template = \x60outer \x24{ \x60require('./b')\x60 }\x60
if (ok) /require(fake)/.test(source)
const quotient = a / b / c;
import.meta.url
require('./c')
import('./b' + suffix)
require(path)
""")
        result = self.analyze()
        self.assertEqual({"c"}, result.graph["a"])
        self.assertEqual([11, 12], [s["line"] for s in result.findings[0]["sites"]])

    def test_tsx_markup(self):
        self.module("page", "src/page.tsx", """
import {A} from "./a"
export default () => <div>Don't count require(x) here <b>{import("./b")}</b></div>
""")
        result = self.analyze()
        self.assertEqual({"a", "b"}, result.graph["page"])
        self.assertFalse(result.findings)

    def test_tsx_generic_jsx_tags(self):
        self.module("page", "src/page.tsx", """
import {A} from "./a"
import {B} from "./b"
const nested = 1 < 2 && 3 > 2
const also = left < right
export default function Page() {
  return (
    <div>
      <SegmentedToggle<ZoomedLoupeMode>
        value={mode}
        onChange={setMode}
      />
      <OpsTabList<TabId> items={items} />
      <Pair<Key, Value> left={key} right={value}></Pair>
      <Box<Foo<Bar>> title="nested">{require("./c")}</Box>
      <Wrap<Map<string, List<Item>>> />
      <Ui.Select<Mode, Option> />
      <Fn<() => void> run={load} />
      <Bound<T extends Mode> />
      {import("./b")}
    </div>
  )
}
""")
        result = self.analyze()
        self.assertEqual({"a", "b", "c"}, result.graph["page"])
        self.assertFalse(result.findings)

    def test_tsx_generic_jsx_keeps_comparisons_and_imports(self):
        self.module("view", "src/view.tsx", """
import type { Mode } from "./a"
const smaller = count < limit
const tagged = tag < other
export const node = <Panel>{require("./c")}</Panel>
const load = () => import("./b")
function identity<T>(value: T) { return value }
const copy = <T,>(value: T) => value
""")
        result = self.analyze()
        self.assertEqual({"a", "b", "c"}, result.graph["view"])
        self.assertFalse(result.findings)
        self.assertEqual(
            [("word", "const"), ("word", "x"), ("symbol", "=")],
            [(token.kind, token.value) for token in tokenize("const x = <Comp<T> />", tsx=True)])
        self.assertEqual(
            [("word", "const"), ("word", "x"), ("symbol", "="), ("word", "a"),
             ("symbol", "<"), ("word", "b")],
            [(token.kind, token.value) for token in tokenize("const x = a < b", tsx=True)])

    def test_unreadable(self):
        for source in ("/* open", "import('oops'", 'import "broken', "import { x ]",
                       "import { x } from ;", "const x = /invalid", "import()"):
            with self.subTest(source=source):
                self.source("a", source)
                self.call("check", code=3)


class GodotTests(Fixture):
    def setUp(self):
        super().setUp()
        self.init("gdscript")
        self.write("project.godot", '[autoload]\nGameState="*res://src/c.gd"\n[editor]\n')

    def test_classes_autoloads_and_noise(self):
        self.source("b", "class_name Widget\nextends Node")
        self.source("a", "extends Widget\nvar state = GameState\n")
        self.write(".godot/global_script_class_cache.cfg",
                   'list=[{\n"class": &"Widget",\n"path": "res://src/b.gd"\n}]')
        self.assertEqual({"b", "c"}, self.analyze().graph["a"])
        self.source("a", """
# Widget.new()
var s = 'GameState'
var m = \"\"\"load(variable)
Widget\"\"\"
""")
        self.assertFalse(self.analyze().edges)
        for form in ["var x: Widget", "Widget.new()", "Widget.static_method()"]:
            self.source("a", form)
            self.assertEqual({"b"}, self.analyze().graph["a"])
        for form in ['root.get_node("GameState")', 'get_node_or_null("GameState")',
                     'get_node(^"/root/GameState")']:
            self.source("a", form)
            self.assertEqual({"c"}, self.analyze().graph["a"])
        self.source("b", "class_name Renamed")
        self.assertIn("class_cache", self.call("check", code=3))

    def test_loads_extends_scenes_resources_and_uid(self):
        self.write("src/b.gd.uid", "uid://b\n")
        self.module("scene", "src/view.tscn", """
[gd_scene format=3]
[ext_resource type="Script" path="uid://b" id="1"]
[node name="View"]
script = ExtResource("1")
""")
        self.module("resource", "src/file.tres", """
[gd_resource format=3]
[ext_resource path="res://src/view.tscn" type="PackedScene" id=2]
[ext_resource path="res://src/c.gd" type="Script" id=3]
script = ExtResource(3)
""")
        self.source("a", """
extends "res://src/b.gd"
get_tree().change_scene_to_file("res://src/view.tscn")
ResourceLoader.load("res://src/file.tres")
preload("res://src/c.gd")
""")
        result = self.analyze()
        self.assertEqual({"b", "c", "scene", "resource"}, result.graph["a"])
        self.assertEqual({"scene", "c"}, result.graph["resource"])
        self.assertEqual({"b"}, result.graph["scene"])
        self.source("a", 'load("uid://b")')
        self.assertEqual({"b"}, self.analyze().graph["a"])

    def test_dynamic_asset_and_code(self):
        self.source("a", """
load("res://assets/" + name + ".ogg")
load("res://image.png")
load(path)
preload("res://" + name + ".gd")
load("res://music/%s.mp3" % track)
""")
        finding, = self.analyze().findings
        self.assertEqual([4, 5], [site["line"] for site in finding["sites"]])

    def test_lfs_and_malformed_resources(self):
        for ext in ("tscn", "tres"):
            path = "src/view." + ext
            self.write(path, "version https://git-lfs.github.com/spec/v1\noid sha256:abc\n")
            self.assertIn("LFS objects not fetched", self.call("check", code=3))
            self.write(path, 'script = ExtResource("missing")')
            self.call("check", code=3)
            self.write(path, '[ext_resource path="uid://unknown" id="x"]')
            self.call("check", code=3)
            self.write(path, "[gd_scene format=3]")
