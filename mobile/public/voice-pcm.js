// Loaded by the browser's audio rendering thread. The output stays silent.
class VoicePCM extends AudioWorkletProcessor {
  process(inputs) {
    const mono = inputs[0]?.[0];
    if (mono?.length) {
      const samples = new Int16Array(mono.length);
      for (let i = 0; i < mono.length; i++) {
        samples[i] = Math.max(-32768, Math.min(32767, Math.round(mono[i] * 32768)));
      }
      this.port.postMessage(samples.buffer, [samples.buffer]);
    }
    return true;
  }
}

registerProcessor('voice-pcm', VoicePCM);
