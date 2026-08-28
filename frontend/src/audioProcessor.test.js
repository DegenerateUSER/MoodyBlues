import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import vm from 'node:vm'
import { describe, expect, it } from 'vitest'

function processorAt(sampleRate) {
  let Processor
  class Worklet {
    constructor() {
      this.port = { postMessage: () => {} }
    }
  }
  const context = {
    AudioWorkletProcessor: Worklet,
    Float32Array,
    Int16Array,
    Math,
    sampleRate,
    registerProcessor(name, implementation) {
      expect(name).toBe('audio-capture-processor')
      Processor = implementation
    },
  }
  const source = readFileSync(
    resolve(globalThis.process.cwd(), '../static/audio-processor.js'),
    'utf8',
  )
  vm.runInNewContext(source, context)
  return new Processor()
}

describe('audio worklet resampling', () => {
  it('emits exact 20 ms frames totaling 16 kHz for one second at 48 kHz', () => {
    const processor = processorAt(48_000)
    const frames = []
    processor.port.postMessage = (message) => {
      if (message.type === 'audio') frames.push(new Int16Array(message.buffer))
    }
    for (let block = 0; block < 375; block += 1) {
      processor.process([[new Float32Array(128)]])
    }
    expect(frames.every((frame) => frame.length === 320)).toBe(true)
    expect(frames.reduce((total, frame) => total + frame.length, 0)).toBe(16_000)
  })
})
