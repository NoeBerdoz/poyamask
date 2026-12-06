---
part: 4
eyebrow: Quality gate
band: 6.6
clicks: 2
source: 'docs/test-set-decision.md (T2-dev), params.yaml (quality_gate), .github/workflows/demo-publish.yml.'
---

# The gate counts *1,080 test values*, then a person decides

<MlopsTrail :at="3" />

<GateRules />

<!--
Target time 0:40. [speaker] Block 2 ends here.

How does the gate decide? It counts test values. A test value is one piece of personal data in a test text, like this name or this AVS number. It counts as hidden only if every character is masked. Two digits left is a leak.
[click] Our development set has 1,080 such values in 100 texts like the ones users send: prompts, e-mails, PDF, Word and CSV files. A GitHub Actions job counts them on a CPU. The rule is written in our settings file before the score, and the decision uses exact counts.
[click] Then a person reads the result and approves. Only then is anything published, and GitHub logs who approved.

If asked: why our own test set? The public data sets do not look like what users send, and they have almost no Swiss identifiers.
-->
