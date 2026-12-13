import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { defineConfig } from 'vite'

// In a worktree, node_modules can link outside the Slidev workspace.
const katexDist = dirname(createRequire(import.meta.url).resolve('katex/dist/katex.min.css'))

export default defineConfig({
  server: { fs: { allow: [join(katexDist, 'fonts')] } },
  slidev: {
    markdown: {
      markdownSetup(md) {
        // Keep straight quotes and apostrophes exactly as typed in slides.md.
        md.options.typographer = false
      },
    },
  },
})
