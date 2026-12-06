---
part: 2
band: 3
clicks: 3
source: 'Demonstration runs of 5 and 6 December, public on issue #67.'
---

# Every model takes the same path to the laptop

No model reaches the app without a passing test and a person's yes.

<Loop />

<!--
Target time 1:00. [speaker] Block 1 continues.

This is our MLOps loop. Every model takes the same seven steps.
[click] DVC saves each version of the data. We train on Vertex AI, on a cloud GPU. MLflow records every run and every model, with its code, data and settings.
[click] Then the quality gate. A GitHub Actions job tests the model on our 1,080 test values. If it fails, it stays in the cloud. Nothing is published.
[click] If it passes, a person must approve it. Then MLflow gives it a version in the registry. The app installs that version and checks its hash. In our demo runs, 0 of 2 installs had no passing gate.

If asked: the hash check means the app installs exactly the file the gate tested, byte for byte.
If asked: monitoring is Sentry. It records times and errors, never the prompt.
-->
