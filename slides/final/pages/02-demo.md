---
part: 1
left: 02 / Our app in the browser
clicks: 6
---

# We mask detected personal data *before* it leaves your device

<AppDemoB />

<style>
/* At 42 px the headline holds on one line inside the margins. */
.slidev-layout h1 {
  font-size: 42px;
  max-width: none;
}
</style>

<!--
Target time 0:40. [speaker] Block 1 continues. This replay is the demo inside the 8 minutes, and it opens the talk. The real web app is shown only in the questions, if someone asks. The QR code on the last slide opens it.

This is the app we built. The browser replaces the personal values it finds before your message leaves your device.
[click] It runs in desktop and mobile browsers.
[click] We type a made-up name and AVS number.
[click] Our model finds the name, a rule finds the number. The cloud AI gets placeholders for both.
[click] The answer comes back, and the browser puts the real values back.
[click] The app shows the memory of its model engine, live.
[click] Thumbs down asks what went wrong. The comment is masked too, and nothing is saved.

If asked: is this the live app? It is a replay of our web app, with made-up data, so the talk does not depend on the network. The real app is at poyamask.web.app, the QR code on the last slide.
If asked: does it really run on a phone? Our automated checks used desktop Chrome, WebKit and Firefox at phone-sized viewports. We also tried the live app on a phone.
If asked: why no CPU figure? No browser gives a web page an honest CPU figure, so the web app shows memory only.
If asked: what is the memory figure? The memory that the model engine holds in the browser, read the same way in Chrome, Safari and Firefox. 476.6 MB after loading and one message. It changes from one session to the next. In the app, the card says: "Current WebAssembly allocation, including unused space", and "chart shows the last 30 s".
If asked: where does the feedback go? In the web version, nowhere. The page says so. The laptop app saves it in a local file, with placeholders instead of values.
If asked: what is an AVS number? The Swiss social security number. A rule finds it and checks its checksum.
If asked: how good is the model in the browser? With the file the site serves, the model alone hides 952 of our 1,080 test values (88.1 percent). Rules add AVS numbers and IBANs, checked by checksum. A missed value can still go through, so use made-up data.
If asked: how fast? On our reference laptop, in Chrome, the file the site serves takes 587 ms at p95, the teacher 1,536 ms.
If asked: which cloud AI? Gemini 3.5 Flash-Lite from Google, through our backend on Google Cloud in Europe. Only the masked text goes to Gemini. We use the free tier, where Google may use what it receives. That is why we ask for made-up data.

Facts behind the slide, not to read aloud:
- A replay of the web app with made-up data: the prompt, the answer and the comment are made up, with the person and the AVS number of the workflow slide. The slide no longer carries a "Simulated replay" mark; say it if asked.
- Desktop and mobile: the end-to-end checks run in desktop Chrome and WebKit, and the memory checks also cover desktop Firefox, at 1440 x 900 and 390 x 844 (docs/browser-detection.md, NoeBerdoz/poyamask#213, data/web-memory.ts). The team also tried the live app on a phone.
- The texts in the app are its own words (src/pii_pseudonymizer/web/index.html and app.js, with the browser changes of web/live/browser-api.js): the trail under the message, "Shown as the LLM will see it.", "Values put back on this device", the five reasons of the thumbs down (src/pii_pseudonymizer/feedback.py, REASONS), "Your comment is pseudonymized here. The browser version does not save feedback. It would read:", and the memory card "Model engine memory". The ink frame and its labels are the slide's, not the app's. The rest of the app is drawn as grey lines.
- 53 characters: the length of the masked prompt, "Write a contract reminder to <PERSON_1>, AVS <AVS_1>.", the whole text sent for a first message (browser-api.js, compose).
- The comment: the answer printed the AVS number in the letter, and the user types that number to say which one to leave out. The page masks the comment in the browser with the values it already knows in this conversation (browser-api.js, feedbackPreview), so the number gets <AVS_1> again. The form's buttons are below the fold and not shown. In the web version, sending the form answers "Not saved: the browser version keeps no feedback" (browser-api.js, feedback, HTTP 501).
- Memory: since PR NoeBerdoz/poyamask#213 (issue NoeBerdoz/poyamask#212, branch 212-web-cpu-meter) the web app hides the CPU card and shows "Model engine memory", the WebAssembly allocation of the model engine, read in the worker, in decimal MB. 476,577,792 bytes after load and one message, the same in Chrome 158, WebKit 27.2 and Firefox 162, at both sizes; other runs read 397,148,160 bytes (data/web-memory.ts). One reading, so the curve is drawn flat. The old CPU card can come back with <AppDemoB :cpu="true" />.
- 952 of 1,080: the web gate's score for the file the site serves (data/gate.ts, WEB_DUEL; WEB_RELEASE for the 10 December release). 587 and 1,536 ms: data/latency.ts, WEB_REFERENCE. Gemini and the backend: data/web.ts, LLM and SITE. Free tier: docs/gcp-setup.md, "Data".
- If someone asks for the real app and it fails, come back to this slide. The still of the real web app is the appendix page "Backup still of the app in the browser". In the presenter view, press G, type backup, press Enter.
-->
