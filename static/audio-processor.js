/**
 * MoodyBlues — AudioWorklet processor for real-time PCM capture.
 *
 * Captures audio from the microphone, downsamples to 16kHz mono,
 * and sends raw PCM (16-bit signed LE) to the main thread.
 * Also performs energy-based VAD (voice activity detection) with
 * EMA smoothing for robust speech boundary detection.
 */

class AudioCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();

    // Resampling state (browser gives 48kHz by default, we need 16kHz)
    this._inputSampleRate = sampleRate; // global from AudioWorkletGlobalScope
    this._outputSampleRate = 16000;
    this._resampleRatio = this._outputSampleRate / this._inputSampleRate;

    // AudioWorklet calls process() once per render quantum (128 frames).
    // At 48 kHz that's 375 calls/sec; at 44.1 kHz → 344 calls/sec.
    const blocksPerSecond = this._inputSampleRate / 128;

    // VAD configuration
    this._speechThreshold = 0.008;  // smoothed-RMS threshold for speech
    this._silenceTimeout = Math.ceil(blocksPerSecond * 1.5); // 1.5 s of silence before speech_end
    this._speechMinBlocks = Math.ceil(blocksPerSecond * 0.05); // ignore bursts < 50ms

    // VAD runtime state
    this._speechStarted = false;
    this._silenceFrames = 0;
    this._speechFrames = 0;       // how many voiced blocks in current segment
    this._smoothedRMS = 0;
    this._smoothingAlpha = 0.15;  // EMA factor (lower = smoother, less twitchy)
  }

  process(inputs, outputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channelData = input[0]; // mono (first channel)

    // Calculate RMS energy for this block
    let sum = 0;
    for (let i = 0; i < channelData.length; i++) {
      sum += channelData[i] * channelData[i];
    }
    const instantRMS = Math.sqrt(sum / channelData.length);

    // Exponential moving average for smoothing
    this._smoothedRMS =
      this._smoothingAlpha * instantRMS +
      (1 - this._smoothingAlpha) * this._smoothedRMS;

    // VAD logic using smoothed energy
    if (this._smoothedRMS > this._speechThreshold) {
      this._silenceFrames = 0;
      this._speechFrames++;

      if (!this._speechStarted && this._speechFrames >= this._speechMinBlocks) {
        this._speechStarted = true;
        this.port.postMessage({ type: "vad", event: "speech_start" });
      }
    } else if (this._speechStarted) {
      this._silenceFrames++;
      if (this._silenceFrames >= this._silenceTimeout) {
        this._speechStarted = false;
        this._silenceFrames = 0;
        this._speechFrames = 0;
        this.port.postMessage({ type: "vad", event: "speech_end" });
      }
    } else {
      // Not in speech, reset counters
      this._speechFrames = 0;
    }

    // Downsample to 16kHz
    const outputLength = Math.floor(channelData.length * this._resampleRatio);
    const pcm16 = new Int16Array(outputLength);

    for (let i = 0; i < outputLength; i++) {
      // Linear interpolation for resampling
      const srcIndex = i / this._resampleRatio;
      const srcIndexFloor = Math.floor(srcIndex);
      const srcIndexCeil = Math.min(srcIndexFloor + 1, channelData.length - 1);
      const frac = srcIndex - srcIndexFloor;

      const sample =
        channelData[srcIndexFloor] * (1 - frac) +
        channelData[srcIndexCeil] * frac;

      // Convert float32 [-1, 1] to int16 [-32768, 32767]
      pcm16[i] = Math.max(-32768, Math.min(32767, Math.round(sample * 32767)));
    }

    // Send PCM bytes to main thread
    this.port.postMessage(
      { type: "audio", buffer: pcm16.buffer },
      [pcm16.buffer] // transfer ownership for zero-copy
    );

    return true; // keep processor alive
  }
}

registerProcessor("audio-capture-processor", AudioCaptureProcessor);
