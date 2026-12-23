"""Strict, read-only validation of the two v1 JSON documents."""

import json
import re
from datetime import date
from pathlib import Path

MANIFEST = "architecture.layers.json"
BASELINE = "architecture.baseline.json"
EXTENSIONS = {
    "python": (".py",),
    "jsts": (".ts", ".tsx", ".mts", ".js", ".mjs", ".d.ts"),
    "gdscript": (".gd", ".tscn", ".tres"),
}
RULES = {
    "upward_dependency": "STR-2",
    "cycle": "STR-1",
    "isolated_context_dependency": "STR-3",
    "uncovered_file": "STR-9",
    "ambiguous_file": "STR-9",
    "dead_module": "STR-9",
    "fan_in_exceeded": "STR-6",
    "kernel_undeclared_consumer": "STR-6",
    "unresolved_dynamic_load": "STR-1",
    "stale_baseline_entry": "STR-10",
    "baseline_entry_unlinked": "STR-10",
}
PAIR = {"upward_dependency", "isolated_context_dependency", "kernel_undeclared_consumer"}


class ConfigError(ValueError):
    pass


class InputError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ConfigError(message)


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def invalid_constant(value):
    raise ConfigError("invalid JSON constant")


def read_json(path):
    try:
        return json.loads(path.read_text("utf-8"), object_pairs_hook=unique_object,
                          parse_constant=invalid_constant)
    except (OSError, ValueError, RecursionError) as exc:
        raise ConfigError(f"{path.name}: missing, unreadable or invalid JSON") from exc


def string(value, field):
    require(isinstance(value, str) and value.strip() and
            not re.search(r"[\x00-\x1f\ud800-\udfff]", value), f"invalid {field}")
    return value


def fields(obj, required, optional=""):
    require(isinstance(obj, dict), "expected an object")
    missing = set(required.split()) - obj.keys()
    extra = obj.keys() - set((required + " " + optional + " note").split())
    require(not missing, f"missing fields {sorted(missing)}")
    require(not extra, f"unknown keys {sorted(extra)}")
    if "note" in obj:
        require(isinstance(obj["note"], str), "invalid note")


def array(items, name, minimum=0):
    require(isinstance(items, list) and len(items) >= minimum, f"invalid {name}")
    return items


def names(items, name, minimum=1):
    for item in array(items, name, minimum):
        string(item, name)
    require(len(set(items)) == len(items), f"duplicate in {name}")
    return set(items)


def relative(value, field):
    path = string(value, field)
    require(not Path(path).is_absolute() and ".." not in Path(path).parts
            and "\\" not in path, f"{field} must be repo-relative")
    return Path(path).as_posix()


def integer(value, field, minimum=0):
    require(type(value) is int and value >= minimum, f"invalid {field}")


def records(doc, key, required, optional="", unique=None, minimum=0):
    seen = set()
    for row in array(doc.get(key, []), key, minimum):
        fields(row, required, optional)
        if unique:
            value = string(row[unique], unique)
            require(value not in seen, f"duplicate {key}.{unique}")
            seen.add(value)
        yield row


def manifest(path):
    doc = read_json(path)
    fields(doc, "schema repo roots layers modules fan_in_cap",
           "exclude aliases contexts shared_kernels dynamic_loads")
    require(doc["schema"] == "dep-layer-gate/manifest/v1", "invalid manifest schema")
    string(doc["repo"], "repo")
    for root in records(doc, "roots", "path adapter", "package", minimum=1):
        p = root["path"] = relative(root["path"], "root")
        require((path.parent / p).is_dir(), f"missing root {p}")
        adapter = string(root["adapter"], "adapter")
        require(adapter in EXTENSIONS, "unknown adapter")
        if adapter == "python":
            package = string(root.get("package"), "package")
            require(all(part.isidentifier() for part in package.split(".")), "invalid package")
        else:
            require("package" not in root, "package only applies to python")
    for row in records(doc, "exclude", "glob reason"):
        relative(row["glob"], "glob")
        string(row["reason"], "reason")

    aliases = doc.get("aliases", {})
    if aliases != "tsconfig":
        require(isinstance(aliases, dict), "invalid aliases")
        for key, value in aliases.items():
            if key == "note":
                require(isinstance(value, str), "invalid note")
                continue
            string(key, "alias")
            relative(value, "alias path")
            require(key.count("*") <= 1 and value.count("*") <= 1, "invalid alias")

    layers = set()
    ranks = set()
    for layer in records(doc, "layers", "name rank", unique="name", minimum=1):
        integer(layer["rank"], "rank")
        require(layer["rank"] not in ranks, "duplicate layer rank")
        layers.add(layer["name"])
        ranks.add(layer["rank"])

    modules = set()
    contexts = set()
    for mod in records(doc, "modules", "name layer match", "context", "name", 1):
        modules.add(mod["name"])
        require(string(mod["layer"], "layer") in layers, "unknown layer")
        for pattern in names(mod["match"], "match"):
            relative(pattern, "match")
        if "context" in mod:
            contexts.add(string(mod["context"], "context"))
    isolated = set()
    for ctx in records(doc, "contexts", "name", "isolated_from", "name"):
        contexts.add(ctx["name"])
        targets = names(ctx.get("isolated_from", []), "isolated_from", 0)
        require(ctx["name"] not in targets, "context isolated from itself")
        isolated.update(targets)
    require(isolated <= contexts, "unknown isolated context")
    for row in records(doc, "shared_kernels", "module owner consumers rationale", unique="module"):
        string(row["owner"], "owner")
        string(row["rationale"], "rationale")
        require(row["module"] in modules and names(row["consumers"], "consumers") <= modules,
                "unknown kernel or consumer module")
    cap = doc["fan_in_cap"]
    fields(cap, "default", "counts")
    integer(cap["default"], "fan_in_cap.default")
    require(cap.get("counts", "modules") == "modules", "fan-in counts modules")

    sites = set()
    for row in records(doc, "dynamic_loads", "file line targets reason"):
        row["file"] = relative(row["file"], "file")
        integer(row["line"], "line", 1)
        site = (row["file"], row["line"])
        require(site not in sites, "duplicate dynamic load")
        sites.add(site)
        string(row["reason"], "reason")
        row["targets"] = sorted(relative(t, "target") for t in names(row["targets"], "targets"))
    return doc


def valid_link(value, repo):
    if type(value) is int:
        return value > 0
    if not isinstance(value, str):
        return False
    return bool(re.fullmatch(r"#?[1-9][0-9]*", value)
                or re.fullmatch(r"https://github\.com/" + re.escape(repo)
                                + r"/issues/[1-9][0-9]*/?", value, re.I)
                or (re.fullmatch(r"docs/decisions/(?:[\w.-]+/)*[\w.-]+", value)
                    and not {".", ".."}.intersection(value.split("/"))))


def baseline(path, repo):
    doc = read_json(path)
    fields(doc, "schema entries")
    require(doc["schema"] == "dep-layer-gate/baseline/v1", "invalid baseline schema")
    for row in records(doc, "entries", "id kind recorded", "source target modules link", "id"):
        kind = string(row["kind"], "kind")
        require(kind in RULES, "unknown baseline kind")
        if kind == "cycle":
            fields(row, "id kind recorded modules", "link")
            names(row["modules"], "modules", 2)
        else:
            fields(row, "id kind recorded source target", "link")
            string(row["source"], "source")
            if kind in PAIR:
                string(row["target"], "target")
            else:
                require(row["target"] == "", "single-source finding needs empty target")
        recorded = string(row["recorded"], "recorded")
        try:
            require(date.fromisoformat(recorded).isoformat() == recorded, "invalid recorded date")
        except ValueError:
            raise ConfigError("invalid recorded date") from None
        link = row.get("link")
        if link is None or isinstance(link, str) and not link.strip():
            row["link"] = None  # C7 reports a missing link, even on an otherwise valid entry.
        else:
            require(valid_link(link, repo), "invalid baseline link")
    return doc["entries"]
