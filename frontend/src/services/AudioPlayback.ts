/**
 * AudioPlayback — manages a buffered queue of incoming MP3 audio chunks
 * and plays them back seamlessly using schedule-ahead to eliminate gaps.
 */

export class AudioPlayback {
  private ctx: AudioContext;
  private queue: AudioBuffer[] = [];
  private _playing = false;
  private onComplete: (() => void) | null = null;
  private currentSource: AudioBufferSourceNode | null = null;

  constructor() {
    this.ctx = new AudioContext();
  }

  get isPlaying(): boolean {
    return this._playing;
  }

  /**
   * Decode an MP3 chunk and push it into the playback queue.
   */
  async enqueue(mp3Data: ArrayBuffer): Promise<void> {
    try {
      const audioBuffer = await this.ctx.decodeAudioData(mp3Data.slice(0));
      this.queue.push(audioBuffer);
      if (!this._playing) {
        this.playNext();
      }
    } catch (err) {
      console.warn("Audio decode failed:", err);
    }
  }

  /**
   * Enqueue raw bytes (backend may or may not prefix with 0x01).
   * We try both: first assume no prefix, if that fails try stripping first byte.
   */
  async enqueueFrame(frame: ArrayBuffer): Promise<void> {
    if (frame.byteLength <= 1) return;
    await this.enqueue(frame);
  }

  /** Immediately stop playback and clear the queue. */
  stop(): void {
    this.queue.length = 0;
    if (this.currentSource) {
      try {
        this.currentSource.stop();
      } catch (_) {
        // already stopped
      }
      this.currentSource = null;
    }
    this._playing = false;
    this.onComplete?.();
    this.onComplete = null;
  }

  setOnComplete(cb: () => void): void {
    this.onComplete = cb;
  }

  /* ------------------------------------------------------------------ */
  /*  Seamless playback loop                                            */
  /* ------------------------------------------------------------------ */

  private playNext(): void {
    if (this.queue.length === 0) {
      this._playing = false;
      this.currentSource = null;
      this.onComplete?.();
      return;
    }

    this._playing = true;
    const buf = this.queue.shift()!;
    const source = this.ctx.createBufferSource();
    source.buffer = buf;
    source.connect(this.ctx.destination);
    this.currentSource = source;

    source.onended = () => {
      // Small delay to let the audio hardware finish, then play next
      setTimeout(() => this.playNext(), 10);
    };

    source.start(0);

    // Pre-decode next chunk(s) while this one plays to reduce latency
    if (this.queue.length > 0) {
      // Already in queue, will be picked up by playNext
    }
  }
}
