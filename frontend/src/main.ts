/**
 * Application entry point.  Imports global styles, boots the App, and
 * connects to the WebSocket server.
 */

import { App } from "./App";
import "./styles.css";

const app = new App();
app.connect().catch(console.error);

// Expose for debugging
(window as unknown as Record<string, unknown>).voiceApp = app;
