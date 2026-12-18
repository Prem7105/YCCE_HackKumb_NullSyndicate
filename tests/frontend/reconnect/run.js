'use strict'
// Reconnection regression suite. Real headless Chromium with a fake microphone, the real
// AudioWorklet/VAD worker and main.js, against a local WebSocket fixture that can drop,
// refuse or reject connections. No provider, no API key, no physical microphone.
//
//   node tests/frontend/reconnect/run.js "<chrome path>"
//   node tests/frontend/reconnect/run.js "<chrome path>" --only 1,2,10
//   node tests/frontend/reconnect/run.js "<chrome path>" --stress 30
const assert = require('node:assert/strict')
const crypto = require('node:crypto')
const fs = require('node:fs')
const http = require('node:http')
const os = require('node:os')
const path = require('node:path')
const { spawn, spawnSync } = require('node:child_process')

const args = process.argv.slice(2)
const chrome = args.find((a, i) => !a.startsWith('--') && !/^\d/.test(a) && !['--only', '--stress', '--root'].includes(args[i - 1])) || process.env.CHROME_BIN ||
  (process.platform === 'win32' ? 'C:/Program Files/Google/Chrome/Application/chrome.exe' : 'chromium')
const flag = name => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : null }
const only = flag('--only')?.split(',').map(Number)
const stress = Number(flag('--stress') || 0)
const root = path.resolve(flag('--root') || path.join(__dirname, '../../../static'))
const sleep = ms => new Promise(r => setTimeout(r, ms))

// ---------- Local fixture: static files plus a minimal RFC 6455 /voice endpoint ----------
const types = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript',
  '.wasm': 'application/wasm', '.json': 'application/json', '.webp': 'image/webp', '.onnx': 'application/octet-stream' }
const net = { down: false, hang: false, mode: 'normal', sockets: new Set(), accepted: 0, refused: 0, sent: [] }
const server = http.createServer((req, res) => {
  let file
  try {
    const name = decodeURIComponent(new URL(req.url, 'http://localhost').pathname)
    file = path.resolve(root, name === '/' ? 'index.html' : '.' + name)
    if (!file.startsWith(root + path.sep) || !fs.statSync(file).isFile()) throw Error()
  } catch { res.writeHead(404).end(); return }
  res.setHeader('Content-Type', types[path.extname(file)] || 'application/octet-stream')
  fs.createReadStream(file).pipe(res)
})
function frame(opcode, payload) {
  const body = Buffer.isBuffer(payload) ? payload : Buffer.from(payload)
  const head = body.length < 126 ? Buffer.from([0x80 | opcode, body.length])
    : body.length < 65536 ? Buffer.from([0x80 | opcode, 126, body.length >> 8, body.length & 255])
      : Buffer.concat([Buffer.from([0x80 | opcode, 127, 0, 0, 0, 0]), Buffer.from([body.length >>> 24, (body.length >> 16) & 255, (body.length >> 8) & 255, body.length & 255])])
  return Buffer.concat([head, body])
}
const sendJson = (sock, data) => { if (!sock.destroyed) sock.write(frame(1, JSON.stringify(data))) }
const closeFrame = code => frame(8, Buffer.from([code >> 8, code & 255]))
server.on('upgrade', (req, sock) => {
  if (net.down || !req.url.startsWith('/voice')) { net.refused++; sock.destroy(); return }
  // An unanswered upgrade keeps the browser socket CONNECTING, like a stalled network path.
  if (net.hang) { net.sockets.add(sock); sock.on('close', () => net.sockets.delete(sock)); sock.on('error', () => {}); return }
  const accept = crypto.createHash('sha1').update(req.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64')
  sock.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + '\r\n\r\n')
  net.accepted++
  net.sockets.add(sock)
  sock.on('close', () => net.sockets.delete(sock))
  sock.on('error', () => {})
  sock.session = crypto.randomBytes(16).toString('hex')
  sock.revision = 0
  let buffer = Buffer.alloc(0)
  sock.on('data', chunk => {
    buffer = Buffer.concat([buffer, chunk])
    while (buffer.length >= 2) {
      const opcode = buffer[0] & 15, masked = buffer[1] & 128
      let length = buffer[1] & 127, offset = 2
      if (length === 126) { if (buffer.length < 4) return; length = buffer.readUInt16BE(2); offset = 4 }
      else if (length === 127) { if (buffer.length < 10) return; length = Number(buffer.readBigUInt64BE(2)); offset = 10 }
      const mask = masked ? buffer.subarray(offset, offset + 4) : null
      offset += masked ? 4 : 0
      if (buffer.length < offset + length) return
      const data = Buffer.from(buffer.subarray(offset, offset + length))
      if (mask) for (let i = 0; i < data.length; i++) data[i] ^= mask[i & 3]
      buffer = buffer.subarray(offset + length)
      if (opcode === 8) { if (!sock.destroyed) { sock.write(closeFrame(1000)); sock.end() } return }
      if (opcode !== 1) continue
      let message; try { message = JSON.parse(data.toString()) } catch { continue }
      net.sent.push(message.event)
      // Answer snapshots the way the server does: authoritative mode for this fresh session.
      if (message.event === 'snapshot') sendJson(sock, { kind: 'snapshot', session: sock.session,
        state: { session: sock.session, turn: 0, revision: ++sock.revision, mode: sock.mode || 'tutor' } })
    }
  })
  if (net.mode === 'auth') {
    sendJson(sock, { kind: 'error', code: 'missing_credentials', text: 'Set SARVAM_API_KEY and restart.', fatal: true })
    setTimeout(() => { if (!sock.destroyed) { sock.write(closeFrame(1011)); sock.end() } }, 50)
  } else if (net.mode === 'policy') {
    setTimeout(() => { if (!sock.destroyed) { sock.write(closeFrame(1008)); sock.end() } }, 50)
  } else sendJson(sock, { kind: 'ready', session: sock.session, features: { modes: true, hints: true } })
})
const latest = () => [...net.sockets].at(-1)
const drop = () => { for (const sock of net.sockets) sock.destroy() }

// ---------- Chromium over the DevTools protocol ----------
async function until(fn, ms, label) {
  const end = Date.now() + ms
  let last
  do { last = await fn(); if (last) return last; await sleep(100) } while (Date.now() < end)
  throw Error('Timed out after ' + ms + ' ms: ' + label)
}
function devtools(url) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(url), pending = new Map(), errors = []; let seq = 0
    socket.onopen = () => resolve({
      errors,
      send(method, params = {}) { return new Promise((yes, no) => { const id = ++seq; pending.set(id, { yes, no }); socket.send(JSON.stringify({ id, method, params })) }) },
      close() { socket.close() }
    })
    socket.onmessage = event => {
      const m = JSON.parse(event.data)
      if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.no(Error(m.error.message)) : p.yes(m.result) }
      else if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
    }
    socket.onerror = reject
  })
}
// Test-only accounting of browser resources, installed before the application scripts run.
const instrument = `(() => {
  const qa = window.__qa = {ws:[],ctx:[],streams:[],workers:[]}
  const WS = WebSocket
  window.WebSocket = class extends WS { constructor(...a) { super(...a); qa.ws.push(this) } }
  const AC = AudioContext
  window.AudioContext = class extends AC { constructor(...a) { super(...a); qa.ctx.push(this) } }
  const media = navigator.mediaDevices, gum = media.getUserMedia.bind(media)
  media.getUserMedia = async constraints => { const stream = await gum(constraints); qa.streams.push(stream); return stream }
  const W = Worker
  window.Worker = class extends W { constructor(...a) { super(...a); this.alive = true; qa.workers.push(this) } terminate() { this.alive = false; super.terminate() } }
})()`
const RESOURCES = `({openWs:__qa.ws.filter(w=>w.readyState<2).length,wsTotal:__qa.ws.length,
  liveCtx:__qa.ctx.filter(c=>c.state!=='closed').length,
  liveTracks:__qa.streams.flatMap(s=>s.getTracks()).filter(t=>t.readyState==='live').length,
  workers:__qa.workers.filter(w=>w.alive).length,timer:reconnectTimer!=null,attempts,recovery:!!recovery,
  current:!!current,ready:!!current?.ready,session:current?.id||null,
  detached:__qa.ws.slice(0,-1).every(w=>w.onmessage===null&&w.onclose===null)})`
const UI = `({status:el('status').textContent,activity:el('activity').textContent,notice:el('notice').textContent,
  go:el('go').hidden?null:el('go').textContent,stop:!el('stop').hidden,mute:el('mute').hidden?null:el('mute').textContent,
  pressed:el('mute').getAttribute('aria-pressed'),mode:el('mode').value,modeStatus:el('modeStatus').textContent,voice:document.body.dataset.voice})`

async function main() {
  assert.equal(spawnSync(chrome, ['--version'], { encoding: 'utf8' }).status, 0, 'Chrome unavailable: ' + chrome)
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
  const url = 'http://127.0.0.1:' + server.address().port + '/'
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'aaroh-reconnect-'))
  const child = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--use-fake-device-for-media-stream',
    '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required', 'about:blank'], { stdio: 'ignore' })
  const results = [], timings = {}
  let cdp
  try {
    const port = await until(() => { const f = path.join(profile, 'DevToolsActivePort'); return fs.existsSync(f) && fs.readFileSync(f, 'utf8').split('\n')[0] }, 15000, 'DevTools port')
    const target = await until(async () => (await (await fetch('http://127.0.0.1:' + port + '/json/list')).json()).find(t => t.type === 'page'), 10000, 'page target')
    cdp = await devtools(target.webSocketDebuggerUrl)
    for (const m of ['Page', 'Runtime']) await cdp.send(m + '.enable')
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: instrument })
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1366, height: 768, deviceScaleFactor: 1, mobile: false })
    const ev = async expression => {
      const r = await cdp.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true, userGesture: true })
      if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text)
      return r.result.value
    }
    const ui = () => ev(UI), res = () => ev(RESOURCES)
    const fresh = async () => {
      net.down = false; net.hang = false; net.mode = 'normal'; drop(); net.sent = []
      await cdp.send('Page.navigate', { url })
      await until(() => ev('document.readyState==="complete" && typeof el==="function" && typeof Classroom==="object"').catch(() => false), 10000, 'page load')
    }
    let lastUi
    const live = async (label = 'live session') => until(async () => { const u = lastUi = await ui(); return u.status === 'Live' || u.status === 'Muted' ? u : null }, 15000, label).catch(e => { throw Error(e.message + ' ' + JSON.stringify(lastUi) + ' ' + JSON.stringify(cdp.errors.slice(-3)) + ' accepted=' + net.accepted) })
    const begin = async () => { await fresh(); await ev(`el('go').click();true`); await live('initial session'); await sleep(300) }
    const restored = async ms => until(async () => { const u = await ui(); return (u.status === 'Live' || u.status === 'Muted') && /Connection restored/.test(u.activity) ? u : null }, ms, 'restored session')
    // Healthy single-session state: one socket, one context, one microphone track, nothing pending.
    const healthy = async label => {
      await sleep(800)
      const r = await res(), s = net.sockets.size
      assert.equal(r.openWs, 1, label + ': open sockets ' + JSON.stringify(r))
      assert.equal(s, 1, label + ': server connections ' + s)
      assert.equal(r.liveCtx, 1, label + ': live AudioContexts ' + JSON.stringify(r))
      assert.equal(r.liveTracks, 1, label + ': live microphone tracks ' + JSON.stringify(r))
      assert(r.workers <= 1, label + ': VAD workers ' + r.workers)
      assert.equal(r.timer, false, label + ': stale reconnect timer')
      assert(r.ready && r.detached, label + ': session not ready or old socket handlers attached ' + JSON.stringify(r))
      return r
    }
    async function outage(seconds, label, onRestore = null) {
      const before = await res()
      net.down = true; const t0 = Date.now(); drop()
      await sleep(seconds * 1000); net.down = false
      const u = await restored(seconds * 1000 + 20000)
      const ms = Date.now() - t0
      const restoredSnap = onRestore ? await onRestore(before) : null
      ;(timings[label] ||= []).push(ms)
      const after = await healthy(label)
      assert.notEqual(after.session, before.session, label + ': expected a fresh server session')
      assert.match(u.notice, /notes preserved · new session/, label + ': fresh session not identified')
      return { ms, u, after, restoredSnap, before }
    }
    async function scenario(n, name, fn) {
      if (only && !only.includes(n)) return
      try { const note = await fn(); results.push({ n, name, ok: true, note }); console.log('PASS ' + n + ' ' + name + (note ? ' — ' + note : '')) }
      catch (e) { results.push({ n, name, ok: false, note: String(e.message || e).slice(0, 400) }); console.log('FAIL ' + n + ' ' + name + ' — ' + String(e.message || e).slice(0, 400)) }
    }

    if (stress) {
      await begin()
      let ok = 0, failed = 0
      for (let i = 1; i <= stress; i++) {
        try { await outage(1, 'stress'); ok++ } catch (e) { failed++; console.log('cycle ' + i + ' failed: ' + e.message.slice(0, 200)); await begin() }
        // Stay connected past the 10 s stability window so attempts reset, as in normal use.
        await sleep(10500)
      }
      const r = await res(), t = timings.stress || []
      console.log(JSON.stringify({ cycles: stress, recovered: ok, failed, finalResources: r, serverConnections: net.sockets.size,
        recoveryMs: { min: Math.min(...t), median: t.slice().sort((a, b) => a - b)[t.length >> 1], max: Math.max(...t) }, errors: cdp.errors }))
      process.exitCode = failed ? 1 : 0
      return
    }

    await scenario(1, 'network loss 2 s', async () => { await begin(); return (await outage(2, 'loss-2s')).ms + ' ms to recover' })
    await scenario(2, 'network loss 5 s', async () => { await begin(); return (await outage(5, 'loss-5s')).ms + ' ms to recover' })
    await scenario(3, 'network loss 15 s', async () => { await begin(); return (await outage(15, 'loss-15s')).ms + ' ms to recover' })
    await scenario(4, 'network loss during tutor playback', async () => {
      await begin()
      const sock = latest(), audio = Buffer.from(new Int16Array(1600).map((_, i) => Math.round(8000 * Math.sin(i / 8))).buffer).toString('base64')
      for (let i = 0; i < 6; i++) sendJson(sock, { kind: 'pcm', session: sock.session, turn: 0, clause: 1, audio })
      await sleep(150)
      const { ms } = await outage(2, 'loss-playback')
      return ms + ' ms; new worklet, old socket detached'
    })
    await scenario(5, 'network loss during student speech', async () => {
      await begin()
      const old = await ev(`(() => { const t = current.turn + 1; worklet(current,{kind:'speech_start',session:current.id,turn:t,frame:16000,offset:0}); return { id: current.id, turn: current.turn, speechActive: !!current.speechActive } })()`)
      assert(old.speechActive === true, 'speech not active before outage')
      const { ms, after, restoredSnap } = await outage(2, 'loss-speech', () =>
        ev(`({ id: current.id, turn: current.turn, speechActive: !!current.speechActive })`)
      )
      assert.notEqual(restoredSnap.id, old.id, 'session did not reset on reconnect')
      assert.equal(restoredSnap.turn, 0, 'turn count leaked into restored session: ' + JSON.stringify(restoredSnap))
      assert.equal(restoredSnap.speechActive, false, 'speech state leaked into restored session: ' + JSON.stringify(restoredSnap))
      // Verify stale speech from the old session cannot mutate the restored session even after settle.
      await ev(`worklet(current,{kind:'speech_start',session:${JSON.stringify(old.id)},turn:${old.turn + 5},frame:32000,offset:0});true`)
      const stateAfterStale = await ev(`({ id: current.id, turn: current.turn, speechActive: !!current.speechActive, events: (window.HUD?.snapshot?.().events || []).filter(e => e.kind === 'vad.speech_start').map(e => ({ session: e.session, turn: e.turn })) })`)
      assert.equal(stateAfterStale.id, after.session)
      assert(stateAfterStale.turn < old.turn + 5, 'stale old-session speech_start mutated active turn: ' + JSON.stringify(stateAfterStale))
      for (const e of stateAfterStale.events) assert.equal(e.session, after.session, 'stale speech event recorded in new HUD')
      return ms + ' ms (turn=0, speechActive=false at restore)'
    })
    await scenario(6, 'network loss while muted', async () => {
      await begin()
      await ev(`el('mute').click();true`)
      assert.equal((await ui()).status, 'Muted')
      const { u } = await outage(2, 'loss-muted')
      assert.equal(u.status, 'Muted'); assert.equal(u.mute, 'Unmute mic'); assert.equal(u.pressed, 'true')
      assert.equal(await ev('current.stream.getAudioTracks()[0].enabled'), false, 'new microphone track unmuted')
      return 'mute preference preserved'
    })
    await scenario(7, 'network loss during viva', async () => {
      await begin()
      const sock = latest()
      sendJson(sock, { kind: 'transcript.final', session: sock.session, turn: 0, text: 'NOTE-MARKER-VIVA resistance question' })
      sock.mode = 'viva'
      sendJson(sock, { kind: 'mode', session: sock.session, value: 'viva' })
      await until(async () => (await ui()).mode === 'viva', 3000, 'viva mode')
      const { u } = await outage(2, 'loss-viva')
      await until(async () => (await ui()).mode === 'tutor', 3000, 'fresh session mode from snapshot')
      assert.doesNotMatch((await ui()).modeStatus, /Viva active/, 'viva claimed after a fresh session')
      await ev(`el('notes').click();true`); await sleep(300)
      const notes = await ev(`el('markdown').textContent`)
      await ev(`el('preview').close();true`)
      assert.match(notes, /NOTE-MARKER-VIVA/, 'previous notes lost')
      return 'notes preserved; mode reset to the server-confirmed tutor mode'
    })
    await scenario(8, 'repeated disconnect and recovery cycles', async () => {
      await begin()
      const t = []
      for (let i = 0; i < 3; i++) { t.push((await outage(1, 'repeated')).ms); await sleep(10500) }
      const r = await res()
      // Each cycle may spend failed attempts while the link is still down; only one socket may stay open.
      assert.equal(r.openWs, 1, 'open sockets ' + r.openWs)
      assert(r.wsTotal <= 1 + 3 * 5, 'more attempts than the five-per-outage budget: ' + r.wsTotal)
      return 'recoveries ' + t.join(', ') + ' ms; ' + r.wsTotal + ' sockets created, 1 open'
    })
    await scenario(9, 'manual End during reconnect', async () => {
      await begin()
      net.down = true; drop()
      await until(async () => /Reconnecting/.test((await ui()).status), 5000, 'reconnecting state')
      await ev(`el('stop').click();true`)
      const total = (await res()).wsTotal
      net.down = false
      await sleep(5000)
      const r = await res(), u = await ui()
      assert.equal(r.wsTotal, total, 'reconnect continued after End')
      assert.equal(u.status, 'Offline'); assert.equal(u.go, 'Start live session'); assert.equal(r.timer, false)
      assert.equal(r.liveCtx + r.liveTracks + r.openWs, 0, 'resources left after End ' + JSON.stringify(r))
      // End while an attempt is mid-start.
      await begin()
      net.hang = true; drop()
      await until(async () => /Opening fresh session/.test((await ui()).activity), 5000, 'attempt in progress')
      await ev(`el('stop').click();true`)
      net.hang = false; drop(); await sleep(4000)
      const r2 = await res()
      assert.equal((await ui()).status, 'Offline'); assert.equal(r2.timer, false)
      assert.equal(r2.liveCtx + r2.liveTracks + r2.openWs, 0, 'resources left after mid-start End ' + JSON.stringify(r2))
      return 'no further attempts; nothing left open'
    })
    await scenario(10, 'stale AudioContext callback after reconnect scheduling', async () => {
      await begin()
      net.down = true; drop()
      await until(async () => /Reconnecting/.test((await ui()).status), 5000, 'reconnecting')
      await until(() => ev(`__qa.ctx[0].state==='closed'`), 3000, 'old AudioContext closed (its statechange fires)')
      await sleep(50)
      const r = await res()
      assert(r.timer || r.current, 'stale AudioContext callback cancelled the scheduled reconnect ' + JSON.stringify(r))
      assert(r.attempts >= 1 && r.recovery, 'stale callback reset recovery state ' + JSON.stringify(r))
      net.down = false
      await restored(15000); await healthy('after stale callback')
      return 'reconnect survived the old context closing'
    })
    await scenario(11, 'stale callbacks after a newer session is active', async () => {
      await begin()
      await outage(1, 'pre-stale')
      const before = await res()
      await ev(`(()=>{__qa.ctx[0].onstatechange?.();__qa.streams[0].getAudioTracks()[0].onended?.();return true})()`)
      await sleep(500)
      const after = await res(), u = await ui()
      assert.equal(after.session, before.session, 'old session callback replaced the current session')
      assert(after.ready && /Live|Muted/.test(u.status), 'current session closed by stale callback ' + JSON.stringify(u))
      assert.equal(after.attempts, before.attempts); assert.equal(after.openWs, 1)
      return 'old onstatechange and track onended ignored'
    })
    await scenario(12, 'five failed reconnect attempts', async () => {
      await begin()
      const total = (await res()).wsTotal
      net.down = true; const t0 = Date.now(); drop()
      const u = await until(async () => { const v = await ui(); return v.status === 'Failed' ? v : null }, 45000, 'Failed state')
      timings.failed = [Date.now() - t0]
      await sleep(3000)
      const r = await res()
      assert.equal(r.wsTotal - total, 5, 'expected exactly five reconnect sockets, got ' + (r.wsTotal - total))
      assert.match(u.activity, /Unable to reconnect after five attempts/)
      assert.equal(u.go, 'Retry connection'); assert(u.stop, 'End not offered after failure')
      assert.equal(r.timer, false); assert.equal(r.liveCtx + r.liveTracks + r.openWs, 0, 'resources left after failure ' + JSON.stringify(r))
      return 'Failed after ' + timings.failed[0] + ' ms and 5 attempts'
    })
    await scenario(14, 'manual restart after exhausted retries', async () => {
      if (!only || !only.includes(12)) {
        await begin(); net.down = true; drop()
        await until(async () => (await ui()).status === 'Failed', 45000, 'Failed state')
      }
      const sock = latest()
      net.down = false
      await ev(`el('go').click();true`)
      const u = await restored(15000)
      await healthy('manual restart')
      assert.match(u.notice, /notes preserved/)
      return 'Retry connection recovered a fresh session'
    })
    await scenario(13, 'authentication and policy rejection do not retry', async () => {
      await fresh(); net.mode = 'auth'
      await ev(`el('go').click();true`); await sleep(4000)
      let u = await ui(), r = await res()
      assert.equal(u.status, 'Offline'); assert.match(u.activity, /SARVAM_API_KEY/); assert.equal(r.wsTotal, 1, 'auth rejection retried')
      await fresh(); net.mode = 'policy'
      await ev(`el('go').click();true`); await sleep(4000)
      u = await ui(); r = await res()
      assert.equal(u.status, 'Offline'); assert.match(u.activity, /Connection closed/); assert.equal(r.wsTotal, 1, 'policy rejection retried')
      await fresh()
      await ev(`el('go').click();true`); await live()
      const sock = latest(); sock.write(closeFrame(1008)); sock.end(); await sleep(3000)
      u = await ui(); r = await res()
      assert.equal(u.status, 'Offline'); assert.equal(r.wsTotal, 1, 'policy close after ready retried')
      return 'missing credentials, policy before and after ready: one socket each'
    })
    await scenario(15, 'rapid Start/End operations', async () => {
      await fresh()
      for (let i = 0; i < 10; i++) { await ev(`el('go').click();true`); await sleep(i * 17 % 160); await ev(`el('stop').click();true`) }
      await sleep(1500)
      let r = await res()
      assert.equal(r.liveCtx + r.liveTracks + r.openWs, 0, 'resources left after rapid toggles ' + JSON.stringify(r))
      await ev(`el('go').click();true`); await live('final start')
      await healthy('after rapid toggles')
      return 'one session, no orphaned sockets, contexts or tracks'
    })
  } finally {
    cdp?.close(); child.kill(); server.close()
    for (const sock of net.sockets) sock.destroy()
    try { fs.rmSync(profile, { recursive: true, force: true }) } catch {}
  }
  if (!stress) {
    const failed = results.filter(r => !r.ok)
    console.log('Reconnect summary: ' + JSON.stringify({ pass: results.length - failed.length, fail: failed.length, timingsMs: timings }))
    process.exitCode = failed.length ? 1 : 0
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
