// The A2 conversation cockpit (#123). Plain JavaScript, no build step, nothing loaded from elsewhere.
// Every text from the user, the files or the LLM is written with textContent or text nodes only:
// an answer is never read as HTML. answer.js shows a small part of its Markdown as DOM nodes,
// with no link and no image, so it cannot load an image or a script.
'use strict'

;(() => {
  const $ = (selector, root = document) => root.querySelector(selector)
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)]
  const reduce = matchMedia('(prefers-reduced-motion: reduce)')
  // The breakpoints of app.css: under 1200 px the panel is a sheet, under 900 px the sidebar a drawer.
  const compact = matchMedia('(max-width: 1199.98px)')
  const narrow = matchMedia('(max-width: 899.98px)')
  const TOKEN = $('meta[name="pii-session"]').content
  // Where the values stay. The browser version (web/live/browser-api.js) says "this device".
  const PLACE = document.documentElement.dataset.place || 'this laptop'
  const app = $('#app')
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
  const PLACEHOLDER = /<[A-Z_]+_\d+>/g
  const REASONS = [
    ['not_masked', 'A value was not masked'],
    ['masked_by_mistake', 'Something was masked by mistake'],
    ['wrong_answer', 'The answer is wrong'],
    ['restored_wrong', 'A value was put back wrong'],
    ['too_slow', 'Too slow'],
  ]
  const FILE_TYPES = ['pdf', 'txt', 'docx', 'csv']
  const MAX_FILE_BYTES = 20 * 1024 * 1024
  let nextDraftId = 0
  const newDraftId = () => `draft-${++nextDraftId}`
  const isLocalDraft = (id) => id.startsWith('draft-')
  const drafts = new Map()

  const state = {
    status: null,
    conversationId: newDraftId(),
    conversations: [],
    opening: null,
    turnCount: 0,
    busy: false,
    cpu: Array(60).fill(0),
    ram: Array(60).fill(0),
    masking: null,
    lastTurn: null,
    loadStart: null,
  }

  // ---------- small helpers ----------

  function el(tag, className, text) {
    const node = document.createElement(tag)
    if (className) node.className = className
    if (text != null) node.textContent = text
    return node
  }
  const chip = (text) => el('span', 'chip', text)

  // Text with each placeholder as an ink chip.
  function appendWithChips(container, text) {
    let position = 0
    for (const match of text.matchAll(PLACEHOLDER)) {
      container.append(text.slice(position, match.index), chip(match[0]))
      position = match.index + match[0].length
    }
    container.append(text.slice(position))
  }

  // A personal value and its placeholder share one grid cell, so the swap never moves the text.
  // A value that a PDF broke over two lines is shown on one: "Zoé Exemple", not a two-line block.
  function pii(value, placeholder, type, delay) {
    const node = $('#tPii').content.firstElementChild.cloneNode(true)
    $('.pii-v', node).textContent = PoyamaskAnswer.inlineValue(value)
    $('.chip', node).textContent = placeholder
    $('.pii-tag', node).textContent = type
    node.dataset.type = type
    node.style.setProperty('--d', `${delay.toFixed(2)}s`)
    return node
  }

  function appendSegments(container, segments, { start = 0, step = 0.12 } = {}) {
    let index = 0
    for (const segment of segments) {
      if ('value' in segment) {
        container.append(pii(segment.value, segment.placeholder, segment.type, start + index++ * step))
      } else {
        container.append(segment.text)
      }
    }
  }

  async function api(path, { method = 'GET', json, body } = {}) {
    const headers = { 'X-PII-Session': TOKEN }
    if (json !== undefined) headers['Content-Type'] = 'application/json'
    return fetch(path, {
      method,
      headers,
      body: json !== undefined ? JSON.stringify(json) : body,
      cache: 'no-store',
      credentials: 'same-origin',
    })
  }

  // Counts a number up without moving the digits (tabular figures).
  function count(node, to, { duration = 700, format = (v) => v.toFixed(0) } = {}) {
    const from = parseFloat(node.dataset.v) || 0
    node.dataset.v = to
    if (reduce.matches) { node.textContent = format(to); return }
    const t0 = performance.now()
    const step = (now) => {
      const u = Math.min(1, (now - t0) / duration)
      const eased = 1 - Math.pow(1 - u, 3)
      node.textContent = format(from + (to - from) * eased)
      if (u < 1 && node.dataset.v == to) requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }

  // A clock that counts up while we wait.
  function clock(nodes) {
    const t0 = performance.now()
    let frame
    const step = (now) => {
      const text = ((now - t0) / 1000).toFixed(1) + ' s'
      nodes.forEach((node) => (node.textContent = text))
      frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }

  const scroller = $('#scroll')
  function scrollEnd(instant) {
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: instant || reduce.matches ? 'auto' : 'smooth' })
  }

  function sizeLabel(bytes) {
    if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' MB'
    return Math.max(1, Math.round(bytes / 1024)) + ' KB'
  }
  const extension = (name) => (name.split('.').pop() || '').toLowerCase()

  // ---------- the herd of the deck's cover (Poya) ----------

  const ART = {"order":[{"n":"manDrive","s":1979.9,"w":6,"k":0.5},{"n":"cart","s":1948.2,"w":60,"k":0.5},{"n":"manLead","s":1846.6,"w":6,"k":0.5},{"n":"cowLead","s":1808.5,"w":52,"k":0.5},{"n":"cowB1","s":1726,"w":52,"k":0.5},{"n":"cowB2","s":1646.6,"w":52,"k":0.5},{"n":"cowB3","s":1567.2,"w":52,"k":0.5},{"n":"cowB4","s":1487.9,"w":52,"k":0.5},{"n":"manPipe","s":1405.3,"w":6,"k":0.5},{"n":"cowS1","s":1367.2,"w":52,"k":0.5},{"n":"cowS2","s":1287.9,"w":52,"k":0.5},{"n":"cowS3","s":1174.5,"w":52,"k":0.5},{"n":"cowS4","s":1095.1,"w":52,"k":0.5},{"n":"cowS2","s":1012.6,"w":52,"k":0.5},{"n":"cowS1","s":933.2,"w":52,"k":0.5},{"n":"bull","s":850.7,"w":55.12,"k":0.53},{"n":"heifer","s":761.8,"w":45.76,"k":0.44},{"n":"heifer","s":654.8,"w":45.76,"k":0.44},{"n":"calf","s":581.8,"w":40.56,"k":0.39},{"n":"goatA","s":508.7,"w":31,"k":0.5},{"n":"goatW","s":457.9,"w":31,"k":0.5},{"n":"dog","s":407.1,"w":26,"k":0.5},{"n":"goatB","s":359.5,"w":31,"k":0.5},{"n":"pigA","s":305.6,"w":23,"k":0.5},{"n":"pigB","s":264.3,"w":23,"k":0.5},{"n":"pigA","s":223,"w":23,"k":0.5},{"n":"manBoy","s":184.9,"w":4.1,"k":0.41}],"path":[[190,296],[300,288],[840,268],[850.4,266.9],[858.9,264.9],[865.3,262.3],[869.7,259.2],[872,255.9],[872.1,252.5],[870,249.3],[865.7,246.6],[859,244.4],[850,243],[340,214],[326.4,212],[315.8,208],[308,202.7],[303.2,196.4],[301.3,189.6],[302.3,182.9],[306.2,176.7],[313.2,171.5],[323.1,167.7],[336,166],[1000,140]]}

  function walker(path) {
    const points = [path[0]]
    for (let i = 1; i < path.length; i++) {
      const a = path[i - 1], b = path[i]
      const n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2))
      for (let k = 1; k <= n; k++) points.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n])
    }
    const lengths = [0]
    for (let i = 1; i < points.length; i++) lengths.push(lengths[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]))
    return (s) => {
      let i = 1
      while (i < lengths.length - 1 && lengths[i] < s) i++
      const t = (s - lengths[i - 1]) / (lengths[i] - lengths[i - 1] || 1), a = points[i - 1], b = points[i]
      return { x: a[0] + (b[0] - a[0]) * t, y: a[1] + (b[1] - a[1]) * t, dir: Math.sign(b[0] - a[0]) || 1 }
    }
  }

  function herd(group) {
    const at = walker(ART.path)
    const uses = ART.order.map((figure) => {
      const use = document.createElementNS('http://www.w3.org/2000/svg', 'use')
      use.setAttribute('href', '#pa-' + figure.n)
      group.append(use)
      return use
    })
    return (offset) => ART.order.forEach((figure, i) => {
      const p = at(Math.max(4, figure.s + offset))
      const x = p.dir > 0 ? p.x - figure.w : p.x + figure.w
      uses[i].setAttribute('transform', `translate(${x.toFixed(1)} ${p.y.toFixed(1)}) scale(${(p.dir * figure.k).toFixed(3)} ${figure.k})`)
      uses[i].setAttribute('opacity', figure.s + offset < 0 ? 0 : 1)
    })
  }
  const placeHerd = herd($('#herd'))
  placeHerd(0)

  // While the model loads, the herd climbs. GLiNER2 tells no progress, so the climb slows down as
  // it nears the alp and only arrives when the model is ready. No percentage is shown.
  let herdFrame = null
  function climb() {
    cancelAnimationFrame(herdFrame)
    if (reduce.matches) { placeHerd(0); return }
    const expected = (state.status && state.status.load_seconds) || 12
    const step = () => {
      const s = state.status
      if (!s || s.state !== 'loading') { placeHerd(0); return }
      const elapsed = state.loadStart ? (performance.now() - state.loadStart) / 1000 : 0
      $('#loadFig').textContent = Math.floor(elapsed) + ' s'
      const u = 1 - Math.exp(-elapsed / expected)
      placeHerd(-900 * (1 - 0.92 * u))
      herdFrame = requestAnimationFrame(step)
    }
    herdFrame = requestAnimationFrame(step)
  }

  // ---------- model status ----------

  let statusTimer = null
  let statusRead = 0
  let postingInstall = false

  function scheduleStatus() {
    clearTimeout(statusTimer)
    const delay = postingInstall || state.status?.installing ? 500
      : state.status?.state === 'loading' ? 1000 : 5000
    statusTimer = setTimeout(refreshStatus, delay)
  }

  async function refreshStatus() {
    clearTimeout(statusTimer)
    const read = ++statusRead
    try {
      if (postingInstall || state.status?.installing) {
        const progressReply = await api('/api/model/install/progress')
        const progress = progressReply.ok ? await progressReply.json() : null
        if (read !== statusRead) return
        if (progress?.running) renderInstallProgress(progress)
        // The local POST supplies the final message. A second tab reads full status at the end.
        if (postingInstall || progress?.running) return
      }
      const reply = await api('/api/status')
      const status = reply.ok ? await reply.json() : null
      if (read === statusRead && status) applyStatus(status)
    } catch {
      if (read === statusRead) {
        setHint('The app is not running. Start it again with uv run python -m pii_pseudonymizer.', true)
      }
    } finally {
      if (read === statusRead) scheduleStatus()
    }
  }

  const installSteps = $$('.install-steps li')
  const fixed = new Intl.NumberFormat(document.documentElement.lang, { maximumFractionDigits: 2 })

  function downloadSize(bytes) {
    if (bytes >= 1e9) return fixed.format(bytes / 1e9) + ' GB'
    if (bytes >= 1e6) return Math.round(bytes / 1e6) + ' MB'
    if (bytes >= 1e3) return Math.round(bytes / 1e3) + ' KB'
    return bytes + ' B'
  }

  function downloadTime(seconds) {
    const total = Math.ceil(seconds)
    const minutes = Math.floor(total / 60)
    if (minutes >= 60) return Math.floor(minutes / 60) + ' h ' + (minutes % 60) + ' min'
    return minutes + ':' + String(total % 60).padStart(2, '0')
  }

  // Since when the download has been waiting for its first byte (the web app's `waiting`).
  let waitingSince = null
  const SLOW_START_MS = 10_000

  function renderInstallProgress(progress) {
    const panel = $('#installProgress')
    panel.hidden = !progress
    if (!progress) return
    const { phase, failed, total_bytes: total, bytes_received: received,
      bytes_per_second: speed, seconds_left: remaining } = progress
    // Requested, no byte yet: an indeterminate bar instead of one that does not move.
    const waiting = !!progress.waiting && phase === 'download' && !failed
    if (!waiting) waitingSince = null
    else waitingSince ??= Date.now()
    const downloaded = total && received === total && phase !== 'download'
    $('#installTransfer').hidden = phase === 'installed'
    $('#installStats').hidden = !!downloaded
    const downloadDone = $('#downloadDone')
    downloadDone.hidden = !downloaded
    downloadDone.textContent = phase === 'verify' && !failed
      ? 'Download complete. Checking the file…' : 'Download complete'
    const size = total ? `${downloadSize(received)} of ${downloadSize(total)}`
      : failed ? 'Download did not start' : 'Waiting for the model size'
    const sizeLine = $('#installSize')
    sizeLine.textContent = waiting ? 'Preparing the download…' : size
    sizeLine.classList.toggle('waiting', waiting)
    $('#installSlow').hidden = !(waiting && Date.now() - waitingSince >= SLOW_START_MS)
    $('#installSpeed').textContent = speed == null ? '—' : fixed.format(speed / 1e6) + ' MB/s'
    $('#installEta').textContent = remaining == null ? '—' : downloadTime(remaining)
    const track = $('#downloadTrack')
    track.classList.toggle('waiting', waiting)
    const fraction = total ? received / total : 0
    track.style.setProperty('--download', fraction)
    if (total && !waiting) track.setAttribute('aria-valuenow', Math.floor(fraction * 100))
    else track.removeAttribute('aria-valuenow')
    track.setAttribute('aria-valuetext', waiting && total ? `Preparing the download of ${downloadSize(total)}` : size)

    const current = phase === 'offer' ? 0 : installSteps.findIndex((step) => step.dataset.phase === phase)
    installSteps[0].lastElementChild.textContent = phase === 'offer' && failed
      ? 'Find approved model' : 'Download model'
    installSteps.forEach((step, index) => {
      const here = index === current
      const done = index < current || (here && phase === 'installed')
      if (here) step.setAttribute('aria-current', 'step')
      else step.removeAttribute('aria-current')
      step.firstElementChild.textContent = done ? '✓' : here ? (failed ? '×' : '●') : '○'
    })
    const label = phase === 'offer' && !failed ? 'Finding the approved model'
      : phase === 'verify' ? 'Verifying the download'
        : installSteps[current].lastElementChild.textContent
    const announcement = failed ? `Step failed. ${label}.` : label
    const live = $('#installAnnouncement')
    if (live.textContent !== announcement) live.textContent = announcement
  }

  const STATE_TEXT = {
    loading: 'Loading the model',
    ready: 'Model ready',
    'needs-install': 'No working model yet',
    failed: 'The model cannot be used',
  }

  function applyStatus(s) {
    const wasLoading = state.status && state.status.state === 'loading'
    state.status = s
    const card = $('#modelCard')
    card.dataset.tone = s.tone
    card.dataset.state = s.state
    const busy = s.state === 'loading' || s.installing
    const mark = el('span', busy ? 'tick' : 'ok-dot')
    let label = s.installing ? 'Installing the approved model' : STATE_TEXT[s.state] || s.state
    if (s.state === 'ready' && !s.installing) label = s.tone === 'warning' ? 'Ready, with an earlier version' : `Ready: ${s.version}`
    $('#modelSt').replaceChildren(mark, el('span', '', label))
    $('.pilot-h .pulse').hidden = s.state !== 'ready'
    $('.pilot-h .live').hidden = s.state !== 'ready'
    $('#modelBar').hidden = s.state !== 'loading'
    renderInstallProgress(s.install_progress)
    const quiet = s.installing || (s.tone === 'info' && (s.state === 'ready' || s.state === 'loading'))
    $('#modelMsg').textContent = quiet ? '' : s.message
    $('#modelCap').textContent = s.caption || ''
    const install = $('#install')
    install.hidden = !s.action
    install.textContent = s.installing ? 'Installing…' : s.action || ''
    install.disabled = busy
    install.classList.toggle('primary', s.state === 'needs-install')

    const version = $('#version')
    version.textContent = s.state === 'loading' ? 'loading…'
      : s.version === 'no model' ? (s.installing ? 'installing…' : 'no model installed')
        : s.version + (s.sha256 ? ' / ' + s.sha256.slice(0, 7) : '')
    version.title = version.textContent
    version.disabled = !(s.history && s.history.length)
    $('#modelsRows').replaceChildren(...(s.history || []).map((row) => {
      const tr = el('tr')
      tr.append(el('td', '', row.version), el('td', '', row.installed), el('td', 'mono', row.sha256), el('td', 'mono', row.gate_run))
      return tr
    }))

    if (s.state === 'loading') {
      if (!state.loadStart) state.loadStart = performance.now() - (s.elapsed_seconds || 0) * 1000
      if (!wasLoading) climb()
    } else {
      state.loadStart = null
      if (wasLoading) placeHerd(0)
    }
    // The card on the left (below, on a narrow screen) says why; here only where to look.
    const where = narrow.matches ? 'below' : 'at the bottom left'
    $('#heroFailed').textContent = s.installing
      ? `You can start typing now. The model installs in the card ${where}, and Send unlocks when it is ready.`
      : s.action
        ? `Install the detection model to find personal details on ${PLACE} before sending. Use “${s.action}” in the model card ${where}.`
        : s.message
    setAppState()
    updateComposer()
  }

  function setAppState() {
    const s = state.status
    if (state.turnCount) app.dataset.s = 'chat'
    else if (!s || s.state === 'loading') app.dataset.s = 'loading'
    else app.dataset.s = s.can_send ? 'ready' : 'failed'
    placeModelCard()
  }

  // On a narrow screen the sidebar is a closed drawer, so while the model cannot be used its card
  // moves under the first-screen text, where its button and install progress stay in view.
  function placeModelCard() {
    const card = $('#modelCard')
    const target = narrow.matches && app.dataset.s === 'failed' ? $('#heroCard') : $('#side')
    if (card.parentElement === target) return
    const hadFocus = card.contains(document.activeElement)
    target.append(card)
    if (hadFocus) (card.querySelector('button:not([hidden]):not([disabled])') || textarea).focus()
  }

  $('#install').addEventListener('click', async () => {
    if (postingInstall) return
    const previous = state.status
    postingInstall = true
    applyStatus({ ...previous, installing: true, install_progress: { phase: 'offer' } })
    const request = api('/api/model/install', { method: 'POST' })
    refreshStatus()
    try {
      const reply = await request
      const body = await reply.json()
      if (reply.ok) applyStatus(body)
      else {
        applyStatus(previous)
        $('#modelMsg').textContent = body.detail
      }
    } catch {
      applyStatus(previous)
      $('#modelMsg').textContent = 'The app is not running.'
    } finally {
      postingInstall = false
      statusRead++ // Discard any in-flight poll that predates the POST result.
      scheduleStatus()
    }
  })

  // ---------- Send pressed while the model is missing or installing ----------

  function waitsForModel(s = state.status) {
    return !!s && !s.can_send && (s.state === 'needs-install' || !!s.installing)
  }

  // Resolves when a scroll of the container has ended, or after a short wait if the browser
  // fires no scrollend event.
  function scrolled(container) {
    return new Promise((resolve) => {
      const done = () => { clearTimeout(timer); container.removeEventListener('scrollend', done); resolve() }
      const timer = setTimeout(done, 600)
      container.addEventListener('scrollend', done)
    })
  }

  function inView(node, container) {
    const box = node.getBoundingClientRect()
    const view = container.getBoundingClientRect()
    return box.top >= Math.max(view.top, 0) && box.bottom <= Math.min(view.bottom, innerHeight)
  }

  // Restarts a CSS animation class, and removes it when the node's own animation ends.
  function play(node, className) {
    node.classList.remove(className)
    void node.offsetWidth
    node.classList.add(className)
    const end = (event) => {
      if (event.target !== node) return
      node.classList.remove(className)
      node.removeEventListener('animationend', end)
    }
    node.addEventListener('animationend', end)
  }

  let sendNudged = false
  function nudgeText(s) {
    return s.installing
      ? 'The model is still installing. Your message stays here.'
      : 'Install the detection model first. Your message stays here.'
  }

  function announceSend(text) {
    const live = $('#sendNote')
    live.textContent = ''
    // A new text node is announced again even when the sentence is the same as last time.
    setTimeout(() => { live.textContent = text }, 60)
  }

  // The message is kept. The model card comes into view (under the first-screen text, or in the
  // drawer on a narrow screen), shakes once (only an outline pulse with reduced motion) and its
  // Install button, or the install progress, is highlighted. Focus goes to an enabled Install.
  let nudgeRun = 0
  async function nudgeModelCard() {
    const run = ++nudgeRun
    const s = state.status
    const card = $('#modelCard')
    const install = $('#install')
    const progress = $('#installProgress')
    const target = s.installing && !progress.hidden ? progress : install.hidden ? null : install
    const focusInstall = !s.installing && !install.hidden && !install.disabled
    // The same sentence stays visible as the composer hint. The hint announces it when its text
    // changes; a repeated press, or a hint made inert by the drawer, announces it here instead.
    const drawer = narrow.matches && $('#side').contains(card) && openOverlay !== 'side'
    const before = $('#hint').textContent
    sendNudged = true
    updateComposer()
    if (drawer || $('#hint').textContent === before) announceSend(nudgeText(s))

    if (drawer) {
      // Closing the drawer brings focus back to the message.
      setOverlay('side', true, true, textarea)
      if (!reduce.matches) await sleep(360) // The drawer's slide (app.css).
      if (run !== nudgeRun) return
    }
    if (focusInstall) install.focus({ preventScroll: true })
    const container = card.closest('#scroll, #side')
    if (container && !inView(card, container)) {
      // A focused Install button may close the on-screen keyboard: scroll once the layout settles.
      await new Promise(requestAnimationFrame)
      card.scrollIntoView({ block: 'nearest', behavior: reduce.matches ? 'auto' : 'smooth' })
      if (!reduce.matches) await scrolled(container)
      if (run !== nudgeRun) return
    }
    play(card, 'nudge')
    if (target) play(target, 'nudge-target')
  }

  // ---------- composer ----------

  const textarea = $('#ta'), sendButton = $('#send')
  let hintError = false

  function setHint(text, isError = false) {
    hintError = isError
    const hint = $('#hint')
    if (hint.textContent !== text) hint.textContent = text
    hint.setAttribute('role', isError ? 'alert' : 'status')
  }

  let sendStage = ''
  function updateComposer() {
    const s = state.status
    const locked = state.busy || !!state.opening
    const hasContent = textarea.value.trim() || draftFiles().length
    const nudge = waitsForModel()
    sendButton.disabled = locked || !hasContent || (!s?.can_send && !nudge)
    // Without a model a written message cannot be sent, but Send can still be pressed: it then
    // points at the model card (nudgeModelCard). aria-disabled keeps it pressable and focusable.
    if (nudge && !sendButton.disabled) sendButton.setAttribute('aria-disabled', 'true')
    else sendButton.removeAttribute('aria-disabled')
    textarea.readOnly = locked
    $('#attach').disabled = locked
    $$('#att button').forEach((button) => { button.disabled = locked })
    const label = state.busy ? sendStage || `Checking on ${PLACE}` : s && s.state === 'loading' ? 'Model loading' : 'Send'
    if (sendButton.textContent !== label) {
      sendButton.replaceChildren(...(state.busy ? [el('span', 'tick')] : []), label)
    }
    if (!nudge || !hasContent) sendNudged = false
    if (hintError) return
    if (sendNudged) setHint(nudgeText(s))
    else if (s?.installing && !s.can_send) setHint('You can write now. Send unlocks when the model is installed.')
    else if (!s || s.state === 'loading') setHint('You can write now. Send when the model is ready.')
    else if (!s.can_send) setHint(`Sending needs a working model: see the model card ${narrow.matches ? 'above' : 'on the left'}.`)
    else if (state.busy || state.turnCount) setHint('')
    else setHint(`Checked on ${PLACE} before anything is sent.`)
  }

  function draftFiles() {
    return drafts.get(state.conversationId)?.files ?? []
  }

  function saveDraft(files = draftFiles()) {
    const prompt = textarea.value
    if (prompt || files.length) drafts.set(state.conversationId, { prompt, files })
    else drafts.delete(state.conversationId)
  }

  function renderAttachments() {
    const files = draftFiles()
    $('#att').replaceChildren(...files.map((file, index) => {
      const item = el('span', 'att-chip')
      const remove = el('button', '', '×')
      remove.type = 'button'
      remove.setAttribute('aria-label', `Remove ${file.name}`)
      remove.addEventListener('click', () => {
        files.splice(index, 1)
        saveDraft(files)
        renderAttachments()
        updateComposer()
        textarea.focus()
      })
      item.append(el('span', 'doc'), file.name, ' ', el('small', '', sizeLabel(file.size)), remove)
      return item
    }))
  }

  function addFiles(list) {
    if (state.busy || state.opening) return
    hintError = false
    const files = draftFiles()
    for (const file of list) {
      if (!FILE_TYPES.includes(extension(file.name))) { setHint(`${file.name}: only PDF, TXT, DOCX and CSV files can be attached.`, true); continue }
      if (file.size > MAX_FILE_BYTES) { setHint(`${file.name} is too large: attach files of at most 20 MB.`, true); continue }
      if (files.length >= 10) { setHint('Attach at most 10 files to one message.', true); break }
      files.push(file)
    }
    saveDraft(files)
    renderAttachments()
    updateComposer()
  }

  $('#attach').addEventListener('click', () => $('#fileInput').click())
  $('#fileInput').addEventListener('change', (event) => { addFiles(event.target.files); event.target.value = '' })
  const composer = $('#composer')
  composer.addEventListener('dragover', (event) => { event.preventDefault() })
  composer.addEventListener('drop', (event) => { event.preventDefault(); addFiles(event.dataTransfer.files) })
  textarea.addEventListener('input', () => {
    saveDraft()
    hintError = false
    updateComposer()
  })
  textarea.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); composer.requestSubmit() }
  })
  composer.addEventListener('submit', (event) => {
    event.preventDefault()
    // Easter egg: the message "cow" alone is never sent, it starts a poya instead.
    if (!state.busy && !draftFiles().length && textarea.value.trim().toLowerCase() === 'cow') {
      textarea.value = ''
      saveDraft()
      updateComposer()
      cowParade()
      return
    }
    if (sendButton.getAttribute('aria-disabled') === 'true') nudgeModelCard()
    else if (!sendButton.disabled) sendMessage()
    else if (state.status?.can_send && !textarea.readOnly) {
      setHint('Write a message or attach a file first.', true)
    }
  })

  // ---------- easter egg: a poya, the herd's climb to the alp, for about 5 seconds ----------

  const HERD = ['manLead', 'cowLead', 'cowS1', 'cowB1', 'goatA', 'cowS2', 'cowB3', 'calf', 'dog',
    'cowS3', 'heifer', 'goatW', 'cowB2', 'cowS4', 'bull', 'manBoy']
  const HERD_WIDTH = { manLead: 40, manBoy: 40, goatA: 62, goatW: 62, dog: 56 } // cows: 110
  const PEAKS = 'M0 330 120 250 210 290 330 140 420 220 520 170 640 300 760 200 880 90 1000 230 ' +
    '1100 180 1220 280 1340 150 1460 240 1600 190 1600 362 0 362z'
  const SNOW = 'M330 140 302 178 318 172 331 188 346 170 361 177zM880 90 846 138 866 130 881 150 ' +
    '898 128 916 138zM1340 150 1312 188 1328 182 1341 198 1356 180 1371 187z'

  function svg(tag, attributes = {}, ...children) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value)
    node.append(...children)
    return node
  }
  const figure = (id, transform) => svg('use', { href: `#pa-${id}`, transform })

  function herdRow(y, scale, flip, from) {
    const walk = svg('g', { class: 'cow-walk' })
    // Custom properties from script: the page's CSP refuses style attributes in markup.
    walk.style.setProperty('--from', `${from}px`)
    walk.style.setProperty('--to', `${from + 480}px`)
    let x = 0
    HERD.forEach((id, index) => {
      const step = svg('g', { class: 'cow-step' }, figure(id))
      step.style.animationDelay = `${-index * 0.17}s`
      walk.append(svg('g', { transform: `translate(${x} 0)` }, step))
      x += (HERD_WIDTH[id] ?? 110) + 26
    })
    // A flipped row walks right to left, as the rows of a poya painting zigzag up the slope.
    const place = `translate(${flip ? 1600 : 0} ${y}) scale(${flip ? -scale : scale} ${scale})`
    return svg('g', { transform: place },
      svg('line', { x1: -2000, x2: 4000, y1: 1, y2: 1, class: 'cow-ground' }), walk)
  }

  function cowParade() {
    if ($('.cow-parade')) return
    const scene = svg('svg', { class: 'poya', viewBox: '0 0 1600 900', preserveAspectRatio: 'xMidYMid slice' },
      svg('path', { d: PEAKS, fill: 'var(--pa-ink)' }), svg('path', { d: SNOW, fill: 'var(--pa-hole)' }))
    for (let x = 10; x < 1600; x += 46) scene.append(figure(`fir${'ACACE'[x % 5]}`, `translate(${x} 430) scale(.85)`))
    scene.append(figure('chalet', 'translate(1470 500) scale(1.1)'),
      herdRow(530, 1.05, false, -760), herdRow(705, 1.2, true, -900), herdRow(880, 1.4, false, -640))
    const parade = el('div', 'cow-parade')
    parade.setAttribute('aria-hidden', 'true')
    parade.append(scene)
    const close = () => { parade.remove(); removeEventListener('keydown', onKey) }
    const onKey = (event) => { if (event.key === 'Escape') close() }
    parade.addEventListener('click', close)
    addEventListener('keydown', onKey)
    setTimeout(close, 5000)
    document.body.append(parade)
  }

  // ---------- one message ----------

  async function sendMessage() {
    saveDraft()
    const prompt = textarea.value
    const form = new FormData()
    form.append('prompt', prompt)
    form.append('conversation_id', isLocalDraft(state.conversationId) ? '' : state.conversationId)
    for (const file of draftFiles()) form.append('files', file, file.name)
    hintError = false
    state.busy = true
    sendStage = `Checking on ${PLACE}`
    updateComposer()
    let reply
    try {
      reply = await api('/api/messages', { method: 'POST', body: form })
    } catch {
      state.busy = false
      setHint('The app is not running. Start it again with uv run python -m pii_pseudonymizer.', true)
      updateComposer()
      return
    }
    if (!reply.ok) {
      const body = await reply.json().catch(() => ({}))
      state.busy = false
      setHint(body.detail || 'The message could not be sent.', true)
      updateComposer()
      textarea.focus()
      return
    }
    const turn = new Turn({ prompt })
    const connectionError = {
      event: 'error', stage: 'app', message: 'The connection to the app was cut, so the answer is lost.',
    }
    try {
      const reader = reply.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        let newline
        while ((newline = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, newline)
          buffer = buffer.slice(newline + 1)
          if (line.trim()) await turn.handle(JSON.parse(line))
        }
      }
      if (!turn.responseId && turn.lastEvent !== 'error') await turn.handle(connectionError)
    } catch {
      if (!turn.responseId) await turn.handle(connectionError)
    } finally {
      state.busy = false
      sendStage = ''
      if (turn.responseId) {
        drafts.delete(state.conversationId)
        textarea.value = ''
        renderAttachments()
      } else {
        setHint('Your draft is still here. Send again when ready.', true)
        textarea.focus()
      }
      updateComposer()
      loadConversations()
    }
  }

  // The minimum time each stage stays on screen, so the masking can be seen. The answer itself
  // never waits for an animation.
  const HOLD = { read: 450, detected: 900, masked: 1100, sent: 0 }

  class Turn {
    constructor({ prompt = '', instant = false } = {}) {
      this.node = $('#tTurn').content.firstElementChild.cloneNode(true)
      // The read event does not send the prompt back: the page already has it.
      this.prompt = prompt
      this.instant = instant
      this.shownAt = 0
      this.lastEvent = null
      this.stopClock = () => {}
      if (instant) this.node.classList.add('instant')
      this.wireFeedback()
    }

    async hold() {
      if (this.instant || reduce.matches || !this.lastEvent) return
      const wait = (HOLD[this.lastEvent] || 0) - (performance.now() - this.shownAt)
      if (wait > 0) await sleep(wait)
    }

    async handle(event) {
      await this.hold()
      this.shownAt = performance.now()
      this.lastEvent = event.event
      const method = this['on_' + event.event]
      if (method) method.call(this, event)
    }

    set stage(name) { this.node.dataset.s = name }

    on_read(event) {
      if (event.conversation_id !== state.conversationId) {
        const draft = drafts.get(state.conversationId)
        drafts.delete(state.conversationId)
        state.conversationId = event.conversation_id
        if (draft) drafts.set(state.conversationId, draft)
      }
      if (!this.instant && !state.turnCount) $('#title').textContent = titleOf(event.sources)
      state.turnCount++
      setAppState()
      const bubble = $('.bubble', this.node)
      for (const source of event.sources) {
        if (source.kind === 'prompt') {
          bubble.hidden = false
          $('.tx', bubble).textContent = this.instant
            ? source.segments.map((g) => g.text ?? g.value).join('')
            : this.prompt
        } else {
          $('.files', this.node).append(fileCard(source))
        }
      }
      this.stage = 'detecting'
      $('#msgs').append(this.node)
      resetPanel('Looking…')
      sendStage = `Checking on ${PLACE}`
      updateComposer()
      scrollEnd(this.instant)
    }

    on_detected(event) {
      const cards = [$('.bubble', this.node), ...$$('.file', this.node)].filter((n) => !n.hidden)
      event.sources.forEach((source, i) => {
        const tx = $('.tx', cards[i])
        tx.replaceChildren()
        appendSegments(tx, source.segments, { start: i ? 0.25 : 0.1, step: i ? 0.07 : 0.12 })
        // Distinct placeholders, as the message total counts them: a repeated value counts once.
        const found = new Set(source.segments.filter((s) => 'value' in s).map((s) => s.placeholder)).size
        const sum = $('.sum', cards[i])
        if (sum) sum.textContent = `${found} of ${event.found} values`
      })
      $('.me', this.node).classList.add('found')
      const nFound = $('.n-found', this.node)
      if (this.instant) nFound.textContent = event.found
      else count(nFound, event.found, { duration: 900 })
      nFound.nextSibling.textContent = event.found === 1 ? ' value in this message' : ' values in this message'
      trail(this.node, [], 'found')
      showDetected(event, this.instant)
      this.detected = event
    }

    on_masked(event) {
      const me = $('.me', this.node)
      me.classList.remove('found')
      $$('.bubble, .file', this.node).forEach((n) => n.classList.add('masked'))
      this.stage = 'masked'
      trail(this.node, ['found'], 'masked')
      // The exact count, at once: a number counting up looked like two different sizes.
      $('.n-chars', this.node).textContent = event.chars_sent
      if (event.history_turns) {
        $('.n-chars', this.node).nextSibling.textContent =
          ` characters, with ${event.history_turns} earlier ${event.history_turns === 1 ? 'message' : 'messages'}`
      }
      showMasked(event, this.instant)
      this.masked = event
      sendStage = 'Sending placeholders'
      updateComposer()
    }

    on_sent() {
      this.stage = 'waiting'
      trail(this.node, ['found', 'masked'], 'sent')
      $('.via', this.node).textContent = viaLine()
      const trip = $('#tripFig')
      trip.replaceChildren(el('span', 'tick'), ' ', el('span', '', '0.0 s'))
      this.stopClock = clock([$('.wfig', this.node), trip.lastChild])
      sendStage = 'Waiting for the LLM'
      updateComposer()
      scrollEnd(this.instant)
    }

    on_answer(event) {
      this.stopClock()
      this.responseId = event.response_id
      $('.via', this.node).textContent = viaLine()
      const text = $('.text', this.node)
      text.replaceChildren()
      text.classList.add('chips')
      // The answer's Markdown as DOM nodes, each value in red where its placeholder was.
      const index = event.parts.filter((part) => part.placeholder).length
      PoyamaskAnswer.render(text, event.parts, (i, part) =>
        pii(part.text, part.placeholder, part.placeholder.slice(1).replace(/_\d+>$/, ''), i * 0.11))
      this.answerText = event.parts.map((part) => part.placeholder ? PoyamaskAnswer.inlineValue(part.text) : part.text).join('')
      if (event.unknown.length) {
        const warn = $('.warn', this.node)
        warn.hidden = false
        warn.append('The response contains placeholders that were never sent or that the model changed. They are shown as they are:')
        event.unknown.forEach((token) => warn.append(' ', chip(token)))
      }
      $$('.bubble, .file', this.node).forEach((n) => { n.classList.remove('masked'); n.classList.add('restored') })
      this.stage = 'restored'
      trail(this.node, ['found', 'masked', 'sent', 'restored'], null)
      $('#tripFig').textContent = event.round_trip_s.toFixed(1) + ' s'
      const flip = () => text.classList.add('restored')
      // Once the values are back, their placeholders stop taking room: a short value such as
      // "2025" would otherwise keep the width of <DATE_1>. One reflow, after the flips.
      const settle = () => this.node.classList.add('settled')
      if (this.instant || reduce.matches) { flip(); settle() } else {
        setTimeout(flip, 650)
        setTimeout(settle, 650 + index * 110 + 700)
      }
      if (this.masked && this.masked.history_dropped) {
        const warn = $('.warn', this.node)
        warn.hidden = false
        warn.prepend(`The LLM saw the last ${this.masked.history_turns} earlier messages of this conversation, not the oldest ${this.masked.history_dropped}. `)
      }
      state.lastTurn = this
      sendStage = `Checking the answer on ${PLACE}`
      updateComposer()
      scrollEnd(this.instant)
    }

    on_error(event) {
      this.stopClock()
      this.stage = 'error'
      const error = $('.err', this.node)
      error.hidden = false
      error.textContent = event.message
      if (!this.node.isConnected) {
        // Refused before reading: show the message on its own.
        state.turnCount++
        setAppState()
        $('.me', this.node).hidden = true
        $('#msgs').append(this.node)
      }
      $('#tripFig').textContent = '-'
      // The user's own text again, with the values in red: nothing of it left as placeholders.
      $$('.bubble, .file', this.node).forEach((n) => { n.classList.remove('masked'); n.classList.add('restored') })
      $('.me', this.node).classList.remove('found')
      if (event.stage === 'read' || event.stage === 'detect') resetPanel('Nothing was sent')
      scrollEnd(this.instant)
    }

    // ----- feedback on this answer -----

    wireFeedback() {
      const node = this.node
      const up = $('.up', node), down = $('.down', node), form = $('.fb', node), note = $('.fb-note', node)
      const sendFeedback = $('.fb-send', node), comment = $('.fb-text', node), preview = $('.prev', node)
      const id = 'fb' + Math.random().toString(36).slice(2)
      comment.id = id
      $('.fb-label', node).htmlFor = id
      down.setAttribute('aria-controls', id + 'form')
      form.id = id + 'form'
      const reasons = $('.reasons', node)
      REASONS.forEach(([key, label]) => {
        const button = el('button', 'reason')
        button.type = 'button'
        button.dataset.key = key
        button.setAttribute('aria-pressed', 'false')
        button.append(el('i'), label)
        button.addEventListener('click', () => {
          button.setAttribute('aria-pressed', button.getAttribute('aria-pressed') !== 'true')
          canSend()
        })
        reasons.append(button)
      })
      let rating = null
      // One save at a time: clicks while a thumb is being saved are ignored.
      let saving = false
      const chosen = () => $$('.reason[aria-pressed="true"]', node).map((b) => b.dataset.key)
      const canSend = () => { sendFeedback.disabled = !chosen().length && !comment.value.trim() }
      const setNote = (parts) => { note.replaceChildren(...parts); note.classList.toggle('on', parts.length > 0) }
      // A closed form is out of the tab order too.
      const open = (on) => { form.classList.toggle('open', on); form.inert = !on; down.setAttribute('aria-expanded', on) }
      const pop = (button) => { button.classList.remove('pop'); void button.offsetWidth; button.classList.add('pop') }
      const press = (which) => {
        up.setAttribute('aria-pressed', which === 'up')
        down.setAttribute('aria-pressed', which === 'down')
      }
      const save = async (body) => {
        try {
          const reply = await api('/api/feedback', { method: 'POST', json: { response_id: this.responseId, ...body } })
          const result = await reply.json()
          if (!reply.ok) return { error: result.detail || 'Not saved.' }
          return result
        } catch {
          return { error: 'Not saved: the app is not running.' }
        }
      }

      up.addEventListener('click', async () => {
        if (saving) return
        const on = rating !== 'up'
        open(false)
        press(on ? 'up' : null)
        pop(up)
        saving = true
        const result = await save({ rating: on ? 'up' : null })
        saving = false
        // Not saved: the previous choice stays, so the next click sends this thumb again.
        if (result.error) { press(rating); setNote([result.error]); return }
        rating = on ? 'up' : null
        setNote(result.note ? [result.note] : on ? ['Thanks. Saved, without any text.'] : [])
      })
      down.addEventListener('click', () => {
        if (saving) return
        if (rating === 'down' && !form.classList.contains('open')) { open(true); setNote([]); return }
        const on = down.getAttribute('aria-pressed') !== 'true'
        press(on ? 'down' : rating === 'up' ? 'up' : null)
        pop(down)
        open(on)
        setNote([])
        if (on) { setTimeout(() => $('.reason', node).focus({ preventScroll: true }), 120); setTimeout(() => scrollEnd(), 480) }
      })
      let previewTimer = null
      comment.addEventListener('input', () => {
        canSend()
        clearTimeout(previewTimer)
        previewTimer = setTimeout(async () => {
          if (!comment.value.trim()) { preview.textContent = '-'; return }
          try {
            const reply = await api('/api/feedback/preview', { method: 'POST', json: { response_id: this.responseId, comment: comment.value } })
            const body = await reply.json()
            if (!reply.ok) { preview.textContent = body.detail; return }
            preview.replaceChildren()
            for (const segment of body.segments) preview.append('value' in segment ? chip(segment.placeholder) : segment.text)
          } catch {
            preview.textContent = 'The app is not running.'
          }
        }, 300)
      })
      $('.fb-cancel', node).addEventListener('click', () => {
        open(false)
        press(rating)
        down.focus()
      })
      $('.fb-card', node).addEventListener('submit', async (event) => {
        event.preventDefault()
        if (sendFeedback.disabled || saving) return
        sendFeedback.disabled = true
        const keys = chosen()
        saving = true
        const result = await save({ rating: 'down', reasons: keys, comment: comment.value })
        saving = false
        sendFeedback.disabled = false
        if (result.error) { setNote([result.error]); return }
        rating = 'down'
        press('down')
        open(false)
        const n = keys.length
        const what = [n ? `${n} ${n > 1 ? 'reasons' : 'reason'}` : '', result.comment_saved ? 'your comment' : ''].filter(Boolean).join(' and ')
        const change = el('button', '', 'Change')
        change.type = 'button'
        change.addEventListener('click', () => { open(true); setNote([]) })
        setNote(result.note ? [result.note + ' ', change] : [`Thanks. Saved ${what || 'your choice'}, without personal data. `, change])
        down.focus()
      })
      $('.copy-btn', node).addEventListener('click', async () => {
        const copied = $('.copied', node)
        try {
          await navigator.clipboard.writeText(this.answerText || '')
          copied.textContent = 'Copied, with your values'
        } catch {
          copied.textContent = 'Could not copy'
        }
        setTimeout(() => (copied.textContent = ''), 1800)
      })
    }
  }

  function titleOf(sources) {
    const first = sources[0]
    if (!first) return 'New conversation'
    return first.kind === 'file' ? first.name : 'Conversation'
  }

  function fileCard(source) {
    const card = $('#tFile').content.firstElementChild.cloneNode(true)
    $('.nm', card).textContent = source.name
    $('.doc b', card).textContent = extension(source.name)
    $('.mt', card).textContent = `${extension(source.name).toUpperCase()} / ${sizeLabel(source.size)}`
    $('.tx', card).textContent = ''
    return card
  }

  function trail(node, on, current) {
    $$('.trail span', node).forEach((span) => {
      span.classList.toggle('on', on.includes(span.dataset.k))
      span.classList.toggle('cur', span.dataset.k === current)
    })
  }

  function viaLine() {
    let host = ''
    try { host = new URL(state.status.backend).host } catch { host = '' }
    return `The LLM answers through the project's backend server${host ? ' (' + host + ')' : ''}. Both see only placeholders.`
  }

  // ---------- the Masking and Pilot panel ----------

  function resetPanel(aux) {
    app.classList.remove('has-found', 'has-masked', 'has-detected')
    $('#ledger').replaceChildren()
    $('#maskAux').textContent = aux
    $('#panelCount').hidden = true
    $('#openPanel').removeAttribute('aria-label')
    $('#openSheet').disabled = true
    $('#howLine').replaceChildren()
    $('#types').replaceChildren()
  }

  function showDetected(event, instant) {
    if (event.model_calls != null) state.lastCalls = event.model_calls
    const values = []
    const seen = new Set()
    for (const source of event.sources) {
      for (const segment of source.segments) {
        if ('value' in segment && !seen.has(segment.placeholder)) {
          seen.add(segment.placeholder)
          values.push(segment)
        }
      }
    }
    $('#ledger').replaceChildren(...values.map((value, i) => {
      const li = el('li')
      li.style.setProperty('--d', `${(instant ? 0 : 0.2 + i * 0.12).toFixed(2)}s`)
      const type = el('span', 't')
      const mark = el('span', 'src ' + value.by)
      mark.title = `found by a ${value.by}`
      const name = el('span', '', value.type)
      name.title = value.type
      type.append(mark, name)
      const shown = el('span', 'v', PoyamaskAnswer.inlineValue(value.value))
      shown.title = shown.textContent
      shown.tabIndex = 0
      const slot = el('span', 'slot')
      const placeholder = chip(value.placeholder)
      placeholder.title = value.placeholder
      slot.append(el('span', 'skel'), placeholder)
      li.append(type, shown, slot)
      return li
    }))
    const byModel = values.filter((v) => v.by === 'model').length
    const model = el('span', 'lg'), rule = el('span', 'lg')
    model.append(el('span', 'src model'), `${byModel} by the model`)
    rule.append(el('span', 'src rule'), `${values.length - byModel} by rules`)
    $('#howLine').replaceChildren(model, rule)
    $('#maskAux').textContent = values.length ? `${values.length} ${values.length === 1 ? 'value' : 'values'} in the last message` : 'Nothing personal found'
    const panelCount = $('#panelCount')
    panelCount.textContent = values.length
    panelCount.hidden = false
    $('#openPanel').setAttribute('aria-label', `Masking: ${values.length} ${values.length === 1 ? 'value' : 'values'} found in the last message`)
    if (!instant && !reduce.matches) { panelCount.classList.remove('bump'); void panelCount.offsetWidth; panelCount.classList.add('bump') }
    app.classList.add('has-found')
    // The time of this message, counted up while the values appear.
    const fig = $('#msFig')
    if (instant) fig.textContent = Math.round(event.masking_ms)
    else count(fig, event.masking_ms, { duration: 900 })
    $('#ledgerEmpty').textContent = values.length ? '' : 'Nothing personal found in this message.'
  }

  function showMasked(event, instant) {
    app.classList.add('has-masked', 'has-detected')
    $('#openSheet').disabled = false
    const body = $('#wireTx')
    body.replaceChildren()
    appendWithChips(body, event.sent_text)
    $('#sheetChars').textContent = event.chars_sent
    const omitted = event.history_omitted_unknown
    const note = $('#sheetHistoryNote')
    note.hidden = !omitted
    note.textContent = ''
    if (omitted) {
      note.textContent = omitted === 1
        ? '1 earlier message was left out because its reply contained an unknown placeholder.'
        : `${omitted} earlier messages were left out because their replies contained unknown placeholders.`
    }
    // Found by type: each value once, filled for the model, outlined for a rule.
    const entries = Object.entries(event.by_type)
    const most = Math.max(1, ...entries.map(([, c]) => (c.model || 0) + (c.rule || 0)))
    $('#types').replaceChildren(...entries.map(([type, counts], i) => {
      const row = el('div')
      row.style.setProperty('--d', `${(instant ? 0 : 0.2 + i * 0.08).toFixed(2)}s`)
      const track = el('span', 'track')
      for (const by of ['model', 'rule']) {
        if (!counts[by]) continue
        const fill = el('span', 'fill ' + by)
        fill.style.setProperty('--w', counts[by] / most)
        fill.style.setProperty('--d', row.style.getPropertyValue('--d'))
        track.append(fill)
      }
      const name = el('span', '', type)
      name.title = type
      row.append(name, track, el('b', 'fig', String((counts.model || 0) + (counts.rule || 0))))
      return row
    }))
    $('#typesEmpty').textContent = entries.length ? '' : 'Nothing personal in this message.'
    showStats(event.masking, true, event)
  }

  // Masking time per message: the last 12 bars, and the median and p95 of the whole session.
  function showStats(stats, current, event) {
    state.masking = stats
    if (!stats || !stats.count) return
    const bars = $('#bars'), axis = $('#barsX')
    const top = Math.max(...stats.last, stats.p95_ms) * 1.15
    const offset = stats.count - stats.last.length
    bars.replaceChildren(...stats.last.map((value, i) => {
      const bar = el('i')
      bar.style.setProperty('--h', `${(value / top) * 100}%`)
      if (current && i === stats.last.length - 1) bar.className = 'cur grow'
      return bar
    }))
    const median = el('span', 'med')
    median.style.setProperty('bottom', `${(stats.median_ms / top) * 100}%`)
    median.append(el('span', '', `median ${Math.round(stats.median_ms)}`))
    bars.append(median)
    axis.replaceChildren(...stats.last.map((_, i) => el('span', current && i === stats.last.length - 1 ? 'cur' : '', current && i === stats.last.length - 1 ? 'now' : String(offset + i + 1))))
    const note = $('#msNote')
    note.replaceChildren(
      'Median ', el('b', 'fig', `${Math.round(stats.median_ms)} ms`),
      ', p95 ', el('b', 'fig', `${Math.round(stats.p95_ms)} ms`),
      `, ${stats.count} ${stats.count === 1 ? 'message' : 'messages'}.`,
      event && state.lastCalls != null
        ? ` This one: ${state.lastCalls} model ${state.lastCalls === 1 ? 'call' : 'calls'}.`
        : ` Slowest: ${Math.round(stats.slowest_ms)} ms.`,
    )
  }

  // ---------- CPU and memory, live ----------

  function spark(svg, data, max) {
    const n = data.length
    // Draw only the readings since the last gap. Missing samples are not zeroes.
    const first = data.lastIndexOf(null) + 1
    const points = data.slice(first).map((v, i) => [((first + i) / (n - 1)) * 100, 30 - (Math.min(max, v) / max) * 28 - 1])
    const d = 'M' + points.map((p) => p[0].toFixed(2) + ' ' + p[1].toFixed(2)).join('L')
    $('.area', svg).setAttribute('d', d + `L100 30L${points[0][0]} 30Z`)
    $('.line', svg).setAttribute('d', d)
  }

  async function pollMetrics() {
    try {
      const reply = await api('/api/metrics')
      if (reply.ok) {
        const m = await reply.json()
        const cpu = m.cpu_percent, bytes = m.wasm_bytes ?? m.rss_bytes
        $('.proc').hidden = cpu == null && bytes == null
        $('#cpuCard').hidden = cpu == null
        $('#ramCard').hidden = bytes == null
        state.cpu.push(cpu); state.cpu.shift()
        if (cpu != null) {
          $('#cpuFig').textContent = cpu.toFixed(0)
          spark($('#cpuSpark'), state.cpu, 100)
          const caption = { masking: 'high while it checks your text', loading: 'high while the model loads' }
          $('#cpuCap').textContent = caption[m.phase] || (cpu < 20 ? 'quiet, last 30 s' : 'last 30 s')
        }
        const wasm = m.wasm_bytes != null
        const memory = bytes == null ? null : bytes / (wasm ? 1e6 : 1024 ** 3)
        state.ram.push(memory); state.ram.shift()
        if (memory != null) {
          $('#ramFig').textContent = memory.toFixed(wasm ? 1 : 2)
          $('#ramUnit').textContent = wasm ? 'MB' : 'GB'
          spark($('#ramSpark'), state.ram, Math.max(2, ...state.ram) * 1.1)
          $('#ramCap').textContent = wasm
            ? 'Current WebAssembly allocation, including unused space · chart shows the last 30 s'
            : `of ${Math.round(m.total_bytes / 1024 ** 3)} GB, last 30 s`
        }
        if (!state.masking && m.masking.count) showStats(m.masking, false)
      }
    } catch { /* the status poll says when the app is gone */ }
    setTimeout(pollMetrics, 500)
  }

  // ---------- sheets ----------

  function sheet(button, panel, close) {
    const set = (on) => {
      panel.classList.toggle('open', on)
      button.setAttribute('aria-expanded', on)
      if (on) close.focus()
    }
    button.addEventListener('click', () => set(!panel.classList.contains('open')))
    close.addEventListener('click', () => { set(false); button.focus() })
    return { set, panel, button }
  }
  const sentSheet = sheet($('#openSheet'), $('#sheet'), $('#closeSheet'))
  const modelsSheet = sheet($('#version'), $('#modelsSheet'), $('#closeModels'))
  const setSheet = sentSheet.set
  const openSheet = () => [sentSheet, modelsSheet].find((s) => s.panel.classList.contains('open'))
  // The two sheets live in the panel: whatever hides the panel closes them too.
  const closeSheets = () => { sentSheet.set(false); modelsSheet.set(false) }

  // ---------- the drawer and the panel sheet of smaller windows ----------

  // Each one is a modal dialog only while its window size makes it an overlay: the rest of the
  // page is inert, focus goes to its Close button and back to the button that opened it.
  // landing: where focus goes when a wider window turns the overlay into a column and its Close
  // button disappears.
  const overlays = {
    side: { node: $('#side'), opener: $('#openSide'), close: $('#closeSide'), media: narrow, landing: $('#newChat') },
    panel: { node: $('#panel'), opener: $('#openPanel'), close: $('#closePanel'), media: compact, landing: $('#hMask') },
  }
  let openOverlay = null
  let returnFocus = null
  function setOverlay(name, on, restoreFocus = true, from = overlays[name].opener) {
    const overlay = overlays[name]
    if (on && !overlay.media.matches) return
    if (on && openOverlay && openOverlay !== name) setOverlay(openOverlay, false, false)
    if (!on && openOverlay !== name) return
    openOverlay = on ? name : null
    if (!on && name === 'panel') closeSheets()
    app.classList.toggle(name + '-shown', on)
    overlay.opener.setAttribute('aria-expanded', String(on))
    if (on) {
      overlay.node.setAttribute('role', 'dialog')
      overlay.node.setAttribute('aria-modal', 'true')
    } else {
      overlay.node.removeAttribute('role')
      overlay.node.removeAttribute('aria-modal')
    }
    for (const other of [$('.chat'), ...Object.values(overlays).map((o) => o.node)]) {
      if (other !== overlay.node) other.inert = on
    }
    if (on) {
      returnFocus = from
      overlay.close.focus()
    } else if (restoreFocus) (returnFocus?.isConnected ? returnFocus : overlay.opener).focus()
  }
  for (const [name, overlay] of Object.entries(overlays)) {
    overlay.opener.addEventListener('click', () => setOverlay(name, true))
    overlay.close.addEventListener('click', () => setOverlay(name, false))
    overlay.media.addEventListener('change', () => {
      // The browser may already have moved focus to the body when its control was hidden.
      const focused = document.activeElement === document.body ? lastFocus : document.activeElement
      if (!focused || !overlay.node.contains(focused)) {
        if (overlay.media.matches && name === 'panel') closeSheets()
        else if (!overlay.media.matches) setOverlay(name, false, false)
        return
      }
      if (overlay.media.matches) {
        // The column becomes a closed overlay: its sheets close, and focus goes to the button
        // that opens it again.
        if (name === 'panel') closeSheets()
        overlay.opener.focus()
      } else {
        // The overlay becomes a column and its Close button disappears: focus goes to the column.
        setOverlay(name, false, false)
        if (focused === overlay.close || !focused.checkVisibility()) overlay.landing.focus()
      }
    })
  }
  let lastFocus = null
  addEventListener('focusin', (event) => { lastFocus = event.target })
  $('#scrim').addEventListener('click', () => { if (openOverlay) setOverlay(openOverlay, false) })
  $('#msgs').addEventListener('click', (event) => {
    const button = event.target.closest('.see-masking')
    if (!button) return
    setOverlay('panel', true, true, button)
  })
  // Escape closes the frontmost dialog only: the drawer, else a sheet in the panel, else the panel.
  addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return
    const sheetOpen = openSheet()
    if (openOverlay === 'side') setOverlay('side', false)
    else if (sheetOpen) { sheetOpen.set(false); sheetOpen.button.focus() }
    else if (openOverlay) setOverlay(openOverlay, false)
    else return
    event.stopPropagation()
  }, true)
  narrow.addEventListener('change', () => { if (state.status) applyStatus(state.status); else placeModelCard() })

  // ---------- conversations ----------

  function timeLabel(iso) {
    const date = new Date(iso)
    if (Date.now() - date < 60000) return 'Now'
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }

  async function loadConversations() {
    try {
      const reply = await api('/api/conversations')
      if (!reply.ok) return
      state.conversations = await reply.json()
      renderConversations()
    } catch { /* shown by the status poll */ }
  }

  function renderConversations() {
    const savedIds = new Set(state.conversations.map((item) => item.id))
    const unfinished = [...drafts.keys()].filter((id) => !savedIds.has(id))
      .map((id) => ({ id, title: 'New conversation' }))
    const items = [...unfinished, ...state.conversations]
    $('#hist').replaceChildren(...items.map((item) => {
      const li = el('li')
      const button = el('button')
      button.type = 'button'
      button.append(el('span', '', item.title), el('span', '', item.updated ? timeLabel(item.updated) : 'Draft'))
      if (item.id === state.conversationId) li.setAttribute('aria-current', 'page')
      button.addEventListener('click', () => { setOverlay('side', false, false); openConversation(item.id) })
      li.append(button)
      return li
    }))
    const current = state.conversations.find((item) => item.id === state.conversationId)
    if (current) $('#title').textContent = current.title
  }

  function selectConversation(id, title) {
    state.conversationId = id
    state.turnCount = 0
    textarea.value = drafts.get(id)?.prompt ?? ''
    hintError = false
    renderAttachments()
    $('#msgs').replaceChildren()
    $('#title').textContent = title
    setSheet(false)
    resetPanel('Nothing found yet')
    $('#ledgerEmpty').textContent = 'Values appear here, by type, as they are found.'
    $('#typesEmpty').textContent = 'No message yet.'
    $('#tripFig').textContent = '-'
    renderConversations()
  }

  async function replayConversation(conversation) {
    for (const view of conversation.turns) {
      const turn = new Turn({ instant: true })
      await turn.handle({ event: 'read', conversation_id: conversation.id, sources: view.sources.map((s) => ({ ...s, chars: 0 })) })
      await turn.handle({ event: 'detected', sources: view.sources, found: new Set(view.sources.flatMap((s) => s.segments.filter((g) => 'value' in g).map((g) => g.placeholder))).size, model_calls: null, masking_ms: view.masking_ms })
      const byType = {}
      const seen = new Set()
      for (const source of view.sources) for (const g of source.segments) if ('value' in g && !seen.has(g.placeholder)) { seen.add(g.placeholder); (byType[g.type] ||= {})[g.by] = ((byType[g.type] || {})[g.by] || 0) + 1 }
      await turn.handle({ event: 'masked', texts: [], sent_text: view.sent_text, chars_sent: view.chars_sent, by_type: byType, masking: state.masking, history_turns: view.history_turns, history_dropped: view.history_dropped, history_omitted_unknown: view.history_omitted_unknown })
      await turn.handle({ event: 'sent', chars: view.chars_sent })
      await turn.handle({ event: 'answer', response_id: view.response_id, parts: view.parts, unknown: view.unknown, warning: view.warning, round_trip_s: view.round_trip_s, model: view.model })
    }
  }

  async function openConversation(id) {
    if (state.busy) return
    const opening = Symbol()
    state.opening = opening
    updateComposer()
    try {
      let conversation = { id, title: 'New conversation', turns: [] }
      if (!isLocalDraft(id)) {
        const reply = await api('/api/conversations/' + encodeURIComponent(id))
        if (!reply.ok) throw new Error('Could not open conversation')
        conversation = await reply.json()
      }
      if (state.opening !== opening) return
      selectConversation(conversation.id, conversation.title)
      await replayConversation(conversation)
      loadConversations()
    } catch {
      if (state.opening === opening) setHint('Could not open this conversation. Your draft is still here.', true)
    } finally {
      if (state.opening === opening) {
        state.opening = null
        setAppState()
        updateComposer()
        textarea.focus()
      }
    }
  }

  $('#newChat').addEventListener('click', () => {
    if (state.busy) return
    setOverlay('side', false, false)
    state.opening = null
    selectConversation(newDraftId(), 'New conversation')
    setAppState()
    updateComposer()
    loadConversations()
    textarea.focus()
  })

  refreshStatus()
  pollMetrics()
  loadConversations()
  updateComposer()
})()
