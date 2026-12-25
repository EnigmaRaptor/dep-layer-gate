# How the gate works

Both the installed command and `python -m dep_layer_gate` call
`dep_layer_gate.cli.main`. A run reads the app checkout and two JSON files
once. No application module runs. The checker uses no model, service, code
generator or external language parser.

## 1. Establish the inputs

`cli.py` resolves the manifest argument, defaulting to
`architecture.layers.json` in the working directory. Its parent anchors
the source tree and the default `architecture.baseline.json`. An explicit
baseline or output path is relative to the caller's working directory.

`config.py` rejects invalid JSON, duplicate keys, unknown fields, wrong
types and schema versions. It checks root directories, unique names and
ranks, layer references, isolation pairs, kernel ownership and consumers,
the explicit fan-in cap and dynamic declarations. Module context labels
can also identify the other side of an isolation pair. Historical module
names in the baseline are kept for comparison so a rename can surface as
stale and new. A missing link is a C7 finding. A supplied malformed link
is a configuration error. Link validation is syntactic and offline.

## 2. Inventory and ownership

`discovery.listing` invokes `git ls-files -z` from the app root. Missing
Git or a directory outside a work tree selects a filesystem walk that
skips .git. Other Git failures stop analysis. Git selects paths, then the
adapters read the working files at those paths. Run on a clean checkout
when verifying a commit.

`select` filters by adapter suffix, root directory and exclusions. The
glob translator anchors the whole path. In particular `**/` matches zero
or more directory segments. `checks.Analysis.assign` tests every candidate
against each module's patterns. Multiple matching patterns within one
module count once. No match and multiple owners produce C4 findings.
A module matching no file is dead. The remaining file-to-module table
provides the endpoints of every graph edge. Even files with coverage
findings are scanned so unreadable input still stops the run.

## 3. Turn language constructs into file edges

The adapter interface yields a source file, a one-based line and a target
path. A missing target value signals a dynamic site. External dependencies
produce no edge. Each adapter indexes all relevant roots before resolving
references, so an import can cross package or directory boundaries.

- `python_adapter.py` indexes dotted package names and package initializers.
  An AST visitor walks functions and module bodies, skips TYPE_CHECKING
  bodies and visits their else branches. Relative imports use the enclosing
  package. A from-import prefers the named submodule, falling back to the
  base module. Literal importlib.import_module and __import__ calls resolve
  by name. Computed arguments, including variable references, need declarations.
- `tokens.py` supplies string, word and punctuation tokens with line
  numbers. It skips comments, handles quoting and checks balanced delimiters.
  For JS it also recognizes regexes and templates and distinguishes TSX
  markup from embedded expressions. JSX opening tags may carry TypeScript
  type arguments, including nested lists such as `<Comp<Foo<Bar>>>`.
  `jsts.py` recognizes static imports and re-exports including type
  dependencies, side effects, import calls and require calls, including
  TypeScript assignments. It applies manifest
  aliases or tsconfig paths and baseUrl, then checks file and index candidates
  for .ts, .tsx, .mts, .js, .mjs and .d.ts. A .js specifier can name TypeScript.
  Unmapped package imports are external.
- `godot.py` groups files by nearest project.godot. It indexes .uid sidecars,
  reads autoloads and builds a class table from .gd scripts. A conflicting
  global script class cache stops the run. Identifiers, extends clauses,
  autoload lookups, literal loads and scene changes yield targets. A known
  non-code asset suffix can resolve uncertainty about an expression.
  Scene and resource readers reject LFS pointers before extracting external
  script and scene paths and resolving script bindings by ID.

These tokenizers inspect dependency syntax. Use the app's compiler and tests
to validate the complete language grammar. Editor-connected signals,
string-based calls, shared tables, global state and duplicate rules are
outside the import graph.

## 4. Build and check the full graph

`Analysis.extract` replaces a dynamic site with every declared target for
that file and line. A missing declaration produces C6. A declaration must
reference existing files. Excluded and out-of-scope targets have no owner.
`connect` drops unassigned endpoints and self-edges. Each distinct module
pair retains its earliest witness in file and line order.

`check_edges` compares target and source layer ranks (C1), unordered
isolated context pairs (C3) and actual kernel consumers (C5). Reversing
the graph gives each module's distinct callers. The cap applies to every
non-kernel. Consumer lists apply independently of the cap.

`graph.components` runs iterative Tarjan traversal. It tracks discovery
order, the lowest reachable active index and a stack of active vertices.
Each nontrivial strongly connected component yields one C2 finding with
all its members. A breadth-first search within the component finds a
closed witness path with one stored file and line per hop. The path may
visit a subset of a large component. Its membership list is complete.

## 5. Compare and report

`checks.ratchet` compares the current findings to the baseline. Ordinary
keys contain kind, source and target. Single-source findings use an empty
target. Coverage starts at the file or dead module. Unresolved sites are
grouped by source module with all locations in JSON. Cycle keys contain
the sorted membership. A linked match stays visible as baselined. A new
identity fails. Stale entries and missing links produce independent C7
failures and cannot be cleared by baselining those diagnostics.

`reports.py` writes only the three report filenames. It checks for policy
path collisions and replaces files through temporary siblings. The
full graph supplies module metrics and the layer matrix. Blast radius
counts distinct reverse-reachable modules, dependency cone counts forward
reachability and both exclude the starting module. Instability is fan-out
divided by total degree, or zero for an isolated module.

For graph.json, each component becomes a numbered node with member names
and internal edges. The resulting graph is acyclic. Processing sinks first
identifies direct neighbors reachable through other neighbors and removes
those redundant connections. Remaining edges carry original witnesses.
`report.html` embeds data with HTML delimiters escaped. It draws the reduced
connections between individual members in ranked bands. Selection traces
the full graph in both directions. No network connection is used.

## 6. Exit policy

The parser returns 4 for usage errors. Invalid policy returns 2. Unreadable
input, parsing errors and report I/O failures return 3. Check and baseline
show return 1 for any unmatched or C7 finding and 0 otherwise. Baseline
verify limits its verdict to baseline validity and C7. Graph still requires
valid inputs and returns 0 after producing reports even with findings.
The required merge and deploy command is check.
