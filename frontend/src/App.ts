/**
 * App – top-level application shell.  Wires together the WebSocket client,
 * audio capture/playback, chat UI, telemetry visualisation, and replay
 * dashboard.
 */

import { AudioCapture } from "./services/AudioCapture";
import { AudioPlayback } from "./services/AudioPlayback";
import { WebSocketClient } from "./services/WebSocketClient";
import { Chat } from "./components/Chat";
import { TelemetryViz } from "./components/TelemetryViz";
import { ReplayDashboard } from "./components/ReplayDashboard";
import type { ChatMessage, TelemetryPayload } from "./types";

export class App {
  private ws: WebSocketClient;
  private capture: AudioCapture;
  private playback: AudioPlayback;
  private chat: Chat;
  private telemetry: TelemetryViz;
  private replay: ReplayDashboard;
  private messages: ChatMessage[] = [];
  private pcmChunks: Int16Array[] = [];
  private isRecording = false;

  constructor() {
    this.ws = new WebSocketClient();
    this.capture = new AudioCapture();
    this.playback = new AudioPlayback();

    const appEl = document.getElementById("app")!;

    // Layout
    const layout = document.createElement("div");
    layout.className = "app-layout";

    const leftCol = document.createElement("div");
    leftCol.className = "col-chat";
    const rightCol = document.createElement("div");
    rightCol.className = "col-side";

    layout.appendChild(leftCol);
    layout.appendChild(rightCol);
    appEl.appendChild(layout);

    // Chat
    this.chat = new Chat(leftCol);

    // Telemetry
    this.telemetry = new TelemetryViz(rightCol);

    // Replay dashboard
    this.replay = new ReplayDashboard(rightCol);

    // Wire events
    this.setupEvents();
  }

  /* ------------------------------------------------------------------ */
  /*  Event wiring                                                       */
  /* ------------------------------------------------------------------ */

  private setupEvents(): void {
    // Chat mic button
    this.chat.setOnSpeakStart(() => this.startRecording());
    this.chat.setOnSpeakEnd(() => this.stopRecording());
    this.chat.setOnInterrupt(() => this.handleInterrupt());

    // WebSocket messages
    this.ws.onMessage((msg) => this.handleMessage(msg));
    this.ws.onBinary((data) => this.handleBinary(data));
    this.ws.onStatusChange((s) => this.chat.setStatus(s));

    // Replay
    this.replay.setOnReplay((sessionId) => this.replaySession(sessionId));
  }

  /* ------------------------------------------------------------------ */
  /*  Connection                                                         */
  /* ------------------------------------------------------------------ */

  async connect(): Promise<void> {
    try {
      await this.ws.connect();
      this.chat.addSystemMessage("Connected! Hold the mic button to speak.");
      await this.replay.refresh();
    } catch (err) {
      this.chat.addSystemMessage(`Connection failed: ${err}`);
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Recording                                                          */
  /* ------------------------------------------------------------------ */

  private async startRecording(): Promise<void> {
    if (this.isRecording) return;
    this.isRecording = true;
    this.pcmChunks = [];

    // Interrupt any ongoing playback
    if (this.playback.isPlaying) {
      this.playback.stop();
      this.ws.sendInterrupt();
    }

    try {
      await this.capture.start((pcmBytes) => {
        // DEBUG
        console.log(`[MIC] chunk: ${pcmBytes.byteLength} bytes, ws: ${this.ws.status}`);
        // Store for replay save
        this.pcmChunks.push(new Int16Array(pcmBytes));
        // Send raw PCM directly to backend (direct WS, no prefix needed)
        this.ws.sendBinary(pcmBytes);
      });
      this.chat.addSystemMessage("🎙 Listening…");
    } catch (err) {
      this.isRecording = false;
      this.chat.addSystemMessage(`Microphone error: ${err}`);
    }
  }

  private stopRecording(): void {
    if (!this.isRecording) return;
    this.isRecording = false;
    this.capture.stop();
    // Tell backend we're done speaking — triggers pipeline immediately
    this.ws.sendJSON({ type: "end_of_speech", payload: { ts: Date.now() } });
    console.log("[MIC] Released — sent end_of_speech signal");
    this.chat.addSystemMessage("Processing…");
  }

  /* ------------------------------------------------------------------ */
  /*  Interrupt (barge-in)                                               */
  /* ------------------------------------------------------------------ */

  private handleInterrupt(): void {
    this.playback.stop();
    this.ws.sendInterrupt();
    if (this.isRecording) {
      this.isRecording = false;
      this.capture.stop();
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Incoming message handling                                          */
  /* ------------------------------------------------------------------ */

  private handleMessage(msg: { type: string; payload: Record<string, unknown> }): void {
    switch (msg.type) {
      case "session.ready":
        this.chat.addSystemMessage(
          `Session ready: ${msg.payload.session_id}`,
        );
        break;

      case "asr.final": {
        const text = String(msg.payload.text ?? "");
        const turnId = String(msg.payload.turn_id ?? "");
        // Ensure user message exists before any assistant tokens
        if (!this.chat.hasBubble(turnId)) {
          this.chat.addUserMessage(text, turnId);
        }
        this.messages.push({
          role: "user",
          text,
          timestamp: Date.now(),
          turnId,
        });
        break;
      }

      case "llm.token": {
        const token = String(msg.payload.token ?? "");
        const turnId = String(msg.payload.turn_id ?? "");
        // If user bubble doesn't exist yet (ASR not finalized), create it
        if (!this.chat.hasBubble(turnId)) {
          this.chat.addUserMessage("(listening...)", turnId);
        }
        this.chat.appendAssistantToken(token, turnId);
        break;
      }

      case "llm.sentence": {
        const sentence = String(msg.payload.sentence ?? "");
        const turnId = String(msg.payload.turn_id ?? "");
        // Find or create the assistant message for this turn
        const lastMsg = this.messages[this.messages.length - 1];
        if (lastMsg && lastMsg.role === "assistant" && lastMsg.turnId === turnId) {
          // Already appending tokens, nothing extra needed
        } else {
          this.messages.push({
            role: "assistant",
            text: sentence,
            timestamp: Date.now(),
            turnId,
          });
        }
        break;
      }

      case "telemetry": {
        const payload = msg.payload as unknown as TelemetryPayload;
        this.telemetry.addTelemetry(payload);
        // Update the last assistant message with metrics
        const lastMsg = this.messages[this.messages.length - 1];
        if (lastMsg && lastMsg.role === "assistant") {
          lastMsg.metrics = payload.metrics;
        }
        break;
      }

      case "error":
        this.chat.addSystemMessage(`⚠️ ${msg.payload.message}`);
        break;

      case "interrupt.ack":
        // Interrupt acknowledged by server
        break;

      case "pong":
        // Heartbeat reply — ignore
        break;

      default:
        // Unknown message type — ignore
        break;
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Incoming binary (audio)                                            */
  /* ------------------------------------------------------------------ */

  private handleBinary(data: ArrayBuffer): void {
    this.playback.enqueueFrame(data);
  }

  /* ------------------------------------------------------------------ */
  /*  Replay                                                             */
  /* ------------------------------------------------------------------ */

  private async replaySession(sessionId: string): Promise<void> {
    this.chat.addSystemMessage(`Replaying session ${sessionId}…`);
    try {
      const resp = await fetch(`/api/sessions/${sessionId}`);
      if (!resp.ok) throw new Error("Session not found");
      const meta = await resp.json();
      const transcripts = meta.transcripts as string[] | undefined;
      if (transcripts) {
        for (const t of transcripts) {
          this.chat.addSystemMessage(`📝 "${t}"`);
        }
      }
      this.chat.addSystemMessage("Replay complete.");
    } catch (err) {
      this.chat.addSystemMessage(`Replay error: ${err}`);
    }
  }
}
