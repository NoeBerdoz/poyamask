# Slides

We have two [Slidev](https://sli.dev) decks. They share one `package.json`:

- `seminar/slides.md`: the seminar talk on 2026-11-16 (8 min + 3 min questions)
- `final/slides.md`: the final talk, mid-December 2026 (8 min + 3 min questions)

Both talks are about the technique, not the product. Most of the time goes to how distillation and quantization work, why we use them, what they cost, and what we measured. The use case only sets the scene.

```sh
cd slides
npm install            # first time only
npm run dev:seminar    # live preview, reloads when you save
npm run export:seminar # PDF export, needs playwright-chromium
```

Replace `seminar` with `final` for the final talk.

The seminar deck is also online at https://noeberdoz.github.io/poyamask/seminar/. The workflow `.github/workflows/slides.yml` publishes it again on every push to `main` that changes the slides.

## Seminar deck design

Each slide of the seminar deck lives in its own file in `seminar/pages/`, and `seminar/THEME.md` says how the slides look and how to write one.

The slides after "Questions?" are an appendix for readers. We do not present them, but they make the PDF explain the theory on its own.

We fill in the numbers in two files. `seminar/data/baseline.ts` holds the v0 baselines, and `seminar/data/goals.ts` holds the short form of the SMART goals.

## Final deck design

The final deck follows the same design rules as the seminar deck (`seminar/THEME.md`): paper, ink, one red, Instrument Sans and Fragment Mono. Its fonts, `style.css`, layouts and basic components are copies in `final/`, so the seminar deck stays unchanged.

Each slide lives in its own file in `final/pages/`, listed in `final/slides.md` in the order of the talk: our app in the browser as the demo, the big picture of the model (fine-tune, distill, quantize), the fine-tuning step as we ran it (why, versioned data, a cloud job, MLflow, a check), an animated scene for distillation (a calf learns from a cow) and one for quantization (a big cow becomes a small one), the MLOps workflow one step per click with the quality gate, the T2-final result, the goals and one lesson slide. The cover, the gate, the scenes, the goals and the closing slide carry the procession art (`final/components/art/`), and the demo slide simulates our web app in a browser window (`final/components/app/`). The presented slides stay light: no source line at their foot. The sources of each slide are in its speaker notes and in the reader appendix after the questions, whose pages keep a source line.

Every number on a slide comes from `final/data/*.ts`. Each value has a comment that names its source file and line, such as `docs/distillation.md` or `params.yaml`. A number we do not have yet stays a visible "to measure" chip.

The speaker notes say what to say, the target time and where each speaker's block starts (`[speaker]`). The pages after "Questions?" are a backup still for the live demo and an appendix for readers.

The closing slide carries a QR code that opens the web app, https://poyamask.web.app. It is a static file, `final/public/qr-poyamask.svg`. To write it again, run `node final/scripts/qr.mjs` from `slides/`: it uses `uqr`, which `@slidev/cli` already depends on.

```sh
npm run dev:final     # live preview
npm run export:final  # PDF, each slide in its final state
```
