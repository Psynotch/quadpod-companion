/*
 * QuadPod Companion — Mobile-Friendly Active Web Controller (Hosted on ESP32)
 *
 * Uses built-in ESP32 WebServer.h (no extra third-party async libraries needed).
 * Supports both Tap Mode (fixed steps) and Active Hold-to-Walk Mode.
 */

#pragma once

#include <Arduino.h>
#include <WebServer.h>

static const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>Buddy QuadPod Controller</title>
<style>
  :root {
    --bg: #0f172a; --card: #1e293b; --btn: #334155; --accent: #38bdf8;
    --danger: #ef4444; --ok: #22c55e; --text: #f8fafc; --muted: #94a3b8;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; user-select: none; }
  body {
    margin: 0; padding: 14px; font-family: system-ui, -apple-system, sans-serif;
    background: var(--bg); color: var(--text); max-width: 460px; margin-inline: auto;
  }
  header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
  h1 { font-size: 1.15rem; margin: 0; }
  .pill { font-size: 0.75rem; padding: 4px 10px; border-radius: 999px; background: var(--card); color: var(--accent); }
  .card { background: var(--card); border-radius: 14px; padding: 12px; margin-bottom: 12px; }
  .row { display: flex; gap: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
  .dpad {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px;
    max-width: 290px; margin: 8px auto;
  }
  button {
    border: 0; border-radius: 12px; padding: 14px 10px; font-size: 0.95rem;
    font-weight: 600; color: var(--text); background: var(--btn); cursor: pointer;
    touch-action: manipulation; transition: transform 0.06s, background 0.12s;
  }
  button:active, button.active { transform: scale(0.95); background: var(--accent); color: #0f172a; }
  button.stop { background: var(--danger); color: #fff; }
  button.stop:active { background: #dc2626; color: #fff; }
  button.ok { background: #15803d; }
  .grid3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .grid4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
  label { font-size: 0.85rem; color: var(--muted); }
  input[type=range] { width: 100%; accent-color: var(--accent); }
  input[type=text] {
    flex: 1; padding: 9px 10px; border-radius: 10px; border: 1px solid #475569;
    background: #0f172a; color: var(--text); font-size: 0.9rem;
  }
  .empty { visibility: hidden; }
  .status { font-size: 0.8rem; color: var(--muted); text-align: center; margin-top: 4px; }
</style>
</head>
<body>
  <header>
    <h1>Buddy Spider Controller</h1>
    <span class="pill" id="conn">Ready</span>
  </header>

  <div class="card">
    <div class="row" style="margin-bottom:8px;">
      <label><input type="checkbox" id="holdMode" checked> Hold-to-Walk (Active)</label>
      <label>Speed: <span id="spdVal">1.0</span>x</label>
    </div>
    <input type="range" id="spd" min="0.5" max="1.8" step="0.1" value="1.0">

    <div class="dpad">
      <div class="empty"></div>
      <button data-move="FWD">&#9650; Fwd</button>
      <div class="empty"></div>
      <button data-move="LEFT">&#9664; Left</button>
      <button class="stop" onclick="sendRaw('STOP')">STOP</button>
      <button data-move="RIGHT">Right &#9654;</button>
      <div class="empty"></div>
      <button data-move="BACK">&#9660; Back</button>
      <div class="empty"></div>
    </div>
  </div>

  <div class="card">
    <div class="grid3">
      <button class="ok" onclick="cmd('STAND',1)">Stand</button>
      <button onclick="cmd('SIT',1)">Sit</button>
      <button onclick="cmd('WAVE',3)">Wave</button>
      <button onclick="cmd('SHAKE',3)">Shake</button>
      <button onclick="cmd('DANCE',6)">Dance</button>
      <button onclick="cmd('DEMO',1)">Demo</button>
    </div>
  </div>

  <div class="card">
    <div class="row" style="margin-bottom:8px;">
      <label>OLED Eyes &amp; Mood</label>
    </div>
    <div class="grid4" style="margin-bottom:8px;">
      <button onclick="face('IDLE')">Idle</button>
      <button onclick="face('HAPPY')">Happy</button>
      <button onclick="face('LISTEN')">Listen</button>
      <button onclick="face('SPEAK')">Speak</button>
    </div>
    <div class="row">
      <input type="text" id="banner" placeholder="OLED message (e.g. Hi Owais!)" maxlength="28">
      <button onclick="sendBanner()">Show</button>
    </div>
  </div>

  <div class="card">
    <div class="grid3">
      <button onclick="sendRaw('CAL')">90&deg; Cal</button>
      <button onclick="sendRaw('R')">Sleep / Off</button>
      <button onclick="sendRaw('PING')">Ping</button>
    </div>
    <div class="status" id="log">Connected to ESP32</div>
  </div>

<script>
const logEl = document.getElementById('log');
const connEl = document.getElementById('conn');
const holdEl = document.getElementById('holdMode');
const spdEl = document.getElementById('spd');
const spdValEl = document.getElementById('spdVal');

async function api(url) {
  try {
    const r = await fetch(url);
    const txt = await r.text();
    connEl.textContent = 'Online';
    connEl.style.color = '#22c55e';
    logEl.textContent = txt.trim() || 'OK';
  } catch (e) {
    connEl.textContent = 'Offline';
    connEl.style.color = '#ef4444';
  }
}

function cmd(name, n) { api(`/cmd?c=${encodeURIComponent(name)}&n=${n}`); }
function sendRaw(raw) { api(`/raw?q=${encodeURIComponent(raw)}`); }
function face(mood) { api(`/raw?q=${encodeURIComponent('FACE:' + mood)}`); }
function sendBanner() {
  const txt = document.getElementById('banner').value.trim();
  api(`/raw?q=${encodeURIComponent('FACE:HAPPY:' + txt)}`);
}

spdEl.addEventListener('input', () => { spdValEl.textContent = spdEl.value; });
spdEl.addEventListener('change', () => { api(`/speed?v=${spdEl.value}`); });

document.querySelectorAll('button[data-move]').forEach(btn => {
  const move = btn.dataset.move;
  let active = false;

  const startMove = (e) => {
    e.preventDefault();
    if (holdEl.checked) {
      if (active) return;
      active = true;
      btn.classList.add('active');
      cmd(move, 25);
    } else {
      cmd(move, 2);
    }
  };

  const stopMove = (e) => {
    if (!holdEl.checked || !active) return;
    e.preventDefault();
    active = false;
    btn.classList.remove('active');
    sendRaw('STOP');
  };

  btn.addEventListener('pointerdown', startMove);
  btn.addEventListener('pointerup', stopMove);
  btn.addEventListener('pointercancel', stopMove);
  btn.addEventListener('pointerleave', stopMove);
});
</script>
</body>
</html>
)rawliteral";
