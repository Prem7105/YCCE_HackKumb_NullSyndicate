import {Converter} from './filter.mjs'

async function asset(name, digest) {
  const response = await fetch('/assets/'+name, {redirect:'error', mode:'same-origin'})
  if (!response.ok) throw Error('missing '+name)
  const bytes = await response.arrayBuffer()
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))
  if (Array.from(hash,b=>b.toString(16).padStart(2,'0')).join('') !== digest)
    throw Error('integrity '+name)
  return bytes
}

async function load() {
  const [js,wasmBinary] = await Promise.all([
    asset('rnnoise.js','83a86f528a0f4d5c61a84be40dac9f15e5d114f24971bd5953f7f21879bc9bdf'),
    asset('rnnoise.wasm','677147b9248aedc0a00de79dc090d1ecead37c08c8bb773a790da16109d2c487')
  ])
  const url = URL.createObjectURL(new Blob([js],{type:'text/javascript'}))
  try { return await (await import(url)).default({wasmBinary}) }
  finally { URL.revokeObjectURL(url) }
}

let id, runtime, state, input, output, sequence=0
const filter = new Converter()
function dispose() {
  if (state) runtime._rnnoise_destroy(state)
  if (input) runtime._free(input)
  if (output) runtime._free(output)
  state = input = output = 0
  close()
}

self.onmessage = async ({data:d}) => {
  const begin = performance.now()
  try {
    if (d.kind === 'init' && !id) {
      id = {session:d.session,epoch:d.epoch}
      runtime = await load()
      state = runtime._rnnoise_create(0)
      input = runtime._malloc(480*4)
      output = runtime._malloc(480*4)
      if (!state || !input || !output) throw Error('allocation')
      postMessage({...id,kind:'ready',bytes:runtime.HEAPF32.byteLength})
      return
    }
    if (!id || d.session !== id.session || d.epoch !== id.epoch) return
    if (d.kind === 'dispose') return dispose()
    if (d.kind !== 'frame' || d.sequence !== sequence++ ||
        !(d.pcm instanceof Float32Array) || d.pcm.length !== 160) throw Error('discontinuity')
    const frame = runtime.HEAPF32.subarray(input/4,input/4+480)
    filter.up(d.pcm,frame)
    for (let i=0; i<480; i++) frame[i] = Math.max(-32768,Math.min(32767,frame[i]*32768))
    runtime._rnnoise_process_frame(state,output,input)
    const result = runtime.HEAPF32.subarray(output/4,output/4+480)
    for (let i=0; i<480; i++) result[i] /= 32768
    filter.down(result,d.pcm)
    if (!d.pcm.every(Number.isFinite)) throw Error('non-finite')
    postMessage({...id,kind:'frame',sequence:d.sequence,pcm:d.pcm,
      bytes:runtime.HEAPF32.byteLength,ms:performance.now()-begin},[d.pcm.buffer])
  } catch (e) {
    postMessage({...id,kind:'error',reason:e.message})
    dispose()
  }
}
