# Voice Assistant Pipeline

<div align="center">

**A real-time, low-latency multimodal voice assistant built from scratch.**

*Showcasing mastery over streaming data, tight latency budgets, and edge cases of real-time bidirectional communication.*

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://python.org)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.4%2B-3178C6.svg)](https://typescriptlang.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111%2B-009688.svg)](https://fastapi.tiangolo.com)
[![Vite](https://img.shields.io/badge/Vite-5.2%2B-646CFF.svg)](https://vitejs.dev)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     CLIENT (Browser)                            │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │ AudioCapture  │  │  Chat UI     │  │ TelemetryViz         │  │
│  │ (Web Audio    │  │  Messages +  │  │ Waterfall + History  │  │
│  │  API, 16kHz)  │  │  Mic Button  │  │ Canvas Charts        │  │
│  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │
│         │                  │                      │              │
│  ┌──────┴──────────────────┴──────────────────────┴───────────┐ │
│  │                  WebSocketClient (bidirectional)            │ │
│  └──────┬──────────────────┬──────────────────────┬───────────┘ │
│         │  binary audio    │  JSON control/audio  │             │
│         ▼                  ▼                      ▼             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │AudioPlayback │  │  Chat Store  │  │ ReplayDashboard      │  │
│  │ (MP3 queue)  │  │  Messages[]  │  │ Session management   │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└─────────────────────────────┬───────────────────────────────────┘
                              │ WebSocket (ws://)
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     SERVER (FastAPI + AsyncIO)                  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                    Orchestrator (THE BRAIN)               │   │
│  │                                                          │   │
│  │  VAD ──► ASR ──► LLM (stream) ──► SentenceBuffer ──► TTS│   │
│  │                                                          │   │
│  │  State Machine: IDLE → LISTENING → PROCESSING_ASR        │   │
│  │    → STREAMING_LLM → STREAMING_TTS → LISTENING            │   │
│  │                                                          │   │
│  │  ├─ Interrupt Handler (barge-in)                         │   │
│  │  ├─ Timeout Management (ASR 1.5s, LLM TTFT 2.0s)         │   │
│  │  ├─ Graceful Degradation (fallback responses)            │   │
│  │  └─ Conversation History (last 10 turns)                 │   │
│  └──────┬──────────┬──────────┬──────────┬─────────────────┘   │
│         │          │          │          │                      │
│  ┌──────┴───┐ ┌────┴───┐ ┌───┴────┐ ┌──┴──────────────┐       │
│  │  Audio   │ │  ASR   │ │  LLM   │ │  TTS             │       │
│  │Processor │ │ Service│ │ Service│ │  Service         │       │
│  │          │ │        │ │        │ │                   │       │
│  │ RMS VAD  │ │Deepgram│ │ Groq   │ │ Edge-TTS         │       │
│  │ Resample │ │ Nova-2 │ │ LLaMA  │ │ (en-US-Aria)     │       │
│  │ WAV wrap │ │ +Groq  │ │ 70B    │ │                   │       │
│  └──────────┘ └────────┘ └────────┘ └───────────────────┘       │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  Telemetry   │  │  Connection  │  │  ReplayEngine        │  │
│  │  Collector   │  │  Manager     │  │  Save/Load/Replay    │  │
│  │              │  │              │  │  WAV + JSON sessions │  │
│  │ t_0 → t_e2e  │  │ Session state│  │  Deterministic debug │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Features

### Phase 1: End-to-End Streaming Pipeline
- **Client Audio Capture** — Web Audio API captures mic input, downsamples to 16kHz/16-bit mono PCM, streams raw binary chunks over WebSocket
- **Backend Orchestration** — Async FastAPI WebSocket server with state machine (`IDLE → LISTENING → PROCESSING_ASR → STREAMING_LLM → STREAMING_TTS → LISTENING`)
- **LLM Streaming Loop** — Tokens streamed from Groq API immediately, grouped into sentences via `SentenceBuffer` for natural TTS prosody
- **TTS Chunking & Playback** — Edge-TTS synthesizes each sentence independently; audio chunks queued and stitched seamlessly in the browser

### Phase 2: Latency Tracking & Telemetry
- **Monotonic Timers** — `time.perf_counter()` at every pipeline stage: `t_vad_end`, `t_asr_start/end`, `t_llm_ttft`, `t_llm_end`, `t_tts_ttfb`, `t_first_audio_sent`
- **Waterfall Visualization** — Canvas-based stacked bar chart showing where every millisecond was spent per turn
- **History Strip** — Rolling 30-turn latency histogram with color-coded thresholds

### Phase 3: Resilience & Debugging
- **Barge-In (Interruption)** — User can speak while assistant is responding; immediately cancels LLM/TTS and resets state
- **Timeout Management** — ASR timeout (1.5s), LLM TTFT timeout (2.0s) with graceful fallback responses
- **Replay Dashboard** — Save session audio + telemetry; load and deterministically replay sessions for debugging

---

## Deploy for Free

### Option A: Railway (Backend) + Vercel (Frontend) — Easiest

**Backend on Railway:**

```bash
# 1. Push your repo to GitHub
# 2. Go to railway.app/new → Deploy from GitHub repo
# 3. Set root directory to backend/
# 4. Set start command: uvicorn main:app --host 0.0.0.0 --port $PORT
# 5. Add env vars in Railway dashboard:
```

| Variable | Value |
|----------|-------|
| `GROQ_API_KEY` | Get free key at [console.groq.com](https://console.groq.com/keys) |
| `DEEPGRAM_API_KEY` | Get free key at [console.deepgram.com](https://console.deepgram.com) |
| `LLM_MODEL` | `llama-3.3-70b-versatile` |

6. Note your Railway URL (e.g. `https://voice-assistant-production.up.railway.app`)

**Frontend on Vercel:**

```bash
# 1. Go to vercel.com/new → import your GitHub repo
# 2. Set root directory to frontend/
# 3. Add env var: VITE_BACKEND_URL=voice-assistant-production.up.railway.app  (NO protocol)
# 4. Deploy
```

### Option B: Render (Backend) + Netlify (Frontend)

**Backend on Render:** Create Web Service from GitHub, root `backend/`, build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`, add same env vars as above.

**Frontend on Netlify:** Build with `npm run build`, publish `dist/`. Set `VITE_BACKEND_URL` to your Render URL without protocol.

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 18+**
- **Groq API Key** (free at [console.groq.com](https://console.groq.com))
- *(Optional)* **Deepgram API Key** (free at [deepgram.com](https://deepgram.com))

### 1. Clone & Setup

```bash
cd voice-assistant-pipeline
cp .env.example .env
# Edit .env and add your GROQ_API_KEY
```

### 2. Backend

```bash
# Create virtual environment
python -m venv .venv

# Windows
.venv\Scripts\activate

# Install dependencies
pip install -r backend/requirements.txt

# Run server
cd backend
python main.py
# → Listening on ws://0.0.0.0:8000/ws
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
# → Open http://localhost:5173
```

### 4. Talk!

Hold the **🎤 Hold to talk** button, speak, and release. The assistant responds in real-time with full latency telemetry.

---

## Latency Budget

| Component | Target | Measured |
|-----------|--------|----------|
| ASR (Deepgram Nova-2) | < 500ms | ~200-400ms |
| LLM TTFT (Groq LLaMA 70B) | < 300ms | ~100-250ms |
| TTS TTFB (Edge-TTS) | < 200ms | ~50-150ms |
| **Total E2E** | **< 1000ms** | **~400-800ms** |

---

## Project Structure

```
voice-assistant-pipeline/
├── backend/
│   ├── main.py                    # FastAPI entry point
│   ├── requirements.txt           # Python dependencies
│   ├── app/
│   │   ├── config.py              # Settings (pydantic-settings)
│   │   ├── models/
│   │   │   └── schemas.py         # Data models + state machine
│   │   ├── processors/
│   │   │   ├── orchestrator.py    # THE BRAIN - pipeline coordinator
│   │   │   ├── audio_processor.py # VAD, RMS, resampling
│   │   │   ├── connection_manager.py  # WebSocket session management
│   │   │   └── telemetry.py       # Latency tracking
│   │   ├── services/
│   │   │   ├── asr_service.py     # Deepgram + Groq Whisper
│   │   │   ├── llm_service.py     # Groq streaming + input sanitization
│   │   │   ├── tts_service.py     # Edge-TTS synthesis
│   │   │   └── sentence_buffer.py # Token → sentence grouping
│   │   ├── routes/
│   │   │   └── websocket.py       # WebSocket endpoint
│   │   └── replay/
│   │       └── replay_engine.py   # Save/load/replay sessions
│   └── tests/
│       └── test_sentence_buffer.py  # 9 unit tests (all passing)
├── frontend/
│   ├── index.html                 # Entry HTML
│   ├── package.json               # Node dependencies
│   ├── vite.config.ts             # Vite config + proxy
│   └── src/
│       ├── main.ts                # App entry point
│       ├── App.ts                 # Main application shell
│       ├── styles.css             # Global styles (dark theme)
│       ├── types/index.ts         # TypeScript definitions
│       ├── services/
│       │   ├── WebSocketClient.ts   # Bidirectional WS channel
│       │   ├── AudioCapture.ts     # Web Audio API capture
│       │   └── AudioPlayback.ts    # MP3 queue + playback
│       └── components/
│           ├── Chat.ts             # Voice chat UI
│           ├── TelemetryViz.ts     # Canvas waterfall charts
│           └── ReplayDashboard.ts  # Replay debugger
├── .env.example                   # Environment template
├── .gitignore
└── pyproject.toml                 # Python project config
```

---

## Technical Decisions

### Why Edge-TTS over Kokoro?
Edge-TTS provides consistent, high-quality synthesis with zero configuration. Kokoro-82M requires PyTorch + GPU for low latency. Edge-TTS works instantly on CPU.

### Why SentenceBuffer instead of character-by-character TTS?
Synthesizing punctuation and fragmented words sounds robotic. The `SentenceBuffer` accumulates tokens and only sends complete sentences/clauses to TTS, ensuring natural prosody.

### Why httpx over aiohttp?
Both are fully async. httpx provides a cleaner OpenAI-compatible client interface and better SSE streaming support for the Groq API.

### WebSocket Protocol Design
- **Binary frames**: 1-byte type prefix (`0x01` = audio) + payload
- **JSON frames**: Typed messages with `{type, payload, timestamp}`
- **Same connection**: Bidirectional audio + control on one WS (no SSE or HTTP/2 needed)

---

## Security

The LLM service includes **prompt injection detection** that scans user input for known attack patterns (system prompt override attempts, role hijacking, delimiter breaking, encoding tricks) before sending to the API.

---

## License

MIT — built as a portfolio project showcasing real-time systems engineering.

---