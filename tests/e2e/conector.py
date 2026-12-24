"""Conversa com o Piko como o aplicativo do Claude faz: MCP pela entrada e saída padrão."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

LICAO = """tipo = "como"
quando = ["fechar o caixa"]
programa = "caixa"
janela = "Caixa"
[[passos]]
janela = "Caixa"
escrever = "Dia"
valor = "1"
muda = true
"""


async def principal():
    comando = os.environ.get("PIKO_CONECTOR", "").split() or [sys.executable, "-m", "piko", "conector"]
    # Como no computador da pessoa: sem isto, o teste passaria mesmo com o acento chegando errado.
    ambiente = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    licoes = Path(ambiente.setdefault("PIKO_PASTA", tempfile.mkdtemp())) / "licoes"
    licoes.mkdir(parents=True, exist_ok=True)
    (licoes / "como-fechar-o-caixa.toml").write_text(LICAO, encoding="utf-8")
    p = StdioServerParameters(command=comando[0], args=comando[1:], env=ambiente)
    async with stdio_client(p) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        print([t.name for t in (await s.list_tools()).tools])
        r = await s.call_tool("listar_janelas", {})
        assert not r.is_error and "janelas" in (lista := json.loads(r.content[0].text))
        (tarefa,) = lista["tarefas_ensinadas"]
        assert (tarefa["licao"], tarefa["muda"]) == ("como-fechar-o-caixa", ["Dia"]), tarefa
        r = await s.call_tool("seguir_licao", {"licao": tarefa["licao"], "valores": [], "do_passo": 1})
        assert r.is_error and "falta o valor de Dia" in r.content[0].text, r.content[0].text
        r = await s.call_tool("ler_tela", {"janela": "LIQUIDAÇÕES"})
        assert r.is_error and "LIQUIDAÇÕES" in r.content[0].text, r.content[0].text
        pedido = {"titulo": "Teste", "colunas": ["Produto", "Valor"], "linhas": [["Água", "12,50"]]}
        r = await s.call_tool("criar_planilha", pedido)
        assert not r.is_error, r.content[0].text
        assert os.path.getsize(json.loads(r.content[0].text)["arquivo"]) > 1000
        # Ninguém clica no cartão. O aplicativo do Claude espera 60 segundos por resposta, e depois fecha o Piko.
        inicio = time.monotonic()
        r = await s.call_tool("abrir_site", {"endereco": "https://loja.exemplo.com.br/pedido"})
        espera, passou = json.loads(r.content[0].text), time.monotonic() - inicio
        assert espera["situacao"] == "espera a pessoa" and passou < 55, (espera, passou)
        r = await s.call_tool("listar_janelas", {})
        assert r.is_error and "chame andamento" in r.content[0].text, r.content[0].text
        print(f"CONECTOR OK, com o cartão aberto há {passou:.0f} s")


anyio.run(principal)
