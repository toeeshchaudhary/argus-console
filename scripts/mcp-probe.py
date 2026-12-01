"""Minimal MCP client check: list tools and call one."""
import json
import sys
import urllib.request

PORT = sys.argv[1] if len(sys.argv) > 1 else "8080"
TOOL = sys.argv[2] if len(sys.argv) > 2 else None
URL = f"http://localhost:{PORT}/mcp"


def post(payload, sid=None):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    if sid:
        req.add_header("Mcp-Session-Id", sid)
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read().decode()
        return r.headers.get("Mcp-Session-Id"), (json.loads(raw) if raw.strip() else {"status": r.status})


sid, init = post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                             "clientInfo": {"name": "probe", "version": "1"}}})
post({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
_, tools = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
names = [t["name"] for t in tools.get("result", {}).get("tools", [])]
print(f"port {PORT}: {len(names)} tools ->", ", ".join(names))
if TOOL:
    _, res = post({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                   "params": {"name": TOOL, "arguments": {"track_id": "TRK-02"}}}, sid)
    text = res.get("result", {}).get("content", [{}])[0].get("text", "")
    print(f"call {TOOL}:", text[:200])
