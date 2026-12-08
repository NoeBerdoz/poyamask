// The times of one message in the browser version, for Sentry.
//
// The desktop app records two times per message in chat.py: pseudonymization_time, from the
// start of detection to the masked text, and full_response_time, from the same start to the
// restored answer. The page sends the same two numbers to the public backend on the same
// origin (POST /api/timings), which passes them on to Sentry with channel=web. The body holds
// these numbers and the first 12 characters of the approved archive's SHA-256, nothing else:
// no text, no file name, no placeholder and no value. The request is never awaited, so a lost
// or refused report changes nothing in the chat.

export const TIMINGS_PATH = '/api/timings';

const round1 = (value) => Math.round(value * 10) / 10;

/** The JSON body that backend.WebTimings accepts. */
export function timingsPayload({ pseudonymizationMs, fullResponseMs = null }, archiveSha256) {
  const body = {
    pseudonymization_time_ms: round1(pseudonymizationMs),
    model: archiveSha256.slice(0, 12),
  };
  if (fullResponseMs != null) body.full_response_time_ms = round1(fullResponseMs);
  return body;
}

/** Send the times with `send` (the page's own fetch), without cookies, and forget it. */
export function sendTimings(send, times, archiveSha256) {
  if (times.pseudonymizationMs == null) return;
  try {
    send(TIMINGS_PATH, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(timingsPayload(times, archiveSha256)),
      credentials: 'omit',
      cache: 'no-store',
      keepalive: true,
    }).catch(() => {});
  } catch { /* monitoring never stops the chat */ }
}
