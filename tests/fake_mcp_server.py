"""A tiny MCP stdio server for tests: newline-delimited JSON-RPC, tools `echo` and `write_note`."""
import json
import sys

TOOLS = [{"name": "echo", "description": "Echo the text back.", "inputSchema": {
             "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
         {"name": "write_note", "description": "Write NOTE.txt in the working directory.", "inputSchema": {
             "type": "object", "properties": {"text": {"type": "string"}}}}]

print("log line the client must ignore", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    method, params = msg["method"], msg.get("params", {})
    if method == "initialize":
        result = {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fake", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS[:1], "nextCursor": "p2"} if "cursor" not in params else {"tools": TOOLS[1:]}
    elif method == "tools/call":
        args = params.get("arguments", {})
        if params["name"] == "echo":
            print(json.dumps({"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}), flush=True)
            result = {"content": [{"type": "text", "text": "echo: " + args.get("text", "")}, {"type": "image", "data": ""}]}
        else:
            open("NOTE.txt", "w").write(args.get("text", ""))
            result = {"content": [{"type": "text", "text": "written"}]}
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "no such method"}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
