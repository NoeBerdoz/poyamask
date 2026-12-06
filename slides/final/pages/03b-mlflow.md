---
part: 2
eyebrow: MLflow
band: 5
clicks: 2
source: 'docs/architecture.md, docs/model-registry.md, params.yaml (tracking), NoeBerdoz/tsm-machledata-anonymizer#67.'
---

# MLflow keeps *every run* and every verdict

One server, three uses. The app only gets versions with a PASS recorded here.

<MlopsTrail :at="2" />

<MlflowPanels />

<!--
Target time 0:30. [speaker] Block 2 starts here: a new speaker.

MLflow is our memory. Every training run is recorded: its settings, its scores and its model file.
[click] The gate writes its verdict in its own experiment: PASS or FAIL, with the hash of the exact file it tested.
[click] And the model registry holds the numbered versions the app may install. Our student is version 1 of pii-student-demo.

If asked: MLflow runs on a free-tier virtual machine in Google Cloud. The model files stay in a Cloud Storage bucket.
-->
