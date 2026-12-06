---
part: 4
eyebrow: Registry to the app
band: 8
clicks: 2
source: 'docs/model-registry.md (Delivery), NoeBerdoz/tsm-machledata-anonymizer#67 (scenario 4, run 47675775444).'
---

# The app installs only *the exact file* that passed

<MlopsTrail :at="5" />

<Delivery />

<!--
Target time 0:30. [speaker] Block 3 continues.

How does a version reach the laptop? The backend offers it only if the gate passed for the same file hash.
[click] It sends a signed link, valid 15 minutes. The app checks the size, the SHA-256 and that the model loads, then installs it.
[click] If the download fails, the app keeps the last good version. We tested it.
-->
