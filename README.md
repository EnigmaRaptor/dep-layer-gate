# dep-layer-gate

A static dependency checker for Python, JavaScript, TypeScript and Godot
projects. It reads the files in your checkout, groups them into modules
using one JSON manifest and checks the actual connections between modules.
Run it at the root of the app you want to check.

You need Python 3.11 or newer. The checker and tests use only the standard
library. Git selects tracked files when available. No Node, Godot or model
service is required. Fetch Git LFS objects before checking a Godot project.

## Install and pin

Each app pins one release of the private repository
`EnigmaRaptor/dep-layer-gate`. The app owner changes the pin by reviewed PR.
Use an account or runner that already has read access.

- With a submodule, add the private repository at `tools/dep-layer-gate`,
  check out the approved full commit SHA there and commit the submodule
  pointer in the app. On each runner initialize the pinned submodule with
  `git submodule update --init tools/dep-layer-gate`. Compare
  `git -C tools/dep-layer-gate rev-parse HEAD` to the recorded SHA.
- With a release file, pin the tag, full commit SHA and SHA-256 of the
  exact archive in the app. Verify the file before extracting it into
  `tools/dep-layer-gate`. Keep the reviewed checksum in the app, separate
  from the download.

### Release verification

**v1.0.0 commit SHA — pending tag. SHA-256 — pending release archive.**
These are placeholders. After tagging, the release maintainer can prepare
a source archive in the shared checkout and compute its checksum as follows.

```sh
git rev-parse 'v1.0.0^{commit}'
git archive --format=tar --prefix=dep-layer-gate/ -o dep-layer-gate-v1.0.0.tar v1.0.0
sha256sum dep-layer-gate-v1.0.0.tar
```

Publish that exact archive and record the checksum line including its file
name as `dep-layer-gate-v1.0.0.sha256` in the consuming app. For another
archive format, hash the actual published bytes. After downloading the
matching archive, run the following from the app root.

```sh
sha256sum -c dep-layer-gate-v1.0.0.sha256 &&
  mkdir -p tools &&
  tar -xf dep-layer-gate-v1.0.0.tar -C tools
```

Use a clean destination. The expected checksum result is `OK`. Stop on
a mismatch. To run directly from the pinned checkout or extracted archive
without a package install, use the first command below. To get the console
script, use the second in an active Python environment with setuptools
and wheel available for the build.

```sh
PYTHONPATH=tools/dep-layer-gate python3 -m dep_layer_gate --help
python3 -m pip install --no-index --no-deps --no-build-isolation ./tools/dep-layer-gate
```

From the shared checker checkout itself, `python3 -m dep_layer_gate --help`
works directly and `python3 -m unittest discover -v` runs the self-tests.

## Describe an app

Place both policy files at the app root. Use plain JSON. Unknown fields
fail validation. Every object accepts a string `note`. Start with a small
`architecture.layers.json` like this for a Python app with `app/db.py`
and `app/web.py`.

```json
{
  "schema": "dep-layer-gate/manifest/v1",
  "repo": "org/app",
  "roots": [{"path": "app", "adapter": "python", "package": "app"}],
  "exclude": [{"glob": "**/tests/**", "reason": "tests exercise all layers"}],
  "layers": [{"name": "storage", "rank": 0}, {"name": "ui", "rank": 1}],
  "modules": [
    {"name": "db", "match": ["app/db.py"], "layer": "storage"},
    {"name": "web", "match": ["app/web.py"], "layer": "ui"}
  ],
  "fan_in_cap": {"default": 5, "counts": "modules"}
}
```

Here `web` can import `db`. An import in the opposite direction points
upward. Importing both ways also makes a cycle. The cap of five is just
an example. Each app must choose a cap.

- Give each root a directory and adapter (`python`, `jsts` or `gdscript`).
  Python also needs its import package. Each source file, including
  generated code and package initializers, must match exactly one module.
  Paths are relative to the repo. A single `*` stops at a slash and
  `**` can span directories. Every exclusion needs a reason.
- Give layers unique integer ranks starting with the most stable at zero.
  Edges may go to equal or lower ranks. Cycles fail even within one layer.
  Modules may have a `context`. Use
  `"contexts": [{"name":"orders","isolated_from":["billing"]},{"name":"billing"}]`
  to prohibit edges in both directions.
- For JS/TS, use `"aliases": {"@/*":"src/*"}` or
  `"aliases": "tsconfig"` to read `compilerOptions.paths` from
  `tsconfig.json`. Include runtime scripts such as `scripts/*.mjs` in roots.
- Fan-in counts distinct modules. Only a declared shared kernel may exceed
  the cap. For example, `"shared_kernels": [{"module":"db","owner":"platform","consumers":["web"],"rationale":"transaction helpers"}]`.
  A kernel must list every actual consumer even below the cap.
- Declare non-literal code loads with all possible file targets, for
  example `"dynamic_loads": [{"file":"app/web.py","line":12,"targets":["app/db.py"],"reason":"runtime backend selection"}]`.
  Keep the line in sync with the call. Each in-scope target adds an edge.

## Record existing violations

Start `architecture.baseline.json` with an empty list.

```json
{"schema":"dep-layer-gate/baseline/v1","entries":[]}
```

Run `dep-layer-gate baseline show` and review each finding. People edit
both files in a PR. The tool never writes either one. If the example has
a pre-existing two-way dependency, a proposed baseline might look like this.

```json
{
  "schema": "dep-layer-gate/baseline/v1",
  "entries": [
    {"id":"B-1","kind":"cycle","modules":["db","web"],"link":"#42","recorded":"2026-12-23"},
    {"id":"B-2","kind":"upward_dependency","source":"db","target":"web","link":"#42","recorded":"2026-12-23"}
  ]
}
```

Use real links and the date of recording. Each entry needs a unique ID
and a same-repo Issue number, a full GitHub Issue URL for that repo or a
path under `docs/decisions/`. The checker validates the link format offline.
Aaron approves baseline additions. Cycles remain violations until fixed.

For cycles, list every module in the strongly connected component. Other
findings match by kind, source and target. Use an empty target for
single-source findings. Coverage uses the file path or dead module name.
Fan-in uses the affected module. Unresolved loads use the loading module,
with all sites in JSON. Moving a line leaves identity intact. Update entries
on a rename and remove fixed entries in the same PR. Stale and unlinked
entries themselves always fail.

## Run locally and in CI

```sh
dep-layer-gate check
dep-layer-gate check --format json --report-dir reports
dep-layer-gate graph --out-dir reports
dep-layer-gate baseline verify
dep-layer-gate baseline show
```

All commands take `--manifest PATH`. Its containing directory is the repo
root. Check and both baseline commands accept `--baseline PATH`.
By default the baseline sits beside the manifest. Both files are required,
including for graph. Report paths are relative to the working directory.

Check and show compare current findings to the baseline. Verify checks
the baseline for schema, links and stale entries. Graph writes reports
even with findings and returns zero if it succeeds. Use **check** as the
gate. Text output includes a witness and summary, for example

```text
upward_dependency db -> web (app/db.py:1) [STR-2]
1 violations, 1 failing, 0 baselined
```

| Exit | Meaning |
| --- | --- |
| 0 | Passed or command completed successfully |
| 1 | New violations, stale entries or missing links |
| 2 | Missing or invalid policy, reference or root |
| 3 | Unreadable input, parse failure, LFS pointer or report I/O failure |
| 4 | Incorrect command or arguments |

Run check on every PR into the working branch without path filters, and
on the exact commit before every deploy. Prefer self-hosted runners. In
repos without runner CI the owner runs it on the PR head and records the
exit code before merge. Every nonzero gate exit blocks the operation.
There is no bypass or warning mode. Update the manifest with source changes
in the same PR. Cite a decision record for layer or cap changes.

## Read the reports

Graph defaults to `dep-layer-report/`. Check writes reports only with
`--report-dir`. Upload them as CI artifacts if supported or write them to
the job log directory. Preserve the gate exit code.

- `graph.json` groups cycles, retains their internal edges and removes
  redundant paths from the drawing.
- `metrics.json` uses the full graph for fan-in, fan-out, reachability,
  instability, the source-by-target layer matrix and totals.
- Open `graph.html` offline. Select a module for its dependents and
  dependencies. Red marks new findings and amber marks recorded ones.

See [Architecture](docs/ARCHITECTURE.md) for the analysis steps and
limits, [Goals](docs/GOALS.md) for acceptance criteria and
[Decisions](docs/decisions/README.md) for adoption.
