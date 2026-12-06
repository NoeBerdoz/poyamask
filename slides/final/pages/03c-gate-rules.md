---
part: 4
eyebrow: Quality gate
band: 6.6
clicks: 2
source: 'docs/test-set-decision.md (T2-dev), params.yaml (quality_gate), .github/workflows/demo-publish.yml.'
---

# The gate counts 1,080 test values, then a person decides

<MlopsTrail :at="3" />

<GateRules />

<!--
Target time 0:45. [speaker] Block 2 ends here.

How does the gate decide? It counts test values: one name or number in a test text. A value counts as hidden only if every character is masked. Two digits left is a leak.
[click] Why 1,080? We wrote our own 100 texts like users send. Public data looks different and has almost no Swiss numbers. A GitHub Actions job counts them, against a bar set before the run.
[click] Then a person approves. Why? A test cannot see everything. Someone checks the result and the file before anything reaches users.
-->
