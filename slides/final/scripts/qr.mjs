// Writes public/qr-poyamask.svg, the QR code of the closing slide, which opens the web version.
// It uses uqr, which @slidev/cli already depends on (slides/package-lock.json), so the deck needs
// no package of its own for it. Run it from slides/ after npm install:
//   node final/scripts/qr.mjs
// Error correction M, a quiet zone of four modules, ink on white: the slide shows it on a card.
import { writeFileSync } from 'node:fs'
import { renderSVG } from 'uqr'

const URL_OF_SITE = 'https://poyamask.web.app'
const svg = renderSVG(URL_OF_SITE, { ecc: 'M', border: 4, pixelSize: 8, blackColor: '#161616', whiteColor: '#ffffff' })
  // whole modules only, so no hairline shows between two dark modules when the code is scaled
  .replace('<svg ', '<svg shape-rendering="crispEdges" ')
writeFileSync(new URL('../public/qr-poyamask.svg', import.meta.url), svg + '\n')
console.log(`public/qr-poyamask.svg: ${URL_OF_SITE}`)
