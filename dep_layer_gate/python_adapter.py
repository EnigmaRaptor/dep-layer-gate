"""Resolve imports against the complete set of Python roots."""

import ast
from importlib.util import resolve_name
from pathlib import PurePosixPath

from .config import ConfigError, InputError


def module_name(file, root):
    parts = PurePosixPath(file).relative_to(root["path"]).with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join((root["package"], *parts))


class Imports(ast.NodeVisitor):
    def __init__(self, modules, package):
        self.modules = modules
        self.package = package
        self.edges = []

    def add(self, name, line):
        if name in self.modules:
            self.edges.append((line, self.modules[name]))

    def visit_If(self, node):
        test = node.test
        if ((isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or
                (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")):
            for child in node.orelse:
                self.visit(child)
        else:
            self.generic_visit(node)

    def visit_Import(self, node):
        for alias in node.names:
            self.add(alias.name, node.lineno)

    def visit_ImportFrom(self, node):
        name = resolve_name("." * node.level + (node.module or ""), self.package)
        for alias in node.names:
            sub = f"{name}.{alias.name}"
            self.add(sub if sub in self.modules else name, node.lineno)

    def visit_Call(self, node):
        func = node.func
        builtin = isinstance(func, ast.Name) and func.id == "__import__"
        library = (isinstance(func, ast.Attribute) and func.attr == "import_module"
                   and isinstance(func.value, ast.Name) and func.value.id == "importlib")
        if builtin or library:
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            arg = node.args[0] if node.args else kwargs.get("name")
            name = literal(arg)
            if name and name.startswith("."):
                package = node.args[1] if len(node.args) > 1 else kwargs.get("package")
                base = literal(package)
                if isinstance(package, ast.Name) and package.id == "__package__":
                    base = self.package
                name = resolve_name(name, base) if base else None
            if name is None:
                self.edges.append((node.lineno, None))
            else:
                self.add(name, node.lineno)
        self.generic_visit(node)


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def scan(base, files):
    modules = {}
    for file, root in files.items():
        name = module_name(file, root)
        if name in modules:
            raise ConfigError(f"multiple sources for Python module {name}")
        modules[name] = file
    for name, file in modules.items():
        package = name if PurePosixPath(file).name == "__init__.py" else name.rpartition(".")[0]
        visitor = Imports(modules, package)
        try:
            visitor.visit(ast.parse((base / file).read_bytes(), filename=file))
        except (SyntaxError, ValueError, ImportError, RecursionError) as exc:
            raise InputError(f"{file}:{getattr(exc, 'lineno', 1)}: cannot parse Python") from exc
        for line, target in visitor.edges:
            yield file, line, target
