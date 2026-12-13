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

Each slide lives in its own file in `final/pages/`. The order is in `final/slides.md`. After the cover, we show how the web app masks a message and puts the values back in the reply. The demo is a replay in a browser window (`final/components/app/`).

A question slide asks how the model fits in your browser: the published model is a big cow next to a small browser window. We then show how we fine-tune it, teach a smaller student by distillation and round its weights for the browser. The MLOps slide follows the model through training, the quality gate and its delivery to the browser, then the app in use with monitoring (`final/components/mlops/`). We finish with our five SMART goals, what we learned and Questions. The procession art is in `final/components/art/`.

Every number on a slide comes from `final/data/*.ts`. Each value has a comment that names its source file and line, such as `docs/distillation.md` or `params.yaml`. A number we do not have yet stays a visible "to measure" chip.

The speaker notes say what to say, the target time and where each speaker's block starts (`[speaker]`). The notes also give the sources for the presented slides. The appendix after "Questions?" starts with an "Appendix" divider slide, then the MLOps architecture of the project on one page. One page each follows for fine-tuning, distillation, quantization and the final result on the texts we kept for the end, then the theory and the references. The fine-tuning, distillation, quantization, final result and theory pages show no internal test set or goal code on the slide. Their speaker notes give the internal sources.

The closing slide carries a QR code that opens the web app, https://poyamask.web.app. It is a static file, `final/public/qr-poyamask.svg`. To write it again, run `node final/scripts/qr.mjs` from `slides/`: it uses `uqr`, which `@slidev/cli` already depends on.

```sh
npm run dev:final     # live preview
npm run export:final  # PDF, each slide in its final state
```
