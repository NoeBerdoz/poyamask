---
part: 1
eyebrow: Our app in the browser
clicks: 4
---

# We mask detected personal data *before* it leaves your device

<AppDemoB />

<style>
/* The same headline as pages/02-demo.md: at 42 px it holds on one line inside the margins. */
.slidev-layout h1 {
  font-size: 42px;
  max-width: none;
}
</style>

<!--
Target time 0:40. [speaker] Block 1 continues. This replay is the demo inside the 8 minutes, and it opens the talk. The real web app is shown only in the questions, if someone asks. The QR code on the last slide opens it.

This is a replay of our web app. The model is stored in the browser, and the app shows its memory live.
[click] We type a made-up name and AVS number, the Swiss social security number. Our model finds the name, a rule finds the number.
[click] They become placeholders. Only this text goes to the cloud AI.
[click] The answer comes back, and the browser puts the real values back.
[click] Thumbs down asks what went wrong. The comment is masked here too, and the web version saves nothing.

If asked: why no CPU figure? No browser gives a web page an honest CPU figure, so the web app shows memory only. Chrome measures it. Other browsers show no figure at all.
If asked: where does 504.6 MB come from? It is Chrome's reading for our page on the reference laptop, after 300 timed messages. The real app shows its own reading.
If asked: where does the feedback go? In the web version, nowhere. The page says so. The laptop app saves it in a local file, with placeholders instead of values.
If asked: how good is the model in the browser? With the file the site serves, the model alone hides 952 of our 1,080 test values (88.1 percent). Rules add AVS numbers and IBANs, checked by checksum. A missed value can still go through, so use made-up data.
If asked: how fast? On our reference laptop, in Chrome, the file the site serves takes 587 ms at p95, the teacher 1,536 ms.
If asked: which cloud AI? Gemini 3.5 Flash-Lite from Google, through our backend on Google Cloud in Europe. Only the masked text goes to Gemini. We use the free tier, where Google may use what it receives. That is why we ask for made-up data.

Facts behind the slide, not to read aloud:
- A replay, not the live app: the window bar says "Simulated replay". The prompt, the answer and the comment are made up, with the person and the AVS number of the workflow slide.
- The texts in the app are its own words (src/pii_pseudonymizer/web/index.html and app.js, with the browser changes of web/live/browser-api.js): the trail under the message, "Shown as the LLM will see it.", "Values put back on this device", the five reasons of the thumbs down (src/pii_pseudonymizer/feedback.py, REASONS) and "Your comment is pseudonymized here. The browser version does not save feedback. It would read:". The ink frame and its label are the slide's, not the app's. The rest of the app is drawn as grey lines.
- 53 characters: the length of the masked prompt, "Write a contract reminder to <PERSON_1>, AVS <AVS_1>.", the whole text sent for a first message (browser-api.js, compose).
- The comment: the page masks it in the browser with the values it already knows in this conversation (browser-api.js, feedbackPreview), so Marie Dupont gets <PERSON_1> again. The form's buttons are below the fold and not shown. In the web version, sending the form answers "Not saved: the browser version keeps no feedback" (browser-api.js, feedback, HTTP 501).
- Memory: performance.measureUserAgentSpecificMemory(), Chrome only, the page and its worker (browser-api.js, measureMemory). The web app prints it in decimal MB with one decimal and hides the CPU card, since PR #213 (issue NoeBerdoz/poyamask#212). 504,629,917 bytes for the served model on the i5-1130G7, Chrome 159, 10 December 2026, after the web O3 timing (data/web-memory.ts; results/browser/browser-latency-i5-1130G7-web-student-2.json). One reading, so the curve is drawn flat. The old CPU card can come back with <AppDemoB :cpu="true" />.
- 952 of 1,080: the web gate's score for the file the site serves (data/gate.ts, WEB_DUEL; WEB_RELEASE for the 10 December release). 587 and 1,536 ms: data/latency.ts, WEB_REFERENCE. Gemini and the backend: data/web.ts, LLM and SITE. Free tier: docs/gcp-setup.md, "Data".
- If someone asks for the real app and it fails, come back to this slide. The still of the real web app is the appendix page "Backup still of the app in the browser". In the presenter view, press G, type backup, press Enter.
-->
