// What Sentry watches once a model is in use, for the MLOps proposal pages (code and production).
//
// What reaches Sentry (docs/architecture.md, "Monitoring" and "The web version"):
//   - the laptop app records pseudonymization_time (the masking on the device) and
//     full_response_time for each message, with channel=desktop, and its errors without their
//     message (src/pii_pseudonymizer/chat.py:31, :272-273 and :343-344);
//   - the web app loads no Sentry script. After each message the page posts the same two times,
//     with the first 12 characters of the model's SHA-256 and no text, to the public backend
//     (web/live/timings.js), which records them with channel=web
//     (src/pii_pseudonymizer/backend.py, public_timings) when its SENTRY_DSN is set; the
//     backend's own errors go to Sentry without their message;
//   - never a prompt, a file text, an answer or a mapping value (docs/architecture.md:113).
export const WATCHED = { metric: 'pseudonymization_time', web: 'channel=web', desktop: 'channel=desktop' }

// The alert rule: params.yaml:194-196 (monitoring: alert_window_minutes 10,
// alert_p95_threshold_ms 10000). Sentry alerts by e-mail when the p95 of pseudonymization_time
// over 10 minutes is above 10,000 ms: in a 10-minute window, more than 1 message in 20 took over
// 10 seconds to mask (README.md:117, results/o5/README.md:5). The rule is set by hand in Sentry.
export const ALERT_RULE = { windowMinutes: 10, thresholdSeconds: 10, share: '1 in 20' }

// The one test of the rule: results/o5/README.md:3-9, 7 December 2026. A second laptop app (port
// 8502, commit c47a1cd) with a 12-second slowdown; five fake prompts; issue PYTHON-3 opened at
// 11:27 CET with an evaluated p95 of 12,201.227 ms, and the e-mail arrived. It ran on the laptop
// app, before the channel attribute existed (docs/architecture.md:111). Whether the rule also
// counts the web app's times depends on the Sentry project the public backend reports to, which
// the repository does not record: the slide claims the alert for the laptop app only.
export const ALERT_TEST = { date: 'December 7th', app: 'laptop app', p95Seconds: 12.2 }
