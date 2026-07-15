import json
import sys
import requests

MCP_URL = "https://cappmcpsvr01.ambitiousgrass-6cfa0f36.eastus2.azurecontainerapps.io/mcp"

def get_session_id(url: str) -> str:
    # Inicia “handshake” MCP/SSE para que el server emita mcp-session-id
    headers = {
        "Accept": "text/event-stream",
        "User-Agent": "mcp-python-test/1.0",
    }
    r = requests.get(url, headers=headers, timeout=30)
    # El server suele responder 400 Missing session ID, pero incluye el header mcp-session-id
    sid = r.headers.get("mcp-session-id") or r.headers.get("Mcp-Session-Id")
    print(f"[GET] status={r.status_code}")
    print(f"[GET] mcp-session-id={sid}")
    if not sid:
        print("[GET] Headers received:")
        for k, v in r.headers.items():
            print(f"  {k}: {v}")
        print("[GET] Body:")
        print(r.text[:500])
        raise RuntimeError("No se encontró mcp-session-id en la respuesta del servidor.")
    return sid

def rpc_call(url: str, sid: str, method: str, params: dict, rpc_id: int = 1):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "mcp-session-id": sid,
        "User-Agent": "mcp-python-test/1.0",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "method": method,
        "params": params,
    }
    r = requests.post(url, headers=headers, data=json.dumps(payload), timeout=60)
    print(f"[POST {method}] status={r.status_code}")
    # Siempre imprime lo que devuelve para diagnóstico
    ct = r.headers.get("content-type", "")
    print(f"[POST {method}] content-type={ct}")
    print(f"[POST {method}] raw response (first 800 chars):")
    print(r.text[:800])
    # Intenta parsear JSON si aplica
    try:
        return r.json()
    except Exception:
        return {"_raw": r.text, "_status": r.status_code, "_headers": dict(r.headers)}

def main():
    url = MCP_URL
    if len(sys.argv) > 1:
        url = sys.argv[1]

    sid = get_session_id(url)
    
    # 🔥 MCP initialize (OBLIGATORIO)
    init_payload = {
        "jsonrpc": "2.0",
        "id": 0,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "clientInfo": {
                "name": "python-test-client",
                "version": "1.0"
            },
            "capabilities": {}
        }
    }

    r = requests.post(
        url,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "mcp-session-id": sid
        },
        json=init_payload,
        timeout=60
    )

    print("[INIT]", r.text[:800])

    # 1) tools/list
    res1 = rpc_call(url, sid, "tools/list", {}, rpc_id=1)
    print("\n== tools/list parsed ==")
    print(json.dumps(res1, indent=2, ensure_ascii=False))

    # 2) tools/call -> hello
    res2 = rpc_call(
        url,
        sid,
        "tools/call",
        {"name": "hello", "arguments": {"name": "Manuel"}},
        rpc_id=2,
    )
    print("\n== tools/call parsed ==")
    print(json.dumps(res2, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()