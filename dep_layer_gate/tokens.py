"""Small lexers for dependency syntax. Keep strings separate from identifiers."""

import re
from typing import NamedTuple

from .config import InputError


class Token(NamedTuple):
    kind: str
    value: str
    line: int


WORD = re.compile(r"[\w$]+")
ESCAPE = re.compile(r"\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.S)
REGEX = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
BEFORE_REGEX = set("=(:,[!&|?{};+~%^*->") | {
    "return", "throw", "case", "yield", "await", "typeof", "void", "else", "default",
}
CLOSE = {"(": ")", "{": "}", "[": "]"}


def unescape(match):
    code = match[0][1:]
    if len(code) > 1:
        return chr(int(code[1:], 16))
    return {"n": "\n", "r": "\r", "t": "\t", "\n": ""}.get(code, code)


def quoted_end(text, start, mark):
    i = start + len(mark)
    while i < len(text):
        if text.startswith(mark, i):
            return i + len(mark)
        if text[i] == "\n" and len(mark) == 1 and mark != "`":
            break
        if text[i] == "\\":
            i += 2
        elif mark == "`" and text.startswith("${", i):
            # A nested template in a substitution must not end the outer one.
            i = substitution_end(text, i + 2)
        else:
            i += 1
    raise InputError("unterminated string")


def substitution_end(text, i):
    depth = 1
    while i < len(text):
        if text[i] in "'\"`":
            i = quoted_end(text, i, text[i])
        elif text.startswith(("//", "/*"), i):
            i = comment_end(text, i)
        else:
            depth += (text[i] == "{") - (text[i] == "}")
            if not depth:
                return i + 1
            i += 1
    raise InputError("unterminated template")


def comment_end(text, i):
    if text.startswith("/*", i):
        end = text.find("*/", i + 2)
        if end < 0:
            raise InputError("unterminated comment")
        return end + 2
    end = text.find("\n", i)
    return len(text) if end < 0 else end


JSX_NAME = re.compile(r"[\w$.:-]+")


def skip_type_arguments(text, i):
    if i >= len(text) or text[i] != "<":
        raise InputError("unterminated JSX type arguments")
    angles = brackets = 0
    while i < len(text):
        if text[i] in "'\"`":
            i = quoted_end(text, i, text[i])
        elif text.startswith(("//", "/*"), i):
            i = comment_end(text, i)
        elif text.startswith("=>", i):
            i += 2
        else:
            c = text[i]
            if c == "<":
                angles += 1
            elif c in "([{":
                brackets += 1
            elif c in ")]}" and brackets:
                brackets -= 1
            elif c == ">" and not brackets:
                angles -= 1
                i += 1
                if not angles:
                    return i
                continue
            i += 1
    raise InputError("unterminated JSX type arguments")


def jsx_open(text, i):
    if text.startswith("<>", i):
        return True
    name = JSX_NAME.match(text, i + 1) if i < len(text) and text[i] == "<" else None
    if not name:
        return False
    end = name.end()
    if end < len(text) and text[end] == "<":
        try:
            end = skip_type_arguments(text, end)
        except InputError:
            return False
    return end < len(text) and (text[end] in "/>" or text[end].isspace())


def tokenize(text, godot=False, tsx=False):
    if "\0" in text:
        raise InputError("unexpected NUL byte")
    result = []
    stack = []
    i, line = 0, 1
    regex_ok = True
    markup = []
    mode = "code"
    expressions = {}
    while i < len(text):
        c = text[i]
        start = i
        token = None
        if mode == "tag" and c == "<":
            i = skip_type_arguments(text, i)
        else:
            if mode != "code" and c == "{":
                expressions[len(stack)] = mode
                mode = "code"
            if mode == "text" and text.startswith("</", i):
                end = text.find(">", i)
                if end == -1:
                    raise InputError("unterminated JSX tag")
                i = end + 1
                mode = markup.pop()
                regex_ok = False
            elif (tsx and c == "<" and (mode == "text" or mode == "code" and regex_ok)
                  and jsx_open(text, i)
                  and not re.match(r"<\w+\s+extends\s", text[i:i + 100])):
                markup.append(mode)
                mode = "tag"
                i += 1
            elif mode == "tag" and text.startswith("/>", i):
                mode = markup.pop()
                i += 2
                regex_ok = False
            elif mode == "tag" and c == ">":
                mode = "text"
                i += 1
            elif mode == "tag" and c in "'\"":
                i = quoted_end(text, i, c)
            elif mode != "code" or c.isspace():
                i += 1
            elif (godot and c == "#") or (not godot and text.startswith(("//", "/*", "#!"), i)):
                i = comment_end(text, i)
            elif c in "'\"" or (c == "`" and not godot):
                mark = c * 3 if godot and text.startswith(c * 3, i) else c
                i = quoted_end(text, i, mark)
                raw = text[start + len(mark):i - len(mark)]
                token = Token("template", "", line) if c == "`" else Token(
                    "string", ESCAPE.sub(unescape, raw), line)
            elif c == "/" and not godot and regex_ok:
                match = REGEX.match(text, i)
                if match:
                    i = match.end()
                    token = Token("regex", "", line)
                elif not result or result[-1].value in ("=", "return", "(", "[", ":"):
                    raise InputError(f"unterminated regex on line {line}")
                else:
                    i += 1
                    token = Token("symbol", c, line)
            elif match := WORD.match(text, i):
                i = match.end()
                token = Token("word", match[0], line)
            else:
                i += 1
                token = Token("symbol", c, line)
        line += text.count("\n", start, i)
        if token is None:
            continue
        regex_ok = token.kind in ("word", "symbol") and token.value in BEFORE_REGEX
        if token.kind == "symbol":
            if c in CLOSE:
                control = bool(result and result[-1].value in ("if", "while", "for", "with"))
                stack.append((CLOSE[c], control))
            elif c in CLOSE.values():
                if not stack or stack[-1][0] != c:
                    raise InputError(f"unmatched delimiter on line {token.line}")
                _, regex_ok = stack.pop()
                if len(stack) in expressions:
                    mode = expressions.pop(len(stack))
        result.append(token)
    if stack:
        raise InputError(f"missing {stack[-1][0]}")
    if markup:
        raise InputError("unterminated JSX element")
    return result


def source_tokens(path, godot=False):
    try:
        return tokenize(path.read_text("utf-8-sig"), godot, path.suffix == ".tsx")
    except (InputError, RecursionError) as exc:
        raise InputError(f"{path.name}: {exc}") from exc


def first_argument(tokens, opening):
    depth = 0
    for j in range(opening + 1, len(tokens)):
        token = tokens[j]
        if token.kind == "symbol":
            if depth == 0 and token.value in (",", ")"):
                return tokens[opening + 1:j]
            depth += (token.value in CLOSE) - (token.value in CLOSE.values())
    raise InputError("incomplete call")


def literal(arg):
    if len(arg) == 1 and arg[0].kind == "string":
        return arg[0].value
    return None
