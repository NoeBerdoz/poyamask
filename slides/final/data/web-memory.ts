// The memory of the web app's page, for the Pilot panel of the demo slide (pages/proposals/demo-b.md).
//
// The web app reads its memory with performance.measureUserAgentSpecificMemory(), in Chrome only
// and only on a cross-origin isolated page (web/live/browser-api.js, measureMemory). No browser
// gives a page an honest CPU figure, so the web app hides its CPU card and shows memory only;
// WebKit and Firefox show no resource row at all (NoeBerdoz/poyamask#212, PR #213, branch
// 212-web-cpu-meter, commit 436d802). With no total memory for a page, the app prints the
// reading in decimal MB with one decimal, captioned "Latest estimate for this page" and "chart
// shows the last 30 s" (src/pii_pseudonymizer/web/app.js:1209-1228 on that branch).
//
// The value: the same call, on the same served model file (model.onnx 45936eba...), on the
// reference laptop (Intel Core i5-1130G7), Chrome 159, ONNX Runtime Web 1.31.1, 4 threads, after
// the 300 timed calls of the web O3 timing on 10 December 2026:
// results/browser/browser-latency-i5-1130G7-web-student-2.json:1, "memory":{"measured":504629917}
// (docs/browser-detection.md:434). 504,629,917 / 1e6 = 504.6, as the app prints it.
// It is one reading after a benchmark, not a trace: the slide draws the app's curve flat at it.
export const WEB_MEMORY = {
  bytes: 504629917,
  where: 'Intel Core i5-1130G7, Chrome 159',
  when: '10 December 2026, after the web O3 timing',
}

// What the app prints for a page: decimal MB with one decimal (app.js:1220-1224 on PR #213).
export const memoryMb = (bytes: number) => (bytes / 1e6).toFixed(1)
