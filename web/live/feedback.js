// The thumbs of the browser version, for the project team.
//
// The desktop app writes each thumb to feedback.jsonl and sends the same record to its backend
// (src/pii_pseudonymizer/app.py, POST /api/feedback). The page sends it to the public backend on
// the same origin (POST /api/feedback), which stores it in Cloud Storage with channel=web. A
// comment is pseudonymized in this browser first, with the placeholders of its conversation, and
// only the masked text is sent. The body holds the rating, the reasons, that masked comment, the
// first 12 characters of the approved archive's SHA-256 and the two times of the answer: no
// message, no answer, no value and no placeholder mapping.

export const FEEDBACK_PATH = '/api/feedback';
// feedback.REASONS, in the same order.
export const REASONS = ['not_masked', 'masked_by_mistake', 'wrong_answer', 'restored_wrong', 'too_slow'];
export const MAX_COMMENT = 2000; // feedback.MAX_COMMENT
const MAX_TIMING_MS = 600000; // backend.MAX_TIMING_MS
const SEND_TIMEOUT_MS = 10000;

const COMMENT_NOT_CHECKED =
  'Your thumb was saved, but not your comment: the local model could not check it for personal data.';
const COMMENT_TOO_LONG =
  `Your thumb was saved, but not your comment: with its placeholders it is longer than ${MAX_COMMENT} characters.`;

const round1 = (value) => Math.round(value * 10) / 10;
// Python counts code points, JavaScript UTF-16 units: the limit is counted as Python does.
const pyLength = (text) => [...text].length;
const time = (value) => (Number.isFinite(value) && value >= 0 && value <= MAX_TIMING_MS ? round1(value) : null);

/** The JSON body that backend.WebFeedback accepts. `comment` is the masked comment or null. */
export function feedbackPayload({ responseId, rating, reasons = [], comment = null, times = {} }, archiveSha256) {
  const down = rating === 'down';
  const body = {
    response_id: responseId,
    rating,
    reasons: down ? REASONS.filter((reason) => reasons.includes(reason)) : [],
    comment: down && comment ? comment : null,
    model: archiveSha256.slice(0, 12),
  };
  const pseudonymization = time(times.pseudonymizationMs);
  const full = time(times.fullResponseMs);
  if (pseudonymization !== null) body.pseudonymization_time_ms = pseudonymization;
  if (full !== null && pseudonymization !== null && full >= pseudonymization) body.full_response_time_ms = full;
  return body;
}

/**
 * Save one thumb on `turn` as app.py's POST /api/feedback does, and return [status, body] for
 * app.js. `send` is the page's own fetch, `mask(comment)` resolves to the masked comment.
 */
export async function saveFeedback({ send, mask, turn, archiveSha256 }, { rating, reasons = [], comment = '' }) {
  if (
    !['up', 'down', null].includes(rating) ||
    !Array.isArray(reasons) ||
    reasons.some((reason) => !REASONS.includes(reason))
  ) {
    return [422, { detail: 'Unknown rating or reason.' }];
  }
  // Taking back a thumb that was never saved saves nothing.
  if (rating === null && !turn.rated) return [200, { saved: false, comment_saved: false, note: '' }];
  let masked = null;
  let note = '';
  if (rating === 'down' && typeof comment === 'string' && comment.trim()) {
    try {
      masked = await mask(comment);
      if (pyLength(masked) > MAX_COMMENT) {
        masked = null;
        note = COMMENT_TOO_LONG;
      }
    } catch {
      masked = null;
      note = COMMENT_NOT_CHECKED;
    }
  }
  const body = feedbackPayload(
    {
      responseId: turn.responseId,
      rating,
      reasons,
      comment: masked,
      times: { pseudonymizationMs: turn.maskingMs, fullResponseMs: turn.fullResponseMs },
    },
    archiveSha256,
  );
  try {
    const reply = await send(FEEDBACK_PATH, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      credentials: 'omit',
      cache: 'no-store',
      signal: AbortSignal.timeout(SEND_TIMEOUT_MS),
    });
    if (!reply.ok) {
      return [502, { detail: `Not saved: the project's server refused it (HTTP ${reply.status}). Try again in a moment.` }];
    }
  } catch {
    return [502, { detail: 'Not saved: the project\'s server could not be reached. Check the connection and try again.' }];
  }
  turn.rated = rating !== null;
  return [200, { saved: true, comment_saved: masked !== null, note }];
}
