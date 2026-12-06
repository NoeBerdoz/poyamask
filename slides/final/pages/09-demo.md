---
part: 4
eyebrow: Live demo
band: 9
clicks: 4
source: 'A simulation of our app. Real: archive size (DVC pointer), version, masking time (docs/distillation.md). Illustration: speed, CPU, memory.'
---

# Our app replaces personal data *before* it leaves the laptop

<AppDemo />

<!--
Target time 0:30. [speaker] Block 3 continues. This simulation is the demo inside the 8 minutes. The real app on the laptop is shown only in the questions, if someone asks.

Here is a replay of our app. Speed, CPU and memory are an illustration.
[click] We install the approved student. The app checks the file and loads it.
[click] We type a made-up name and AVS number. The student finds the name, a rule the number.
[click] Only this text, with placeholders, goes to the cloud AI.
[click] The answer comes back, with the real values put back.

If asked: the model alone hides 954 of 1,080 test values. Rules add AVS numbers, IBANs, phones and e-mails. A missed value is a leak, and we count it.

Facts behind the slide, not to read aloud:
- Marie Dupont and the AVS number are made up, the same as on the recap slide.
- 126 MB is the compressed archive the app downloads (models/student/student-distilled-int8.tar.gz.dvc, 126,190,785 bytes). Unpacked, the student is 154 MB, the size on the other slides.
- pii-student-demo v1 and a450a8c are the published version and its archive hash (data/app.ts).
- 332 ms is our student's median on an Intel Core i7-1355U (docs/distillation.md, line 501). The real app measures its own time on the laptop it runs on.
- The AVS number is found by a rule with its checksum, as are IBANs, phone numbers and e-mails (src/pii_anonymizer/rules.py). Our student finds names, addresses and the rest. The app marks each value with what found it.
- Illustration, not a measurement: the download speed and time left, and the CPU and memory curves. The real app, shown in the questions, measures its own values.
- If someone asks for the real app and it fails, come back to this slide: it shows the same steps. The still of the real app is the first appendix page, "Backup still of the app on the laptop" (slide 14 today). In the presenter view, press G, type its number, press Enter.
-->
