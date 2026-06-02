/**
 * Chat – the main voice interface: mic button + message list.
 *
 * Shows the conversation transcript, a press-and-hold "speak" button,
 * and connection status.
 */

/* ------------------------------------------------------------------ */
/*  Component                                                          */
/* ------------------------------------------------------------------ */

export class Chat {
  private root: HTMLElement;
  private msgList: HTMLElement;
  private micBtn: HTMLButtonElement;
  private statusEl: HTMLElement;
  private _onSpeakStart: (() => void) | null = null;
  private _onSpeakEnd: (() => void) | null = null;
  private _onInterrupt: (() => void) | null = null;
  private micPressed = false;

  constructor(parent: HTMLElement) {
    this.root = el("div", "chat-root");

    // Header
    const header = el("div", "chat-header");
    header.innerHTML = `<span class="chat-title">🎙 Voice Assistant</span>`;
    this.statusEl = el("span", "chat-status disconnected");
    this.statusEl.textContent = "Disconnected";
    header.appendChild(this.statusEl);
    this.root.appendChild(header);

    // Message list
    this.msgList = el("div", "chat-messages");
    this.root.appendChild(this.msgList);

    // Mic button area
    const micWrap = el("div", "mic-wrap");
    this.micBtn = document.createElement("button");
    this.micBtn.className = "mic-btn";
    this.micBtn.innerHTML = "🎤<br><small>Hold to talk</small>";
    this.micBtn.addEventListener("pointerdown", () => this.pressMic());
    this.micBtn.addEventListener("pointerup", () => this.releaseMic());
    this.micBtn.addEventListener("pointerleave", () => {
      if (this.micPressed) this.releaseMic();
    });
    micWrap.appendChild(this.micBtn);

    const interruptBtn = document.createElement("button");
    interruptBtn.className = "interrupt-btn";
    interruptBtn.textContent = "⏹ Stop";
    interruptBtn.addEventListener("click", () => {
      this._onInterrupt?.();
      this.addSystemMessage("Interrupted");
    });
    micWrap.appendChild(interruptBtn);

    this.root.appendChild(micWrap);
    parent.appendChild(this.root);
  }

  /* ------------------------------------------------------------------ */
  /*  Public API                                                         */
  /* ------------------------------------------------------------------ */

  hasBubble(turnId?: string): boolean {
    if (!turnId) return false;
    return this.msgList.querySelector(
      `.bubble-wrap[data-turn-id="${turnId}"]`,
    ) !== null;
  }

  setStatus(s: string): void {
    this.statusEl.className = `chat-status ${s}`;
    const labels: Record<string, string> = {
      connected: "🟢 Connected",
      connecting: "🟡 Connecting…",
      disconnected: "🔴 Disconnected",
      error: "🔴 Error",
    };
    this.statusEl.textContent = labels[s] ?? s;
  }

  addUserMessage(text: string, turnId?: string): void {
    this.appendBubble("user", text, turnId);
  }

  addAssistantMessage(text: string, turnId?: string): void {
    this.appendBubble("assistant", text, turnId);
  }

  appendAssistantToken(token: string, turnId?: string): void {
    // Find or create the latest assistant bubble for this turn
    let bubble = this.findBubble(turnId);
    if (!bubble) {
      bubble = this.appendBubble("assistant", "", turnId);
    }
    const content = bubble.querySelector(".bubble-text");
    if (content) content.textContent += token;
    this.scrollToBottom();
  }

  addSystemMessage(text: string): void {
    this.appendBubble("system", text);
  }

  setOnSpeakStart(fn: () => void): void {
    this._onSpeakStart = fn;
  }

  setOnSpeakEnd(fn: () => void): void {
    this._onSpeakEnd = fn;
  }

  setOnInterrupt(fn: () => void): void {
    this._onInterrupt = fn;
  }

  /* ------------------------------------------------------------------ */
  /*  Internal                                                           */
  /* ------------------------------------------------------------------ */

  private pressMic(): void {
    this.micPressed = true;
    this.micBtn.classList.add("mic-active");
    this._onSpeakStart?.();
  }

  private releaseMic(): void {
    if (!this.micPressed) return;
    this.micPressed = false;
    this.micBtn.classList.remove("mic-active");
    this._onSpeakEnd?.();
  }

  private appendBubble(
    role: "user" | "assistant" | "system",
    text: string,
    turnId?: string,
  ): HTMLElement {
    const wrap = el("div", `bubble-wrap ${role}`);
    const bubble = el("div", `bubble ${role}`);
    const label = el("span", "bubble-label");
    label.textContent =
      role === "user" ? "You" : role === "assistant" ? "Assistant" : "System";
    const content = el("span", "bubble-text");
    content.textContent = text;
    bubble.appendChild(label);
    bubble.appendChild(content);
    if (turnId) wrap.dataset.turnId = turnId;
    wrap.appendChild(bubble);
    this.msgList.appendChild(wrap);
    this.scrollToBottom();
    return wrap;
  }

  private findBubble(turnId?: string): HTMLElement | null {
    if (!turnId) return null;
    return this.msgList.querySelector(
      `.bubble-wrap[data-turn-id="${turnId}"]`,
    );
  }

  private scrollToBottom(): void {
    requestAnimationFrame(() => {
      this.msgList.scrollTop = this.msgList.scrollHeight;
    });
  }
}

/* ------------------------------------------------------------------ */
/*  Tiny helper                                                        */
/* ------------------------------------------------------------------ */

function el(tag: string, cls: string): HTMLElement {
  const e = document.createElement(tag);
  e.className = cls;
  return e;
}
