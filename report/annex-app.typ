// Annex A: the application interface, as desktop and phone mockups.
// Written separately from main.typ and included at the end of it.
// The mockups are PNG files rendered from the captures in annex-src/captures/
// by annex-src/render-mockups.sh, which also writes figures/annex/boxes.json:
// the position of each device frame inside its PNG, in CSS pixels.
#import "theme/poyamask-report.typ": *

// Landscape pages, except the second one. The page setting stays inside this file.
#set page(flipped: true)

// Annex figures are numbered A1, A2 and so on, apart from the report's own.
#set figure(numbering: n => "A" + str(n))
#counter(figure.where(kind: image)).update(0)

#let boxes = json("figures/annex/boxes.json")

// A mockup whose device frame is `width` wide. The PNG carries a white margin
// around the frame for its shadow. The side and top margins are pulled
// outside, so the frame's edges line up with the text and with each other.
// Under the frame, `shade` of the margin stays, enough for the visible part
// of the shadow, so every caption sits at the same distance from its frame.
#let shade = 2.5mm
#let mockup(name, width) = {
  let b = boxes.at(name)
  let k = width / b.frame.at(0)
  pad(
    left: -b.left * k,
    right: -b.right * k,
    top: -b.top * k,
    bottom: -calc.max(b.bottom * k - shade, 0mm),
    image("figures/annex/" + name + ".png", width: b.shot.at(0) * k),
  )
}

// A figure that stays where it is written. Each one sits in a grid cell as
// wide as its device frame, so the caption takes the frame's width.
#let shot(name, width, caption) = figure(
  placement: none,
  mockup(name, width),
  caption: caption,
)

// Measures of the three pages: one large desktop window on the first, two on
// the second, which is upright so that each takes the width of the text, and
// three phones on the third.
#let large = 200mm        // width of the window that shares its page with the heading
#let medium = 176mm       // width of the text on the upright page
#let phone = 63mm         // width of a phone body

#heading(numbering: none)[Annex A: Application Interface]

#align(center, block(width: 82%, below: 14pt, {
  set align(center)
  set par(justify: false, first-line-indent: 0pt)
  [The captures come from the live browser edition at #mono("poyamask.web.app"), taken on 15 and 18 December 2026 with the delivered student model (#mono("pii-student") ONNX int8) installed in the browser. Every name, address and number shown is invented or a published example. The timings on screen come from single demonstration messages, not from our measurements.]
}))

#v(1fr)
#align(center, block(width: large)[
  #shot("desktop-conversation", large)[Desktop screenshot of one exchange on a fictional French prompt, showing detected values in red, the Masking panel and the Pilot panel.] <fig-app>
])
#v(1fr)

// This page is upright: the two windows are stacked, more than twice as wide
// as they would be beside the first one.
#page(flipped: false)[
  #v(1fr)
  #align(center, block(width: medium)[
    #shot("desktop-install", medium)[Desktop screenshot of first-visit model download, SHA-256 verification, extraction and loading in the browser while Send stays locked.] <fig-app-install>
    #v(1fr)
    #shot("desktop-file", medium)[Desktop screenshot of a fictional PDF reference letter attached to a translation request, with its detected values replaced locally, restored in the translation and the file name withheld.] <fig-app-file>
  ])
  #v(1fr)
]

#v(1fr)
#align(center, grid(
  columns: (phone,) * 3,
  column-gutter: 18mm,
  align: top,
  [
    #shot("mobile-conversation", phone)[Phone screenshot of a fictional German prompt with detected values in red and the reply restored locally.] <fig-app-mobile-chat>
  ],
  [
    #shot("mobile-masking", phone)[Phone screenshot of the Masking and Pilot sheet listing each detected value, its type, its source (model or rule) and its placeholder.] <fig-app-mobile-masking>
  ],
  [
    #shot("mobile-sent", phone)[Phone screenshot of the text sent to the cloud LLM for the same message, with every personal value replaced by a placeholder.] <fig-app-mobile-sent>
  ],
))
#v(1fr)
