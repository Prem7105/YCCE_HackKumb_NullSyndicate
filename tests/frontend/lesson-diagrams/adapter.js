// Offline fixtures only. Production uses stream_tutor and the existing Visuals queue.
function splitResponse(chunks) {
  let speech = '', suffix = '', started = false
  for (const chunk of chunks) {
    const boundary = started ? 0 : chunk.search(/[|@]/)
    if (boundary < 0) speech += chunk
    else {
      speech += chunk.slice(0,boundary)
      suffix = (suffix+chunk.slice(boundary+Number(!started && chunk[boundary] === '|'))).slice(0,181)
      started = true
    }
  }
  return {speech:speech.trim(),suffix}
}

function simulator(display,clear,freeze,diagnose) {
  let session, turn, last, active, drawn, enabled = true
  const queue = new Map()
  function reset(id,t=0,pause=false) {
    session = id
    turn = t
    last = 0
    active = null
    queue.clear()
    if (pause) freeze()
    else clear()
  }
  function draw(card) {
    if (!enabled || drawn) return false
    try {
      const diagram = LessonDiagrams.parse(card.text)
      display(diagram,diagram ? diagram.caption : card.text)
      drawn = true
      return true
    } catch (err) {
      diagnose(err.message.slice(0,32))
      return false
    }
  }
  function receive(d) {
    if (d.session !== session || !Number.isSafeInteger(d.turn)) return false
    if (d.kind === 'speech_start' && d.turn > turn) {
      reset(session,d.turn,true)
      return true
    }
    if (d.turn !== turn || last === Infinity) return false
    if (d.kind === 'playback.cut' && d.reason === 'provider_failure') {
      reset(session,turn,true)
      last = Infinity
      return true
    }
    const c = d.clause
    if (!Number.isSafeInteger(c) || c < 1) return false
    if (d.kind === 'card' && enabled && typeof d.text === 'string' && d.text.length <= 4096) {
      if (active === c) return draw(d)
      if (c <= last || queue.has(c) || queue.size >= 32) return false
      queue.set(c,d)
      return true
    }
    if (d.kind === 'playback.start' && c > last) {
      active = last = c
      drawn = false
      if (queue.has(c)) draw(queue.get(c))
      for (const key of queue.keys()) if (key <= c) queue.delete(key)
      return true
    }
    if (active !== c) return false
    if (d.kind === 'playback.complete') active = null
    else if (d.kind === 'playback.cut') {
      reset(session,turn,true)
      last = Infinity
    } else return false
    return true
  }
  return {receive,reset,enable(value) { enabled = value; queue.clear(); clear() }}
}
if (typeof module !== 'undefined') module.exports = {splitResponse,simulator}
