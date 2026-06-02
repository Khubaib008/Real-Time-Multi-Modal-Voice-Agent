/**
 * AudioCapture – captures microphone input, resamples to 16 kHz / 16-bit /
 * mono, and streams raw PCM chunks via a ScriptProcessor node.
 */

export type AudioChunkHandler = (pcmBytes: ArrayBuffer) => void;

export class AudioCapture {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private stream: MediaStream | null = null;
  private _capturing = false;
  private chunkHandler: AudioChunkHandler | null = null;

  get isCapturing(): boolean {
    return this._capturing;
  }

  /* ------------------------------------------------------------------ */
  /*  Lifecycle                                                          */
  /* ------------------------------------------------------------------ */

  async start(onChunk?: AudioChunkHandler): Promise<void> {
    if (this._capturing) return;
    this.chunkHandler = onChunk ?? null;

    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
        sampleRate: 16000,
      },
    });

    this.ctx = new AudioContext({ sampleRate: 16000 });

    // Browsers suspend AudioContext until user interaction (click/keypress).
    // Resume it to ensure the ScriptProcessor produces audio data.
    if (this.ctx.state === "suspended") {
      await this.ctx.resume();
    }

    this.source = this.ctx.createMediaStreamSource(this.stream);

    // ScriptProcessor is deprecated but still the most compatible way to
    // get raw PCM in a cross-browser fashion.  AudioWorklet is the modern
    // alternative but requires a separate JS file.
    this.processor = this.ctx.createScriptProcessor(4096, 1, 1);

    this.processor.onaudioprocess = (evt: AudioProcessingEvent) => {
      const input = evt.inputBuffer.getChannelData(0);
      const pcm = this.floatToInt16(input);
      this.chunkHandler?.(pcm.buffer as ArrayBuffer);
    };

    this.source.connect(this.processor);
    this.processor.connect(this.ctx.destination);
    this._capturing = true;
  }

  stop(): void {
    if (!this._capturing) return;
    this._capturing = false;

    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());

    if (this.ctx && this.ctx.state !== "closed") {
      this.ctx.close().catch(() => {});
    }

    this.processor = null;
    this.source = null;
    this.stream = null;
    this.ctx = null;
    this.chunkHandler = null;
  }

  /* ------------------------------------------------------------------ */
  /*  Helpers                                                            */
  /* ------------------------------------------------------------------ */

  /**
   * Convert Float32 audio samples (−1…+1) to 16-bit signed integer PCM.
   */
  private floatToInt16(samples: Float32Array): Int16Array {
    const buf = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      buf[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return buf;
  }

  /* ------------------------------------------------------------------ */
  /*  Recording to WAV (for replay save)                                */
  /* ------------------------------------------------------------------ */

  /**
   * Capture audio until `stop()` is called, return raw PCM bytes.
   * Useful for the replay save / upload feature.
   */
  static buildWav(
    pcmChunks: Int16Array[],
    sampleRate: number = 16000,
  ): Blob {
    const totalLen = pcmChunks.reduce((s, c) => s + c.length, 0);
    const pcm = new Int16Array(totalLen);
    let offset = 0;
    for (const chunk of pcmChunks) {
      pcm.set(chunk, offset);
      offset += chunk.length;
    }

    const dataLen = pcm.byteLength;
    const headerLen = 44;
    const buf = new ArrayBuffer(headerLen + dataLen);
    const view = new DataView(buf);

    // RIFF header
    writeStr(view, 0, "RIFF");
    view.setUint32(4, 36 + dataLen, true);
    writeStr(view, 8, "WAVE");
    // fmt chunk
    writeStr(view, 12, "fmt ");
    view.setUint32(16, 16, true); // chunk size
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true); // byte rate
    view.setUint16(32, 2, true); // block align
    view.setUint16(34, 16, true); // bits per sample
    // data chunk
    writeStr(view, 36, "data");
    view.setUint32(40, dataLen, true);

    const bytes = new Uint8Array(buf, headerLen);
    bytes.set(new Uint8Array(pcm.buffer));

    return new Blob([buf], { type: "audio/wav" });
  }
}

function writeStr(view: DataView, offset: number, str: string) {
  for (let i = 0; i < str.length; i++) {
    view.setUint8(offset + i, str.charCodeAt(i));
  }
}
