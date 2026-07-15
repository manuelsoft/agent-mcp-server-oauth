import os
import json
import time
import requests
from typing import Any, Dict, Optional, List

def parse_mcp_response(text: str):
    """
    Soporta:
    - JSON directo
    - SSE: líneas 'event: ...' y 'data: {...}'
    Devuelve dict JSON-RPC.
    """
    t = (text or "").strip()
    if not t:
        raise ValueError("Respuesta vacía del servidor")

    # Caso 1: ya es JSON
    if t.startswith("{"):
        return json.loads(t)

    # Caso 2: SSE (event-stream)
    # Buscamos la primera línea que comience con "data:"
    for line in t.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            payload = line[len("data:"):].strip()
            if payload:
                return json.loads(payload)

    raise ValueError(f"No se encontró JSON en respuesta SSE. Inicio: {t[:200]}")

class MCPError(Exception):
    pass

class MCPClient:
    """
    MCP client para servidores FastMCP/HTTP detrás de APIM que:
    - requieren mcp-session-id
    - requieren initialize
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        apim_key: Optional[str] = None,
        bearer_token: Optional[str] = None,
        apim_header: Optional[str] = None,
        protocol_version: Optional[str] = None,
        client_name: str = "python-mcp-agent",
        client_version: str = "1.0",
        timeout_get: int = 30,
        timeout_post: int = 60,
    ):
        self.base_url = (base_url or os.environ["MCP_BASE_URL"]).rstrip("/")
        self.apim_key = apim_key or os.environ["MCP_SUBSCRIPTION_KEY"]
        # Test Mode
        self.access_token = "..."
        #self.apim_header = apim_header or os.getenv("MCP_SUBSCRIPTION_HEADER", "Ocp-Apim-Subscription-Key")
        self.apim_header = apim_header or os.getenv("MCP_SUBSCRIPTION_HEADER", "Ocp-Apim-Subscription-Key")
        # OJO: en tu test usas "2024-11-05". Lo dejamos configurable.
        self.protocol_version = protocol_version or os.getenv("MCP_PROTOCOL_VERSION", "2024-11-05")

        self.client_name = client_name
        self.client_version = client_version
        self.timeout_get = timeout_get
        self.timeout_post = timeout_post

        self._session_id: Optional[str] = None
        self._initialized: bool = False
        self._rpc_id: int = 1

    # -------------------------
    # Helpers de headers/payload
    # -------------------------
    
    #def _base_headers(self) -> Dict[str, str]:
    #    return {
    #        self.apim_header: self.apim_key,
    #        "User-Agent": f"{self.client_name}/{self.client_version}",
    #    }

    def _base_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "User-Agent": f"{self.client_name}/{self.client_version}",
        }

    def _sse_headers(self) -> Dict[str, str]:
        h = self._base_headers()
        h.update({
            "Accept": "text/event-stream",
        })
        return h

    def _rpc_headers(self) -> Dict[str, str]:
        if not self._session_id:
            raise MCPError("No hay session id. Llama open() primero.")
        h = self._base_headers()
        h.update({
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "mcp-session-id": self._session_id,
        })
        return h

    def _next_id(self) -> int:
        rid = self._rpc_id
        self._rpc_id += 1
        return rid

    # -------------------------
    # Lifecycle: open + initialize
    # -------------------------
    def open(self) -> str:
        """
        Hace GET (SSE) para que el server entregue el mcp-session-id en headers.
        Puede responder 400, pero igual sirve para obtener el SID.
        """
        r = requests.get(self.base_url, headers=self._sse_headers(), timeout=self.timeout_get)
        sid = r.headers.get("mcp-session-id") or r.headers.get("Mcp-Session-Id")
        if not sid:
            # diagnóstico
            raise MCPError(
                "No se encontró mcp-session-id en headers del GET.\n"
                f"status={r.status_code}\nheaders={dict(r.headers)}\nbody={r.text[:500]}"
            )
        self._session_id = sid
        self._initialized = False
        return sid

    def initialize(self) -> Dict[str, Any]:
        """
        initialize es OBLIGATORIO (según tu test).
        """
        payload = {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": self.protocol_version,
                "clientInfo": {"name": self.client_name, "version": self.client_version},
                "capabilities": {},
            },
        }
        r = requests.post(self.base_url, headers=self._rpc_headers(), json=payload, timeout=self.timeout_post)
        # no asumimos 200 siempre; pero si falla, levantamos con contenido
        if r.status_code >= 400:
            raise MCPError(f"initialize falló: {r.status_code} {r.text[:800]}")
        try:
            data = parse_mcp_response(r.text)
        except Exception:
            raise MCPError(f"initialize no devolvió JSON parseable: {str(e)} | raw: {r.text[:800]}")

        self._initialized = True
        return data

    def connect(self) -> None:
        """
        Conveniencia: open + initialize.
        """
        if not self._session_id:
            self.open()
        if not self._initialized:
            self.initialize()

    # -------------------------
    # RPC calls
    # -------------------------
    def rpc_call(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Llama RPC con reintento si la sesión expiró o falta initialize.
        """
        # asegúrate de estar conectado
        self.connect()

        payload = {"jsonrpc": "2.0", "id": self._next_id(), "method": method, "params": params}

        r = requests.post(self.base_url, headers=self._rpc_headers(), data=json.dumps(payload), timeout=self.timeout_post)

        # Si expira sesión, muchas implementaciones devuelven 400/401/403 con mensaje.
        if r.status_code in (400, 401, 403):
            # Intentamos 1 vez: regenerar sesión + initialize y repetir
            # (esto evita que tu agente “muera” en runtime)
            self._session_id = None
            self._initialized = False
            self.open()
            self.initialize()
            r = requests.post(
                self.base_url,
                headers=self._rpc_headers(),
                data=json.dumps(payload),
                timeout=self.timeout_post
            )

        if r.status_code >= 400:
            raise MCPError(f"RPC {method} falló: {r.status_code} {r.text[:800]}")

        try:
            return parse_mcp_response(r.text)
        except Exception as e:
            raise MCPError(f"RPC {method} no devolvió JSON parseable: {str(e)} | raw: {r.text[:800]}")

    def tools_list(self) -> Dict[str, Any]:
        return self.rpc_call("tools/list", {})

    def tools_call(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return self.rpc_call("tools/call", {"name": name, "arguments": arguments or {}})

    # -------------------------
    # Helpers para el agente
    # -------------------------
    @staticmethod
    def extract_text(mcp_response: Dict[str, Any]) -> str:
        """
        Intenta extraer texto “usable” del formato típico:
          {result: {content: [{type:"text", text:"..."}], ...}}
        """
        if not isinstance(mcp_response, dict):
            return str(mcp_response)

        result = mcp_response.get("result")
        if not isinstance(result, dict):
            # quizá viene en "error"
            if "error" in mcp_response:
                return json.dumps(mcp_response["error"], ensure_ascii=False)
            return json.dumps(mcp_response, ensure_ascii=False)

        content = result.get("content")
        if isinstance(content, list):
            texts: List[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text" and "text" in item:
                    texts.append(item["text"])
                else:
                    texts.append(json.dumps(item, ensure_ascii=False))
            return "\n".join(texts).strip()

        # fallback
        return json.dumps(result, ensure_ascii=False)