"""Run C1–C6 on the complete graph, then compare identities against the baseline."""

from . import godot, graph, jsts, python_adapter
from .config import BASELINE, MANIFEST, RULES, ConfigError
from .discovery import glob, listing, select


def identity(row):
    if row["kind"] == "cycle":
        return "cycle", tuple(sorted(row["modules"]))
    return row["kind"], row["source"], row["target"]


def finding(kind, source, target="", file=MANIFEST, line=1, **details):
    return dict(kind=kind, source=source, target=target, file=file, line=line,
                rule=RULES[kind], **details)


def ratchet(findings, entries, baseline_name):
    current = {identity(v) for v in findings}
    linked = {}
    for entry in entries:
        key = identity(entry)
        if not entry["link"]:
            findings.append(finding("baseline_entry_unlinked", entry["id"], file=baseline_name))
        else:
            linked.setdefault(key, []).append(entry["id"])
        if key not in current:
            findings.append(finding("stale_baseline_entry", entry["id"], file=baseline_name))
    for item in findings:
        ids = sorted(linked.get(identity(item), [])) if item["rule"] != "STR-10" else []
        item["baseline_ids"] = ids
        item["status"] = "baselined" if ids else "new"
    findings.sort(key=lambda v: (identity(v), v["file"], v["line"]))


class Analysis:
    def __init__(self, doc, entries, manifest_name=MANIFEST, baseline_name=BASELINE):
        self.doc = doc
        self.entries = entries
        self.manifest = manifest_name
        self.baseline = baseline_name
        self.modules = {m["name"]: m for m in doc["modules"]}
        self.ranks = {layer["name"]: layer["rank"] for layer in doc["layers"]}
        self.owners = {}
        self.edges = {}
        self.graph = {m: set() for m in self.modules}
        self.findings = []

    def assign(self, files):
        matched = set()
        patterns = [(name, [glob(p) for p in mod["match"]])
                    for name, mod in self.modules.items()]
        for file in sorted(files):
            owners = sorted(name for name, globs in patterns if any(
                pattern.fullmatch(file) for pattern in globs))
            matched.update(owners)
            if len(owners) == 1:
                self.owners[file] = owners[0]
            else:
                kind = "ambiguous_file" if owners else "uncovered_file"
                self.findings.append(finding(kind, file, file=file, matches=owners))
        for name in sorted(self.modules.keys() - matched):
            self.findings.append(finding("dead_module", name, file=self.manifest))

    def connect(self, file, line, target):
        a, b = self.owners.get(file), self.owners.get(target)
        if a and b and a != b:
            self.graph[a].add(b)
            previous = self.edges.get((a, b))
            if not previous or (file, line) < (previous["file"], previous["line"]):
                self.edges[a, b] = dict(file=file, line=line)

    def extract(self, base):
        paths = listing(base)
        sources = select(self.doc, paths)
        files = set().union(*sources.values())
        self.assign(files)
        listed = set(paths)
        declared = {}
        for load in self.doc.get("dynamic_loads", []):
            if load["file"] not in files or not listed.issuperset(load["targets"]):
                raise ConfigError("dynamic_loads needs an in-scope source and existing targets")
            declared[load["file"], load["line"]] = load["targets"]

        adapters = [
            python_adapter.scan(base, sources["python"]),
            jsts.scan(base, sources["jsts"], self.doc.get("aliases", {})),
            godot.scan(base, sources["gdscript"], [p for p in paths if p.endswith(".uid")]),
        ]
        unresolved = {}
        for adapter in adapters:
            for file, line, target in adapter:
                if target is not None:
                    self.connect(file, line, target)
                elif (file, line) in declared:
                    for possible in declared[file, line]:
                        self.connect(file, line, possible)
                else:
                    source = self.owners.get(file, file)
                    unresolved.setdefault(source, []).append(dict(file=file, line=line))
        for source, sites in unresolved.items():
            sites.sort(key=lambda s: (s["file"], s["line"]))
            self.findings.append(finding("unresolved_dynamic_load", source, **sites[0], sites=sites))

    def check_edges(self):
        isolated = {frozenset((ctx["name"], other)) for ctx in self.doc.get("contexts", [])
                    for other in ctx.get("isolated_from", [])}
        kernels = {k["module"]: set(k["consumers"]) for k in self.doc.get("shared_kernels", [])}
        for (a, b), where in self.edges.items():
            src, dst = self.modules[a], self.modules[b]
            if self.ranks[src["layer"]] < self.ranks[dst["layer"]]:
                self.findings.append(finding("upward_dependency", a, b, **where))
            if frozenset((src.get("context"), dst.get("context"))) in isolated:
                self.findings.append(finding("isolated_context_dependency", a, b, **where))
            if b in kernels and a not in kernels[b]:
                self.findings.append(finding("kernel_undeclared_consumer", a, b, **where))
        for name, consumers in self.incoming.items():
            if name not in kernels and len(consumers) > self.doc["fan_in_cap"]["default"]:
                self.findings.append(finding("fan_in_exceeded", name, file=self.manifest,
                                             consumers=sorted(consumers)))

    def run(self, base):
        self.extract(base)
        self.incoming = graph.reverse(self.graph)
        self.check_edges()
        self.groups = graph.components(self.graph)
        for group in self.groups:
            if len(group) > 1:
                path = graph.witness(self.graph, group)
                hops = [dict(source=a, target=b, **self.edges[a, b]) for a, b in path]
                self.findings.append(finding("cycle", modules=group, witness=hops, **hops[0]))
        ratchet(self.findings, self.entries, self.baseline)
        return self
