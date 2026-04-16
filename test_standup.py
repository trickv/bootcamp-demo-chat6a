import json, time, urllib.request, urllib.parse, websocket
CDP = "http://localhost:9222"

def new_tab(url):
    info = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"{CDP}/json/new?{urllib.parse.quote(url, safe=':/?=&')}", method="PUT")).read())
    ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=10)
    mid = [0]
    def cmd(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": method, "params": params or {}}))
        while True:
            d = json.loads(ws.recv())
            if d.get("id") == mid[0]:
                if "error" in d: raise RuntimeError(d["error"])
                return d.get("result", {})
    def ev(expr, ap=False):
        r = cmd("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": ap})
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"])
        return r.get("result", {}).get("value")
    cmd("Page.enable"); cmd("Runtime.enable")
    return info["id"], ev, ws

def close(tid, ws):
    try: ws.close()
    except: pass
    try: urllib.request.urlopen(f"{CDP}/json/close/{tid}").read()
    except: pass

def wait(fn, t=5):
    t0 = time.time()
    while time.time()-t0 < t:
        try:
            v = fn()
            if v: return v
        except: pass
        time.sleep(0.1)
    return None

results = []
def check(n, c, d=""):
    s = "PASS" if c else "FAIL"
    results.append((s,n,d))
    print(f"[{s}] {n}" + (f" — {d}" if d else ""))

URL = "http://localhost:8000/"

# Tab 1: alice
t1, ev1, ws1 = new_tab(URL + "?name=alice")
wait(lambda: ev1("ws && ws.readyState===1"), 3)
# Tab 2: bob
t2, ev2, ws2 = new_tab(URL + "?name=bob")
wait(lambda: ev2("ws && ws.readyState===1"), 3)
time.sleep(0.3)

# alice types /standup -> modal opens
ev1("document.getElementById('msgInput').value='/standup'")
ev1("document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}))")
time.sleep(0.3)
open_ = ev1("!document.getElementById('standupModal').classList.contains('hidden')")
check("/standup opens modal", open_)

# fill form and submit
ev1("""
  document.getElementById('suYesterday').value='shipped feature A';
  document.getElementById('suToday').value='working on feature B';
  document.getElementById('suBlockers').value='waiting on design review';
  document.getElementById('standupForm').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}));
""")
time.sleep(0.4)
closed = ev1("document.getElementById('standupModal').classList.contains('hidden')")
check("modal closes after submit", closed)

# bob sees alice's standup card
got = wait(lambda: "shipped feature A" in (ev2("document.getElementById('messages').innerText") or ""), 3)
check("bob sees alice's standup broadcast", got)
check("bob sees blockers line", "waiting on design review" in (ev2("document.getElementById('messages').innerText") or ""))

# bob posts standup via modal too
ev2("document.getElementById('msgInput').value='/standup'")
ev2("document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}))")
time.sleep(0.2)
ev2("""
  document.getElementById('suYesterday').value='reviewed PRs';
  document.getElementById('suToday').value='deploy to staging';
  document.getElementById('suBlockers').value='';
  document.getElementById('standupForm').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}));
""")
time.sleep(0.4)

# alice runs /summary
ev1("document.getElementById('msgInput').value='/summary'")
ev1("document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}))")
got = wait(lambda: "Standup summary" in (ev1("document.getElementById('messages').innerText") or ""), 3)
check("/summary renders summary card", got)
txt = ev1("document.getElementById('messages').innerText") or ""
check("summary includes alice", "alice" in txt)
check("summary includes bob", "bob" in txt)
check("summary shows alice's today", "working on feature B" in txt)
check("summary shows bob's today", "deploy to staging" in txt)

# bob also sees the summary (broadcast)
txt2 = ev2("document.getElementById('messages').innerText") or ""
check("summary broadcast to bob", "Standup summary" in txt2)

# regular chat still works
ev1("document.getElementById('msgInput').value='normal message'")
ev1("document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}))")
got = wait(lambda: "normal message" in (ev2("document.getElementById('messages').innerText") or ""), 2)
check("normal chat still works", got)

close(t1, ws1); close(t2, ws2)
p = sum(1 for s,_,_ in results if s=="PASS")
f = sum(1 for s,_,_ in results if s=="FAIL")
print(f"\n{p} passed, {f} failed")
exit(0 if f==0 else 1)
