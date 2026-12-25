"""Os campos que o próprio navegador desenha: data, mês, hora e número. Num navegador em inglês, o mês vem antes do
dia, e a hora tem AM e PM. O que vale é o que o site recebe.

Uso: python tests/e2e/datas_windows.py [CAMINHO_DO_NAVEGADOR]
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

programa = sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files\Google\Chrome\Application\chrome.exe"
no_firefox = "firefox" in programa.lower()
MES = ("2026-12",) * 2 if no_firefox else ("12/2026", "2026-12")  # nele, o campo de mês é uma caixa de texto comum
# Como a página abre, e o que a pessoa vê em cada campo.
NO_COMECO = {
    "Cliente": "", "De": "", "Até": "31/01/2026", "Quantidade": "", "Desconto": "1.5", "Competência": "", "Hora": "",
    "Saída": "00:10", "Entrega": "", "Neste ano": "01/03/2026", "Dia": "", "Mês": "", "Ano": "", "Busca": "",
    "E-mail": "", "Telefone": "",
}  # fmt: skip
# O que se pede, e o que o site tem de receber.
UM = {
    "Cliente": ("Mercado São João",) * 2, "De": ("24/12/2026", "2026-12-24"), "Até": ("2026-12-31", "2026-12-31"),
    "Quantidade": ("150",) * 2, "Desconto": ("1.234,5", "1234.5"), "Competência": MES, "Hora": ("14:30",) * 2,
    "Saída": ("12:00",) * 2, "Entrega": ("24/12/2026 14:30", "2026-12-24T14:30"),
    "Neste ano": ("05/11/2026", "2026-11-05"), "Dia": ("9",) * 2, "Mês": ("8",) * 2, "Ano": ("1990",) * 2,
    "Busca": ("arroz",) * 2, "E-mail": ("ana@exemplo.com",) * 2, "Telefone": ("1133334444",) * 2,
}  # fmt: skip
OUTRO = {
    "Telefone": ("1122221111",) * 2, "Entrega": ("03/02/2027 às 9h", "2027-02-03T09:00"), "Hora": ("00:05",) * 2,
    "De": ("01/02/2026", "2026-02-01"), "Competência": ("2027-02",) * 2, "Até": ("15/12/2026", "2026-12-15"),
    "Desconto": ("7,25", "7.25"), "Quantidade": ("7",) * 2, "Cliente": ("Padaria",) * 2,
}  # fmt: skip
VAZIO = {"De": ("", ""), "Hora": ("", ""), "Quantidade": ("", ""), "Cliente": ("Fim",) * 2}
recebido, problemas = [0, []], []


class Site(SimpleHTTPRequestHandler):
    def log_message(self, *_): ...

    def do_POST(self):
        dado = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if dado[0] > recebido[0]:
            recebido[:] = dado
        self.send_response(204)
        self.end_headers()


def conferir(o_que, certo, extra=""):
    print(f"  {'certo: ' if certo else 'ERRADO:'} {o_que} {'' if certo else extra}", flush=True)
    if not certo:
        problemas.append(o_que)


def esperar(condicao, segundos=5):
    limite = time.time() + segundos
    while not (certo := condicao()) and time.time() < limite:
        time.sleep(0.2)
    return certo


def preencher(vez, pedido):
    """`pedido`: {nome: (o que se pede, o que o site tem de receber)}"""
    comeco = time.perf_counter()
    campos = [{"campo": nome, "valor": valor} for nome, (valor, _) in pedido.items()]
    texto, _ = f.usar("preencher", {"janela": janela, "campos": campos})
    print(f"{vez}: {len(campos)} campos em {time.perf_counter() - comeco:.1f}s {texto[:300]}", flush=True)
    feito, certos = json.loads(texto), {nome: valor for nome, (_, valor) in pedido.items()}
    nao = [c for c in feito.get("campos", [feito]) if not c.get("conferido")]
    conferir(f"{vez}: conferiu todos", not nao, nao)
    tem = lambda: {nome: valor for nome, valor in recebido[1] if nome in pedido}  # noqa: E731
    esperar(lambda: tem() == certos, 3)
    trocados = {nome: valor for nome, valor in tem().items() if valor != certos[nome]}
    conferir(f"{vez}: o site recebeu os valores certos", not trocados, trocados)


servidor = ThreadingHTTPServer(("127.0.0.1", 0), partial(Site, directory=str(AQUI)))
threading.Thread(target=servidor.serve_forever, daemon=True).start()
linha = comando(programa, f"http://127.0.0.1:{servidor.server_port}/datas.html")
if "chrome" in programa.lower():
    linha.insert(1, "--lang=pt-BR")
    NO_COMECO["Desconto"] = "1,5"
navegador = subprocess.Popen(linha)
f = Ferramentas(Mao(), lambda titulo, detalhes, sempre="": True)
try:
    abertas = lambda: json.loads(f.usar("listar_janelas", {})[0])["janelas"]  # noqa: E731
    janela = esperar(lambda: next((j["id"] for j in abertas() if "Campos do navegador" in j["titulo"]), ""), 60)
    lidos = lambda: json.loads(f.usar("ler_tela", {"janela": janela})[0]).get("conteudo_da_tela", {}).get("campos", [])  # noqa: E731
    valores = lambda: {c["nome"]: c["valor"] for c in lidos()}  # noqa: E731
    conferir("leu os campos do jeito que a pessoa vê", esperar(lambda: valores() == NO_COMECO, 30), valores())
    preencher("tudo", UM)
    preencher("fora de ordem", OUTRO)
    preencher("apagar", VAZIO)
finally:
    fechar(navegador)
print("PROBLEMAS:", problemas or "nenhum", flush=True)
sys.exit(bool(problemas))
