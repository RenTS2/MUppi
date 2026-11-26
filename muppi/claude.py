"""Cliente mínimo da API do Claude (Anthropic). Só é usado se o usuário ligar a IA e cadastrar a própria chave."""
import json
import re
import urllib.error
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"


def _extrair_json(texto):
    texto = re.sub(r"^```(?:json)?|```$", "", texto.strip(), flags=re.M).strip()
    ini = min([i for i in (texto.find("["), texto.find("{")) if i >= 0], default=-1)
    fim = max(texto.rfind("]"), texto.rfind("}"))
    if ini < 0 or fim < ini:
        raise ValueError("resposta sem JSON")
    return json.loads(texto[ini:fim + 1])


def claude_json(chave, modelo, sistema, usuario, max_tokens=3000, timeout=90):
    corpo = {"model": modelo, "max_tokens": max_tokens, "system": sistema,
             "messages": [{"role": "user", "content": usuario}]}
    req = urllib.request.Request(API_URL, data=json.dumps(corpo).encode("utf-8"), method="POST", headers={
        "x-api-key": chave, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            dados = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Claude API {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
    texto = "".join(b.get("text", "") for b in dados.get("content", []) if b.get("type") == "text")
    return _extrair_json(texto)
