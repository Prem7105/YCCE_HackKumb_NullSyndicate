// One dedicated worker per AudioWorkletNode. Epochs are allocated by that node.
let runtime, model, stream, loading = false, busy = false
async function loadRuntime() {
 return import('./models/ort.wasm.min.mjs')
}
async function infer(samples, state, context) {
 const input = new Float32Array(576)
 input.set(context)
 input.set(samples, 64)
 const tensor = (type, data, dims) => new runtime.Tensor(type, data, dims)
 const feeds = {input:tensor('float32', input, [1,576]),
                sr:tensor('int64', BigInt64Array.of(16000n), []),
                state:tensor('float32', state, [2,1,128])}
 const result = await model.run(feeds)
 const {output, stateN} = result
 if (output?.type !== 'float32' || String(output.dims) !== '1,1' ||
     stateN?.type !== 'float32' || String(stateN.dims) !== '2,1,128' ||
     !stateN.data.every(Number.isFinite)) throw Error('Invalid model output tensors')
 const probability = output.data[0]
 if (!Number.isFinite(probability) || probability < 0 || probability > 1) throw Error('Invalid probability')
 return {probability, state:stateN.data}
}

async function load() {
 runtime = await loadRuntime()
 runtime.env.wasm.numThreads = 1
 runtime.env.wasm.proxy = false
 runtime.env.wasm.wasmPaths = new URL('./models/', self.location.href).href
 model = await runtime.InferenceSession.create(new URL('./models/silero_vad.onnx', self.location.href).href,
                                               {executionProviders:['wasm']})
 try {
  if (String([...model.inputNames].sort()) !== 'input,sr,state' ||
      String([...model.outputNames].sort()) !== 'output,stateN') throw Error('Unexpected model graph')
  await infer(new Float32Array(512), new Float32Array(256), new Float32Array(64))
 } catch (error) {
  const invalid = model
  model = null
  await invalid.release()
  throw error
 }
}

function reply(s, kind, extra) {
 self.postMessage({kind, session:s.session, epoch:s.epoch, ...extra})
}
function fail(s, code, error) {
 if (stream !== s || s.failed) return
 s.failed = true
 s.queue.length = 0
 reply(s, 'vad.error', {code, message:String(error.message || error)})
}
async function initialize() {
 // Keep one waiter during warmup. Resets replace the target stream without
 // retaining every superseded epoch until the model finishes loading.
 if (loading) return
 loading = true
 const start = performance.now()
 try {
  if (!model) await load()
  if (stream.failed) return
  stream.ready = true
  reply(stream, 'vad.ready', {workerInitMs:performance.now()-start})
 } catch (error) { fail(stream, 'initialization', error) }
 finally { loading = false }
}
async function drain() {
 if (busy) return
 busy = true
 try {
  while (stream?.ready && !stream.failed && stream.queue.length) {
   const s = stream, window = s.queue.shift()
   const start = performance.now()
   try {
    const result = await infer(window.samples, s.state, s.context)
    if (s !== stream || s.failed) continue
    s.state = result.state
    s.context.set(window.samples.subarray(448))
    reply(s, 'vad.score', {sequence:window.sequence, startFrame:window.startFrame,
          endFrame:window.endFrame, probability:result.probability, inferenceMs:performance.now()-start,
          workerQueueMs:start-window.queuedAt})
   } catch (error) { fail(s, 'inference', error) }
  }
 } finally { busy = false }
}
self.onmessage = ({data:d}) => {
 if (!d || !Number.isSafeInteger(d.epoch) || d.epoch < 1 ||
     !(typeof d.session === 'string' || d.session === null)) return
 if (d.kind === 'vad.init' || d.kind === 'vad.reset') {
  if (stream && d.epoch <= stream.epoch) return
  stream = {session:d.session, epoch:d.epoch, queue:[], sequence:0, end:null,
            state:new Float32Array(256), context:new Float32Array(64)}
  initialize()
  return
 }
 if (!stream || stream.epoch !== d.epoch || stream.session !== d.session || stream.failed) return
 if (d.kind === 'vad.stop') { stream.failed = true; stream.queue.length = 0; return }
 if (d.kind !== 'vad.window' || !stream.ready) return
 if (!(d.samples instanceof Float32Array) || d.samples.length !== 512 ||
     !Number.isSafeInteger(d.startFrame) || d.startFrame < 0 || d.endFrame !== d.startFrame+512 ||
     d.sequence !== stream.sequence || (stream.end !== null && d.startFrame !== stream.end)) {
  fail(stream, 'discontinuity', 'Invalid or discontinuous audio window')
  return
 }
 if (stream.queue.length >= 4) { fail(stream, 'backlog', 'Inference queue full'); return }
 stream.sequence++
 stream.end = d.endFrame
 d.queuedAt = performance.now()
 stream.queue.push(d)
 drain()
}
