# Non-negotiables

The adopted v1 specification sets these constraints.

- §1.2 requires Python 3.11 or newer and only the standard library. Runtime dependencies on third parties stay at zero.
- §§1.3–1.6 require closed failure on unknown fields, gaps or overlaps in coverage, unreadable input and LFS pointers in place of resources or scenes.
- §1.5 requires sorted, deterministic output without timestamps.
- §§1.5 and 3.4 make every nonzero gate exit a failure. No bypass flag, variable, marker, warning-only mode or CI override is allowed.
- §1.5 keeps the manifest and baseline read-only. People review edits in PRs.
- §§2.1–2.2 require an Issue or decision-record link for every baseline entry. Stale entries fail until removed.
- §2.3 keeps every baselined cycle a violation until fixed.
