/**
 * TelemetryViz — renders a vertical bar chart showing where every
 * millisecond was spent in the most recent interaction turn.
 */

import type { TelemetryPayload } from "../types";

const SEGMENTS = [
  { key: "asr", label: "ASR", color: "#6366f1" },
  { key: "llm_ttft", label: "LLM TTFT", color: "#f59e0b" },
  { key: "llm_gen", label: "LLM Gen", color: "#10b981" },
  { key: "tts_ttfb", label: "TTS TTFB", color: "#3b82f6" },
  { key: "network", label: "Network", color: "#6b7280" },
];

export class TelemetryViz {
  private root: HTMLElement;
  private history: TelemetryPayload[] = [];
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;

  constructor(parent: HTMLElement) {
    this.root = document.createElement("div");
    this.root.className = "telemetry-root";
    this.root.innerHTML = `<h3>Latency Telemetry</h3>`;

    this.canvas = document.createElement("canvas");
    this.canvas.className = "telemetry-canvas";
    this.root.appendChild(this.canvas);

    const ctx = this.canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas 2D not supported");
    this.ctx = ctx;

    parent.appendChild(this.root);
    this.drawEmpty();
  }

  addTelemetry(payload: TelemetryPayload): void {
    this.history.push(payload);
    this.draw(payload);
  }

  /* ------------------------------------------------------------------ */
  /*  Rendering                                                          */
  /* ------------------------------------------------------------------ */

  private drawEmpty(): void {
    const w = this.root.clientWidth || 500;
    const h = 500;
    this.canvas.width = w;
    this.canvas.height = h;
    const { ctx } = this;
    ctx.fillStyle = "#13151a";
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#6b7280";
    ctx.font = "bold 18px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Waiting for first interaction", w / 2, h / 2);
  }

  private draw(payload: TelemetryPayload): void {
    const m = payload.metrics;
    const w = this.root.clientWidth || 500;
    const h = 600;
    this.canvas.width = w;
    this.canvas.height = h;
    const { ctx } = this;

    // Background
    ctx.fillStyle = "#0f1117";
    ctx.fillRect(0, 0, w, h);

    // --- Title ---
    ctx.fillStyle = "#e2e8f0";
    ctx.font = "bold 22px system-ui, sans-serif";
    ctx.textAlign = "left";
    const title = `Turn ${payload.turn_id}  ·  E2E: ${m.total_e2e_latency_ms.toFixed(0)} ms`;
    ctx.fillText(title, 30, 40);

    // --- Vertical bars ---
    const values = [
      m.asr_latency_ms,
      m.llm_ttft_ms,
      m.llm_total_duration_ms,
      m.tts_ttfb_ms,
      m.network_overhead_ms,
    ].map((v) => Math.max(0, v));

    const maxVal = Math.max(...values, 500); // minimum scale 500ms
    const barAreaTop = 70;
    const barAreaBottom = h - 120; // leave room for history strip
    const barAreaHeight = barAreaBottom - barAreaTop;
    const barCount = SEGMENTS.length;
    const barSpacing = 30;
    const barWidth = Math.min(100, (w - 60 - (barCount - 1) * barSpacing) / barCount);

    const totalBarWidth = barCount * barWidth + (barCount - 1) * barSpacing;
    const startX = (w - totalBarWidth) / 2;

    SEGMENTS.forEach((seg, i) => {
      const val = values[i];
      const barH = (val / maxVal) * barAreaHeight;
      const x = startX + i * (barWidth + barSpacing);
      const y = barAreaBottom - barH;

      // Bar shadow
      ctx.fillStyle = "rgba(0,0,0,0.3)";
      this.fillRoundRect(ctx, x + 3, y + 3, barWidth, barH, 8);

      // Bar
      ctx.fillStyle = seg.color;
      this.fillRoundRect(ctx, x, y, barWidth, barH, 8);

      // Value label on top of bar
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 20px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(
        `${val.toFixed(0)} ms`,
        x + barWidth / 2,
        y - 10,
      );

      // Stage label below bar
      ctx.fillStyle = seg.color;
      ctx.font = "bold 15px system-ui, sans-serif";
      ctx.fillText(seg.label, x + barWidth / 2, barAreaBottom + 25);

      // Bar tick mark
      ctx.fillStyle = "#4b5563";
      ctx.fillRect(x, barAreaBottom, barWidth, 2);
    });

    // --- Scale line ---
    ctx.strokeStyle = "#2a2d38";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(startX - 10, barAreaBottom);
    ctx.lineTo(startX + totalBarWidth + 10, barAreaBottom);
    ctx.stroke();

    // Scale markers every 500ms
    ctx.fillStyle = "#6b7280";
    ctx.font = "12px system-ui, sans-serif";
    ctx.textAlign = "left";
    for (let ms = 0; ms <= maxVal; ms += Math.ceil(maxVal / 4 / 500) * 500) {
      const yTick = barAreaBottom - (ms / maxVal) * barAreaHeight;
      ctx.fillRect(startX - 10, yTick, 8, 1);
      ctx.fillText(`${ms}`, startX - 45, yTick + 5);
    }

    // --- History strip ---
    const stripY = h - 55;
    ctx.fillStyle = "#1e2028";
    ctx.fillRect(0, stripY - 8, w, 60);

    ctx.fillStyle = "#9ca3af";
    ctx.font = "bold 13px system-ui, sans-serif";
    ctx.textAlign = "left";
    ctx.fillText("History", 30, stripY + 5);

    const recent = this.history.slice(-30);
    const histBarW = Math.max(6, (w - 100) / 30 - 2);
    const maxE2eHist = Math.max(2000, ...recent.map((p) => p.metrics.total_e2e_latency_ms));
    recent.forEach((p, i) => {
      const bh = Math.max(4, (p.metrics.total_e2e_latency_ms / maxE2eHist) * 30);
      const color =
        p.metrics.total_e2e_latency_ms < 600
          ? "#10b981"
          : p.metrics.total_e2e_latency_ms < 1200
            ? "#f59e0b"
            : "#ef4444";
      ctx.fillStyle = color;
      ctx.fillRect(
        100 + i * (histBarW + 2),
        stripY + 35 - bh,
        histBarW,
        bh,
      );
    });
  }

  /* ------------------------------------------------------------------ */
  /*  Canvas helper                                                      */
  /* ------------------------------------------------------------------ */

  private fillRoundRect(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    w: number,
    h: number,
    r: number,
  ) {
    if (w < 1 || h < 1) return;
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
    ctx.fill();
  }
}
