---
part: 1
eyebrow: Live demo
clicks: 3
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
Target time 0:35. [speaker] Block 1 continues. This simulation is the demo inside the 8 minutes, and it opens the talk: it shows what we built before we say how. The real app on the laptop is shown only in the questions, if someone asks.

This is our app, in a simple replay. Our small model is already installed on the laptop. The CPU curve is an illustration. The memory figures are measured.
[click] We type a made-up name and AVS number, the Swiss social security number. The student finds the name, a rule the number.
[click] The app replaces them with placeholders, so the cloud AI never sees the real values.
[click] The answer comes back, and the app puts the real values back.

If asked: the model alone hides 954 of 1,080 test values (88.3 percent). Rules add AVS numbers and IBANs, checked by checksum, and phones and e-mails, found by pattern. A missed value is a leak, and we count it.

Facts behind the slide, not to read aloud:
- Marie Dupont and the AVS number are made up, the same as on the workflow slide.
- 126 MB is the compressed archive the app downloads (models/student/student-distilled-int8.tar.gz.dvc, 126,190,785 bytes). Unpacked, the student is 154 MB, the size on the other slides.
- The install itself is not played: the talk opens here, before the gate is explained. The model shown installed is pii-student-demo v1, archive hash a450a8c (data/app.ts). The slide does not print them.
- 210 ms is our student's median on our reference laptop, an Intel Core i5-1130G7 (results/o3/o3-reference-timing.json, line 255). The real app measures its own time on the laptop it runs on.
- The AVS number is found by a rule that checks its checksum, as are IBANs. Phone numbers and e-mails are found by a pattern rule (src/pii_pseudonymizer/rules.py, find_avs, find_iban, find_phone, find_email). Our student finds names, addresses and the rest. The app marks each value with what found it.
- Memory of the app: 0.11 GB with no model, 1.17 GB with the student loaded, 1.31 GB after one prompt. Measured with the real app and the delivered int8 student on an Apple silicon laptop, December 7th, 2026 (data/app.ts).
- Illustration, not a measurement: the CPU curve, the shape of the memory curve between its measured points, and the grey lines that stand for the rest of the app's text. The real app, shown in the questions, measures its own values.
- If someone asks for the real app and it fails, come back to this slide: it shows the same steps. The still of the real app is the first appendix page, "Backup still of the app on the laptop" (slide 12 today). In the presenter view, press G, type its number, press Enter.

Sources: A simulation of our app (the window bar says "Simulated replay"). Real: archive size (DVC pointer), masking time (results/o3/o3-reference-timing.json), memory (measured, data/app.ts). Illustration: the CPU curve.
-->
