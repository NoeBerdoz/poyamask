// The memory card of the web app's Pilot, for the demo slide (pages/02-demo.md).
//
// No browser gives a page an honest CPU figure, so the web app hides its CPU card. Its memory card,
// "Model engine memory", shows the WebAssembly allocation of the model engine, read in the worker,
// in Chrome, Safari/WebKit and Firefox. The app prints it in decimal MB with one decimal, captioned
// "Current WebAssembly allocation, including unused space", a middle dot, "chart shows the last
// 30 s" (NoeBerdoz/poyamask#212, PR NoeBerdoz/poyamask#213, branch 212-web-cpu-meter at 5ab2035:
// src/pii_pseudonymizer/web/app.js:1207-1227, web/live/browser-api.js:294-297 and 699).
//
// The value: the browser checks of PR NoeBerdoz/poyamask#213 on 12 December 2026 (report-web-memory.md, table
// "Browser checks"): after the model loaded and one real message was masked, Chrome 158,
// WebKit 27.2 and Firefox 162 each read 476,577,792 bytes, at 1440 x 900 and at 390 x 844.
// 476,577,792 / 1e6 = 476.6, as the app prints it. Allocation varies between sessions: other runs
// read 397,148,160 bytes (397.1 MB). One reading, so the slide draws the app's curve flat at it.
export const WEB_MEMORY = {
  bytes: 476577792,
  label: 'Model engine memory',
  when: '12 December 2026, after load and one message',
}

// What the app prints for the WebAssembly allocation: decimal MB with one decimal
// (app.js:1219-1223 on branch 212-web-cpu-meter).
export const memoryMb = (bytes: number) => (bytes / 1e6).toFixed(1)
