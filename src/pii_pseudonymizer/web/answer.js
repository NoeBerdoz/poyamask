// The LLM's answer as the page shows it, for app.js. Plain JavaScript, no build step.
//
// LLMs answer in Markdown. The page shows a small part of it: bold, italic, inline code, line
// breaks, bullet and numbered lists, and, so that they do not show as raw marks, headings, code
// blocks and rules. Links and images stay plain text: an image would load from elsewhere and
// could carry a restored value in its address. Everything is built as DOM nodes with
// createElement and text nodes, never parsed as HTML.
//
// The answer comes as parts: text from the LLM, and real values put back in place of the
// placeholders. Only the text is read as Markdown. Each value becomes a slot, private-use
// characters that the parser keeps as they are, and the renderer asks app.js for the value's
// node at that slot, so a value inside bold text or a list item is still the red value.
'use strict'

;(function (root) {
  const OPEN = ''
  const CLOSE = ''
  const SLOT = /(\d+)/g
  const ESCAPABLE = '\\`*_{}[]()#+-.!|>~'
  const SPACE = /\s/
  const WORD = /[\p{L}\p{N}]/u

  /** A value shown inline: a name that a PDF broke over two lines reads "Zoé Exemple". */
  function inlineValue(value) {
    return String(value).replace(/\s+/g, ' ').trim()
  }

  /** The answer's Markdown source, each value replaced by its slot. */
  function source(parts) {
    let index = 0
    return parts.map((part) => part.placeholder
      ? OPEN + index++ + CLOSE
      : String(part.text).replace(/[]/g, '�')).join('')
  }

  // ---------- inline: code, bold, italic ----------

  // The end of a code span opened by `ticks` backticks, or -1.
  function codeEnd(s, from, ticks) {
    for (let j = from; j < s.length; j++) {
      if (s[j] !== '`') continue
      let k = j
      while (s[k] === '`') k++
      if (k - j === ticks) return j
      j = k
    }
    return -1
  }

  function opens(s, i, mark) {
    const next = s[i + mark.length]
    if (next === undefined || SPACE.test(next)) return false
    // snake_case and 3*4*5 stay as they are.
    return mark[0] !== '_' || !WORD.test(s[i - 1] ?? '')
  }

  // The start of the closing mark, or -1. Code spans and escapes are skipped.
  function closes(s, from, mark) {
    for (let j = from; j < s.length; j++) {
      const c = s[j]
      if (c === '\\') { j++; continue }
      if (c === '`') {
        let k = j
        while (s[k] === '`') k++
        const end = codeEnd(s, k, k - j)
        if (end >= 0) j = end + (k - j) - 1
        else j = k - 1
        continue
      }
      if (!s.startsWith(mark, j)) continue
      if (mark.length === 1 && s[j + 1] === mark) { j++; continue }
      if (j === from || SPACE.test(s[j - 1])) continue
      if (mark[0] === '_' && WORD.test(s[j + mark.length] ?? '')) continue
      return j
    }
    return -1
  }

  /** Inline nodes: {t: 'text', v}, {t: 'code', v}, {t: 'strong' | 'em', c: [nodes]}. */
  function inline(s) {
    const out = []
    let text = ''
    const flush = () => { if (text) out.push({ t: 'text', v: text }); text = '' }
    let i = 0
    while (i < s.length) {
      const c = s[i]
      if (c === '\\' && ESCAPABLE.includes(s[i + 1] ?? '\0')) {
        text += s[i + 1]
        i += 2
      } else if (c === '`') {
        let k = i
        while (s[k] === '`') k++
        const ticks = k - i
        const end = codeEnd(s, k, ticks)
        if (end < 0) {
          text += s.slice(i, k)
          i = k
          continue
        }
        let v = s.slice(k, end)
        if (v.length > 2 && v.startsWith(' ') && v.endsWith(' ') && v.trim()) v = v.slice(1, -1)
        flush()
        out.push({ t: 'code', v })
        i = end + ticks
      } else if (c === '*' || c === '_') {
        const mark = s[i + 1] === c ? c + c : c
        const end = opens(s, i, mark) ? closes(s, i + mark.length, mark) : -1
        if (end < 0) {
          text += mark
          i += mark.length
          continue
        }
        flush()
        out.push({ t: mark.length === 2 ? 'strong' : 'em', c: inline(s.slice(i + mark.length, end)) })
        i = end + mark.length
      } else {
        text += c
        i++
      }
    }
    flush()
    return out
  }

  // ---------- blocks: paragraphs, lists, headings, code blocks, rules ----------

  const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/
  const HEADING = /^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/
  const RULE = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/
  const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/
  const indentOf = (spaces) => spaces.replace(/\t/g, '    ').length

  /**
   * Blocks: {type: 'p', lines: [[nodes]]}, {type: 'h', level, content: [nodes]},
   * {type: 'pre', text}, {type: 'hr'}, {type: 'ul' | 'ol', start, items: [{lines, lists}]}.
   */
  function parse(markdown) {
    const blocks = []
    const lines = markdown.replace(/\r\n?/g, '\n').split('\n')
    let paragraph = null
    let stack = [] // the open lists, outermost first: {indent, list}
    let blank = false
    const closeAll = () => { paragraph = null; stack = [] }

    for (let n = 0; n < lines.length; n++) {
      const line = lines[n]
      const fence = FENCE.exec(line)
      if (fence) {
        closeAll()
        const body = []
        const closing = new RegExp(`^ {0,3}${fence[1][0] === '`' ? '`' : '~'}{${fence[1].length},}\\s*$`)
        for (n++; n < lines.length && !closing.test(lines[n]); n++) body.push(lines[n])
        blocks.push({ type: 'pre', text: body.join('\n') })
        blank = false
        continue
      }
      if (!line.trim()) {
        paragraph = null
        blank = true
        continue
      }
      const item = ITEM.exec(line)
      if (item && !RULE.test(line)) {
        paragraph = null
        const indent = indentOf(item[1])
        const type = /\d/.test(item[2]) ? 'ol' : 'ul'
        while (stack.length && stack[stack.length - 1].indent > indent + 1) stack.pop()
        let top = stack[stack.length - 1]
        if (top && indent < top.indent + 2 && top.list.type !== type) {
          stack.pop()
          top = stack[stack.length - 1]
        }
        const entry = { lines: [inline(item[3].trim())], lists: [] }
        if (top && indent < top.indent + 2) {
          top.list.items.push(entry)
        } else {
          const list = { type, start: type === 'ol' ? parseInt(item[2], 10) : 1, items: [entry] }
          if (top) top.list.items[top.list.items.length - 1].lists.push(list)
          else blocks.push(list)
          stack.push({ indent, list })
        }
        blank = false
        continue
      }
      // A line under a list item, indented or right after it, continues the item.
      const top = stack[stack.length - 1]
      if (top && (!blank || /^\s{2,}/.test(line)) && !HEADING.test(line) && !RULE.test(line)) {
        const items = top.list.items
        items[items.length - 1].lines.push(inline(line.trim()))
        blank = false
        continue
      }
      stack = []
      blank = false
      const heading = HEADING.exec(line)
      if (heading) {
        paragraph = null
        blocks.push({ type: 'h', level: heading[1].length, content: inline(heading[2]) })
      } else if (RULE.test(line)) {
        paragraph = null
        blocks.push({ type: 'hr' })
      } else if (paragraph) {
        paragraph.lines.push(inline(line.trim()))
      } else {
        paragraph = { type: 'p', lines: [inline(line.trim())] }
        blocks.push(paragraph)
      }
    }
    return blocks
  }

  // ---------- DOM ----------

  /**
   * Write the answer's parts into `container` as DOM nodes. `value(index, part)` returns the
   * node of the index-th value, in the order of the parts.
   */
  function render(container, parts, value, doc = container.ownerDocument) {
    const values = parts.filter((part) => part.placeholder)
    const el = (tag, className) => {
      const node = doc.createElement(tag)
      if (className) node.className = className
      return node
    }
    const text = (parent, s) => {
      let position = 0
      for (const match of s.matchAll(SLOT)) {
        if (match.index > position) parent.append(doc.createTextNode(s.slice(position, match.index)))
        const index = Number(match[1])
        parent.append(value(index, values[index]))
        position = match.index + match[0].length
      }
      if (position < s.length) parent.append(doc.createTextNode(s.slice(position)))
    }
    const nodes = (parent, list) => {
      for (const node of list) {
        if (node.t === 'text') text(parent, node.v)
        else if (node.t === 'code') { const code = el('code'); text(code, node.v); parent.append(code) }
        else { const span = el(node.t); nodes(span, node.c); parent.append(span) }
      }
      return parent
    }
    const lines = (parent, all) => {
      all.forEach((line, i) => {
        if (i) parent.append(el('br'))
        nodes(parent, line)
      })
      return parent
    }
    const block = (b) => {
      if (b.type === 'p') return lines(el('p'), b.lines)
      if (b.type === 'h') return nodes(el('p', `md-h md-h${Math.min(b.level, 3)}`), b.content)
      if (b.type === 'hr') return el('hr')
      if (b.type === 'pre') { const pre = el('pre'); const code = el('code'); text(code, b.text); pre.append(code); return pre }
      const list = el(b.type)
      if (b.type === 'ol' && b.start !== 1) list.setAttribute('start', String(b.start))
      for (const item of b.items) {
        const li = lines(el('li'), item.lines)
        for (const sub of item.lists) li.append(block(sub))
        list.append(li)
      }
      return list
    }
    container.replaceChildren(...parse(source(parts)).map(block))
  }

  root.PoyamaskAnswer = { inlineValue, source, inline, parse, render }
})(globalThis)
