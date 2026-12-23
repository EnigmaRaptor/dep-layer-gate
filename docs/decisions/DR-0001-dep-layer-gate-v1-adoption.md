# DR-0001 · Adopt dep-layer-gate v1

Aaron adopted DEPENDENCY_LAYER_GATE_SPEC.md on 2026-12-23.
[Issue #1](https://github.com/EnigmaRaptor/dep-layer-gate/issues/1)
tracks implementation and identifies the authoritative specification.

Section 6 confirms the December 22 choices of CallPhoto, Intvest,
Build-A-Book, BABi and Sleepy Joe, a ratchet for existing violations
and full v1. This covers layers, cycles even within a layer, optional
context isolation, coverage, kernel fan-in, dynamic loads and reports.
Database ownership stays outside v1. Each app chooses its cap.

On December 23 Aaron included pre-existing cycles in the linked ratchet,
amending IV-15 and CP-18. STR-1 still forbids cycles. New violations fail
and fixed entries must be removed. Aaron chose one shared private repository,
EnigmaRaptor/dep-layer-gate, pinned per app. He adopted the STR-2 and STR-9
clarifications and approved the five rollout Issues.

At 3:03 AM ET on 2026-12-23 Aaron authorized seeding docs/GOALS.md
from the adopted spec as the initial goal tree and acceptance criteria.
