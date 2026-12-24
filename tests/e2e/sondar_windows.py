"""Mede ler a janela inteira numa pergunta só ao Windows, contra o agent-desktop. Experimento: sai quando decidir.

Uso: python tests/e2e/sondar_windows.py CAMINHO_DO_NAVEGADOR
"""

import collections
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko.mao import Mao  # noqa: E402

P, HR = ctypes.c_void_p, ctypes.HRESULT
ole, aut = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32")
ctypes.WinDLL("user32").SetThreadDpiAwarenessContext(P(-4))
aut.SysFreeString.argtypes = [P]
mao, programas = Mao(), []


def guid(texto):
    dado = (ctypes.c_byte * 16)()
    ole.CLSIDFromString(texto, ctypes.byref(dado))
    return dado


def metodo(numero, *tipos):
    return ctypes.WINFUNCTYPE(HR, *tipos)(numero, f"m{numero}")


R = ctypes.POINTER(P)
soltar = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
# IUIAutomation
da_janela = metodo(10, P, P, R)  # ElementFromHandleBuildCache
visao_de_controle = metodo(18, R)
tudo_serve = metodo(21, R)
novo_pedido = metodo(20, R)
# IUIAutomationCacheRequest
quero, alcance, filtro, modo = metodo(3, ctypes.c_int), metodo(7, ctypes.c_int), metodo(9, P), metodo(11, ctypes.c_int)
# IUIAutomationElement
filhos, valor_de = metodo(19, R), metodo(12, ctypes.c_int, P)
tipo_de, nome_de = metodo(53, ctypes.POINTER(ctypes.c_int)), metodo(55, R)
ligado_de, fora_de = metodo(60, ctypes.POINTER(ctypes.c_int)), metodo(70, ctypes.POINTER(ctypes.c_int))
classe_de, lugar_de = metodo(62, R), metodo(75, ctypes.POINTER(wintypes.RECT))
quantos, pegar = metodo(3, ctypes.POINTER(ctypes.c_int)), metodo(4, ctypes.c_int, R)
PROPRIEDADES = [30003, 30005, 30010, 30022, 30012, 30001, 30045, 30046, 30086, 30079, 30070, 30008, 30019, 30101, 30011]


def texto_de(ler, no):
    s = P()
    ler(no, ctypes.byref(s))
    if not s:
        return ""
    t = ctypes.wstring_at(s)
    aut.SysFreeString(s)
    return t


class Uia:
    def __init__(self, controle=True, modo_leve=True):
        self.u = P()
        ole.CoCreateInstance(
            guid("{ff48dba4-60ef-4201-aa87-54103eef594e}"), None, 1,
            guid("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"), ctypes.byref(self.u),
        )  # fmt: skip
        self.pedido, condicao = P(), P()
        novo_pedido(self.u, ctypes.byref(self.pedido))
        for p in PROPRIEDADES:
            quero(self.pedido, p)
        (visao_de_controle if controle else tudo_serve)(self.u, ctypes.byref(condicao))
        filtro(self.pedido, condicao)
        alcance(self.pedido, 7)  # ele, os filhos e os de dentro
        modo(self.pedido, 0 if modo_leve else 1)

    def ler(self, h):
        raiz = P()
        t0 = time.perf_counter()
        da_janela(self.u, P(h), self.pedido, ctypes.byref(raiz))
        t1 = time.perf_counter()
        nos = []

        def andar(no, fundo):
            tipo, ligado, fora, r = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), wintypes.RECT()
            tipo_de(no, ctypes.byref(tipo))
            ligado_de(no, ctypes.byref(ligado))
            fora_de(no, ctypes.byref(fora))
            lugar_de(no, ctypes.byref(r))
            nos.append((fundo, tipo.value - 50000, texto_de(nome_de, no), texto_de(classe_de, no), ligado.value,
                        fora.value, (r.left, r.top, r.right, r.bottom)))  # fmt: skip
            lista = P()
            filhos(no, ctypes.byref(lista))
            if lista:
                n = ctypes.c_int()
                quantos(lista, ctypes.byref(n))
                for i in range(n.value):
                    filho = P()
                    pegar(lista, i, ctypes.byref(filho))
                    andar(filho, fundo + 1)
                    soltar(filho)
                soltar(lista)

        andar(raiz, 0)
        soltar(raiz)
        return nos, (t1 - t0) * 1000, (time.perf_counter() - t1) * 1000


def esperar_janela(titulo, segundos=60):
    limite = time.time() + segundos
    while time.time() < limite:
        for j in mao.janelas():
            if titulo in j.get("title", ""):
                return j["id"]
        time.sleep(0.3)
    raise AssertionError(f"não abriu {titulo}")


def comparar(nome, id_):
    h = int(id_.removeprefix("w-"))
    print(f"\n== {nome}", flush=True)
    for _ in range(4):
        t = time.perf_counter()
        dados = mao.arvore(id_)
        dele = (time.perf_counter() - t) * 1000
        pilha, n = [dados["tree"]], 0
        while pilha:
            no = pilha.pop()
            n += 1
            pilha += no.get("children") or []
        print(f"  agent-desktop {dele:7.0f} ms, {n} nós, inteira {dados.get('complete')}", flush=True)
    for controle, leve in ((True, True), (True, False), (False, True)):
        try:
            u = Uia(controle, leve)
            for _ in range(4):
                nos, pedir, andar = u.ler(h)
                print(f"  numa pergunta (só controles {controle}, leve {leve}): {pedir:7.0f} ms + {andar:6.0f} ms,"
                      f" {len(nos)} nós", flush=True)  # fmt: skip
        except Exception as erro:
            traceback.print_exc(file=sys.stdout)
            print("  FALHOU", erro)
    print("  tipos:", collections.Counter(n[1] for n in nos).most_common(12))
    print("  primeiros:", *[n for n in nos if n[2]][:25], sep="\n    ", flush=True)


class H(BaseHTTPRequestHandler):
    def log_message(self, *_): ...

    def do_GET(self):
        paginas = {"/": "pagina.html", "/listas": "listas.html", "/relatorio": "relatorio.html"}
        nome = paginas.get(self.path.split("?")[0])
        if nome:
            corpo = (AQUI / nome).read_bytes()
        elif self.path == "/listas.js":
            corpo = (AQUI / "listas.js").read_bytes()
        else:
            linhas = "".join(
                f"<tr><td>{i}<td>Cliente número {i}<td><a href='#{i}'>Pedido {i}</a><td>{i},00<td><button>Abrir</button>"
                for i in range(400)
            )
            corpo = f"<!doctype html><meta charset=utf-8><title>Piko Grande</title><table>{linhas}</table>".encode()
        self.send_response(200)
        self.send_header("content-type", "text/javascript" if self.path.endswith(".js") else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(corpo)


def navegador(caminho, titulo):
    opcoes = [f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--disable-sync"]
    opcoes += ["--disable-background-networking", "--window-size=1200,760", "--window-position=20,20"]
    programas.append(subprocess.Popen([sys.argv[1], *opcoes, f"http://127.0.0.1:{servidor.server_port}{caminho}"]))
    id_ = esperar_janela(titulo)
    time.sleep(3)
    mao.arvore(id_)  # a primeira leitura só acorda o navegador
    time.sleep(1)
    comparar(f"Chrome, {caminho}", id_)


def rodar(cenario, *dados):
    try:
        cenario(*dados)
    except Exception as erro:
        traceback.print_exc(file=sys.stdout)
        print("CENÁRIO FALHOU:", erro, flush=True)


def salvar_como():
    cheia = Path(tempfile.mkdtemp())
    for i in range(60):
        (cheia / f"vendas {i:03}.csv").write_text("a;b", encoding="utf-8")
    salvar = (
        "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.SaveFileDialog; "
        f"$d.Title = 'Guardar teste'; $d.FileName = 'a'; $d.InitialDirectory = '{cheia}'; [void]$d.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", salvar]))
    id_ = esperar_janela("Guardar teste")
    time.sleep(2)
    comparar("Salvar como", id_)


def formulario():
    roteiro = ["powershell", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / "formulario_windows.ps1")]
    programas.append(subprocess.Popen([*roteiro, str(Path(tempfile.mkdtemp()) / "s.jsonl")]))
    id_ = esperar_janela("Pedido de Venda")
    time.sleep(1)
    comparar("formulário", id_)


try:
    ole.CoInitializeEx(None, 0)
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    rodar(formulario)
    rodar(salvar_como)
    rodar(navegador, "/", "Piko Teste Web")
    rodar(navegador, "/listas", "Execução de Scripts")
    rodar(navegador, "/grande", "Piko Grande")
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
    print(json.dumps({"fim": True}), flush=True)
    os._exit(0)
