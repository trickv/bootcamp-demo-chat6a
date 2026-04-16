import asyncio
import json
from collections import deque
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

app = FastAPI()

MAX_MESSAGES = 1000
history: deque = deque(maxlen=MAX_MESSAGES)
clients: set[WebSocket] = set()
standups: dict[str, dict] = {}  # name -> {yesterday, today, blockers, ts}
parking_lot: list[dict] = []  # [{name, text, ts}, ...]
lock = asyncio.Lock()


async def broadcast(payload: dict):
    dead = []
    data = json.dumps(payload)
    for ws in clients:
        try:
            await ws.send_text(data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    name = None
    clients.add(ws)
    try:
        await ws.send_text(json.dumps({"type": "history", "messages": list(history)}))
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except Exception:
                continue

            if msg.get("type") == "join":
                name = (msg.get("name") or "anon").strip()[:40] or "anon"
                evt = {
                    "type": "system",
                    "text": f"{name} joined",
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "message":
                if not name:
                    continue
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                text = text[:2000]
                evt = {
                    "type": "message",
                    "name": name,
                    "text": text,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "standup":
                if not name:
                    continue
                def clip(s): return (s or "").strip()[:1000]
                report = {
                    "yesterday": clip(msg.get("yesterday")),
                    "today": clip(msg.get("today")),
                    "blockers": clip(msg.get("blockers")),
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    standups[name] = report
                evt = {
                    "type": "standup",
                    "name": name,
                    "report": report,
                    "ts": report["ts"],
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "summary":
                if not name:
                    continue
                async with lock:
                    snapshot = [{"name": n, **r} for n, r in standups.items()]
                evt = {
                    "type": "summary",
                    "requested_by": name,
                    "reports": snapshot,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "summary2":
                if not name:
                    continue
                async with lock:
                    snapshot = [{"name": n, **r} for n, r in standups.items()]
                evt = {
                    "type": "summary2",
                    "requested_by": name,
                    "reports": snapshot,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "park":
                if not name:
                    continue
                text = (msg.get("text") or "").strip()[:1000]
                if not text:
                    continue
                entry = {
                    "name": name,
                    "text": text,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    parking_lot.append(entry)
                evt = {
                    "type": "park",
                    "entry": entry,
                    "ts": entry["ts"],
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
            elif msg.get("type") == "parkinglot":
                if not name:
                    continue
                async with lock:
                    snapshot = list(parking_lot)
                evt = {
                    "type": "parkinglot",
                    "requested_by": name,
                    "items": snapshot,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
                async with lock:
                    history.append(evt)
                await broadcast(evt)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        clients.discard(ws)
        if name:
            evt = {
                "type": "system",
                "text": f"{name} left",
                "ts": datetime.utcnow().isoformat() + "Z",
            }
            async with lock:
                history.append(evt)
            await broadcast(evt)


INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>chat6</title>
<meta name="viewport" content="width=device-width,initial-scale=1" />
<style>
  :root {
    --bg: #0f1115;
    --panel: #171a21;
    --panel2: #1f232c;
    --text: #e6e8ee;
    --muted: #8a93a6;
    --accent: #7c5cff;
    --accent2: #4fd1c5;
    --border: #252a35;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: linear-gradient(135deg, #0f1115, #141824);
    color: var(--text);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .card {
    width: min(760px, 96vw);
    height: min(88vh, 900px);
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: 0 20px 60px rgba(0,0,0,.5);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  header {
    padding: 14px 18px;
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: var(--panel2);
  }
  header .title {
    font-weight: 600;
    letter-spacing: .3px;
  }
  header .title .dot {
    display: inline-block;
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--accent2);
    margin-right: 8px;
    box-shadow: 0 0 10px var(--accent2);
  }
  header .who { color: var(--muted); font-size: 13px; }
  .join {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-direction: column;
    gap: 14px;
    padding: 24px;
  }
  .join h2 { margin: 0; font-weight: 600; }
  .join p { color: var(--muted); margin: 0; text-align: center; }
  .join form { display: flex; gap: 8px; width: min(360px, 100%); }
  input, button {
    font: inherit;
  }
  input[type=text] {
    flex: 1;
    background: var(--panel2);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 12px 14px;
    border-radius: 10px;
    outline: none;
  }
  input[type=text]:focus { border-color: var(--accent); }
  button {
    background: var(--accent);
    color: white;
    border: 0;
    padding: 12px 18px;
    border-radius: 10px;
    cursor: pointer;
    font-weight: 600;
  }
  button:hover { filter: brightness(1.1); }
  button:disabled { opacity: .5; cursor: not-allowed; }
  .messages {
    flex: 1;
    overflow-y: auto;
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .msg .meta {
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 2px;
  }
  .msg .name { color: var(--accent2); font-weight: 600; margin-right: 6px; }
  .msg .body {
    background: var(--panel2);
    padding: 8px 12px;
    border-radius: 10px;
    display: inline-block;
    max-width: 100%;
    word-wrap: break-word;
    white-space: pre-wrap;
  }
  .mine .body { background: #2a2350; }
  .mine .name { color: #b9a8ff; }
  .system {
    text-align: center;
    color: var(--muted);
    font-size: 12px;
    font-style: italic;
  }
  .composer {
    display: flex;
    gap: 8px;
    padding: 12px;
    border-top: 1px solid var(--border);
    background: var(--panel2);
  }
  .composer input { margin: 0; }
  .hidden { display: none !important; }

  .standup, .summary {
    border: 1px solid var(--border);
    background: #1b2030;
    border-radius: 10px;
    padding: 10px 14px;
  }
  .standup .head, .summary .head {
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 6px;
  }
  .standup .head .who { color: var(--accent2); font-weight: 600; }
  .summary { background: #1a2530; border-left: 3px solid var(--accent2); }
  .standup .row { margin: 4px 0; }
  .standup .label {
    display: inline-block;
    min-width: 80px;
    color: var(--muted);
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: .5px;
  }
  .standup .val { white-space: pre-wrap; }
  .standup .blockers .val { color: #ffb4b4; }
  .summary .entry { padding: 8px 0; border-top: 1px solid var(--border); }
  .summary .entry:first-of-type { border-top: 0; }
  .summary .entry .who { color: var(--accent2); font-weight: 600; }
  .summary .entry .when { color: var(--muted); font-size: 12px; margin-left: 6px; }
  .summary .entry .line { margin: 2px 0 2px 10px; font-size: 14px; white-space: pre-wrap; }
  .summary .entry .line .lbl { color: var(--muted); font-size: 11px; text-transform: uppercase; margin-right: 6px; }
  .summary .entry .blockers { color: #ffb4b4; }
  .summary .empty { color: var(--muted); font-style: italic; }

  .modal-backdrop {
    position: fixed; inset: 0;
    background: rgba(0,0,0,.6);
    display: flex; align-items: center; justify-content: center;
    z-index: 10;
  }
  .modal {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    width: min(480px, 92vw);
    display: flex; flex-direction: column; gap: 12px;
  }
  .modal h3 { margin: 0; }
  .modal label { font-size: 12px; color: var(--muted); }
  .modal textarea {
    width: 100%;
    background: var(--panel2);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 10px;
    border-radius: 8px;
    resize: vertical;
    min-height: 50px;
    font: inherit;
    outline: none;
  }
  .modal textarea:focus { border-color: var(--accent); }
  .modal .actions { display: flex; gap: 8px; justify-content: flex-end; }
  .modal button.secondary { background: var(--panel2); color: var(--text); }

  .hint {
    font-size: 11px;
    color: var(--muted);
    padding: 4px 14px 0;
  }
</style>
</head>
<body>
  <div class="card">
    <header>
      <div class="title"><span class="dot"></span>chat6</div>
      <div class="who" id="who"></div>
    </header>

    <div class="join" id="joinView">
      <h2>Join the chat</h2>
      <p>Pick any name. Open another tab to chat as someone else.</p>
      <form id="joinForm">
        <input type="text" id="nameInput" placeholder="Your name" maxlength="40" autofocus required />
        <button type="submit">Enter</button>
      </form>
    </div>

    <div class="messages hidden" id="messages"></div>
    <div class="hint hidden" id="hint">Tip: <b>/standup</b> post update · <b>/summary</b> see standups · <b>/park &lt;topic&gt;</b> save to parking lot · <b>/parkinglot</b> view it</div>
    <form class="composer hidden" id="composer">
      <input type="text" id="msgInput" placeholder="Message, /standup, /summary, /park, /parkinglot…" maxlength="2000" autocomplete="off" />
      <button type="submit">Send</button>
    </form>
  </div>

  <div class="modal-backdrop hidden" id="standupModal">
    <form class="modal" id="standupForm">
      <h3>Daily standup</h3>
      <div>
        <label for="suYesterday">Yesterday</label>
        <textarea id="suYesterday" maxlength="1000" placeholder="What did you do yesterday?"></textarea>
      </div>
      <div>
        <label for="suToday">Today</label>
        <textarea id="suToday" maxlength="1000" placeholder="What will you do today?"></textarea>
      </div>
      <div>
        <label for="suBlockers">Blockers</label>
        <textarea id="suBlockers" maxlength="1000" placeholder="Anything blocking you? (leave blank if none)"></textarea>
      </div>
      <div class="actions">
        <button type="button" class="secondary" id="suCancel">Cancel</button>
        <button type="submit">Post</button>
      </div>
    </form>
  </div>

<script>
  let ws = null;
  let myName = null;

  const joinView = document.getElementById('joinView');
  const messagesEl = document.getElementById('messages');
  const composer = document.getElementById('composer');
  const who = document.getElementById('who');
  const msgInput = document.getElementById('msgInput');

  function fmtTime(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch { return ''; }
  }

  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, c => ({
      '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
    })[c]);
  }

  function renderStandup(msg) {
    const r = msg.report || {};
    const row = (label, val, cls='') => val
      ? `<div class="row ${cls}"><span class="label">${label}</span><span class="val">${escapeHtml(val)}</span></div>`
      : '';
    const div = document.createElement('div');
    div.className = 'standup';
    div.innerHTML = `
      <div class="head"><span class="who">${escapeHtml(msg.name)}</span> posted standup · ${fmtTime(msg.ts)}</div>
      ${row('Yesterday', r.yesterday)}
      ${row('Today', r.today)}
      ${row('Blockers', r.blockers, 'blockers')}
    `;
    return div;
  }

  function renderSummary(msg) {
    const div = document.createElement('div');
    div.className = 'summary';
    const head = `<div class="head">Standup summary · requested by <b>${escapeHtml(msg.requested_by)}</b> · ${fmtTime(msg.ts)}</div>`;
    const reports = msg.reports || [];
    if (!reports.length) {
      div.innerHTML = head + `<div class="empty">No standups posted yet.</div>`;
      return div;
    }
    const entries = reports.map(r => {
      const line = (lbl, val, cls='') => val
        ? `<div class="line ${cls}"><span class="lbl">${lbl}</span>${escapeHtml(val)}</div>` : '';
      return `<div class="entry">
        <span class="who">${escapeHtml(r.name)}</span><span class="when">${fmtTime(r.ts)}</span>
        ${line('Yesterday', r.yesterday)}
        ${line('Today', r.today)}
        ${line('Blockers', r.blockers, 'blockers')}
      </div>`;
    }).join('');
    div.innerHTML = head + entries;
    return div;
  }

  function renderSummary2(msg) {
    const div = document.createElement('div');
    div.className = 'summary';
    const head = `<div class="head">Standup summary (by field) · requested by <b>${escapeHtml(msg.requested_by)}</b> · ${fmtTime(msg.ts)}</div>`;
    const reports = msg.reports || [];
    if (!reports.length) {
      div.innerHTML = head + `<div class="empty">No standups posted yet.</div>`;
      return div;
    }
    const section = (lbl, key, cls='') => {
      const lines = reports
        .filter(r => (r[key] || '').trim())
        .map(r => `<div class="line ${cls}"><span class="who">${escapeHtml(r.name)}</span> ${escapeHtml(r[key])}</div>`)
        .join('');
      if (!lines) return '';
      return `<div class="entry"><div class="lbl" style="text-transform:uppercase;font-size:11px;color:var(--muted);margin-bottom:4px;">${lbl}</div>${lines}</div>`;
    };
    div.innerHTML = head
      + section('Yesterday', 'yesterday')
      + section('Today', 'today')
      + section('Blockers', 'blockers', 'blockers');
    return div;
  }

  function renderPark(msg) {
    const e = msg.entry || {};
    const div = document.createElement('div');
    div.className = 'summary';
    div.innerHTML = `<div class="head">&#x1f17f;&#xfe0f; <span class="who">${escapeHtml(e.name)}</span> parked an item · ${fmtTime(e.ts)}</div>
      <div class="line">${escapeHtml(e.text)}</div>`;
    return div;
  }

  function renderParkingLot(msg) {
    const div = document.createElement('div');
    div.className = 'summary';
    const head = `<div class="head">&#x1f17f;&#xfe0f; Parking lot · requested by <b>${escapeHtml(msg.requested_by)}</b> · ${fmtTime(msg.ts)}</div>`;
    const items = msg.items || [];
    if (!items.length) {
      div.innerHTML = head + `<div class="empty">Parking lot is empty.</div>`;
      return div;
    }
    const entries = items.map((it, i) => `<div class="entry">
      <span style="color:var(--muted);font-size:12px;">${i+1}.</span>
      <span class="who">${escapeHtml(it.name)}</span>
      <span class="when">${fmtTime(it.ts)}</span>
      <div class="line">${escapeHtml(it.text)}</div>
    </div>`).join('');
    div.innerHTML = head + entries;
    return div;
  }

  function render(msg) {
    let div;
    if (msg.type === 'system') {
      div = document.createElement('div');
      div.className = 'system';
      div.textContent = msg.text;
    } else if (msg.type === 'standup') {
      div = renderStandup(msg);
    } else if (msg.type === 'summary') {
      div = renderSummary(msg);
    } else if (msg.type === 'summary2') {
      div = renderSummary2(msg);
    } else if (msg.type === 'park') {
      div = renderPark(msg);
    } else if (msg.type === 'parkinglot') {
      div = renderParkingLot(msg);
    } else {
      div = document.createElement('div');
      div.className = 'msg' + (msg.name === myName ? ' mine' : '');
      div.innerHTML = `
        <div class="meta"><span class="name">${escapeHtml(msg.name)}</span><span>${fmtTime(msg.ts)}</span></div>
        <div class="body">${escapeHtml(msg.text)}</div>
      `;
    }
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function enterChat(name) {
    myName = name;
    who.textContent = 'as ' + name;
    joinView.classList.add('hidden');
    messagesEl.classList.remove('hidden');
    composer.classList.remove('hidden');
    document.getElementById('hint').classList.remove('hidden');
    msgInput.focus();
    connect();
  }

  document.getElementById('joinForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const name = document.getElementById('nameInput').value.trim();
    if (!name) return;
    const url = new URL(window.location.href);
    url.searchParams.set('name', name);
    window.history.replaceState({}, '', url);
    enterChat(name);
  });

  (function autoJoin() {
    const params = new URLSearchParams(window.location.search);
    const name = (params.get('name') || '').trim().slice(0, 40);
    if (name) enterChat(name);
  })();

  function connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'join', name: myName }));
    };
    ws.onmessage = (ev) => {
      const data = JSON.parse(ev.data);
      if (data.type === 'history') {
        messagesEl.innerHTML = '';
        data.messages.forEach(render);
      } else {
        render(data);
      }
    };
    ws.onclose = () => {
      const d = document.createElement('div');
      d.className = 'system';
      d.textContent = 'disconnected — reconnecting…';
      messagesEl.appendChild(d);
      setTimeout(connect, 1500);
    };
  }

  composer.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = msgInput.value.trim();
    if (!text || !ws || ws.readyState !== 1) return;
    const cmd = text.toLowerCase();
    if (cmd === '/standup') {
      openStandupModal();
      msgInput.value = '';
      return;
    }
    if (cmd === '/summary') {
      ws.send(JSON.stringify({ type: 'summary' }));
      msgInput.value = '';
      return;
    }
    if (cmd === '/summary2') {
      ws.send(JSON.stringify({ type: 'summary2' }));
      msgInput.value = '';
      return;
    }
    if (cmd.startsWith('/park ')) {
      const parkText = text.slice(6).trim();
      if (parkText) ws.send(JSON.stringify({ type: 'park', text: parkText }));
      msgInput.value = '';
      return;
    }
    if (cmd === '/parkinglot') {
      ws.send(JSON.stringify({ type: 'parkinglot' }));
      msgInput.value = '';
      return;
    }
    ws.send(JSON.stringify({ type: 'message', text }));
    msgInput.value = '';
  });

  const standupModal = document.getElementById('standupModal');
  const standupForm = document.getElementById('standupForm');
  const suY = document.getElementById('suYesterday');
  const suT = document.getElementById('suToday');
  const suB = document.getElementById('suBlockers');

  function openStandupModal() {
    standupModal.classList.remove('hidden');
    suY.focus();
  }
  function closeStandupModal() {
    standupModal.classList.add('hidden');
  }
  document.getElementById('suCancel').addEventListener('click', closeStandupModal);
  standupModal.addEventListener('click', (e) => {
    if (e.target === standupModal) closeStandupModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !standupModal.classList.contains('hidden')) closeStandupModal();
  });
  standupForm.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!ws || ws.readyState !== 1) return;
    const payload = {
      type: 'standup',
      yesterday: suY.value,
      today: suT.value,
      blockers: suB.value,
    };
    if (!payload.yesterday.trim() && !payload.today.trim() && !payload.blockers.trim()) return;
    ws.send(JSON.stringify(payload));
    suY.value = suT.value = suB.value = '';
    closeStandupModal();
    msgInput.focus();
  });
</script>
</body>
</html>
"""


@app.get("/")
async def index():
    return HTMLResponse(INDEX_HTML)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
