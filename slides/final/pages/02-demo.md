---
part: 1
eyebrow: Our app in the browser
clicks: 3
---

# We mask detected personal data *before* it leaves your device

<AppDemo />

<style>
/* This headline runs about 1,186 px at the deck's 44 px and wraps, which pushes the browser
   window into the footer. At 42 px it fits on one line inside the 72 px margins (1,132 px). The
   scoped selector (.slidev-layout h1[data-v]) outranks the theme's .slidev-layout h1. */
.slidev-layout h1 {
  font-size: 42px;
  max-width: none;
}
</style>

<!--
Target time 0:35. [speaker] Block 1 continues. This simulation is the demo inside the 8 minutes, and it opens the talk: it shows what we built before we say how. The real web app is shown only in the questions, if someone asks. The QR code on the last slide opens it.

This is a simulated replay of our app in the browser, at poyamask.web.app. Our small model is already downloaded and stored in the browser.
[click] We type a made-up name and AVS number, the Swiss social security number. In the browser, our model finds the name, and a rule finds the number.
[click] The app replaces them with placeholders. Only this masked text goes to the cloud AI, so it does not see these two values.
[click] The answer comes back with placeholders, and the browser puts the real values back.

If asked: with the file the site serves, the model alone hides 952 of our 1,080 test values (88.1 percent). Rules add AVS numbers and IBANs, checked by checksum, and phones and e-mails, found by pattern. A missed value can still go through, so use made-up data.
If asked: how fast is it in the browser? The real app shows its own time for each message. This replay shows no time. On our reference laptop, in Chrome, the file the site serves takes 587 ms at p95, the teacher 1,536 ms. Our official speed result, 1.7 times faster than the teacher, was measured in PyTorch on the same laptop.
If asked: which cloud AI? Gemini 3.5 Flash-Lite from Google, through our backend on Google Cloud in Europe. Only the masked text goes to Gemini. We use the free tier, where Google may use what it receives to improve its products. That is why we ask for made-up data. Our backend does not log prompts or answers.
If asked: is there still a laptop app? Yes. The same page also runs as a local app, with the PyTorch file of the same student.

Facts behind the slide, not to read aloud:
- Marie Dupont and the AVS number are made up, the same as on the workflow slide.
- The browser runs our student, exported to ONNX, with ONNX Runtime Web (WebAssembly) in a worker. It downloads about 155 MB of model files once (data/web.ts, MODEL_BYTES), checks the SHA-256 of each file before it loads it, and keeps them for the next visit. The install itself is not played: the talk opens here, before the gate is explained.
- Only the text with placeholders goes to our backend, the Cloud Run service pii-backend-public in europe-west4, which asks Gemini 3.5 Flash-Lite and can fall back to Gemini 3.1 Flash-Lite (data/web.ts, SITE and LLM). The real values and the placeholder table stay in the browser, which puts the values back (docs/browser-detection.md, "The live demonstration").
- 952 of 1,080 is the web gate's score for the file the site serves, with native ONNX Runtime set to compute like the browser. Chrome found exactly the same values as that check on 105 texts, our 100 test texts among them (data/gate.ts, WEB_DUEL, run 48298624542). The site was published again on December 10th as version 5, run 48651436770, with the same model file and the same two results (WEB_RELEASE). The PyTorch file of the same student finds 954.
- The AVS number is found by a rule that checks its checksum, as are IBANs. Phone numbers and e-mails are found by a pattern rule (src/pii_pseudonymizer/rules.py, ported to web/browser/src/rules.js). Our student finds names, addresses and the rest. The app marks each value with what found it.
- No speed or memory figure on the slide: it is a replay, not a measurement. The file the site serves was timed in Chrome on the reference laptop: 587 ms at p95, the teacher 1,536 ms, a ratio of 0.38 (data/latency.ts, WEB_REFERENCE). The real app shows its own figures.
- Illustration, not a measurement: the grey lines stand for the rest of the app's text, the Pilot panel at the bottom right included.
- If someone asks for the real app and it fails, come back to this slide: it shows the same steps. The still of the real web app is the appendix page "Backup still of the app in the browser". In the presenter view, press G, type backup, press Enter.

Free tier: docs/gcp-setup.md, "Data" ("On the free tier, Google may use the prompts and responses to improve its products").

Sources: A simulation of our web app (the window bar says "Simulated replay"). The texts "Stored in this browser" and "Values put back on this device" are the web app's own words (web/live/browser-api.js). Real: the model files (data/web.ts) and the web gate's score (data/gate.ts).
-->
