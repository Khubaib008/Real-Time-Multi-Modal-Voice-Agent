/**
 * ReplayDashboard – UI for loading, replaying, and inspecting recorded
 * sessions.  Lists saved sessions, lets the user play back audio, and
 * shows the original telemetry side-by-side with any new run.
 */

import type { SessionReplay, TelemetryPayload } from "../types";

export class ReplayDashboard {
  private root: HTMLElement;
  private listEl: HTMLElement;
  private detailEl: HTMLElement;
  private statusEl: HTMLElement;
  private sessions: SessionReplay[] = [];
  private onReplay: ((sessionId: string) => void) | null = null;

  constructor(parent: HTMLElement) {
    this.root = el("div", "replay-root");
    this.root.innerHTML = `
      <h3>🔄 Replay Debugger</h3>
      <div class="replay-status">No sessions loaded</div>
      <div class="replay-list"></div>
      <div class="replay-detail" style="display:none"></div>
    `;
    this.statusEl = this.root.querySelector(".replay-status") as HTMLElement;
    this.listEl = this.root.querySelector(".replay-list") as HTMLElement;
    this.detailEl = this.root.querySelector(".replay-detail") as HTMLElement;
    parent.appendChild(this.root);
  }

  setOnReplay(fn: (sessionId: string) => void): void {
    this.onReplay = fn;
  }

  async refresh(baseUrl: string = ""): Promise<void> {
    try {
      const resp = await fetch(`${baseUrl}/api/sessions`);
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      this.sessions = data.sessions ?? [];
      this.renderList();
    } catch (err) {
      this.statusEl.textContent = `Error: ${err}`;
    }
  }

  /* ------------------------------------------------------------------ */
  /*  Render                                                             */
  /* ------------------------------------------------------------------ */

  private renderList(): void {
    this.listEl.innerHTML = "";
    if (this.sessions.length === 0) {
      this.statusEl.textContent = "No saved sessions found.";
      return;
    }
    this.statusEl.textContent = `${this.sessions.length} session(s)`;

    for (const s of this.sessions) {
      const row = el("div", "replay-item");
      const date = new Date(s.created_at * 1000).toLocaleString();
      row.innerHTML = `
        <div class="replay-item-info">
          <span class="replay-id">${s.session_id}</span>
          <span class="replay-meta">${date} · ${s.transcript_count} turn(s) ${s.has_audio ? "· 🎧 audio" : ""}</span>
        </div>
        <div class="replay-item-actions">
          <button class="replay-load-btn">Load</button>
          <button class="replay-del-btn">✕</button>
        </div>
      `;
      row.querySelector(".replay-load-btn")!.addEventListener("click", () => {
        this.loadSession(s.session_id);
      });
      row.querySelector(".replay-del-btn")!.addEventListener("click", async () => {
        await fetch(`/api/sessions/${s.session_id}`, { method: "DELETE" });
        await this.refresh();
      });
      this.listEl.appendChild(row);
    }
  }

  private async loadSession(sessionId: string): Promise<void> {
    try {
      const resp = await fetch(`/api/sessions/${sessionId}`);
      if (!resp.ok) throw new Error("Not found");
      const meta = await resp.json();
      this.renderDetail(meta);
    } catch (err) {
      this.statusEl.textContent = `Load error: ${err}`;
    }
  }

  private renderDetail(meta: Record<string, unknown>): void {
    this.detailEl.style.display = "block";
    const transcripts = meta.transcripts as string[] | undefined;
    const telemetry = meta.telemetry as TelemetryPayload[] | undefined;

    let html = `<h4>Session ${meta.session_id}</h4>`;

    if (transcripts?.length) {
      html += "<h5>Transcripts</h5><ul>";
      for (const t of transcripts) {
        html += `<li>${esc(String(t))}</li>`;
      }
      html += "</ul>";
    }

    if (telemetry?.length) {
      html += "<h5>Telemetry Log</h5>";
      for (const t of telemetry) {
        if (t && t.metrics) {
          const m = t.metrics;
          html += `
          <div class="replay-turn">
            <span class="turn-id">Turn ${t.turn_id}</span>
            <span class="turn-latency">E2E: ${m.total_e2e_latency_ms.toFixed(0)}ms</span>
            <span class="turn-breakdown">
              ASR ${m.asr_latency_ms.toFixed(0)} ·
              LLM-TTFT ${m.llm_ttft_ms.toFixed(0)} ·
              TTS-TTFB ${m.tts_ttfb_ms.toFixed(0)}
            </span>
          </div>`;
        }
      }
    }

    html += `<button class="replay-play-btn">▶ Replay Audio</button>`;
    this.detailEl.innerHTML = html;

    this.detailEl
      .querySelector(".replay-play-btn")!
      .addEventListener("click", () => this.onReplay?.(String(meta.session_id)));
  }
}

function el(tag: string, cls: string): HTMLElement {
  const e = document.createElement(tag);
  e.className = cls;
  return e;
}

function esc(s: string): string {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}
