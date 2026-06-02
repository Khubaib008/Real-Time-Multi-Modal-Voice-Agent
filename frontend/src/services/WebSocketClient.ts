/**
 * WebSocketClient – bidirectional streaming channel to the voice assistant
 * backend.  Wraps the browser WebSocket so that binary audio frames and
 * JSON control messages can coexist on the same connection.
 */

import type { SocketMessage } from "../types";

type MessageHandler = (msg: SocketMessage) => void;
type BinaryHandler = (data: ArrayBuffer) => void;
type StatusHandler = (status: string) => void;

export class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string;
  private reconnectDelay = 1000;
  private maxReconnectDelay = 30_000;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private messageHandlers: MessageHandler[] = [];
  private binaryHandlers: BinaryHandler[] = [];
  private statusHandlers: StatusHandler[] = [];
  private _status: string = "disconnected";

  constructor(url?: string) {
    this.url = url ?? this.buildUrl();
  }

  /* ------------------------------------------------------------------ */
  /*  Public API                                                         */
  /* ------------------------------------------------------------------ */

  get status(): string {
    return this._status;
  }

  async connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.setStatus("connecting");
      const ws = new WebSocket(this.url);
      ws.binaryType = "arraybuffer";

      ws.onopen = () => {
        this.ws = ws;
        this.setStatus("connected");
        this.reconnectDelay = 1000;
        resolve();
      };

      ws.onmessage = (evt: MessageEvent) => {
        if (typeof evt.data === "string") {
          try {
            const parsed = JSON.parse(evt.data) as SocketMessage;
            this.messageHandlers.forEach((h) => h(parsed));
          } catch {
            // ignore malformed JSON
          }
        } else if (evt.data instanceof ArrayBuffer) {
          this.binaryHandlers.forEach((h) => h(evt.data));
        }
      };

      ws.onerror = () => {
        this.setStatus("error");
        if (this.ws === ws) {
          reject(new Error("WebSocket connection failed"));
        }
      };

      ws.onclose = () => {
        this.setStatus("disconnected");
        this.ws = null;
        this.scheduleReconnect();
      };
    });
  }

  disconnect(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.setStatus("disconnected");
  }

  sendJSON(payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  sendBinary(data: ArrayBuffer | Uint8Array): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(data);
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Event subscription helpers                                         */
  /* ------------------------------------------------------------------ */

  onMessage(handler: MessageHandler): () => void {
    this.messageHandlers.push(handler);
    return () => {
      this.messageHandlers = this.messageHandlers.filter((h) => h !== handler);
    };
  }

  onBinary(handler: BinaryHandler): () => void {
    this.binaryHandlers.push(handler);
    return () => {
      this.binaryHandlers = this.binaryHandlers.filter((h) => h !== handler);
    };
  }

  onStatusChange(handler: StatusHandler): () => void {
    this.statusHandlers.push(handler);
    return () => {
      this.statusHandlers = this.statusHandlers.filter((h) => h !== handler);
    };
  }

  /* ------------------------------------------------------------------ */
  /*  Convenience helpers for control messages                          */
  /* ------------------------------------------------------------------ */

  sendInterrupt(): void {
    this.sendJSON({ type: "interrupt", payload: { ts: Date.now() } });
  }

  sendPing(): void {
    this.sendJSON({ type: "ping", payload: { ts: Date.now() } });
  }

  sendConfig(config: Record<string, unknown>): void {
    this.sendJSON({ type: "config", payload: config });
  }

  /* ------------------------------------------------------------------ */
  /*  Internal                                                           */
  /* ------------------------------------------------------------------ */

  private buildUrl(): string {
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    // Use env var if set (for production), otherwise localhost (for dev)
    const backendHost = (import.meta.env as Record<string, string>).VITE_BACKEND_URL;
    if (backendHost) {
      return `${protocol}://${backendHost}/ws`;
    }
    return `${protocol}://localhost:8000/ws`;
  }

  private setStatus(s: string): void {
    this._status = s;
    this.statusHandlers.forEach((h) => h(s));
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer) return;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (this._status === "disconnected") {
        this.connect().catch(() => {});
      }
      this.reconnectDelay = Math.min(this.reconnectDelay * 1.5, this.maxReconnectDelay);
    }, this.reconnectDelay);
  }
}
