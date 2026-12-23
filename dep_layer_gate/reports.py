"""Deterministic artifacts. Only the drawing uses the reduced edge set."""

import json
import os
import tempfile
from collections import Counter
from pathlib import Path

from . import graph
from .config import BASELINE, MANIFEST, ConfigError


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"


def metrics(analysis):
    layers = sorted(analysis.ranks, key=analysis.ranks.get)
    matrix = {a: {b: {"count": 0, "upward": analysis.ranks[a] < analysis.ranks[b]}
                  for b in layers} for a in layers}
    modules = {}
    for name, mod in analysis.modules.items():
        outgoing = analysis.graph[name]
        degree = len(analysis.incoming[name]) + len(outgoing)
        modules[name] = {
            "layer": mod["layer"], "context": mod.get("context"),
            "fan_in": len(analysis.incoming[name]), "fan_out": len(outgoing),
            "blast_radius": len(graph.reachable(analysis.incoming, name)),
            "dependency_cone": len(graph.reachable(analysis.graph, name)),
            "instability": len(outgoing) / degree if degree else 0,
        }
        for target in outgoing:
            matrix[mod["layer"]][analysis.modules[target]["layer"]]["count"] += 1
    return {
        "modules": modules, "layers": layers, "layer_matrix": matrix,
        "totals": dict(modules=len(modules), edges=len(analysis.edges),
                       violations_by_kind=Counter(v["kind"] for v in analysis.findings),
                       baseline_size=len(analysis.entries)),
    }


def write(analysis, directory, manifest, baseline):
    destinations = [directory / name for name in ("graph.json", "metrics.json", "graph.html")]
    protected = {p.resolve() for p in (manifest, baseline, manifest.parent / MANIFEST,
                                       manifest.parent / BASELINE)}
    if any(path.resolve() in protected for path in destinations):
        raise ConfigError("report would overwrite a policy file")
    structure = graph.reduced(analysis.groups, analysis.edges)
    stats = metrics(analysis)
    payload = encode(dict(graph=structure, metrics=stats, findings=analysis.findings,
                          ranks=analysis.ranks, edges=sorted(analysis.edges)))
    template = Path(__file__).with_name("report.html").read_text("utf-8")
    html = template.replace("__PAYLOAD__", payload.replace("<", r"\u003c"))
    directory.mkdir(exist_ok=True, parents=True)
    for path, data in zip(destinations, (encode(structure), encode(stats), html)):
        # Replacement keeps an existing symlink or hard link from redirecting writes.
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data.encode("utf-8"))
                stream.close()
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
