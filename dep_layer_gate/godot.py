"""Godot project symbols, script dependencies and text resource references."""

import posixpath
import re
from collections import defaultdict
from pathlib import PurePosixPath

from .config import InputError
from .tokens import first_argument, literal, source_tokens

ASSET = re.compile(r"\.(?:png|jpe?g|webp|svg|bmp|gif|ogg|wav|mp3|flac|ttf|otf)$", re.I)
EXT = re.compile(r'^\s*\[ext_resource\b(.*)\]\s*(?:;.*)?$')
ATTR = re.compile(r'(\w+)\s*=\s*(?:"([^"]*)"|([^\s]+))')
SCRIPT = re.compile(r'^\s*script\s*=\s*ExtResource\(\s*"?([^"\s)]+)"?\s*\)')
LFS = "version https://git-lfs.github.com/spec/v1"


def project_for(base, file):
    for parent in PurePosixPath(file).parents:
        if (base / parent / "project.godot").is_file():
            return parent
    return PurePosixPath(".")


def target_path(project, path, uids):
    if path.startswith("uid://"):
        if path not in uids:
            raise InputError("unresolved Godot UID")
        return uids[path]
    if path.startswith("res://"):
        return posixpath.normpath(str(project / path[6:]))
    return None


def autoloads(base, project, uids):
    path = base / project / "project.godot"
    if not path.exists():
        return {}
    result = {}
    active = False
    for raw in path.read_text("utf-8-sig").splitlines():
        line = raw.strip()
        if line.startswith("["):
            active = line == "[autoload]"
        elif active and line and not line.startswith((";", "#")):
            match = re.match(r'(\w+)\s*=\s*"\*?([^"]+)"', line)
            if not match:
                raise InputError("invalid project.godot autoload")
            name, value = match.groups()
            result[name] = target_path(project, value, uids)
    return result


def check_cache(base, project, files, classes, uids):
    path = base / project / ".godot/global_script_class_cache.cfg"
    if not path.exists():
        return
    cached = {}
    for block in re.findall(r"\{([^{}]*)\}", path.read_text("utf-8-sig")):
        fields = dict(re.findall(r'"(class|path)"\s*:\s*&?"([^"]*)"', block))
        if "path" in fields:
            file = target_path(project, fields["path"], uids)
            if file in files:
                cached[fields.get("class")] = file
    if cached != classes:
        raise InputError("global_script_class_cache.cfg disagrees with class_name declarations")


def resources(path, project, uids):
    content = path.read_text("utf-8-sig")
    if content.startswith(LFS):
        raise InputError(f"{path.name}: LFS objects not fetched")
    refs = {}
    for line, raw in enumerate(content.splitlines(), 1):
        match = EXT.match(raw)
        if match:
            attrs = {k: v or w for k, v, w in ATTR.findall(match[1])}
            value = attrs.get("path") or attrs.get("uid")
            if not value:
                raise InputError(f"{path.name}:{line}: missing external resource path")
            if value.startswith("uid://") and attrs.get("type") not in (
                    None, "Script", "GDScript", "PackedScene", "Resource"):
                continue
            target = target_path(project, value, uids)
            if "id" in attrs:
                refs[attrs["id"]] = target
            if target and target.endswith((".gd", ".tscn")):
                yield line, target
        elif raw.lstrip().startswith("[ext_resource"):
            raise InputError(f"{path.name}:{line}: malformed ext_resource")
        elif match := SCRIPT.match(raw):
            if match[1] not in refs:
                raise InputError(f"{path.name}:{line}: unknown external script")
            if refs[match[1]]:
                yield line, refs[match[1]]
        elif re.match(r"^\s*script\s*=\s*ExtResource\b", raw):
            raise InputError(f"{path.name}:{line}: malformed external script")


def asset_expression(arg):
    # Only exempt a definite asset suffix, never a mere asset directory prefix.
    if len(arg) < 3 or any(t.value in {"if", "else", "or", "and"} for t in arg):
        return False
    if arg[-2].value == "+" and arg[-1].kind == "string" and ASSET.search(arg[-1].value):
        return True
    # A format substitution can only change the stem of this asset path.
    return (arg[0].kind == "string" and ASSET.search(arg[0].value)
            and arg[1].value == "%" and len(arg) == 3)


def script(tokens, project, classes, autos, uids):
    for i, token in enumerate(tokens):
        if token.kind != "word":
            continue
        name = token.value
        if name in classes or name in autos:
            yield token.line, classes.get(name) or autos[name]
        if i + 1 >= len(tokens):
            continue
        nxt = tokens[i + 1]
        if name == "extends" and nxt.kind == "string":
            target = target_path(project, nxt.value, uids)
            if target:
                yield token.line, target
        if nxt.kind != "symbol" or nxt.value != "(" or name not in {
            "preload", "load", "change_scene_to_file", "get_node", "get_node_or_null", "has_node"
        }:
            continue
        if i and tokens[i - 1].value == "func":
            continue
        arg = first_argument(tokens, i + 1)
        if arg and arg[0].value in ("&", "^") and arg[0].kind == "symbol":
            arg = arg[1:]
        value = literal(arg)
        if name in {"get_node", "get_node_or_null", "has_node"}:
            if value and value.removeprefix("/root/") in autos:
                yield token.line, autos[value.removeprefix("/root/")]
        elif value is not None:
            target = target_path(project, value, uids)
            if target:
                yield token.line, target
        elif name in {"load", "preload"} and not asset_expression(arg):
            yield token.line, None


def scan(base, files, sidecars):
    projects = defaultdict(list)
    for file in files:
        projects[project_for(base, file)].append(file)
    for project, members in projects.items():
        uids = {}
        for sidecar in sidecars:
            if project_for(base, sidecar) == project:
                uid = (base / sidecar).read_text("utf-8-sig").strip()
                if uid.startswith("uid://"):
                    if uid in uids:
                        raise InputError(f"{sidecar}: duplicate Godot UID")
                    uids[uid] = sidecar.removesuffix(".uid")
        autos = autoloads(base, project, uids)
        scripts = {}
        classes = {}
        for file in members:
            if file.endswith(".gd"):
                tokens = scripts[file] = source_tokens(base / file, godot=True)
                for i, token in enumerate(tokens):
                    if token.kind == "word" and token.value == "class_name":
                        if i + 1 >= len(tokens) or tokens[i + 1].kind != "word":
                            raise InputError(f"{file}: invalid class_name")
                        name = tokens[i + 1].value
                        if name in classes:
                            raise InputError(f"{file}: duplicate class_name")
                        classes[name] = file
            else:
                for line, target in resources(base / file, project, uids):
                    yield file, line, target
        check_cache(base, project, members, classes, uids)
        for file, tokens in scripts.items():
            for line, target in script(tokens, project, classes, autos, uids):
                yield file, line, target
