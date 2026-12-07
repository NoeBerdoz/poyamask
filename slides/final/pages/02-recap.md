---
part: 1
clicks: 2
---

# A normal prompt can carry personal data

<PromptTrip />

<!--
Target time 0:20. [speaker] Block 1 continues.

A quick reminder. Someone types a prompt with a name, an AVS number, the Swiss social security number, and an address.
[click] Our app replaces the data it detects. Here the cloud AI gets placeholders.
[click] The answer comes back, and the app puts the real values back.

If asked: the rules check AVS numbers and IBANs with their checksum, and find phone numbers and e-mail addresses by their pattern. The model finds names, addresses and the rest.
Sources: src/pii_pseudonymizer/rules.py (find_avs, find_iban, find_phone, find_email).
-->
