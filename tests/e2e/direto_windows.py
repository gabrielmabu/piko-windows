"""O que o Piko pergunta e pede direto ao Windows, em janelas de verdade: tem de acertar o lugar e recusar o resto.

Tudo é feito com outra janela na frente, tapando as do teste: a pessoa pode estar usando outra coisa.

Uso: python tests/e2e/direto_windows.py CAMINHO_DO_NAVEGADOR...
"""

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

FILHO = 0x50000000  # WS_CHILD e WS_VISIBLE
MODELO = [
    ["Direto do Piko", (20, 20, 330, 150), (0x90C80000 | 0x40) - 2**32, None, (9, "Segoe UI")],
    [128, "Exportar", 101, (10, 10, 60, 16), FILHO],
    [128, "Sa&lvar tudo", 102, (80, 10, 60, 16), FILHO],
    [128, "Marcar", 103, (150, 10, 60, 16), FILHO | 3],  # caixa de marcar
    [128, "Perguntar", 104, (220, 10, 60, 16), FILHO],
    [128, "Moldura", 900, (6, 32, 90, 36), FILHO | 7],  # em volta do próximo, e por cima dele
    [128, "Na moldura", 105, (14, 44, 60, 16), FILHO],
    [130, "", 901, (104, 40, 70, 24), FILHO | 0x100 | 7],  # SS_NOTIFY: fica com o clique, e tapa o próximo
    [128, "Coberto", 106, (110, 44, 56, 16), FILHO],
    [128, "Desligado", 107, (180, 44, 60, 16), FILHO | 0x08000000],
    [129, "relatorio", 201, (10, 80, 140, 14), FILHO | 0x00800080],
    [129, "segredo", 202, (10, 100, 140, 14), FILHO | 0x00800080 | 0x20],
    [129, "fixo", 203, (160, 80, 140, 14), FILHO | 0x00800080 | 0x800],
]
NOMES = {parte[2]: parte[1] for parte in MODELO[1:]}
PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Piko Direto</title>
<style>body{font:16px sans-serif;display:grid;gap:14px;justify-items:start;margin:24px}</style>
<p>Relatórios do dia</p>
<button onclick="manda('salvou')">Salvar pedido</button>
<button onclick="manda('desligado')" disabled>Fechado</button>
<a href="#fim" onclick="manda('link')"><span>Abrir relatório</span></a>
<div role="button" tabindex="0" onclick="manda('desenhado')"><b>Baixar planilha</b></div>
<label>Cliente <input id="cliente" onfocus="manda('foco no cliente')"></label>
<label>Total <input readonly value="10" onfocus="manda('foco no total')"></label>
<label>Cidade <input></label>
<script>const manda = (o) => fetch("/", {method: "POST", body: `${o} ${navigator.userActivation?.isActive}`});</script>
"""


def a_janela(saida: str) -> None:
    """Uma janela de pergunta do Windows, com o que se pode apertar e o que não. Anota em SAIDA o que foi apertado."""
    import win32gui

    def anotar(texto):
        with open(saida, "a", encoding="utf-8") as f:
            f.write(texto + "\n")

    def comando(h, _mensagem, wparam, _lparam):
        qual, aviso = wparam & 0xFFFF, wparam >> 16
        if aviso == 0 and qual in NOMES:
            anotar(NOMES[qual])
            if qual == 104:
                anotar(f"respondeu {win32gui.MessageBox(h, 'Gravar mesmo?', 'Confirma do Piko', 4)}")  # Sim e Não
        return 1

    win32gui.DialogBoxIndirect(win32gui.GetModuleHandle(None), MODELO, 0, {0x0111: comando})  # WM_COMMAND


if sys.argv[1:2] == ["--janela"]:
    a_janela(sys.argv[2])
    sys.exit()

from navegadores import comando, fechar  # noqa: E402

from piko import direto  # noqa: E402
from piko.executor import ler_janela  # noqa: E402
from piko.mao import Mao  # noqa: E402
from piko.teclado import digitar  # noqa: E402
from piko.visao import quanto_mudou  # noqa: E402

mao, programas, problemas, recebidos = Mao(), [], [], []
u = ctypes.WinDLL("user32")
u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
u.SetThreadDpiAwarenessContext(-4)
u.GetForegroundWindow.restype = ctypes.c_void_p
u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]


def conferir(o_que, certo, detalhe=""):
    print(("  certo: " if certo else "  ERRADO: ") + o_que, "" if certo else detalhe, flush=True)
    if not certo:
        problemas.append(o_que)


def esperar(condicao, segundos=60):
    limite = time.monotonic() + segundos
    while not (achado := condicao()) and time.monotonic() < limite:
        time.sleep(0.1)
    return achado


def janela(titulo):
    achada = esperar(lambda: next((j["id"] for j in mao.janelas() if titulo in j["title"]), None))
    assert achada, f"não abriu {titulo}"
    return achada


def medir(nome, fazer, vezes=5):
    tempos = []
    for _ in range(vezes):
        comeco = time.perf_counter()
        volta = fazer()
        tempos.append((time.perf_counter() - comeco) * 1000)
    print(f"  {nome}: {sorted(tempos)[vezes // 2]:.1f} ms", flush=True)
    return volta


def tapar():
    u.ShowWindow(int(tampa.removeprefix("w-")), 9)  # SW_RESTORE
    mao.trazer_para_frente(tampa)
    time.sleep(0.3)


def destapar():
    """O navegador deixa para depois o que ninguém vê, e o Firefox nem começa a abrir a página."""
    u.ShowWindow(int(tampa.removeprefix("w-")), 6)  # SW_MINIMIZE
    time.sleep(0.5)


def controles(id_):
    """Pelo texto de cada um: o meio, em pixels da tela."""
    import win32gui

    achados = {}

    def visitar(h, _):
        r = wintypes.RECT()
        u.GetWindowRect(ctypes.c_void_p(h), ctypes.byref(r))
        nome = NOMES.get(win32gui.GetDlgCtrlID(h)) or win32gui.GetWindowText(h)
        achados[nome] = ((r.left + r.right) / 2, (r.top + r.bottom) / 2)

    win32gui.EnumChildWindows(int(id_.removeprefix("w-")), visitar, None)
    return achados


# --- a janela de pergunta ---


def do_windows():
    saida = Path(tempfile.mkdtemp()) / "apertados.txt"
    programas.append(subprocess.Popen([sys.executable, __file__, "--janela", str(saida)]))
    j = janela("Direto do Piko")
    onde = controles(j)
    lidos = lambda: saida.read_text(encoding="utf-8").splitlines() if saida.exists() else []  # noqa: E731
    caixa = next(b.caixa for b in ler_janela(mao, j).botoes if b.rotulo == "Exportar")
    longe = max(abs(caixa.x + caixa.largura / 2 - onde["Exportar"][0]), abs(caixa.meio - onde["Exportar"][1]))
    conferir("os pontos são os mesmos do agent-desktop", longe <= 2, longe)
    tapar()
    na_frente = u.GetForegroundWindow()

    conferir("sabe que é uma janela de pergunta", direto.do_windows(j) and not direto.do_windows(tampa))
    esperados = []
    for texto, nome in (("Exportar", "Exportar"), ("Sa&lvar tudo", "Salvar tudo"), ("Na moldura", "Na moldura")):
        esperados.append(texto)
        apertou = medir(f"apertar {nome}", lambda t=texto, n=nome: direto.apertar(j, *onde[t], n), 1)
        conferir(f"apertou {nome}", apertou and esperar(lambda: lidos() == esperados, 3), lidos())
    for nome, porque in (("Coberto", "há algo por cima"), ("Desligado", "está desligado"), ("Marcar", "é uma caixa")):
        conferir(f"não aperta {nome}: {porque}", not direto.apertar(j, *onde[nome], nome))
    conferir("não aperta se o nome é outro", not direto.apertar(j, *onde["Exportar"], "Excluir"))
    conferir("não aperta onde não há botão", not direto.apertar(j, *onde["relatorio"], "Exportar"))

    campo, novo = onde["relatorio"], "Vendas de ação & cia 2026.xlsx"
    conferir("lê o campo", direto.escrito(j, *campo) == "relatorio", direto.escrito(j, *campo))
    conferir("troca o nome inteiro", medir("escrever", lambda: direto.escrever(j, *campo, novo), 1))
    conferir("e ele ficou com o nome novo", direto.escrito(j, *campo) == novo, direto.escrito(j, *campo))
    conferir("não lê senha", direto.escrito(j, *onde["segredo"]) is None)
    conferir("nem escreve nela", not direto.escrever(j, *onde["segredo"], "x"))
    conferir("não escreve no que é só de ler", not direto.escrever(j, *onde["fixo"], "x"))
    conferir("não escreve num botão", not direto.escrever(j, *onde["Exportar"], "x"))

    direto.apertar(j, *onde["Perguntar"], "Perguntar")
    pergunta = janela("Confirma do Piko")
    conferir("com a pergunta aberta, não aperta na de trás", not direto.apertar(j, *onde["Exportar"], "Exportar"))
    conferir("nem escreve na de trás", not direto.escrever(j, *campo, "x"))
    nela = controles(pergunta)
    sim = next(t for t in nela if t.replace("&", "") in ("Yes", "Sim"))
    tapar()
    apertou = direto.apertar(pergunta, *nela[sim], sim.replace("&", ""))
    conferir("responde à pergunta", apertou and esperar(lambda: "respondeu 6" in lidos(), 3), lidos())
    conferir("não apertou mais nada", lidos() == [*esperados, "Perguntar", "respondeu 6"], lidos())
    conferir("não trouxe nada para a frente", u.GetForegroundWindow() == na_frente)
    conferir("janela que já fechou não dá erro", not direto.apertar(pergunta, *nela[sim], "Yes"))


# --- a foto e a lista de janelas ---


def da_foto(j):
    marca = medir("a lista das janelas", direto.janelas)
    um = medir("tirar a foto da que está tapada", lambda: direto.foto(j))
    conferir("a janela deixou tirar a foto", bool(um), um)
    if um:
        time.sleep(0.5)
        dois = direto.foto(j)
        conferir("parada, a foto é a mesma", um[1] == dois[1] and quanto_mudou(um[0], dois[0]) == 0)
        b = next(k["bounds"] for k in mao.janelas() if k["id"] == j)
        sobra = (um[1]["x"] - b["x"], b["x"] + b["width"] - um[1]["x"] - um[1]["width"], um[1]["y"] - b["y"])
        conferir("a foto diz o lugar certo", all(0 <= s <= 20 for s in sobra), (um[1], b))
    conferir("parada, a lista é a mesma", marca == direto.janelas())
    mao.janela("minimize", j)
    conferir("minimizada, a lista mudou", esperar(lambda: marca != direto.janelas(), 3))
    conferir("e não há foto", direto.foto(j) is None)
    mao.janela("restore", j)
    time.sleep(1)
    tapar()


# --- a página ---


class H(BaseHTTPRequestHandler):
    def log_message(self, *_): ...

    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGINA.encode())

    def do_POST(self):
        recebidos.append(self.rfile.read(int(self.headers["content-length"])).decode())
        self.send_response(204)
        self.end_headers()


def da_pagina(navegador):
    recebidos.clear()
    destapar()
    endereco = f"http://127.0.0.1:{servidor.server_port}/"
    aberto = subprocess.Popen(comando(navegador, endereco, (80, 80, 900, 600)))
    try:
        na_pagina(navegador)
    finally:
        fechar(aberto)  # a janela dele voltaria para a frente no próximo, e a página contaria um foco a mais


def na_pagina(navegador):
    j = janela("Piko Direto")
    esperar(lambda: ler_janela(mao, j).botao("Salvar pedido"))
    tapar()
    da_foto(j)
    lida, na_frente = ler_janela(mao, j), u.GetForegroundWindow()
    onde = {b.rotulo: (b.caixa.x + b.caixa.largura / 2, b.caixa.meio) for b in lida.botoes if b.caixa}
    campos = {c.rotulo: c.caixa for c in lida.campos if c.caixa}
    print("  botões:", list(onde), "campos:", list(campos), flush=True)

    esperados, pelo_mouse = [], Path(navegador).stem == "firefox"  # nele, este clique não é de confiança
    for nome, dito in (("Salvar pedido", "salvou"), ("Abrir relatório", "link"), ("Baixar planilha", "desenhado")):
        clicou = medir(f"clicar em {nome}", lambda n=nome: direto.acionar(j, *onde[n], n), 1)
        if pelo_mouse:
            conferir(f"deixa {nome} para o mouse", not clicou)
        else:
            esperados.append(f"{dito} true")  # true: para o site, foi a pessoa. Sem isso, ele não abre nem baixa nada
            conferir(f"clicou em {nome}, uma vez", clicou and esperar(lambda: recebidos == esperados, 5), recebidos)
        ditos = medir(f"saber que ali é {nome}", lambda n=nome: direto.nomes_no_ponto(j, *onde[n]))
        conferir(f"sabe que ali é {nome}", nome in ditos, ditos)
    conferir("não clica se o nome é outro", not direto.acionar(j, *onde["Salvar pedido"], "Excluir"))
    conferir("não clica no desligado", not direto.acionar(j, *onde["Fechado"], "Fechado"))
    vazio = (onde["Salvar pedido"][0] + 500, onde["Salvar pedido"][1])
    ditos = direto.nomes_no_ponto(j, *vazio)
    conferir("onde não há botão, não diz nome nenhum", not ditos, ditos)

    conferir("não trouxe o navegador para a frente", u.GetForegroundWindow() == na_frente)

    destapar()
    mao.trazer_para_frente(j)  # o cursor é para digitar, e quem digita já trouxe a janela
    time.sleep(0.5)
    c = campos["Cliente"]
    meio, caixa = (c.x + c.largura / 2, c.meio), (c.x, c.y, c.largura, c.altura)
    conferir("não põe o cursor se o nome é outro", not direto.focar(j, *meio, "Fornecedor", caixa))
    outra = (c.x, c.y + 60, c.largura, c.altura)
    conferir("nem se a caixa é outra", not direto.focar(j, *meio, "Cliente", outra))
    foi = medir("pôr o cursor", lambda: direto.focar(j, *meio, "Cliente", caixa), 1)
    conferir("pôs o cursor no campo", foi and esperar(lambda: "foco no cliente" in str(recebidos), 5), recebidos)
    t = campos["Total"]
    meio, caixa = (t.x + t.largura / 2, t.meio), (t.x, t.y, t.largura, t.altura)
    conferir("não põe o cursor no que é só de ler", not direto.focar(j, *meio, "Total", caixa))
    time.sleep(0.5)
    conferir("não mexeu em mais nada", len(recebidos) == len(esperados) + 1, recebidos)
    seguidos(j, campos)

    # De tanto perguntar, nada pode ir ficando para trás: a rotina de um dia faz isto milhares de vezes.
    contar = ctypes.WinDLL("user32").GetGuiResources
    antes = contar(ctypes.c_void_p(-1), 0)
    for _ in range(150):
        direto.nomes_no_ponto(j, *onde["Salvar pedido"])
        direto.foto(j)
    sobra = contar(ctypes.c_void_p(-1), 0) - antes
    conferir("não deixa nada para trás", sobra <= 5, sobra)


def ocupar():
    """Um computador em que quase não sobra vez para o navegador."""
    laco = "import time\nwhile 1:\n t = time.perf_counter() + 0.09\n while time.perf_counter() < t: pass\n time.sleep(0.01)"
    acima = subprocess.ABOVE_NORMAL_PRIORITY_CLASS
    return [subprocess.Popen([sys.executable, "-c", laco], creationflags=acima) for _ in range(os.cpu_count())]


def seguidos(j, campos):
    """Dois campos, um logo depois do outro: o fim do que foi digitado no primeiro não pode cair no segundo."""
    pid = next(k["pid"] for k in mao.janelas() if k["id"] == j)
    estao, errados, demoras = dict.fromkeys(("Cliente", "Cidade"), ""), [], []
    ctypes.WinDLL("kernel32").SetPriorityClass(ctypes.c_void_p(-1), subprocess.HIGH_PRIORITY_CLASS)
    ocupantes = ocupar() if os.environ.get("OCUPADO") else []
    for n in range(int(os.environ.get("VEZES", 10))):
        certos = {"Cliente": f"{n} Distribuidora de Água São João Ltda", "Cidade": f"{n} Santana do Livramento"}
        for nome, dito in certos.items():
            c = campos[nome]
            meio = (c.x + c.largura / 2, c.meio)
            direto.focar(j, *meio, nome, (c.x, c.y, c.largura, c.altura))
            mao.teclas("ctrl+a", j, trazer=False)
            digitar(dito, pid)
            comeco = time.perf_counter()
            direto.chegou(j, *meio, dito, estao[nome])
            demoras.append((time.perf_counter() - comeco) * 1000)
        estao = {c.rotulo: c.valor for c in ler_janela(mao, j).campos if c.rotulo in certos}
        errados += [estao] if estao != certos else []
    for p in ocupantes:
        p.kill()
    demoras.sort()
    print(f"  as letras chegarem: {demoras[len(demoras) // 2]:.0f} ms, e até {demoras[-1]:.0f}", flush=True)
    conferir("cada nome ficou inteiro no campo dele", not errados, errados)


def rodar(nome, cenario, *dados):
    print(f"\n== {nome}", flush=True)
    try:
        cenario(*dados)
    except Exception as erro:  # um cenário que falha não esconde o resultado dos outros
        traceback.print_exc(file=sys.stdout)
        problemas.append(f"{nome}: {type(erro).__name__}: {erro}")


try:
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    da_frente = (
        "Add-Type -AssemblyName System.Windows.Forms; $f = New-Object Windows.Forms.Form; $f.Text = 'Tampa do teste'; "
        "$f.StartPosition = 'Manual'; $f.Left = 0; $f.Top = 0; $f.Width = 1500; $f.Height = 900; $f.TopMost = $true; "
        "$r = New-Object Windows.Forms.Label; $r.Text = 'A pessoa está usando esta'; $r.AutoSize = $true; "
        "$f.Controls.Add($r); [void]$f.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", da_frente]))
    tampa = janela("Tampa do teste")
    rodar("janela de pergunta do Windows", do_windows)
    for navegador in sys.argv[1:]:
        rodar(f"página no {Path(navegador).stem}", da_pagina, navegador)
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
    print("PROBLEMAS:", json.dumps(problemas, ensure_ascii=False) if problemas else "nenhum", flush=True)
    os._exit(bool(problemas))
