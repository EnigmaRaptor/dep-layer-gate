"""Command dispatch and exit policy."""

import argparse
import sys
from pathlib import Path

from . import config, reports
from .checks import Analysis


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(4, f"{self.prog}: {message}\n")


def parser():
    root = Parser(prog="dep-layer-gate", description="Check module dependencies against declared layers.")
    commands = root.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Run the merge and deploy gate")
    graph = commands.add_parser("graph", help="Write offline reports")
    baseline = commands.add_parser("baseline", help="Inspect the read-only ratchet")
    actions = baseline.add_subparsers(dest="action", required=True)
    verify = actions.add_parser("verify", help="Check baseline links and freshness")
    show = actions.add_parser("show", help="Compare findings with the baseline")
    for sub in (check, graph, verify, show):
        sub.add_argument("--manifest", type=Path, default=Path(config.MANIFEST))
        if sub is not graph:
            sub.add_argument("--baseline", type=Path)
    check.add_argument("--format", choices=("text", "json"), default="text")
    check.add_argument("--report-dir", type=Path)
    graph.add_argument("--out-dir", type=Path, default=Path("dep-layer-report"))
    return root


def describe(item):
    text = ("{kind} {source} -> {target} ({file}:{line}) [{rule}]").format(**item)
    if "witness" in item:
        text += " modules=" + ",".join(item["modules"]) + " witness=" + ", ".join(
            "{source} -> {target} ({file}:{line})".format(**hop) for hop in item["witness"])
    if item["baseline_ids"]:
        text += " baselined=" + ",".join(item["baseline_ids"])
    return text


def run(args):
    base = args.manifest.parent
    policy = getattr(args, "baseline", None) or base / config.BASELINE
    doc = config.manifest(args.manifest)
    entries = config.baseline(policy, doc["repo"])
    analysis = Analysis(doc, entries, args.manifest.name, policy.name).run(base)
    directory = getattr(args, "out_dir", None) or getattr(args, "report_dir", None)
    if directory:
        reports.write(analysis, directory, args.manifest, policy)
    if args.command == "graph":
        return 0
    findings = analysis.findings
    if getattr(args, "action", None) == "verify":
        findings = [v for v in findings if v["rule"] == "STR-10"]
    failed = sum(v["status"] == "new" for v in findings)
    summary = dict(total=len(findings), failed=failed, baselined=len(findings) - failed)
    if getattr(args, "format", None) == "json":
        print(reports.encode(dict(violations=findings, summary=summary)), end="")
    else:
        for item in findings:
            print(describe(item))
        print("{total} violations, {failed} failing, {baselined} baselined".format(**summary))
    return int(bool(failed))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return run(args)
    except config.ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    except (config.InputError, OSError, UnicodeError) as exc:
        print(f"input/output error: {exc}", file=sys.stderr)
        return 3
