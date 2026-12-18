// Blackman-windowed sinc, 7.2 kHz cutoff on the 48 kHz grid.
// Each causal FIR contributes 72 samples. Histories span all frame boundaries.
const taps = Float64Array.from({length:145}, (_, i) => {
  const x = i - 72, w = Math.PI * i / 72
  const sinc = x ? Math.sin(.3*Math.PI*x)/(Math.PI*x) : .3
  return sinc * (.42 - .5*Math.cos(w) + .08*Math.cos(2*w))
})
const sum = taps.reduce((a,b) => a+b)
for (let i=0; i<taps.length; i++) taps[i] /= sum

export class Converter {
  low = new Float32Array(48+160)
  high = new Float32Array(144+480)

  up(input, output) {
    const x = this.low
    x.set(input,48)
    // Polyphase interpolation skips the inserted zeros.
    for (let i=0; i<160; i++) for (let p=0; p<3; p++) {
      let value=0
      for (let k=p,j=i+48; k<taps.length; k+=3) value += taps[k]*x[j--]
      output[3*i+p] = value*3
    }
    x.copyWithin(0,160)
  }
  down(input, output) {
    const x = this.high
    x.set(input,144)
    for (let i=0; i<160; i++) {
      let value=0
      for (let k=0; k<taps.length; k++) value += taps[k]*x[144+3*i-k]
      output[i] = value
    }
    x.copyWithin(0,480)
  }
}
