# Goal tree

Seeded from the adopted DEPENDENCY_LAYER_GATE_SPEC.md under Aaron's
2026-12-23 3:03 AM ET authorization. Section numbers refer to that spec.

| ID | Goal | Definition of good | Parent | Must not break |
| --- | --- | --- | --- | --- |
| G1 | Provide one deterministic static fitness function for the consuming repos (§1.1). | The checker builds the real dependency graph from source and checks it against one declared manifest without model inference. | Project purpose | STR-1, STR-2, STR-6 and STR-9 as checked under STR-10 |
| G1.1 | Expose the CLI contract (§1.5, §3). | Check, graph, baseline verify and show return the specified codes 0–4 and identify violations with locations and rules. | G1 | Read-only policy files and blocking merge and deploy gates |
| G1.2 | Validate the declarations (§1.3, §2.1). | Unknown keys, missing roots, invalid references and malformed documents fail. Entries have unique IDs, dates and links. | G1 | Each app declares its own cap |
| G1.3 | Build the module graph (§1.4). | Git files or a filesystem walk determine scope. Files have exactly one owner or a finding. External, excluded and intra-module edges disappear. | G1 | Coverage and source evidence |
| G1.3.1 | Read Python dependencies (§1.6). | AST imports include nested, relative and dynamic loads and omit TYPE_CHECKING bodies. | G1.3 | Cross-package cycles remain visible |
| G1.3.2 | Read JS and TS dependencies (§1.6). | Tokenization follows aliases, type imports, exports, require, dynamic imports and script files. | G1.3 | Generated code remains in scope |
| G1.3.3 | Read Godot dependencies (§1.6). | Scripts, classes, autoloads, scenes and resources resolve to files. LFS pointers return 3. | G1.3 | Unresolved code loads fail closed |
| G1.4 | Enforce C1–C7 (§1.7). | Fixtures expose upward edges, cyclic components with witnesses, isolation, coverage, fan-in, consumer, dynamic load and ratchet violations. | G1 | Checks use the full graph |
| G1.4.1 | Ratchet existing violations (§2). | Linked matches including existing cycles stay visible. New, stale and unlinked items fail check. Line movement preserves identity. | G1.4 | STR-1 and review of baseline changes |
| G1.5 | Explain structure offline (§1.8). | Reports contain the reduced graph with cycle internals, full metrics, matrix, totals and clickable offline HTML. | G1 | Full graph reachability and visible violations |
| G1.6 | Reproduce results (§1.5). | Repeated runs give identical sorted output and timestamp-free artifacts. | G1 | Useful file and line evidence |
| G1.7 | Distribute one pinned checker (§1.2, §3.6). | Apps can pin the private release and run with Python 3.11+ and the standard library. | G1 | Updates by reviewed pin change |
| G1.8 | Self-test v1 (§5). | Fixtures exercise every violation kind and adapter, LFS and stale entries. | G1 | Zero third-party runtime dependencies |
