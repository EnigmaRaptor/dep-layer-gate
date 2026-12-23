"""Resolve JS and TS dependencies without running a compiler."""

import json
import posixpath
import re

from .config import EXTENSIONS, ConfigError, InputError, require, string, unique_object
from .tokens import first_argument, literal, source_tokens

# Keep quoted strings intact while removing JSONC comments and trailing commas.
JSONC = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.S)


def aliases(base, setting):
    if setting != "tsconfig":
        return [(k, [v]) for k, v in setting.items() if k != "note"]
    try:
        raw = (base / "tsconfig.json").read_text("utf-8-sig")
        clean = JSONC.sub(lambda m: m[0] if m[0][0] == '"' else " ", raw)
        clean = re.sub(r",\s*(?=[}\]])", "", clean)
        opts = json.loads(clean, object_pairs_hook=unique_object)["compilerOptions"]
        prefix = string(opts.get("baseUrl", "."), "baseUrl")
        paths = opts["paths"]
        require(isinstance(paths, dict), "invalid paths")
        result = []
        for key, choices in paths.items():
            require(key.count("*") <= 1 and isinstance(choices, list) and choices, "bad path")
            result.append((string(key, "alias"), [
                posixpath.join(prefix, string(p, "alias path")) for p in choices
            ]))
        return result
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError) as exc:
        raise ConfigError("invalid tsconfig.json paths") from exc


def candidates(spec, file, mapping):
    if spec.startswith(("./", "../")):
        yield posixpath.join(posixpath.dirname(file), spec)
        return
    for key, paths in mapping:
        prefix, star, suffix = key.partition("*")
        if star and spec.startswith(prefix) and spec.endswith(suffix):
            capture = spec[len(prefix):len(spec) - len(suffix)]
            for path in paths:
                yield path.replace("*", capture)
            return
        if not star and spec == key:
            yield from paths
            return
        if key.endswith("/") and spec.startswith(key):
            for path in paths:
                yield posixpath.join(path, spec[len(key):])
            return


def resolve(spec, file, mapping, files):
    for raw in candidates(spec, file, mapping):
        path = posixpath.normpath(raw)
        if path.endswith(".js"):
            for ext in (".ts", ".tsx", ".d.ts"):
                if path[:-3] + ext in files:
                    return path[:-3] + ext
        if path in files:
            return path
        for stem in (path, path + "/index"):
            for ext in EXTENSIONS["jsts"]:
                if stem + ext in files:
                    return stem + ext
    return None


def specifiers(tokens):
    if tokens and tokens[-1].kind == "word" and tokens[-1].value == "import":
        if len(tokens) == 1 or tokens[-2].value != ".":
            raise InputError("incomplete import")
    for i, token in enumerate(tokens[:-1]):
        op = token.value
        if token.kind != "word" or op not in {"import", "export", "require"}:
            continue
        if i and tokens[i - 1].value == ".":
            continue
        nxt = tokens[i + 1]
        if op == "import" and nxt.kind == "string":
            yield token.line, nxt.value
        elif op != "export" and nxt.value == "(":
            arg = first_argument(tokens, i + 1)
            if not arg:
                raise InputError(f"missing {op} argument on line {token.line}")
            yield token.line, literal(arg)
        elif op != "require" and nxt.value != ".":
            # Only import clauses and re-exports can have a 'from' specifier.
            j = i + 1
            if tokens[j].value == "type":
                j += 1
            if op == "export" and (j == len(tokens) or tokens[j].value not in ("*", "{")):
                continue
            clause = op == "import" and nxt.value not in (":", ",", "}", "as", "?")
            while j < len(tokens):
                t = tokens[j]
                if t.kind == "word" and t.value == "from" and j + 1 < len(tokens):
                    if tokens[j + 1].kind == "string":
                        yield token.line, tokens[j + 1].value
                        break
                if t.value == "=":
                    # TypeScript import assignment. A require() is scanned separately.
                    break
                if t.value in (";", "(", "import", "export"):
                    if clause:
                        raise InputError(f"invalid import on line {token.line}")
                    break
                if t.value == "{":
                    while j < len(tokens) and tokens[j].value != "}":
                        j += 1
                j += 1
            else:
                if clause:
                    raise InputError(f"incomplete import on line {token.line}")


def scan(base, files, setting):
    mapping = sorted(aliases(base, setting), key=lambda item: (
        "*" in item[0], -len(item[0].partition("*")[0]), item[0]))
    for file in files:
        tokens = source_tokens(base / file)
        for line, spec in specifiers(tokens):
            if spec is None:
                yield file, line, None
            else:
                target = resolve(spec, file, mapping, files)
                if target:
                    yield file, line, target
