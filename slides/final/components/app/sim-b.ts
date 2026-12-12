// The script of demo slide B (pages/proposals/demo-b.md, <AppDemoB />): what the app's own lines
// say at each step, the feedback the user gives, and the figures of the Pilot panel.
//
// The prompt, the answer and the two values are the ones of ./sim.ts. The other texts are the
// web app's own words: src/pii_pseudonymizer/web/index.html and app.js, with the changes that
// web/live/browser-api.js makes in the browser ("this laptop" becomes "this device", and the
// feedback line says that the browser version saves nothing).
import { AVS, PERSON, type Part, type Val } from './sim'
import { WEB_MEMORY, memoryMb } from '../../data/web-memory'

// The CPU card. No browser gives a page an honest CPU figure, so the web app hides it and shows
// memory only (NoeBerdoz/poyamask#212, PR #213). Set to true to draw the card as the app drew it
// before that PR: "-" and "not available here". Without it the memory card takes the whole row.
export const SHOW_CPU = false

export const VALUES_B: Val[] = [PERSON, AVS]

// The text the app sends: the prompt with its placeholders. For a first message the sent text is
// this text alone (browser-api.js, compose), and the trail counts its characters.
export const SENT_TEXT = 'Write a contract reminder to <PERSON_1>, AVS <AVS_1>.'
export const CHARS_SENT = [...SENT_TEXT].length

// The trail under the message (index.html #tTurn .trail; app.js on_detected to on_answer)
export const TRAIL = [
  `Found ${VALUES_B.length} values in this message`,
  'Replaced',
  `Sent ${CHARS_SENT} characters`,
  'Restored on this device',
]

// The thumbs down (index.html .fb-card; feedback.py REASONS, the same list as app.js REASONS)
export const REASONS = [
  'A value was not masked',
  'Something was masked by mistake',
  'The answer is wrong',
  'A value was put back wrong',
  'Too slow',
]
export const REASON_PICKED = 2

// The comment the user types, with the name already known in this conversation. The page masks
// it in the browser before it shows the preview (browser-api.js, feedbackPreview: the known values
// are searched again, so the name gets its earlier placeholder).
export const COMMENT: Part[] = [{ t: 'The letter forgets the date for ' }, { v: PERSON }, { t: '.' }]
export const COMMENT_TEXT = COMMENT.map((p) => p.t ?? p.v!.text).join('')
// The browser version's line above the preview (browser-api.js, the last lines)
export const PRIVACY = 'Your comment is pseudonymized here. The browser version does not save feedback. It would read:'

// The Pilot panel: memory as the app prints it for a page (PR #213: decimal MB, one decimal). The
// app's caption is "Latest estimate for this page", a middle dot, "chart shows the last 30 s";
// the slide sets it on two lines, without the dot (keyboard characters only).
export const MEMORY = { fig: memoryMb(WEB_MEMORY.bytes), unit: 'MB', cap: ['Latest estimate for this page', 'chart shows the last 30 s'] }
// The CPU card as the app drew it in a browser before PR #213 (only with SHOW_CPU)
export const CPU = { fig: '-', unit: '%', cap: ['not available here'] }

