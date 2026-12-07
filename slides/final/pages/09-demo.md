---
part: 4
eyebrow: Live demo
clicks: 4
---

# We mask detected personal data *before* it leaves the laptop

<AppDemo />

<style>
/* This headline runs 1,160 px at the deck's 44 px and wraps, which pushes the laptop's base
   off the slide. At 42 px it fits on one line inside the 72 px margins. The scoped selector
   (.slidev-layout h1[data-v]) outranks the theme's .slidev-layout h1. */
.slidev-layout h1 {
  font-size: 42px;
  max-width: none;
}
</style>

<!--
Target time 0:30. [speaker] Block 3 continues. This simulation is the demo inside the 8 minutes. The real app on the laptop is shown only in the questions, if someone asks.

Here is a replay of our app. Download speed, CPU and memory are an illustration.
[click] We install the approved student. The app checks the file and loads it.
[click] We type a made-up name and AVS number. The student finds the name, a rule the number.
[click] Here the cloud AI receives the request with placeholders.
[click] The answer comes back, with the real values put back.

If asked: the model alone hides 954 of 1,080 test values (88.3 percent). Rules add AVS numbers and IBANs, checked by checksum, and phones and e-mails, found by pattern. A missed value is a leak, and we count it.

Facts behind the slide, not to read aloud:
- Marie Dupont and the AVS number are made up, the same as on the recap slide.
- 126 MB is the compressed archive the app downloads (models/student/student-distilled-int8.tar.gz.dvc, 126,190,785 bytes). Unpacked, the student is 154 MB, the size on the other slides.
- pii-student-demo v1 and a450a8c are the published version and its archive hash (data/app.ts).
- 210 ms is our student's median on our reference laptop, an Intel Core i5-1130G7 (results/o3/o3-reference-timing.json, line 255). The real app measures its own time on the laptop it runs on.
- The AVS number is found by a rule that checks its checksum, as are IBANs. Phone numbers and e-mails are found by a pattern rule (src/pii_anonymizer/rules.py, find_avs, find_iban, find_phone, find_email). Our student finds names, addresses and the rest. The app marks each value with what found it.
- Illustration, not a measurement: the download speed and time left, and the CPU and memory curves. The real app, shown in the questions, measures its own values.
- If someone asks for the real app and it fails, come back to this slide: it shows the same steps. The still of the real app is the first appendix page, "Backup still of the app on the laptop" (slide 14 today). In the presenter view, press G, type its number, press Enter.

Sources: A simulation of our app (the window bar says "Simulated replay"; the cloud AI line matches what we say on click 3). Real: archive size (DVC pointer), version, masking time (results/o3/o3-reference-timing.json). Illustration: speed, CPU, memory.
-->
