# The local interface

Issue #123 turned the local app from a form into a chat that shows what our project does while it does it: which values stay on the laptop, what the LLM receives, and how the local model runs. This page records the choice of design, what the interface shows, and how the page talks to the app.

## The choice

We compared three static concepts. Each one played the same six states with invented data: model loading, ready, detecting, masked, waiting for the LLM, restored. All three reuse the identity of the seminar deck (`slides/seminar/THEME.md`): paper and ink, Swiss red only for personal data, placeholders as ink chips in Fragment Mono, Instrument Sans with tabular figures, and the Poya paper-cut of the cover.

| | A. Conversation and drawer | B. Two worlds | C. Pilot board |
| --- | --- | --- | --- |
| Idea | a familiar chat, masking and pilot in a drawer | the screen cut in two by the privacy boundary | a pilot's dashboard, the chat one instrument among others |
| Chat width at 1366 px | 730 px | 556 px | 520 px |
| Risk | least surprising on a projector | the chat appears twice, narrow | cramped as a daily chat, many numbers |

| A | B | C |
| --- | --- | --- |
| ![Concept A](ui/concept-a.png) | ![Concept B](ui/concept-b.png) | ![Concept C](ui/concept-c.png) |

The team chose **A**, revised as **A2, the conversation cockpit**: one right panel with no tabs, the masking list on top and the pilot charts under it, both always in sight at 1366 × 768, and thumbs instead of stars for feedback.

## What the built interface shows

![The interface in light mode, after an answer](ui/restored-light.png)

- **Left:** the conversations since the app started, and the card of the detection model. The conversations are kept in the app's memory only, so no real value is written to disk.
- **Middle:** the chat. While a message is sent, a step trail says where it is (found, replaced, sent, restored). The values turn red, flip into their placeholders, and flip back in the answer. "Shown as the LLM will see it" says that the chips are what leaves, not a change to the user's text. A file shows its values the same way, then folds; its name is never sent.
- **Right, Masking:** the values of the last message, one line each: a filled square when the model found it, an outlined square for a rule, the type, the red value and the chip that replaces it. **Text sent to the LLM** opens the exact text that left, earlier messages included.
- **Right, Pilot:** the model version (it opens the installed models in managed mode), the masking time of each message with the session median and p95 and the number of messages, the values per type, the CPU and memory of this app over the last 30 seconds, and the LLM round trip. None of these numbers holds prompt content.
- **Feedback** under each answer: copy, thumbs up (saved at once), thumbs down (five reasons and an optional comment, pseudonymized on the laptop before it is saved and sent to the project team, with a preview of what will be sent).

| Loading | Dark mode | Thumbs down |
| --- | --- | --- |
| ![Loading the model](ui/loading-light.png) | ![Dark mode](ui/restored-dark.png) | ![The feedback form](ui/feedback-light.png) |

While the model loads, the herd of the cover climbs to the alp. GLiNER2 reports no progress, so the page shows the elapsed seconds and no percentage.

## Motion

Animations move only `transform` and `opacity`, except two: the file preview folds with `grid-template-rows`, and the sparklines are redrawn. A value and its chip share one grid cell, so masking never moves the text around it. Once the answer's values are back, their chips stop taking room, in one reflow. With `prefers-reduced-motion`, the flips become fades, the herd stands still, the scan line and the shimmer stop, and the stages are not held on screen.

## How the page talks to the app

The app is FastAPI on `127.0.0.1`; the page is plain HTML, CSS and JavaScript in `src/pii_pseudonymizer/web/`, with no build step and nothing loaded from another site.

- `POST /api/messages` takes the prompt and the files as a multipart form, read in memory. It answers with one JSON line per stage: `read`, `detected` (the values, cut out of each text by the server), `masked` (the text that will leave), `sent`, `answer` (the restored answer, as text parts), or `error`. The page writes every text with `textContent` or text nodes: an answer is never read as HTML. `answer.js` shows a small part of its Markdown (bold, italic, inline code, line breaks, lists, headings, code blocks and rules) as DOM nodes, with links and images left as plain text, and each restored value stays in red inside it. A value that a PDF broke over two lines is shown on one line, while the mapping keeps its exact text.
- `GET /api/status` and `POST /api/model/install` give the model card. During installation, the page polls `GET /api/model/install/progress` every 500 ms for the current phase, bytes received, approved archive size, smoothed download speed and estimated download time left.
- `GET /api/metrics` gives the CPU, memory and session timings every 500 ms. `GET /api/conversations` gives the sidebar, and `POST /api/feedback` and `POST /api/feedback/preview` handle the thumbs.
- Only the page can call the API: the `Host` header must be this server, an `Origin` from elsewhere is refused, and every call carries a token made at each start of the app. The responses carry a strict Content Security Policy.

## How it is checked

- `tests/test_app.py`, `tests/test_chat.py`, `tests/test_app_security.py` and the delivery tests drive the API with FastAPI's `TestClient`.
- `src/pii_pseudonymizer/o4.py` runs the O4 requests through the same route ([evaluation.md](evaluation.md#leak-and-restoration-checks)).
- `scripts/check_ui.py check` drives Chrome through the scenarios a user meets (a message with a file, damaged placeholders, an image in an answer, a failed backend, unreadable files, a model that fails, install and fallback) and checks what is on screen. Add `--media dark` or `--media light reduced-motion` for the other modes.
