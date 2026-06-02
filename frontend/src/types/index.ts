/** Type definitions for the voice assistant frontend. */

// ---- Enums / Unions ----

export enum MessageType {
  // Client → Server
  AUDIO_CHUNK = "audio.chunk",
  INTERRUPT = "interrupt",
  PING = "ping",
  CONFIG = "config",

  // Server → Client
  ASR_PARTIAL = "asr.partial",
  ASR_FINAL = "asr.final",
  LLM_TOKEN = "llm.token",
  LLM_SENTENCE = "llm.sentence",
  AUDIO_RESPONSE = "audio.response",
  TELEMETRY = "telemetry",
  ERROR = "error",
  PONG = "pong",
  INTERRUPT_ACK = "interrupt.ack",
  SESSION_READY = "session.ready",
}

export type ConnectionStatus =
  | "disconnected"
  | "connecting"
  | "connected"
  | "error";

// ---- Core Interfaces ----

export interface InteractionMetrics {
  asr_latency_ms: number;
  llm_ttft_ms: number;
  llm_total_duration_ms: number;
  tts_ttfb_ms: number;
  total_e2e_latency_ms: number;
  network_overhead_ms: number;
}

export interface TelemetryPayload {
  metrics: InteractionMetrics;
  turn_id: string;
  transcript: string;
  response: string;
  timestamp: number;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  text: string;
  timestamp: number;
  turnId?: string;
  metrics?: InteractionMetrics;
}

export interface SessionReplay {
  session_id: string;
  transcript_count: number;
  has_audio: boolean;
  created_at: number;
}

// ---- Socket Message ----

export interface SocketMessage {
  type: string;
  payload: Record<string, unknown>;
  timestamp: number;
}

// ---- Audio Capture Config ----

export interface AudioCaptureConfig {
  sampleRate: number;
  channelCount: number;
  bufferSize: number; // bytes per chunk
}
