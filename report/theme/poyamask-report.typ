// poyamask-report.typ: the Poyamask report theme, "Article" edition.
//
// A two-column research paper on A4, in the Poyamask art direction: paper,
// black ink, greys and one red that only signals. The body is set in a serif
// for long reading; Instrument Sans carries the headings, captions, tables
// and the front matter; Fragment Mono carries identifiers, labels and the
// running header. The Poya paper-cut appears once: as a thin strip on page
// 1, or, with a cover, on the cover only. Its tree carries no birds.
//
// Usage, in main.typ next to this file:
//
//   #import "poyamask-report.typ": *
//   #show: report.with(
//     title: [...], subtitle: [...], authors: (...), affiliation: [...],
//     course: [...], date: [...], abstract: [...], keywords: (...),
//     repository: [...], cover: "band",
//   )
//
// Options of `report`, besides the content fields above (all optional):
//
//   kind         The label before the course on page 1, or above the title
//                on the cover. Default [Group report]; a draft can say
//                [Layout preview].
//   cover        `none` (default): no cover; page 1 opens with the title
//                block, exactly as without this option. `"band"`: a full
//                title page comes first, without header, footer or page
//                number, and page 1 is the next sheet, numbered 1. Page 1
//                then keeps only the keywords and the abstract across both
//                columns, and no frieze: the cover already carries the
//                title, the authors and the art, and every line repeated on
//                page 1 would cost room in the counted pages. The cover
//                carries the affiliation and the date at the top, then
//                `kind`, the title and the subtitle, then the authors, the
//                course and the repository. At its foot, across the text
//                column, the herd comes down from the alp as on the final
//                talk's cover (band-cover.svg, without its sky and far
//                horizon), in a procession of four cows, each led by her
//                herder; the queen at its head wears the only flowers, and
//                they are the page's one red. The cover reads
//                band-cover.svg from the folder of `art-path`.
//   repository   Shown in the cover's colophon when set, for example
//                [github.com/NoeBerdoz/poyamask]. Default `none`.
//   short-title  Text of the running header from page 2. `auto` uses the
//                title. Keep it under about 50 characters.
//   paper        `false` (default): white page, for print. `true`: the
//                paper tone #f6f5f1 behind every page, for a screen edition.
//   art          `auto` (default): the paper-cut frieze on page 1, read from
//                `art-path`. `none`: no art at all. Any other content is
//                printed in its place, across the top of page 1.
//   art-path     Path of the frieze SVG, relative to this file.
//   wide         Which floats span both columns. `auto` (default): a table
//                that would wrap in one column, and a figure whose image is
//                drawn wider than a column (for example a matplotlib default
//                of 6.4 in), span the page at the top. `"tables"`: only the
//                tables. `none`: never. A figure that sets its own
//                `placement` is always left as written, so
//                `#figure(placement: top, scope: "parent", ...)` forces a
//                wide figure and `placement: none` keeps one in its column.
//                The image check reopens the image file from this theme's
//                folder, so keep main.typ and this file side by side, or
//                use "tables".
//   refs-new-page  `true` (default): the references float to the top of the
//                next page as a band with balanced columns, under any wide
//                figure that lands there, so the counted pages end where the
//                text ends. `false`: they follow the text in the columns.
//   serif        Body face. Default "Source Serif 4 SmText".
//   body-size    Body size. Default 9pt: Source Serif 4 at 9pt has the same
//                apparent size as Times at 10pt, the IEEE body size, because
//                its lowercase letters are taller. Captions, tables, notes,
//                footnotes and references scale with it.
//   line-height  Distance between two baselines of the body. `auto` (default)
//                is 1.28 times the body size: 11.5pt at 9pt.
//
// Helpers: chip, pii, verdict, side, keypoint, mono (see their comments).
//
// Charts and diagrams, drawn with Typst built-ins only (no package), each
// documented above its definition:
//
//   chart-xy     A line or scatter chart with reference lines, linear or
//                log axes, and labels written next to the points.
//   chart-bars   A horizontal bar chart on light tracks, with the values in
//                a column after the bars and optional reference lines.
//   chart-groups Upright bars in groups, one bar per series, with a legend
//                above and the value on top of each bar.
//   flow         A left-to-right flow of numbered steps, with an optional
//                branch under one step (for example a failed gate).
//   digits       Formats a number with a comma between thousands.
//
// They size themselves to the column, or to the page in a figure with
// `placement: top, scope: "parent"`, and their text follows the body size.
// Read the data with `csv("data/file.csv", row-type: dictionary)` and map
// the rows to points or bars, so the numbers come from the results files.
// Citations follow IEEE (numbers in square brackets), set by #bibliography("refs.bib").
// Fonts: build with `typst compile --font-path <fonts folder> main.typ`.

// ---------------------------------------------------------------------------
// Tokens

#let ink = rgb("#161616")
#let muted = rgb("#4a4a45")     // secondary prose
#let muted-2 = rgb("#666660")   // labels, eyebrows, header
#let hair = ink.transparentize(84%)  // rules and borders
#let red = rgb("#da291c")       // the signal, Pantone 485 C
#let paper-tone = rgb("#f6f5f1")

#let sans = "Instrument Sans"
#let mono-face = "Fragment Mono"
#let math-face = "New Computer Modern Math"

// The measures of the page, in one place.
#let margin-x = 17mm
#let gutter = 6mm
#let text-width = 210mm - 2 * margin-x
#let column-width = (text-width - gutter) / 2

// ---------------------------------------------------------------------------
// Small building blocks

// An eyebrow: a mono label in capitals, the deck's voice for labels.
#let eyebrow(body, fill: muted-2, size: 6.5pt) = text(
  font: mono-face,
  size: size,
  tracking: 0.12em,
  fill: fill,
  upper(body),
)

// The paper-cut art, read as text so that its colour variables can be
// resolved for the PDF renderer, which does not read CSS variables. Ink stays
// ink, the cut-out holes take the page colour, and the frieze's own settings
// turn its flowers and marks to ink, so red keeps its role as a signal.
// The two birds perched on the tree (symbol treeL of every Poya SVG) are cut
// away: printed small, they float in the air. They are the last two subpaths
// of the tree's ink path, so the subpaths before them keep their places.
#let paint-cut(s, hole: white, crown: ink) = {
  let h = hole.to-hex()
  s = s.replace(regex("m-32\\.5-7\\.4c1\\.4-\\.6 3\\.8-2\\.8[^\"]*"), "")
  s = s.replace("var(--pa-crown,var(--pa-red,#DA291C))", crown.to-hex())
  s = s.replace("var(--pa-mark,var(--pa-red,#DA291C))", h)
  s = s.replace("var(--pa-red,#DA291C)", "#161616")
  s = s.replace("var(--pa-brass,#B08A3E)", "#161616")
  s = s.replace("var(--pa-ink,#161616)", "#161616")
  s = s.replace("var(--pa-hole,#F6F5F1)", h)
  s = s.replace("#F6F5F1", h)
  s
}

#let paper-cut(path, hole: white, height: auto, width: 100%) = {
  image(bytes(paint-cut(read(path), hole: hole)), format: "svg", width: width, height: height)
}

// ---------------------------------------------------------------------------
// Helpers for the content

// A placeholder, such as #chip[PERSON_1]: an ink chip with light mono text,
// like a redaction. Never red.
#let chip(body) = box(
  fill: ink,
  radius: 1.4pt,
  inset: (x: 0.28em),
  outset: (y: 0.22em),
  text(font: mono-face, size: 0.8em, fill: white, tracking: 0pt)[<#body>],
)

// A real personal value in an example, printed in the red signal.
#let pii(body) = text(fill: red, body)

// A PASS or FAIL mark for a results table. The word and the symbol carry the
// meaning; a FAIL also sits in a thin red frame, so in greyscale it stays the
// more visible of the two. Red adds the signal.
#let verdict(ok) = {
  set text(font: mono-face, size: 0.921em, tracking: 0.06em)
  if ok {
    box(inset: (x: 2.2pt), text(fill: ink)[PASS~✓])
  } else {
    box(
      inset: (x: 2.2pt),
      outset: (y: 2pt),
      stroke: 0.6pt + red,
      radius: 1pt,
      text(fill: red)[FAIL~×],
    )
  }
}

// A short aside inside the column: smaller sans text beside a hairline.
#let side(body) = block(
  width: 100%,
  inset: (left: 7pt, y: 1pt),
  stroke: (left: 0.6pt + ink),
  above: 9pt,
  below: 9pt,
  breakable: false,
  {
    set text(font: sans, size: 0.867em, fill: muted, hyphenate: true)
    set par(leading: 0.42em, justify: false, first-line-indent: 0pt, spacing: 0.6em)
    body
  },
)

// The one takeaway of a section, at most once per section: a rule, a label
// and a sentence in the sans voice, set across the column.
#let keypoint(body) = block(
  width: 100%,
  inset: (top: 6pt, bottom: 7pt),
  stroke: (top: 0.8pt + ink, bottom: 0.4pt + hair),
  above: 11pt,
  below: 11pt,
  breakable: false,
  {
    eyebrow[Key point]
    v(3.5pt)
    set text(font: sans, size: 0.978em, weight: 500, fill: ink, hyphenate: false)
    set par(leading: 0.42em, justify: false, first-line-indent: 0pt)
    body
  },
)

// An identifier, a hash, a version or a file name.
#let mono(body) = text(font: mono-face, size: 0.86em, tracking: 0pt, body)

// ---------------------------------------------------------------------------
// Charts and a flow diagram, drawn with Typst built-ins only
//
// The charts follow the page: no frame, hairline axes, tick labels in the
// sans with tabular digits, axis titles in the mono label voice, and labels
// written next to the points or bars instead of a legend. Series are ink and
// greys, told apart by markers and dashes; red marks the one result to look
// at. Each chart takes the width of its column, or of the page in a wide
// figure, and its text follows the body size, like the captions.

// A number with a comma between thousands: digits(1121) is "1,121", and
// digits(88.333, decimals: 1) is "88.3".
#let digits(n, decimals: 0) = {
  let r = calc.round(calc.abs(n), digits: decimals)
  let whole = calc.trunc(r)
  let s = str(int(whole))
  let out = ""
  for (i, c) in s.clusters().enumerate() {
    if i > 0 and calc.rem(s.len() - i, 3) == 0 { out += "," }
    out += c
  }
  if decimals > 0 {
    let f = str(int(calc.round((r - whole) * calc.pow(10, decimals))))
    while f.len() < decimals { f = "0" + f }
    out += "." + f
  }
  if n < 0 { "-" + out } else { out }
}

// The colours a series or a bar may take, by name.
#let tones = (
  ink: ink,
  muted: muted-2,
  light: color.mix((ink, 42%), (white, 58%)),
  red: red,
)
#let tone-of(t) = if type(t) == color { t } else { tones.at(t) }

// The text voices of a chart.
#let chart-text(body, fill: muted) = text(
  font: sans,
  size: 0.78em,
  fill: fill,
  number-width: "tabular",
  hyphenate: false,
  top-edge: "cap-height",
  bottom-edge: "baseline",
  body,
)
#let chart-title(body) = text(
  font: mono-face,
  size: 0.7em,
  tracking: 0.1em,
  fill: muted-2,
  top-edge: "cap-height",
  bottom-edge: "baseline",
  upper(body),
)
#let chart-axis = 0.45pt + muted-2
#let chart-ref = (paint: muted-2, thickness: 0.6pt, dash: (2.2pt, 1.6pt))

// A label block whose lines align to one side, set tight.
#let chart-label(body, fill: ink, align-to: left) = {
  set par(leading: 0.32em, justify: false, first-line-indent: 0pt)
  set align(align-to)
  box(fill: white, outset: (x: 1pt, y: 1.2pt), chart-text(body, fill: fill))
}

// A marker centred on (0, 0) of a 2r square: circle, square, diamond,
// triangle or ring.
#let chart-marker(shape, fill: ink, r: 2.3pt) = {
  let edge = 0.7pt + white
  let d = 2 * r
  let body = if shape == "circle" {
    circle(radius: r, fill: fill, stroke: edge)
  } else if shape == "square" {
    rect(width: d, height: d, fill: fill, stroke: edge)
  } else if shape == "diamond" {
    polygon((r, 0pt), (d, r), (r, d), (0pt, r), fill: fill, stroke: edge)
  } else if shape == "triangle" {
    polygon((r, 0pt), (d, d), (0pt, d), fill: fill, stroke: edge)
  } else if shape == "ring" {
    circle(radius: r, fill: white, stroke: 0.8pt + fill)
  }
  box(width: d, height: d, body)
}

// Resolves a width given as a ratio of the container, or as a length.
#let chart-width(width, available) = {
  if type(width) == ratio { available * width }
  else if type(width) == relative { available * width.ratio + width.length }
  else { width }
}

// Places `body` next to the point (px, py) on the side `anchor` names:
// "right", "left", "above", "below", "above-right", "above-left",
// "below-right" or "below-left".
#let place-next(px, py, anchor, body, gap: 4pt) = {
  let m = measure(body)
  let (dx, dy) = if anchor == "right" { (px + gap, py - m.height / 2) }
    else if anchor == "left" { (px - gap - m.width, py - m.height / 2) }
    else if anchor == "above" { (px - m.width / 2, py - gap - m.height) }
    else if anchor == "below" { (px - m.width / 2, py + gap) }
    else if anchor == "above-right" { (px + gap * 0.6, py - gap * 0.6 - m.height) }
    else if anchor == "above-left" { (px - gap * 0.6 - m.width, py - gap * 0.6 - m.height) }
    else if anchor == "below-right" { (px + gap * 0.6, py + gap * 0.6) }
    else { (px - gap * 0.6 - m.width, py + gap * 0.6) }
  place(dx: dx, dy: dy, body)
}

// A line or scatter chart, with reference lines.
//
//   #chart-xy(
//     x: (min: 100, max: 2000, log: true, ticks: (100, 200, 500, 1000, 2000),
//         title: [Size on disk, MB]),
//     y: (min: 87, max: 93, ticks: (87, 89, 91, 93), title: [Strict recall, %]),
//     series: (
//       (points: ((1244.4, 91.76), (719.8, 91.67)), line: true, marker: "circle",
//        labels: ([fp32], [pruned]), anchors: ("above", "above")),
//       (points: ((154.2, 88.33),), marker: "diamond", tone: "red",
//        labels: ([Student],), anchors: ("below",)),
//     ),
//     refs: ((axis: "x", value: 155.6, label: [Size limit]),
//            (axis: "y", value: 88.8, label: [Published model])),
//   )
//
// x, y      Axis settings: min, max, ticks (values with a tick and a label),
//           title, log (true for a log scale) and format (a function from a
//           tick value to its label; digits() by default).
// series    Each series: points, an array of (x, y); line, true to join the
//           points; dash, none or a Typst dash such as "dashed"; marker,
//           a shape name or none; tone, "ink", "muted", "light" or "red";
//           labels and anchors, one per point (none for no label).
// refs      Reference lines: axis ("x" for a vertical line at an x value,
//           "y" for a horizontal one), value, label, and where the label
//           sits: at ("end" or "start" of the line) and side ("right" or
//           "left" of a vertical line).
// grid      true draws hairlines at the y ticks.
// width     A ratio of the column (default 100%) or a length.
// height    A length, or auto for aspect times the width.
#let chart-xy(
  series: (),
  x: (:),
  y: (:),
  refs: (),
  grid: true,
  width: 100%,
  height: auto,
  aspect: 0.62,
) = layout(size => {
  let W = chart-width(width, size.width)
  let H = if height == auto { W * aspect } else { height }
  let axis(a) = (
    min: a.at("min"),
    max: a.at("max"),
    log: a.at("log", default: false),
    ticks: a.at("ticks", default: ()),
    title: a.at("title", default: none),
    format: a.at("format", default: v => digits(v)),
  )
  let ax = axis(x)
  let ay = axis(y)
  let unit(a, v) = if a.log {
    (calc.log(v) - calc.log(a.min)) / (calc.log(a.max) - calc.log(a.min))
  } else { (v - a.min) / (a.max - a.min) }

  let ylabels = ay.ticks.map(v => chart-text((ay.format)(v)))
  let lw = ylabels.fold(0pt, (acc, t) => calc.max(acc, measure(t).width))
  let cap = measure(chart-text[0]).height
  let ytitle = if ay.title != none { chart-title(ay.title) }
  let xtitle = if ax.title != none { chart-title(ax.title) }
  let yt-h = if ytitle != none { measure(ytitle).height } else { 0pt }
  let xt-h = if xtitle != none { measure(xtitle).height } else { 0pt }

  let x0 = lw + 5pt
  let x1 = W - 2pt
  let y0 = yt-h + 2.2 * cap
  let y1 = H - cap - 5pt - (if xtitle != none { xt-h + 6pt } else { 0pt })
  let fx(v) = x0 + (x1 - x0) * unit(ax, v)
  let fy(v) = y1 - (y1 - y0) * unit(ay, v)

  box(width: W, height: H, {
    // Grid and axes.
    if grid {
      for v in ay.ticks {
        place(line(start: (x0, fy(v)), end: (x1, fy(v)), stroke: 0.3pt + hair))
      }
    }
    place(line(start: (x0, y1), end: (x1, y1), stroke: chart-axis))
    place(line(start: (x0, y0), end: (x0, y1), stroke: chart-axis))
    for v in ax.ticks {
      let px = fx(v)
      place(line(start: (px, y1), end: (px, y1 + 2.5pt), stroke: chart-axis))
      let t = chart-text((ax.format)(v))
      place(dx: px - measure(t).width / 2, dy: y1 + 5pt, t)
    }
    for (i, v) in ay.ticks.enumerate() {
      let t = ylabels.at(i)
      place(dx: x0 - 4pt - measure(t).width, dy: fy(v) - cap / 2, t)
    }
    if ytitle != none { place(dx: 0pt, dy: 0pt, ytitle) }
    if xtitle != none { place(dx: x1 - measure(xtitle).width, dy: H - xt-h, xtitle) }

    // Reference lines, under the data.
    for r in refs {
      let lab = if r.at("label", default: none) != none {
        chart-label(r.label, fill: muted, align-to: if r.at("side", default: "right") == "left" { right } else { left })
      }
      if r.axis == "x" {
        let px = fx(r.value)
        place(line(start: (px, y0 - 1.6 * cap), end: (px, y1), stroke: r.at("stroke", default: chart-ref)))
        if lab != none {
          let m = measure(lab)
          let dx = if r.at("side", default: "right") == "left" { px - 3pt - m.width } else { px + 3pt }
          place(dx: dx, dy: y0 - 1.6 * cap, lab)
        }
      } else {
        let py = fy(r.value)
        place(line(start: (x0, py), end: (x1, py), stroke: r.at("stroke", default: chart-ref)))
        if lab != none {
          let m = measure(lab)
          let dx = if r.at("at", default: "end") == "end" { x1 - m.width } else { x0 + 3pt }
          let dy = if r.at("below", default: false) { py + 3pt } else { py - 3pt - m.height }
          place(dx: dx, dy: dy, lab)
        }
      }
    }

    // Series: the line first, then the markers, then the labels.
    for s in series {
      let fill = tone-of(s.at("tone", default: "ink"))
      let pts = s.points.map(p => (fx(p.at(0)), fy(p.at(1))))
      if s.at("line", default: false) and pts.len() > 1 {
        let stroke = (paint: fill, thickness: 0.8pt, dash: s.at("dash", default: none))
        place(curve(curve.move(pts.at(0)), ..pts.slice(1).map(p => curve.line(p)), stroke: stroke))
      }
      let shape = s.at("marker", default: "circle")
      if shape != none {
        let r = s.at("size", default: if fill == red { 2.9pt } else { 2.3pt })
        for p in pts {
          place(dx: p.at(0) - r, dy: p.at(1) - r, chart-marker(shape, fill: fill, r: r))
        }
      }
      let labels = s.at("labels", default: ())
      let anchors = s.at("anchors", default: ())
      for (i, l) in labels.enumerate() {
        if l == none { continue }
        let a = if type(anchors) == str { anchors } else { anchors.at(i, default: "right") }
        let side = if a.ends-with("left") { right } else if a == "above" or a == "below" { center } else { left }
        let p = pts.at(i)
        place-next(p.at(0), p.at(1), a, chart-label(l, fill: if fill == red { red } else { ink }, align-to: side), gap: 5pt)
      }
    }
  })
})

// A horizontal bar chart, one bar per row, with the value written after
// each bar.
//
//   #chart-bars(
//     max: 1121,
//     ticks: (0, 250, 500, 750, 1000),
//     title: [Personal values protected, of 1,121],
//     bars: (
//       (label: [Published model], value: 951, tone: "ink"),
//       (label: [Student int8], value: 905, tone: "red", note: [FAIL]),
//     ),
//     refs: ((value: 951, label: [Floor]),),
//   )
//
// bars      Each bar: label, value, tone ("ink", "muted", "light" or "red"),
//           display (the text after the bar; the value by default) and note
//           (a short mark after it, such as a verdict).
// max       The value at the right end of the scale; the bars sit on a
//           light track that runs to it. auto takes the largest value.
// ticks     Values with a tick and a label under the bars.
// refs      Vertical reference lines: value and label.
// thickness Bar thickness, in em of the body text by default.
#let chart-bars(
  bars: (),
  max: auto,
  ticks: (),
  format: v => digits(v),
  title: none,
  refs: (),
  width: 100%,
  thickness: 0.95em,
  gap: 0.8em,
) = layout(size => {
  let W = chart-width(width, size.width)
  let em = measure(box(width: 1em, height: 1pt)).width
  let bh = if type(thickness) == length { thickness.abs + thickness.em * em } else { thickness }
  let g = if type(gap) == length { gap.abs + gap.em * em } else { gap }
  let top = if max == auto { calc.max(..bars.map(b => b.value)) } else { max }

  let names = bars.map(b => chart-text(b.label, fill: ink))
  let values = bars.map(b => {
    let shown = b.at("display", default: none)
    let body = if shown == none { digits(b.value) } else { shown }
    let note = b.at("note", default: none)
    let fill = if tone-of(b.at("tone", default: "ink")) == red { red } else { ink }
    chart-text(fill: fill)[#body#if note != none [#h(0.5em)#note]]
  })
  let lw = names.fold(0pt, (acc, t) => calc.max(acc, measure(t).width))
  let vw = values.fold(0pt, (acc, t) => calc.max(acc, measure(t).width))
  let cap = measure(chart-text[0]).height
  let ref-labels = refs.map(r => if r.at("label", default: none) != none { chart-label(r.label, fill: muted) })
  let rl-h = ref-labels.fold(0pt, (acc, t) => if t == none { acc } else { calc.max(acc, measure(t).height) })

  let x0 = lw + 7pt
  let x1 = W - vw - 6pt
  let y0 = if refs.len() > 0 { rl-h + 5pt } else { 0pt }
  let fx(v) = x0 + (x1 - x0) * v / top
  let n = bars.len()
  let ya = y0 + n * bh + (n - 1) * g + 0.5 * g
  let ttl = if title != none { chart-title(title) }
  let H = ya + 5pt + (if ticks.len() > 0 { cap + 2.5pt } else { 0pt }) + (if ttl != none { measure(ttl).height + 6pt } else { 0pt })

  box(width: W, height: H, {
    for (i, b) in bars.enumerate() {
      let yb = y0 + i * (bh + g)
      place(dx: x0, dy: yb, rect(width: x1 - x0, height: bh, fill: rgb("#efeeea")))
      place(dx: x0, dy: yb, rect(width: fx(b.value) - x0, height: bh, fill: tone-of(b.at("tone", default: "ink"))))
      place(dx: 0pt, dy: yb + (bh - cap) / 2, names.at(i))
      place(dx: x1 + 5pt, dy: yb + (bh - cap) / 2, values.at(i))
    }
    place(line(start: (x0, ya), end: (x1, ya), stroke: chart-axis))
    for v in ticks {
      let px = fx(v)
      place(line(start: (px, ya), end: (px, ya + 2.5pt), stroke: chart-axis))
      let t = chart-text(format(v))
      place(dx: px - measure(t).width / 2, dy: ya + 5pt, t)
    }
    for (i, r) in refs.enumerate() {
      let px = fx(r.value)
      place(line(start: (px, y0 - 2pt), end: (px, ya), stroke: r.at("stroke", default: chart-ref)))
      let lab = ref-labels.at(i)
      if lab != none {
        place(dx: px - measure(lab).width / 2, dy: 0pt, lab)
      }
    }
    if ttl != none { place(dx: x1 - measure(ttl).width, dy: H - measure(ttl).height, ttl) }
  })
})

// Upright bars in groups, one bar per series in each group, with the value on
// top of each bar and the series named above the chart.
//
//   #chart-groups(
//     series: (
//       (label: [Published model], tone: "ink"),
//       (label: [Student int8], tone: "red"),
//     ),
//     groups: (
//       (label: [Legal], values: (84.8, 80.7)),
//       (label: [Medical], values: (83.1, 79.9)),
//     ),
//     max: 100,
//     ticks: (0, 25, 50, 75, 100),
//     title: [Strict recall, %],
//   )
//
// series    Each series: label and tone (a name of `tones` or a colour).
// groups    Each group: label and values, one per series, in their order.
// max       The value at the top of the scale.
// ticks     Values with a label and a hairline across the chart.
// decimals  Decimals of the values on top of the bars.
// height    Height of the plot, without the legend and the labels.
#let chart-groups(
  series: (),
  groups: (),
  max: 100,
  ticks: (),
  format: v => digits(v),
  decimals: 1,
  title: none,
  width: 100%,
  height: 30mm,
  inner: 1pt,
  outer: 0.28,
) = layout(size => {
  let W = chart-width(width, size.width)
  let cap = measure(chart-text[0]).height
  let tick-texts = ticks.map(v => chart-text(format(v)))
  let x0 = tick-texts.fold(0pt, (acc, t) => calc.max(acc, measure(t).width)) + 5pt
  let top = cap + 3pt
  let fy(v) = top + height * (1 - v / max)
  let gw = (W - x0) / groups.len()
  let n = series.len()
  let bw = (gw * (1 - outer) - (n - 1) * inner) / n
  let red-text(s) = if tone-of(s.tone) == red { red } else { ink }

  if title != none { block(below: 0.55em, chart-title(title)) }
  block(below: 0.75em, {
    set par(leading: 0.45em, justify: false, first-line-indent: 0pt)
    series.map(s => box({
      box(width: 0.55em, height: 0.55em, fill: tone-of(s.tone))
      h(0.35em)
      chart-text(s.label, fill: red-text(s))
    })).join(h(1em, weak: true) + sym.zws)
  })
  block(width: W, height: top + height + 5pt + cap, {
    for (i, v) in ticks.enumerate() {
      let y = fy(v)
      if v != 0 { place(line(start: (x0, y), end: (W, y), stroke: 0.4pt + hair)) }
      let t = tick-texts.at(i)
      place(dx: x0 - 5pt - measure(t).width, dy: y - cap / 2, t)
    }
    for (g, group) in groups.enumerate() {
      let gx = x0 + g * gw + gw * outer / 2
      for (i, v) in group.values.enumerate() {
        let s = series.at(i)
        let bx = gx + i * (bw + inner)
        place(dx: bx, dy: fy(v), rect(width: bw, height: height * v / max, fill: tone-of(s.tone)))
        let t = text(size: 0.8em, chart-text(digits(v, decimals: decimals), fill: red-text(s)))
        let m = measure(t)
        place(dx: bx + (bw - m.width) / 2, dy: fy(v) - m.height - 2pt, t)
      }
      let t = chart-text(group.label, fill: ink)
      place(dx: x0 + (g + 0.5) * gw - measure(t).width / 2, dy: top + height + 5pt, t)
    }
    place(line(start: (x0, top + height), end: (W, top + height), stroke: chart-axis))
  })
})

// A flow diagram read left to right: numbered steps joined by arrows, with
// an optional branch under one step.
//
//   #flow(
//     (
//       (title: [Train], detail: [GPU job on Vertex AI]),
//       (title: [Gate], detail: [scores against the champion]),
//     ),
//     branch: (at: 1, label: [FAIL], body: [nothing is published]),
//   )
//
// steps     Each step: title and detail.
// branch    at (the index of the step, from 0), label (printed in the red
//           signal: keep it for a failure or an alert) and body.
#let flow(steps, branch: none) = {
  let arrow-w = 1.15em
  let arrow(dir: "right") = {
    let s = 0.5pt + muted-2
    if dir == "right" {
      box(width: 100%, height: 1em, {
        place(line(start: (0.1em, 0.5em), end: (arrow-w - 0.25em, 0.5em), stroke: s))
        place(polygon((arrow-w - 0.45em, 0.32em), (arrow-w - 0.1em, 0.5em), (arrow-w - 0.45em, 0.68em), fill: muted-2))
      })
    } else {
      box(width: 1em, height: 1.1em, {
        place(line(start: (0.5em, 0pt), end: (0.5em, 0.8em), stroke: s))
        place(polygon((0.32em, 0.75em), (0.5em, 1.1em), (0.68em, 0.75em), fill: muted-2))
      })
    }
  }
  let n = steps.len()
  let cols = ()
  let row = ()
  for (i, st) in steps.enumerate() {
    cols.push(1fr)
    row.push(block(
      width: 100%,
      inset: (top: 4pt),
      stroke: (top: 0.8pt + ink),
      {
        set par(leading: 0.34em, justify: false, first-line-indent: 0pt)
        set par(spacing: 3.5pt)
        par(text(font: mono-face, size: 0.7em, tracking: 0.1em, fill: muted-2, if i < 9 [0#(i + 1)] else [#(i + 1)]))
        par(text(font: sans, size: 0.86em, weight: 500, fill: ink, hyphenate: false, st.title))
        if st.at("detail", default: none) != none {
          par(text(font: sans, size: 0.76em, fill: muted, hyphenate: false, st.detail))
        }
      },
    ))
    if i < n - 1 {
      cols.push(arrow-w)
      row.push(pad(top: 1.45em, arrow()))
    }
  }
  let cells = row
  if branch != none {
    for j in range(2 * n - 1) {
      if j == 2 * branch.at {
        cells.push({
          set par(leading: 0.34em, justify: false, first-line-indent: 0pt)
          set par(spacing: 3pt)
          arrow(dir: "down")
          par(text(font: mono-face, size: 0.7em, tracking: 0.1em, fill: red, upper(branch.label)))
          par(text(font: sans, size: 0.76em, fill: muted, hyphenate: false, branch.body))
        })
      } else { cells.push([]) }
    }
  }
  grid(columns: cols, column-gutter: 2pt, row-gutter: 3pt, align: top + left, ..cells)
}

// ---------------------------------------------------------------------------
// The title block of page 1

#let title-block(
  title: [],
  subtitle: none,
  authors: (),
  affiliation: [],
  course: [],
  date: [],
  abstract: none,
  keywords: (),
  kind: [Group report],
  art: none,
) = {
  set par(first-line-indent: 0pt, justify: false)

  // The frieze: the herd coming down from the alp, the only art of the paper.
  if art != none {
    block(width: 100%, below: 7mm, art)
  }

  // The masthead line: what this is, for which course, and when.
  grid(
    columns: (1fr, auto),
    column-gutter: gutter,
    eyebrow[#kind #h(0.5em)/#h(0.5em) #course], eyebrow(date),
  )
  v(3.2mm)

  // The title: Instrument Sans Medium, never bold; its one emphasis in red.
  {
    show emph: it => text(fill: red, style: "normal", it.body)
    show strong: it => text(fill: red, weight: 500, it.body)
    set text(font: sans, size: 25pt, weight: 500, tracking: -0.018em, fill: ink, hyphenate: false)
    set par(leading: 0.16em)
    block(width: 92%, below: 0pt, title)
  }
  if subtitle != none {
    v(2.6mm)
    set text(font: sans, size: 12pt, weight: 400, fill: muted, hyphenate: false)
    set par(leading: 0.34em)
    block(width: 80%, subtitle)
  }

  v(6.5mm)

  // Front matter on an asymmetric grid: the authors, their affiliation and
  // the keywords on the left, the abstract on the right.
  let meta = {
    set text(font: sans, size: 8.5pt, fill: ink, hyphenate: false)
    set par(leading: 0.36em, spacing: 0.36em)
    eyebrow[Authors]
    v(2.4pt)
    for a in authors [#a \ ]
    v(1.2pt)
    text(fill: muted, affiliation)
    if keywords.len() > 0 {
      v(9pt)
      eyebrow[Keywords]
      v(2.4pt)
      keywords.join(", ")
    }
  }
  let abs = if abstract != none {
    eyebrow[Abstract]
    v(2.4pt)
    set text(font: sans, size: 9pt, fill: ink, hyphenate: true)
    set par(leading: 0.44em, justify: true)
    abstract
  }
  grid(
    columns: (column-width * 0.62, 1fr),
    column-gutter: gutter,
    meta, abs,
  )
  v(5.5mm)
  line(length: 100%, stroke: 0.6pt + ink)
}

// ---------------------------------------------------------------------------
// The paper-cut scene of the cover
//
// The band files of assets/ are windows on one long paper-cut landscape,
// cut from one set of symbols: the alp (x 0 to 1440), the gate, the meadow,
// the village and the church. The ground line runs at y 372 and the border
// strip of hearts and flowers at y 404. `scene` opens any window on it.

// A number for an SVG attribute: a plain minus sign, at most two decimals.
#let svg-num(x) = {
  let r = calc.round(x, digits: 2)
  if r < 0 { "-" + str(-r) } else { str(r) }
}

// Leaves out the sky ("sky": the clouds and the birds) and the far horizon
// at the right of the alp ("far": small firs and a house on a line), as the
// cover of the final talk does (slides/final/components/art/CoverBand.vue
// in the team repository), so the eye goes from the title to the herd. The
// far horizon is one long line that runs on behind the gate: keep it in any
// window but the alp's.
#let scene-lighten(body, drop: ("sky", "far"), sky: 120, far: (1100, 1440, 215, 240)) = {
  let num = "(-?(?:\\d+\\.?\\d*|\\.\\d+))"
  let start = regex("^m\\s*" + num + "[\\s,]*" + num)
  let is-far(x, y) = "far" in drop and x >= far.at(0) and x <= far.at(1) and y >= far.at(2) and y <= far.at(3)
  // Every subpath of the scene's paths is closed and starts with a relative
  // move from the previous start; the kept ones get an absolute move.
  let drop-far(d) = {
    if not d.starts-with("m") { return d }
    let (x, y) = (0.0, 0.0)
    let kept = ()
    for sub in d.split("m").slice(1) {
      let m = ("m" + sub).match(start)
      if m == none or not sub.trim().ends-with(regex("[zZ]")) { return d }
      x += float(m.captures.at(0))
      y += float(m.captures.at(1))
      let rest = ("m" + sub).slice(m.end)
      let lead = rest.match(regex("^[\\s,]*"))
      let after = rest.slice(lead.end)
      if after.len() > 0 and "-.0123456789".contains(after.first()) { rest = "l" + after }
      if not is-far(x, y) { kept.push("M" + svg-num(x) + " " + svg-num(y) + rest) }
    }
    kept.join("")
  }
  body.replace(regex("<(path|use)\\b[^>]*>"), m => {
    let el = m.text
    let d = el.match(regex(" d=\"([^\"]*)\""))
    if d != none {
      let d = d.captures.at(0)
      let s = d.match(start)
      if "sky" in drop and s != none and float(s.captures.at(1)) < sky { return "" }
      return el.replace(d, drop-far(d))
    }
    let t = el.match(regex("translate\\((-?[\\d.]+) (-?[\\d.]+)\\)"))
    if t != none and is-far(float(t.captures.at(0)), float(t.captures.at(1))) { return "" }
    el
  })
}

// The road the herd walks down from the alp, from the band data of the
// final talk (slides/final/components/art/band-data.ts, ROAD): a polyline
// in band units, flat on the ground line from x 1180.
#let scene-road = ((400, 214), (418, 214.4), (436.1, 215.4), (454.3, 216.9), (472.6, 218.8), (490.9, 221.2), (509.3, 224), (527.8, 227.2), (546.4, 230.8), (565, 234.7), (583.8, 239), (602.5, 243.5), (621.4, 248.3), (640.3, 253.3), (659.4, 258.4), (678.4, 263.8), (697.6, 269.3), (716.8, 275), (736.2, 280.7), (755.5, 286.4), (775, 292.3), (794.5, 298.1), (814.2, 303.8), (833.8, 309.6), (853.6, 315.2), (873.4, 320.8), (893.3, 326.2), (913.3, 331.4), (933.4, 336.5), (953.5, 341.3), (973.8, 345.9), (994, 350.2), (1014.4, 354.2), (1034.8, 357.9), (1055.3, 361.2), (1075.9, 364.1), (1096.6, 366.7), (1117.3, 368.7), (1138.2, 370.3), (1159, 371.4), (1180, 372), (6240, 372))

// One figure on the road, placed as the talk places it (placeOn in
// band-data.ts): `x` is the figure's front, it stands on the road at x and
// leans by 0.8 times the slope between x and 30 units back along the road.
// Cows are 104 units long, people 12 from their middle to their front; all
// are drawn 1.15 times larger, with a halo of the page colour.
#let road-figure(id, x) = {
  let pts = scene-road
  let cum = (0.0,)
  for i in range(1, pts.len()) {
    cum.push(cum.last() + calc.sqrt(calc.pow(pts.at(i).at(0) - pts.at(i - 1).at(0), 2) + calc.pow(pts.at(i).at(1) - pts.at(i - 1).at(1), 2)))
  }
  let at(s) = {
    let i = 1
    while i < cum.len() - 1 and cum.at(i) < s { i += 1 }
    let t = (s - cum.at(i - 1)) / (cum.at(i) - cum.at(i - 1))
    let (a, b) = (pts.at(i - 1), pts.at(i))
    (a.at(0) + (b.at(0) - a.at(0)) * t, a.at(1) + (b.at(1) - a.at(1)) * t)
  }
  let (lo, hi) = (0.0, cum.last())
  for _ in range(40) {
    let m = (lo + hi) / 2
    if at(m).at(0) < x { lo = m } else { hi = m }
  }
  let a = at(lo)
  let b = at(lo - 30)
  let ang = calc.atan2(a.at(0) - b.at(0), a.at(1) - b.at(1)).deg() * 0.8
  let k = 1.15
  let w = if id.starts-with("man") { 12 } else { 104 }
  let t = "translate(" + svg-num(a.at(0)) + " " + svg-num(a.at(1)) + ") rotate(" + svg-num(ang) + ") translate(" + svg-num(-w * k) + " 0) scale(" + svg-num(k) + ")"
  let use = "<use href=\"#pb-" + id + "\" transform=\"" + t + "\""
  use + " stroke=\"var(--pa-hole,#F6F5F1)\" stroke-width=\"" + svg-num(3 / k) + "\" stroke-linejoin=\"round\"/>" + use + "/>"
}

// The procession of the cover, read left to right: cow, herder, cow,
// herder, cow, herder, the queen cow with her crown of flowers, her herder.
// Each herder walks just in front of his cow (6 units ahead of its muzzle);
// the four pairs are spaced evenly along the road, from x 452 (where the
// road leaves the alp) to x 1420 (the lead herder's place on the talk's
// cover), about a cow's length apart. Only the queen
// wears flowers; the other cows wear a bell.
#let procession = (
  ("cowS1", 570.0), ("manPipe", 602.7),
  ("cowD4", 837.4), ("manLead", 869.7),
  ("cowC", 1108.8), ("manPipe", 1142.3),
  ("cowQ", 1386.4), ("manLead", 1420.0),
).map(((id, x)) => road-figure(id, x)).join("")

// A window on a paper-cut SVG. `path` is relative to this file. `view` is
// (x, y, width, height) in the units of the drawing; `auto` keeps the file's
// own. `drop` lists what `scene-lighten` leaves out: "sky", "far", and
// "herd", every animal and person of the drawing. `add`, a string of SVG
// elements, is drawn over the rest, such as `procession`. `crown` paints
// the crown of the queen cow, the only symbol that uses it.
#let scene(path, view: auto, drop: (), add: "", crown: ink, hole: white, width: 100%, height: auto) = {
  let s = read(path)
  let cut = s.position("</defs>") + "</defs>".len()
  let head = s.slice(0, cut)
  let rest = s.slice(cut)
  if "herd" in drop {
    rest = rest.replace(regex("<use\\b[^>]*href=\"#pb-(cow|heifer|man|goat|dog)[^>]*>"), "")
  }
  if drop.len() > 0 { rest = scene-lighten(rest, drop: drop) }
  if add != "" { rest = rest.replace("</svg>", add + "</svg>") }
  if view != auto {
    let v = view.map(svg-num).join(" ")
    head = head.replace(regex("<svg\\b[^>]*>"), "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"" + v + "\">", count: 1)
  }
  image(bytes(paint-cut(head + rest, hole: hole, crown: crown)), format: "svg", width: width, height: height)
}

// ---------------------------------------------------------------------------
// The cover: a full page before page 1, without header, footer or number.
// Its type is the theme's: the title in Instrument Sans Medium, the labels
// in the mono eyebrow voice, the names and fields in the sans.

#let cover-title(title, size: 38pt, width: 100%) = {
  show emph: it => text(fill: red, style: "normal", it.body)
  show strong: it => text(fill: red, weight: 500, it.body)
  set text(font: sans, size: size, weight: 500, tracking: -0.022em, fill: ink, hyphenate: false, top-edge: "cap-height", bottom-edge: "baseline")
  set par(leading: 0.3em, justify: false, first-line-indent: 0pt)
  block(width: width, title)
}

#let cover-subtitle(subtitle, size: 14pt, width: 100%) = {
  set text(font: sans, size: size, weight: 400, fill: muted, hyphenate: false, top-edge: "cap-height", bottom-edge: "baseline")
  set par(leading: 0.5em, justify: false, first-line-indent: 0pt)
  block(width: width, subtitle)
}

// A field of the colophon: a mono label, then the value in the sans.
#let cover-field(label, value, size: 9pt) = {
  set par(leading: 0.5em, spacing: 0.5em, justify: false, first-line-indent: 0pt)
  set text(top-edge: "cap-height", bottom-edge: "baseline")
  eyebrow(label, size: 7pt)
  v(3mm)
  set text(font: sans, size: size, fill: ink, hyphenate: false)
  value
}

#let cover-names(authors, size: 10pt) = {
  set text(font: sans, size: size, fill: ink, hyphenate: false, top-edge: "cap-height", bottom-edge: "baseline")
  set par(leading: 0.62em, spacing: 0.62em, justify: false, first-line-indent: 0pt)
  authors.map(a => [#a]).join(linebreak())
}

// The cover shares the grid of the body pages: the text column, a masthead
// 17 mm from the top edge and a foot 17 mm from the bottom edge. The
// affiliation and the date head the page over a rule; `kind`, the title and
// the subtitle hang from 62 mm; the colophon (authors, course, repository)
// from 138 mm. At the foot, across the text column, the herd comes down from
// the alp (band-cover.svg, without its sky and far horizon), as on the
// final talk's cover, in a procession of four cows each led by her herder;
// the queen's crown of flowers, at the head, is the page's one red.
//
// `art-folder` is the folder of the SVGs, relative to this file.
#let cover-page(
  style,
  title: [],
  subtitle: none,
  authors: (),
  affiliation: [],
  course: [],
  date: [],
  kind: [Group report],
  repository: none,
  page-fill: white,
  art-folder: "../assets/",
) = {
  assert(style == "band", message: "cover: none or \"band\"")
  let page-h = 297mm
  let head-y = 17mm
  let foot-y = page-h - 17mm
  // `at` hangs a block from the line y; `upon` stands a block on the line y.
  let at(y, body) = place(top + left, dx: margin-x, dy: y, block(width: text-width, body))
  let upon(y, body) = place(bottom + left, dx: margin-x, dy: y - page-h, block(width: text-width, body))
  set par(first-line-indent: 0pt, justify: false)
  set block(spacing: 0pt)

  let fields = (cover-field[Authors][#cover-names(authors)], cover-field[Course][#course])
  if repository != none { fields.push(cover-field[Repository][#repository]) }

  at(head-y, grid(columns: (1fr, auto), column-gutter: gutter,
    eyebrow(affiliation, size: 7pt), eyebrow(date, size: 7pt)))
  at(head-y + 4.4mm, line(length: 100%, stroke: 0.5pt + ink))
  at(62mm, {
    eyebrow(kind, size: 7pt)
    v(9mm)
    cover-title(title, width: 82%)
    if subtitle != none {
      v(8.5mm)
      cover-subtitle(subtitle)
    }
  })
  at(138mm, grid(columns: (1fr,) * 3, column-gutter: gutter, align: top + left, ..fields))
  upon(foot-y, scene(art-folder + "band-cover.svg", view: (0, 40, 1440, 392),
    drop: ("sky", "far", "herd"), add: procession, hole: page-fill, crown: red))
}

// Page 1 under a cover: the keywords on the left and the abstract on the
// right, in the grid and type of the lower half of the title block.
#let abstract-block(abstract: none, keywords: ()) = {
  set par(first-line-indent: 0pt, justify: false)
  let meta = if keywords.len() > 0 {
    set text(font: sans, size: 8.5pt, fill: ink, hyphenate: false)
    set par(leading: 0.36em, spacing: 0.36em)
    eyebrow[Keywords]
    v(2.4pt)
    keywords.join(", ")
  }
  let abs = if abstract != none {
    eyebrow[Abstract]
    v(2.4pt)
    set text(font: sans, size: 9pt, fill: ink, hyphenate: true)
    set par(leading: 0.44em, justify: true)
    abstract
  }
  grid(
    columns: (column-width * 0.62, 1fr),
    column-gutter: gutter,
    meta, abs,
  )
  v(5.5mm)
  line(length: 100%, stroke: 0.6pt + ink)
}

// ---------------------------------------------------------------------------
// The template

#let report(
  title: [],
  subtitle: none,
  authors: (),
  affiliation: [],
  course: [],
  date: [],
  abstract: none,
  keywords: (),
  kind: [Group report],
  repository: none,
  cover: none,
  short-title: auto,
  paper: false,
  art: auto,
  art-path: "../assets/frieze.svg",
  wide: auto,
  refs-new-page: true,
  serif: "Source Serif 4 SmText",
  body-size: 9pt,
  line-height: auto,
  body,
) = {
  let page-fill = if paper { paper-tone } else { white }
  let line-height = if line-height == auto { body-size * 1.28 } else { line-height }

  set document(title: title, author: authors, keywords: keywords)

  // Running header from page 2: short title in mono, the page number, a
  // hairline. Page 1 carries only its number, at the foot. A cover page
  // carries neither, and page 1 is then the second sheet of the PDF.
  let first = if cover == none { 1 } else { 2 }
  let head-title = if short-title == auto { title } else { short-title }
  set page(
    paper: "a4",
    fill: page-fill,
    margin: (x: margin-x, top: 21mm, bottom: 19mm),
    columns: 2,
    header-ascent: 34%,
    footer-descent: 40%,
    header: context {
      if here().page() > first {
        set text(font: mono-face, size: 6.5pt, fill: muted-2, tracking: 0.12em)
        grid(
          columns: (1fr, auto),
          align: (left + bottom, right + bottom),
          upper(head-title), counter(page).display(),
        )
        v(-2.2pt)
        line(length: 100%, stroke: 0.4pt + hair)
      }
    },
    footer: context {
      if here().page() == first {
        set text(font: mono-face, size: 6.5pt, fill: muted-2, tracking: 0.12em)
        align(right, counter(page).display())
      }
    },
  )
  set columns(gutter: gutter)

  // Body type: a serif on a fixed line, justified and hyphenated.
  set text(
    font: (serif, math-face),
    size: body-size,
    fill: ink,
    lang: "en",
    hyphenate: true,
    top-edge: 0.8em,
    bottom-edge: -0.2em,
    costs: (hyphenation: 70%, runt: 160%),
    number-type: "lining",
  )
  set par(
    justify: true,
    leading: line-height - body-size,
    spacing: line-height - body-size,
    first-line-indent: 1em,
    linebreaks: "optimized",
    justification-limits: (
      spacing: (min: 82%, max: 135%),
      tracking: (min: -0.012em, max: 0.018em),
    ),
  )
  show strong: set text(weight: 600)

  // Inline code and identifiers.
  // Code shows exactly what is typed: no ligature turns "==" or "=>" into one sign.
  show raw: set text(font: mono-face, size: 1.08em, tracking: 0pt, ligatures: false, discretionary-ligatures: false, features: (calt: 0))
  show raw.where(block: true): it => block(
    width: 100%,
    inset: (left: 7pt, y: 2pt),
    stroke: (left: 0.6pt + hair),
    {
      set align(left)
      set par(justify: false, leading: 0.4em, first-line-indent: 0pt)
      set text(size: 0.86em)
      it
    },
  )

  // Links stay ink; the references list prints them in mono.
  show link: set text(fill: ink)

  // Math in New Computer Modern, numbered equations.
  // Inline math never breaks across lines; display math is numbered.
  show math.equation: set text(font: math-face)
  show math.equation.where(block: false): box
  set math.equation(numbering: "(1)", supplement: [Eq.])
  show math.equation.where(block: true): set text(top-edge: "bounds", bottom-edge: "bounds")
  show math.equation.where(block: true): set block(above: 9pt, below: 9pt)

  // Headings: the body serif, semibold. Chapters centred, sections
  // in italic on the left, both with plain arabic numbers (8, 8.2).
  set heading(numbering: "1.1")
  show heading: set text(font: serif, weight: 600, fill: ink, hyphenate: false, top-edge: "cap-height", bottom-edge: "baseline")
  show heading: set par(justify: false, first-line-indent: 0pt, leading: 0.3em)
  show heading.where(level: 1): it => block(
    above: 17pt,
    below: 8pt,
    width: 100%,
    sticky: true,
    align(center, {
      set text(size: body-size + 2pt)
      if it.numbering != none {
        counter(heading).display(it.numbering)
        h(0.6em)
      }
      it.body
    }),
  )
  show heading.where(level: 2): it => block(
    above: 13pt,
    below: 6.5pt,
    sticky: true,
    {
      set text(size: body-size + 0.3pt, style: "italic")
      if it.numbering != none {
        counter(heading).display(it.numbering)
        h(0.6em)
      }
      it.body
    },
  )
  show heading.where(level: 3): it => block(
    above: 10pt,
    below: 5pt,
    sticky: true,
    text(size: body-size, style: "italic", weight: 400, it.body),
  )

  // Lists.
  set list(indent: 0.4em, body-indent: 0.5em, marker: text(fill: muted-2)[--])
  set enum(indent: 0.2em, body-indent: 0.5em)

  // Footnotes: smaller serif, a short hairline above.
  set footnote.entry(
    separator: line(length: 28%, stroke: 0.4pt + ink),
    clearance: 7pt,
    gap: 3pt,
    indent: 0pt,
  )
  show footnote.entry: set text(size: 0.844em)
  show footnote.entry: set par(leading: 0.28em, first-line-indent: 0pt, hanging-indent: 0.9em)

  // Figures and tables: sans captions, the label written as in the text; tables carry their
  // caption above, figures below.
  set figure(gap: 6pt)
  set figure.caption(separator: none)
  show figure: set block(above: 11pt, below: 11pt)
  show figure.where(kind: table): set figure.caption(position: top)
  show figure.caption: it => {
    set text(font: sans, size: 0.78em, fill: muted, hyphenate: false)
    set par(leading: 0.36em, justify: false, first-line-indent: 0pt)
    let label = text(weight: 600, fill: ink)[#it.supplement~#context it.counter.display(it.numbering).]
    block(width: 100%, align(left)[#label#h(0.7em)#it.body])
  }
  set figure(supplement: it => if it.func() == table [Table] else if it.func() == raw [Listing] else [Fig.])

  // Tables: sans, tabular digits, hairlines only.
  set table(
    stroke: (x, y) => (
      top: if y == 0 { 0.7pt + ink } else if y == 1 { 0.45pt + ink } else { 0.35pt + hair },
    ),
    inset: (x: 4.2pt, y: 3.1pt),
  )
  show table: set text(font: sans, size: 0.844em, number-width: "tabular", hyphenate: false, top-edge: "cap-height", bottom-edge: "baseline")
  show table: set par(justify: false, leading: 0.4em, first-line-indent: 0pt)
  show table: it => block(stroke: (bottom: 0.7pt + ink), it)
  show table.cell.where(y: 0): set text(font: mono-face, size: 0.829em, tracking: 0.1em, fill: muted-2)
  show table.cell.where(y: 0): it => upper(it)

  // Wide floats: a table that would wrap in a column, or a figure drawn wider
  // than a column, spans the page at the top.
  show figure: it => {
    if wide == none or it.placement != none { return it }
    context {
      let span = false
      let b = it.body
      if b.func() == table {
        let narrow = measure(b, width: column-width).height
        let broad = measure(b, width: text-width).height
        span = narrow > broad * 1.12
      } else if wide == auto and b.func() == image and type(b.source) == str {
        let natural = measure(image(b.source)).width
        span = natural > column-width * 1.25
      }
      if span {
        place(top, scope: "parent", float: true, clearance: 12pt, it)
      } else {
        it
      }
    }
  }

  // Links to floats. Typst 0.15.1 locates a floating figure where it stands in
  // the source, so a link to it, and its page in the lists of figures and
  // tables, can miss the page it is printed on. Its caption has the printed
  // position: links aim there, raised by the body when the caption is below.
  let printed(el) = {
    let caps = if el.caption == none { () } else {
      query(figure.caption).filter(c => c.kind == el.kind and c.body == el.caption.body)
    }
    if caps.len() != 1 { return (dest: el.location(), loc: el.location()) }
    let loc = caps.first().location()
    let pos = loc.position()
    let up = if caps.first().position == top { 0pt } else {
      let w = if el.placement != none and el.scope == "parent" { text-width } else { column-width }
      measure(el.body, width: w).height + 12pt
    }
    (dest: (page: pos.page, x: pos.x, y: calc.max(0pt, pos.y - up)), loc: loc)
  }
  show ref: it => {
    let el = it.element
    if el == none or el.func() != figure { return it }
    context link(printed(el).dest, [#el.supplement~#numbering(el.numbering, ..el.counter.at(el.location()))])
  }
  show outline.entry: it => {
    if it.element.func() != figure { return it }
    context {
      let p = printed(it.element)
      let n = numbering("1", ..counter(page).at(p.loc))
      link(p.dest, it.indented(it.prefix(), [#it.body() #box(width: 1fr, it.fill) #n]))
    }
  }

  // References: IEEE, numbered in order of first citation, small serif.
  // They start on a new page, so the eight counted pages show at a glance,
  // and their two columns are balanced on that page when the list fits on
  // it. Longer lists flow on.
  set bibliography(style: "ieee", title: [References])
  // Typst 0.15.1's IEEE style puts a comma before "[Online]" and "Accessed:"
  // in journal and web entries, where IEEE ends the date with a full stop.
  show bibliography: it => {
    show regex(", (\[Online\]|Accessed:)"): m => ". " + m.text.slice(2)
    it
  }
  show bibliography: set text(size: 0.833em)
  show bibliography: set par(leading: 0.26em, spacing: 0.45em, first-line-indent: 0pt, justify: false)
  show bibliography: set heading(numbering: none)
  show bibliography: it => {
    if not refs-new-page { return it }
    context {
      let full = measure(block(width: column-width, it)).height
      let half = full / 2 + 2 * line-height
      let body-height = page.height - 21mm - 19mm
      if half < body-height * 0.95 {
        // A balanced two-column band across the page, under any figure that
        // floats to the top of the same page.
        place(top, scope: "parent", float: true, clearance: 0pt,
          block(width: 100%, height: half, columns(2, gutter: gutter, it)))
      } else {
        it
      }
    }
  }

  // With a cover: the cover page, then page 1 numbered 1, which opens with
  // the abstract and keywords across both columns. The art is on the cover.
  if cover != none {
    page(margin: 0pt, columns: 1, header: none, footer: none, {
      // Reset here, so that page 1 is numbered 1 in its own header.
      counter(page).update(0)
      cover-page(
      cover,
      title: title,
      subtitle: subtitle,
      authors: authors,
      affiliation: affiliation,
      course: course,
      date: date,
      kind: kind,
      repository: repository,
      page-fill: page-fill,
      art-folder: art-path.split("/").slice(0, -1).map(d => d + "/").join(""),
    )})
    place(top, scope: "parent", float: true, clearance: 8mm,
      abstract-block(abstract: abstract, keywords: keywords))
  } else {
    // Without a cover, page 1: the title block spans both columns above the
    // body.
    let art-content = if art == auto {
      paper-cut(art-path, hole: page-fill, width: 100%)
    } else { art }
    place(
      top,
      scope: "parent",
      float: true,
      clearance: 8mm,
      title-block(
        title: title,
        subtitle: subtitle,
        authors: authors,
        affiliation: affiliation,
        course: course,
        date: date,
        abstract: abstract,
        keywords: keywords,
        kind: kind,
        art: art-content,
      ),
    )
  }

  body
}
