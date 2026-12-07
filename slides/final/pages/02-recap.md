---
part: 1
clicks: 2
---

# A normal prompt can carry personal data

<PromptTrip />

<!--
Target time 0:30. [speaker] Block 1 continues.

A quick reminder. Someone types a prompt with a name, an AVS number, the Swiss social security number, and an address.
[click] Our app finds the values on the laptop: the model finds the name and the address, a rule checks the AVS number. The cloud AI only gets placeholders.
[click] The answer comes back with placeholders. The app puts the real values back, on the laptop.

If asked: the rules check AVS numbers and IBANs with their checksum, and find phone numbers and e-mail addresses by their pattern. The model finds names, addresses and the rest.
Sources: src/pii_anonymizer/rules.py (find_avs, find_iban, find_phone, find_email).
-->
