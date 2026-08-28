/**
 * Stateful 16 kHz PCM capture with VAD.
 * Emits fixed 20 ms (320 sample) audio frames.
 */
class AudioCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.inputPerOutput = sampleRate / 16000
    this.pendingInput = new Float32Array(0)
    this.inputPosition = 0
    this.pendingPcm = []

    const blocksPerSecond = sampleRate / 128
    this.speechThreshold = 0.008
    this.silenceTimeout = Math.ceil(blocksPerSecond * 1.5)
    this.speechMinimum = Math.ceil(blocksPerSecond * 0.05)
    this.speechStarted = false
    this.silenceFrames = 0
    this.speechFrames = 0
    this.smoothedRms = 0
  }

  updateVad(input) {
    let sum = 0
    for (const sample of input) sum += sample * sample
    const rms = Math.sqrt(sum / input.length)
    this.smoothedRms = 0.15 * rms + 0.85 * this.smoothedRms

    if (this.smoothedRms > this.speechThreshold) {
      this.silenceFrames = 0
      this.speechFrames += 1
      if (!this.speechStarted && this.speechFrames >= this.speechMinimum) {
        this.speechStarted = true
        this.port.postMessage({ type: 'vad', event: 'speech_start' })
      }
    } else if (this.speechStarted) {
      this.silenceFrames += 1
      if (this.silenceFrames >= this.silenceTimeout) {
        this.speechStarted = false
        this.silenceFrames = 0
        this.speechFrames = 0
        this.port.postMessage({ type: 'vad', event: 'speech_end' })
      }
    } else {
      this.speechFrames = 0
    }
  }

  resample(input) {
    const samples = new Float32Array(this.pendingInput.length + input.length)
    samples.set(this.pendingInput)
    samples.set(input, this.pendingInput.length)

    while (this.inputPosition + 1 < samples.length) {
      const lower = Math.floor(this.inputPosition)
      const fraction = this.inputPosition - lower
      const value =
        samples[lower] * (1 - fraction) + samples[lower + 1] * fraction
      this.pendingPcm.push(
        Math.max(-32768, Math.min(32767, Math.round(value * 32767))),
      )
      this.inputPosition += this.inputPerOutput
    }

    const consumed = Math.min(
      Math.floor(this.inputPosition),
      samples.length - 1,
    )
    this.pendingInput = samples.slice(consumed)
    this.inputPosition -= consumed

    while (this.pendingPcm.length >= 320) {
      const frame = Int16Array.from(this.pendingPcm.splice(0, 320))
      this.port.postMessage({ type: 'audio', buffer: frame.buffer }, [
        frame.buffer,
      ])
    }
  }

  process(inputs) {
    const input = inputs[0]?.[0]
    if (!input?.length) return true
    this.updateVad(input)
    this.resample(input)
    return true
  }
}

registerProcessor('audio-capture-processor', AudioCaptureProcessor)
