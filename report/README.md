# Report

The group report, written in [Typst](https://typst.app): 8 numbered pages, then the lists of figures and tables, Annex A (the application) and Annex B (the team).

Build it from the repository root:

```sh
typst compile --font-path report/fonts report/main.typ report/main.pdf
```

Do not commit the PDF: git ignores it.

## What is where

- `main.typ`: the report. `annex-app.typ`: Annex A, included by `main.typ`.
- `theme/poyamask-report.typ`: the layout, the charts and the cover. `assets/`: the paper-cut art of the cover and the page footer.
- `fonts/`: Instrument Sans, Fragment Mono, Source Serif 4, Instrument Serif and Newsreader, each with its licence (SIL Open Font License).
- `data/`: the numbers behind the charts and tables, as CSV files. Most rows name the file of `results/` or the line of `docs/` they come from.
- `figures/`: the sequence diagram, the pipeline diagram and the Annex A mockups (`figures/annex/`).
- `refs.bib`: the references, printed in IEEE style.

## Annex A captures

The captures in `annex-src/captures/` come from https://poyamask.web.app with the delivered student installed in the browser: a desktop window of 1440 x 900 at device scale 2 and a phone view of 390 x 844 at scale 3. All names and numbers in them are invented or published examples. `annex-src/sample-files/lettre-de-recommandation.typ` is the fictional letter attached in Figure A3.

`annex-src/render-mockups.sh` frames the captures in a browser window or a phone body (`annex-src/mockup.html`) with headless Google Chrome, and writes the PNG files and `boxes.json` into `figures/annex/`:

```sh
bash report/annex-src/render-mockups.sh
```
