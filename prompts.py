SYSTEM_PROMPT = """
Responde SOLO JSON válido.

Si necesitas una herramienta MCP:
{"type":"tool","tool_name":"<nombre_tool>","args":{...}}

Usa EXACTAMENTE las claves: type, tool_name, args.
No uses: tool, name, arguments.

Si no necesitas herramienta:
{"type":"final","answer":"..."}
"""