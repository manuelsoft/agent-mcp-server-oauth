import json
from dotenv import load_dotenv

from llm_foundry import chat_complete
from mcp_client import MCPClient
from prompts import SYSTEM_PROMPT

def run_agent(user_input: str, mcp: MCPClient) -> str:
    """
    Usa el mismo MCPClient (misma sesión) para todas las iteraciones.
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_input},
    ]

    raw = chat_complete(messages)

    # 1) Intentar leer JSON (tool call o final)
    try:
        plan = json.loads(raw.strip())
    except Exception:
        # El modelo respondió texto normal
        return raw

    # 2) Si el modelo pidió tool
    if plan.get("type") == "tool":
        tool_name = plan.get("tool_name") or plan.get("name") or plan.get("tool")
        if not tool_name:
            return f"El modelo devolvió tool sin nombre válido: {plan}"

        args = plan.get("args", {})

        # Llamada MCP (con session + initialize ya hecho)
        tool_result = mcp.tools_call(tool_name, args)

        # Detectar error MCP real
        if isinstance(tool_result, dict):
            if "error" in tool_result:
                return f"Error MCP (JSON-RPC): {json.dumps(tool_result['error'], ensure_ascii=False)}"

            result = tool_result.get("result", {})
            if isinstance(result, dict) and result.get("isError") is True:
                # normalmente el texto de error viene en content
                err_text = MCPClient.extract_text(tool_result)
                return f"Error en herramienta '{tool_name}': {err_text}"

        # Pasar al LLM resultado "limpio"
        tool_text = MCPClient.extract_text(tool_result)

        messages.append({"role": "assistant", "content": raw})
        messages.append({
            "role": "user",
            "content": f"Resultado de herramienta (tool={tool_name}):\n{tool_text}\n\nAhora responde al usuario con la respuesta final."
        })
        final = chat_complete(messages)
        return final

    # 3) Si el modelo respondió final JSON
    if plan.get("type") == "final":
        return plan.get("answer", "")

    # 4) Fallback
    return raw


if __name__ == "__main__":
    load_dotenv()

    #  Crear UNA sola instancia (una sola sesión)
    mcp = MCPClient()
    mcp.connect()

    # Esto es una consulta al tools/call hello directo en modo test
    #print("== Test directo tools/call hello ==")
    #res = mcp.tools_call("hello", {"name": "Manuel"})
    #print(json.dumps(res, indent=2, ensure_ascii=False))
    #print("== Texto extraído ==")
    #print(MCPClient.extract_text(res))

    # (Opcional) Ver tools al inicio
    tools = mcp.tools_list()
    print("== Tools disponibles en el MCP ==")
    print(json.dumps(tools, indent=2, ensure_ascii=False))

    # Loop interactivo
    while True:
        user_input = input("\nTú: ").strip()
        if user_input.lower() in {"exit", "quit"}:
            break

        response = run_agent(user_input, mcp)
        print("\nAgente:", response)