"""Drive Chrome via CDP to test chat6 end-to-end."""
import json
import time
import urllib.request
import websocket  # from websocket-client


CDP = "http://localhost:9222"


def http_json(path):
    return json.loads(urllib.request.urlopen(f"{CDP}{path}").read())


class Tab:
    def __init__(self, url):
        info = urllib.request.urlopen(
            urllib.request.Request(f"{CDP}/json/new?{urllib.parse.quote(url, safe=':/?=&')}", method="PUT")
        ).read()
        self.info = json.loads(info)
        self.id = self.info["id"]
        self.ws = websocket.create_connection(self.info["webSocketDebuggerUrl"], timeout=10)
        self._msg_id = 0
        self.send("Page.enable")
        self.send("Runtime.enable")

    def send(self, method, params=None):
        self._msg_id += 1
        mid = self._msg_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            raw = self.ws.recv()
            data = json.loads(raw)
            if data.get("id") == mid:
                if "error" in data:
                    raise RuntimeError(data["error"])
                return data.get("result", {})

    def eval(self, expr, await_promise=False):
        r = self.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r.get("result", {}).get("value")

    def close(self):
        try: self.ws.close()
        except: pass
        try:
            urllib.request.urlopen(f"{CDP}/json/close/{self.id}").read()
        except: pass


import urllib.parse

results = []
def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    results.append((status, name, detail))
    print(f"[{status}] {name}{(' — ' + detail) if detail else ''}")


def wait_for(fn, timeout=5, interval=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = fn()
            if v: return v
        except Exception:
            pass
        time.sleep(interval)
    return None


URL = "http://localhost:8000/"

print("=== Test 1: Join + basic send ===")
t1 = Tab(URL)
time.sleep(0.5)
# Fill join form as alice
t1.eval("document.getElementById('nameInput').value = 'alice'")
t1.eval("document.getElementById('joinForm').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
# Wait for ws open
ok = wait_for(lambda: t1.eval("ws && ws.readyState === 1"))
check("t1 websocket opened", ok)
# URL should now contain ?name=alice
url1 = t1.eval("location.href")
check("URL has ?name=alice", "name=alice" in url1, url1)

print("\n=== Test 2: Second tab joins as bob ===")
t2 = Tab(URL)
time.sleep(0.3)
t2.eval("document.getElementById('nameInput').value = 'bob'")
t2.eval("document.getElementById('joinForm').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
ok = wait_for(lambda: t2.eval("ws && ws.readyState === 1"))
check("t2 websocket opened", ok)

# alice should have received "bob joined" system message
time.sleep(0.5)
got = t1.eval("document.getElementById('messages').innerText")
check("alice sees 'bob joined'", "bob joined" in got, repr(got)[:200])

print("\n=== Test 3: alice sends message, bob receives ===")
t1.eval("document.getElementById('msgInput').value = 'hello from alice'")
t1.eval("document.getElementById('composer').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
ok = wait_for(lambda: "hello from alice" in (t2.eval("document.getElementById('messages').innerText") or ""), timeout=3)
check("bob receives alice's message", ok)

print("\n=== Test 4: bob replies, alice receives ===")
t2.eval("document.getElementById('msgInput').value = 'hi alice!'")
t2.eval("document.getElementById('composer').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
ok = wait_for(lambda: "hi alice!" in (t1.eval("document.getElementById('messages').innerText") or ""), timeout=3)
check("alice receives bob's message", ok)

print("\n=== Test 5: Third tab (charlie) gets history on connect ===")
t3 = Tab(URL)
time.sleep(0.3)
t3.eval("document.getElementById('nameInput').value = 'charlie'")
t3.eval("document.getElementById('joinForm').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
ok = wait_for(lambda: t3.eval("ws && ws.readyState === 1"))
check("t3 websocket opened", ok)
time.sleep(0.5)
hist = t3.eval("document.getElementById('messages').innerText") or ""
check("charlie sees prior message from alice", "hello from alice" in hist, repr(hist)[:200])
check("charlie sees prior message from bob", "hi alice!" in hist)

print("\n=== Test 6: ?name= auto-join on refresh ===")
t4 = Tab(URL + "?name=dave")
time.sleep(0.8)
# Join view should be hidden, ws connected
hidden = t4.eval("document.getElementById('joinView').classList.contains('hidden')")
check("auto-join hides join view", hidden)
ok = wait_for(lambda: t4.eval("ws && ws.readyState === 1"))
check("auto-join opens websocket", ok)
who = t4.eval("document.getElementById('who').innerText")
check("auto-join sets name to dave", "dave" in (who or ""), who)

# dave sends, everyone else receives
t4.eval("document.getElementById('msgInput').value = 'dave here'")
t4.eval("document.getElementById('composer').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
ok = wait_for(lambda: "dave here" in (t1.eval("document.getElementById('messages').innerText") or ""), timeout=3)
check("alice receives dave's message", ok)

print("\n=== Test 7: HTML escaping (XSS safety) ===")
t1.eval("document.getElementById('msgInput').value = '<img src=x onerror=window.__pwn=1>'")
t1.eval("document.getElementById('composer').dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}))")
time.sleep(0.6)
pwned = t2.eval("window.__pwn === 1")
check("XSS payload not executed in bob's tab", not pwned)
raw = t2.eval("document.getElementById('messages').innerText") or ""
check("XSS payload rendered as text", "<img" in raw)

print("\n=== Test 8: Disconnect shows 'left' broadcast ===")
t2.close()
ok = wait_for(lambda: "bob left" in (t1.eval("document.getElementById('messages').innerText") or ""), timeout=3)
check("alice sees 'bob left' after t2 closes", ok)

# Cleanup
for t in (t1, t3, t4):
    t.close()

print("\n=== Summary ===")
passed = sum(1 for s,_,_ in results if s == "PASS")
failed = sum(1 for s,_,_ in results if s == "FAIL")
print(f"{passed} passed, {failed} failed")
exit(0 if failed == 0 else 1)
