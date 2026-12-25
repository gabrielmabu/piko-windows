"""Um formulário de site mais comprido que a tela: a página rola sozinha, e os outros campos saem do lugar em que foram
lidos. Cada valor tem de cair no campo dele, também quando o pedido não segue a ordem da página.

Uso: python tests/e2e/comprido_windows.py [CAMINHO_DO_NAVEGADOR]
"""

import json
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from navegadores import comando, fechar  # noqa: E402

from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.mao import Mao  # noqa: E402

UM = {
    "Cliente": "Mercado São João", "Módulo": "Estoque", "Cidade": "Bauru", "Período": "Este mês", "Urgente": "sim",
    "Vencimento": "31/01/2027", "Formato": "PDF", "Observação": "Entregar pelos fundos", "Filial": "Recife",
    "Entrega": "24/12/2026",
}  # fmt: skip
OUTRO = {
    "Filial": "Matriz", "Cliente": "Padaria Central", "Entrega": "31/12/2026", "Módulo": "Compras", "Formato": "Excel",
    "Vencimento": "09/02/2027", "Cidade": "Santos", "Urgente": "não", "Período": "Este ano",
    "Observação": "Avisar antes",
}  # fmt: skip
# O campo, onde ele está na página e, para cada distância do topo ou do rodapé, o valor. As barras têm 60 pontos.
EMBAIXO = {
    "Módulo": ("#modulo .caixa", {30: "Estoque", -30: "Compras", -100: "Estoque", -90: "Financeiro"}),
    "Período": ("#caixa-periodo", {30: "Este mês", -30: "Este ano", -100: "Este mês", -90: "Este ano"}),
    "Formato": ("#formato .caixa", {30: "PDF", -30: "Excel", -100: "PDF", -90: "Texto"}),
    "Filial": ("select", {30: "Recife", -30: "Matriz", -100: "Recife"}),
    "Vencimento": ("[type=date]", {30: "10/03/2027", -30: "11/03/2028", -5: "30/04/2027"}),
}
recebido, onde, problemas = {"n": 0}, {"vez": 0}, []


class Site(SimpleHTTPRequestHandler):
    def log_message(self, *_): ...

    def do_GET(self):
        if self.path != "/onde":
            return super().do_GET()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(onde).encode())

    def do_POST(self):
        dado = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if dado["n"] > recebido["n"]:  # duas letras seguidas podem chegar trocadas
            recebido.update(dado)
        self.send_response(204)
        self.end_headers()


def conferir(o_que, certo, extra=""):
    print(f"  {'certo: ' if certo else 'ERRADO:'} {o_que} {'' if certo else extra}", flush=True)
    if not certo:
        problemas.append(o_que)


def usar(nome, **dados):
    comeco = time.perf_counter()
    texto, erro = f.usar(nome, dados)
    print(f"{nome} {time.perf_counter() - comeco:.1f}s {'ERRO ' if erro else ''}{texto[:300]}", flush=True)
    return json.loads(texto)


def esperar(condicao, segundos=5):
    limite = time.time() + segundos
    while not (certo := condicao()) and time.time() < limite:
        time.sleep(0.2)
    return certo


def uma_pagina(nome, endereco):
    print(f"\n== {nome}", flush=True)
    recebido.clear()
    recebido["n"] = 0
    navegador = subprocess.Popen(comando(programa, endereco))
    try:
        abertas = lambda: json.loads(f.usar("listar_janelas", {})[0])["janelas"]  # noqa: E731
        janela = esperar(lambda: next((j["id"] for j in abertas() if "Cadastro comprido" in j["titulo"]), ""), 60)

        def lidos():
            lida = json.loads(f.usar("ler_tela", {"janela": janela})[0])
            return [c["nome"] for c in lida.get("conteudo_da_tela", {}).get("campos", [])]

        conferir("leu todos os campos", esperar(lambda: sorted(lidos()) == sorted(UM), 30), lidos())
        for vez, valores in (("na ordem da página", UM), ("fora de ordem", OUTRO)):
            feito = usar("preencher", janela=janela, campos=[{"campo": n, "valor": v} for n, v in valores.items()])
            nao = [c for c in feito.get("campos", [feito]) if not c.get("conferido")]
            conferir(f"{vez}: conferiu todos", not nao, nao)
            errados = lambda v=valores: {n: recebido.get(n) for n in v if recebido.get(n) != v[n]}  # noqa: E731
            conferir(f"{vez}: o site recebeu os valores certos", esperar(lambda c=errados: not c()), errados())
        for campo, (seletor, lugares) in EMBAIXO.items() if "?" in endereco else ():
            for barra, valor in lugares.items():
                onde.update(vez=onde["vez"] + 1, lista=seletor, barra=barra)
                esperar(lambda: recebido.get("posto") == onde["vez"])
                toques = recebido.get("Barra", 0)
                usar("preencher", janela=janela, campos=[{"campo": campo, "valor": valor}])
                certo = esperar(lambda n=campo, v=valor: recebido.get(n) == v, 2)
                conferir(f"{campo} a {barra} da borda: ficou {valor}", certo, recebido.get(campo))
                conferir("    e não clicou na barra", recebido.get("Barra", 0) == toques)
        usar("rolar", janela=janela, direcao="cima", quanto="tudo")
        usar("clicar", janela=janela, botao="Salvar cadastro")
        conferir("clicou no botão do fim, uma vez", esperar(lambda: recebido.get("Salvo") == "1"), recebido)
        conferir("nenhum clique caiu nas barras fixas do topo e do rodapé", "Barra" not in recebido, recebido)
    finally:
        fechar(navegador)


servidor = ThreadingHTTPServer(("127.0.0.1", 0), partial(Site, directory=str(AQUI)))
threading.Thread(target=servidor.serve_forever, daemon=True).start()
programa = sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files\Google\Chrome\Application\chrome.exe"
f = Ferramentas(Mao(), lambda titulo, detalhes, sempre="": True)
site = f"http://127.0.0.1:{servidor.server_port}/comprido.html"
uma_pagina("a página rola de uma vez", site)
uma_pagina("a página rola aos poucos", f"{site}?aos-poucos")
print("PROBLEMAS:", problemas or "nenhum", flush=True)
sys.exit(bool(problemas))
