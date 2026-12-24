"""As listas que os sites desenham: ler, abrir, escolher e avisar quando a opção não existe.

O texto escrito na caixa fica lá e parece certo, mas o site só aceita a opção escolhida. Aconteceu num ERP de verdade.

Uso: python tests/e2e/listas_windows.py [CAMINHO_DO_NAVEGADOR]
"""

import json
import re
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

LISTA = "Escolha um módulo do sistema"


class Quieto(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


servidor = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quieto, directory=str(AQUI)))
threading.Thread(target=servidor.serve_forever, daemon=True).start()
endereco = f"http://127.0.0.1:{servidor.server_port}/listas.html"
programa = sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files\Google\Chrome\Application\chrome.exe"
navegador = subprocess.Popen(comando(programa, endereco), stderr=subprocess.DEVNULL)
f = Ferramentas(Mao(), lambda titulo, detalhes, sempre="": True)
problemas = []


def conferir(o_que, certo, extra=""):
    print(f"  {'certo: ' if certo else 'ERRADO:'} {o_que} {'' if certo else extra}", flush=True)
    if not certo:
        problemas.append(o_que)


def usar(nome, **dados):
    t = time.perf_counter()
    texto, erro = f.usar(nome, dados)
    print(f"{nome} {time.perf_counter() - t:.1f}s {'ERRO ' if erro else ''}{texto[:420]}", flush=True)
    return json.loads(texto)


def ler():
    return f._ler(f.apelidos[janela])


def campo(nome):
    return next((c for c in ler().campos if c.rotulo == nome), None)


def escolhidos():
    """O que a página diz que foi escolhido, e não o que aparece escrito."""
    textos = " ".join(ler().textos)
    achado = re.search(r"Escolhido: (\{.*?\})", textos)
    return json.loads(achado[1]) if achado else {}


def preencher(**valores):
    ids = {normal: campo(nome).id for normal, nome in NOMES.items() if normal in valores}
    f.telas[janela] = ler()
    return usar("preencher", janela=janela, campos=[{"campo": ids[k], "valor": v} for k, v in valores.items()])


NOMES = {"modulo": LISTA, "periodo": "Período", "formato": "Formato", "filial": "Filial"}
limite = time.time() + 60
while time.time() < limite:
    abertas = json.loads(f.usar("listar_janelas", {})[0])["janelas"]
    if janela := next((j["id"] for j in abertas if "Execução de Scripts" in j["titulo"]), ""):
        break
    time.sleep(0.5)
time.sleep(1.5)
limite = time.time() + 20
while not campo(LISTA) and time.time() < limite:
    time.sleep(0.5)
lidos = {c.rotulo: (c.tipo, c.valor) for c in ler().campos}
conferir("leu as quatro listas, todas vazias", lidos == dict.fromkeys(NOMES.values(), ("lista", "")), lidos)

print("1. Clica no nome da lista, e depois na opção", flush=True)
aberta = usar("clicar", janela=janela, botao=LISTA)["conteudo_da_tela"].get("lista_aberta", [])
conferir("a lista abriu e veio na resposta", "Vendas com impostos" in aberta, aberta)
usar("clicar", janela=janela, botao="Vendas com impostos")
conferir("a página aceitou a opção", escolhidos() == {"modulo": "Vendas com impostos"}, escolhidos())
conferir("e o campo mostra ela", campo(LISTA).valor == "Vendas com impostos", campo(LISTA))

print("2. Preenche todas de uma vez, sem o nome exato", flush=True)
feito = preencher(modulo="relatorio 27", periodo="mes passado", formato="pdf", filial="recife")
conferir("conferiu as quatro", all(c["conferido"] for c in feito["campos"]), feito)
certos = {"modulo": "Relatório 27", "periodo": "Mês passado", "formato": "PDF", "filial": "Recife"}
conferir("a página aceitou as quatro", escolhidos() == certos, escolhidos())

print("3. Uma opção que não existe", flush=True)
(feito,) = preencher(modulo="folha de pagamento")["campos"]
conferir("avisou, e disse quais há", not feito["conferido"] and "Vendas com impostos" in feito["motivo"], feito)
conferir(
    "o que já estava escolhido ficou", escolhidos() == certos and campo(LISTA).valor == "Relatório 27", campo(LISTA)
)
conferir("e a lista fechou", not ler().abertas)

print("PROBLEMAS:", problemas or "nenhum", flush=True)
fechar(navegador)
sys.exit(bool(problemas))
