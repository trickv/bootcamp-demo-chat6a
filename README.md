# chat6

Super simple in-memory group chat.

## Run

```
pip install -r requirements.txt
python server.py
```

Open http://localhost:8000 — enter a name, chat. Open another tab for a second identity.

- In-memory only, last 1000 messages retained.
- WebSockets at `/ws`.
- No cookies, no login.
