import base64, json, sys, time, urllib.request, urllib.parse
import websocket

CDP = "http://localhost:9222"
url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/?name=alice"
out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/chat6.png"

info = json.loads(urllib.request.urlopen(urllib.request.Request(
    f"{CDP}/json/new?{urllib.parse.quote(url, safe=':/?=&')}", method="PUT")).read())
ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=15)
mid = 0
def cmd(method, params=None):
    global mid
    mid += 1
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        d = json.loads(ws.recv())
        if d.get("id") == mid:
            return d.get("result", {})

cmd("Page.enable")
cmd("Emulation.setDeviceMetricsOverride", {"width":1280,"height":900,"deviceScaleFactor":1,"mobile":False})
time.sleep(1.5)
# Send a couple messages so UI has content
cmd("Runtime.evaluate", {"expression": """
  (async () => {
    await new Promise(r=>setTimeout(r,400));
    document.getElementById('msgInput').value='hey everyone!';
    document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}));
    await new Promise(r=>setTimeout(r,200));
    document.getElementById('msgInput').value='testing the UI';
    document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true,bubbles:true}));
  })()
""", "awaitPromise": True})
time.sleep(0.8)
r = cmd("Page.captureScreenshot", {"format": "png"})
open(out, "wb").write(base64.b64decode(r["data"]))
print(out)
urllib.request.urlopen(f"{CDP}/json/close/{info['id']}").read()
