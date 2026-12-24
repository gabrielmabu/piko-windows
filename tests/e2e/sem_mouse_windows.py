"""Compara os jeitos de clicar e de digitar sem tomar o mouse nem trazer a janela para a frente, em programas de
verdade, e quanto custam a leitura e a foto de cada tipo de janela.

Uso: python tests/e2e/sem_mouse_windows.py
"""

import contextlib
import ctypes
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageChops, ImageGrab

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko import teclado  # noqa: E402
from piko.mao import ErroMao, Mao  # noqa: E402

u, g, dwm = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.dwmapi
P, UI = ctypes.c_void_p, wintypes.UINT
u.ChildWindowFromPointEx.argtypes, u.ChildWindowFromPointEx.restype = [P, wintypes.POINT, UI], P
u.ScreenToClient.argtypes = u.GetWindowRect.argtypes = [P, P]
u.PostMessageW.argtypes = [P, UI, ctypes.c_size_t, ctypes.c_ssize_t]
u.GetForegroundWindow.restype = u.GetDC.restype = P
u.GetDC.argtypes, u.ReleaseDC.argtypes, u.PrintWindow.argtypes = [P], [P, P], [P, P, UI]
u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = [P], P
g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [P], P
g.CreateCompatibleBitmap.argtypes, g.CreateCompatibleBitmap.restype = [P, ctypes.c_int, ctypes.c_int], P
g.SelectObject.argtypes, g.SelectObject.restype = [P, P], P
g.GetDIBits.argtypes = [P, P, UI, UI, P, P, UI]
g.DeleteObject.argtypes = g.DeleteDC.argtypes = [P]
dwm.DwmGetWindowAttribute.argtypes = [P, wintypes.DWORD, P, wintypes.DWORD]
u.SetThreadDpiAwarenessContext(P(-4))
PASTA = Path(os.environ["PIKO_PASTA"])
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
mao, programas = Mao(), []


# --- os jeitos de mexer ---


def filho(topo, x, y):
    atual = topo
    while True:
        p = wintypes.POINT(round(x), round(y))
        u.ScreenToClient(atual, ctypes.byref(p))
        achado = u.ChildWindowFromPointEx(atual, p, 1 | 2 | 4)
        if not achado or achado == atual:
            return atual, p.x, p.y
        atual = achado


def classe(h):
    texto = ctypes.create_unicode_buffer(200)
    u.GetClassNameW(P(h), texto, 200)
    return texto.value


def mensagem(topo, x, y):
    h, cx, cy = filho(topo, x, y)
    onde = (cy & 0xFFFF) << 16 | (cx & 0xFFFF)
    u.PostMessageW(h, 0x0200, 0, onde)
    u.PostMessageW(h, 0x0201, 1, onde)
    time.sleep(0.02)
    u.PostMessageW(h, 0x0202, 0, onde)
    return classe(h)


def bm_click(topo, x, y):
    h, *_ = filho(topo, x, y)
    u.PostMessageW(h, 0x00F5, 0, 0)
    return classe(h)


def escrever_mensagem(h, texto):
    u.PostMessageW(h, 0x00B1, 0, -1)  # EM_SETSEL: tudo
    for c in texto:
        u.PostMessageW(h, 0x0102, ord(c), 1)


def tecla_mensagem(h, vk):
    codigo = u.MapVirtualKeyW(vk, 0) << 16
    u.PostMessageW(h, 0x0100, vk, 1 | codigo)
    u.PostMessageW(h, 0x0101, vk, 1 | codigo | 0xC0000000)


# --- olhar o que aconteceu ---


def abrir(arquivo, titulo, *mais):
    comando = ["powershell", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / arquivo), *mais]
    programas.append(subprocess.Popen(comando))
    return esperar_janela(titulo)


def esperar_janela(titulo, segundos=60):
    limite = time.time() + segundos
    while time.time() < limite:
        for j in mao.janelas():
            if titulo in j.get("title", ""):
                return j
        time.sleep(0.3)
    raise AssertionError(f"não abriu {titulo}")


def topo_de(j):
    return int(j["id"].removeprefix("w-"))


def nos(j, *opcoes):
    dados = mao.chamar("snapshot", "--window-id", j["id"], "--include-bounds", "--max-depth", "128", *opcoes)
    pilha, achados = [(dados.get("tree") or dados, 0)], []
    while pilha:
        no, fundo = pilha.pop()
        achados.append({**no, "fundo": fundo})
        pilha += [(f, fundo + 1) for f in no.get("children") or []]
    return achados


def nome_de(no):
    return str(no.get("name") or no.get("value") or "")


def achar(j, *nomes):
    return next((n for n in nos(j) if nome_de(n).strip() in nomes and n.get("ref_id")), None)


def meio(no):
    b = no["bounds"]
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def aberta(titulo):
    return any(titulo == j.get("title") for j in mao.janelas())


def tentar(rotulo, fazer, viu, segundos=2.5):
    """Faz, e diz em quanto tempo voltou, em quanto tempo o efeito apareceu, e se o mouse ou a frente mudaram."""
    antes, rato, comeco = u.GetForegroundWindow(), teclado.mouse_em(), time.perf_counter()
    try:
        como = fazer()
    except ErroMao as erro:
        como = f"ErroMao {erro} repetir={erro.pode_repetir}"
    voltou, efeito = time.perf_counter() - comeco, None
    while time.perf_counter() - comeco < segundos + voltou:
        if viu():
            efeito = round(time.perf_counter() - comeco, 2)
            break
        time.sleep(0.03)
    mudou = [n for n, m in (("mouse", rato != teclado.mouse_em()), ("frente", antes != u.GetForegroundWindow())) if m]
    como = json.dumps(como, ensure_ascii=False)[:200] if como is not None else ""
    print(
        f"{'OK  ' if efeito else 'NADA'} {rotulo:58s} voltou {voltou:5.2f} efeito {efeito} {mudou} {como}", flush=True
    )
    return efeito is not None


def medir(rotulo, fazer, vezes=5):
    tempos = []
    for _ in range(vezes):
        comeco = time.perf_counter()
        volta = fazer()
        tempos.append((time.perf_counter() - comeco) * 1000)
    print(f"     {rotulo:50s} {statistics.median(tempos):7.1f} ms, maior {max(tempos):7.1f}", flush=True)
    return volta


# --- a foto, direto do Windows ---


def moldura_visivel(h):
    r = wintypes.RECT()
    dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r))  # DWMWA_EXTENDED_FRAME_BOUNDS
    return r


def foto_direta(h):
    r = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    largura, altura = r.right - r.left, r.bottom - r.top
    tela = u.GetDC(None)
    dc, papel = g.CreateCompatibleDC(tela), g.CreateCompatibleBitmap(tela, largura, altura)
    antes = g.SelectObject(dc, papel)
    try:
        foi = u.PrintWindow(h, dc, 2)  # PW_RENDERFULLCONTENT
        cabeca = (ctypes.c_uint32 * 11)(40, largura, 0x100000000 - altura, 1 | 32 << 16, 0, 0, 0, 0, 0, 0, 0)
        dados = ctypes.create_string_buffer(largura * altura * 4)
        g.SelectObject(dc, antes)
        linhas = g.GetDIBits(dc, papel, 0, altura, dados, cabeca, 0)
    finally:
        g.DeleteObject(papel)
        g.DeleteDC(dc)
        u.ReleaseDC(None, tela)
    if not foi or linhas != altura:
        return None
    imagem = Image.frombuffer("RGB", (largura, altura), dados, "raw", "BGRX", 0, 1)
    v = moldura_visivel(h)
    return imagem.crop((v.left - r.left, v.top - r.top, v.right - r.left, v.bottom - r.top))


def comparar_fotos(nome, j):
    n = [0]

    def do_programa():
        n[0] += 1
        destino = PASTA / f"{nome}{n[0]}.png"
        mao.foto(j["id"], str(destino))
        with Image.open(destino) as aberto:
            return aberto.convert("RGB")

    b = j["bounds"]
    print(f"  FOTO {nome}, {b['width']}x{b['height']}")
    dele = medir("agent-desktop", do_programa)
    minha = medir("direto, PrintWindow", lambda: foto_direta(topo_de(j)))
    caixa = (b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"])
    medir("direto, da tela", lambda: ImageGrab.grab(caixa, all_screens=True))
    if minha is None or minha.size != dele.size:
        print("     tamanhos:", dele.size, minha and minha.size)
        return
    cinza = ImageChops.difference(dele.convert("L"), minha.convert("L")).histogram()
    print(f"     iguais: {dele.size}, pixels diferentes {sum(cinza[32:])} de {dele.width * dele.height}")


def comparar_leituras(nome, j, *procurados):
    print(f"  LEITURA {nome}")
    for opcoes in (("--compact",), (), ("--compact", "--interactive-only"), ("--compact", "--skeleton")):
        lidos = medir(" ".join(opcoes) or "tudo", lambda o=opcoes: nos(j, *o), 3)
        onde = {p: next((n["fundo"] for n in lidos if nome_de(n).strip() == p), None) for p in procurados}
        print(f"       {len(lidos)} nós, fundo de cada um: {onde}")
    for fundo in (3, 5, 7):
        lidos = medir(f"até {fundo} de fundo", lambda f=fundo: nos(j, "--compact", "--max-depth", str(f)), 3)
        print(f"       {len(lidos)} nós, tem: {[p for p in procurados if any(nome_de(n).strip() == p for n in lidos)]}")


# --- os cenários ---


def forms(por_tras):
    j = esperar_janela("Itens do Pedido")
    topo, arquivo = topo_de(j), PASTA / "grade.json"
    for jeito, fazer in (("BM_CLICK", bm_click), ("mensagem", mensagem)):
        por_tras(j)
        excluir = achar(j, "Excluir tudo")
        tentar(
            f"Forms, botão que pergunta, {jeito}",
            lambda f=fazer, n=excluir: f(topo, *meio(n)),
            lambda: aberta("Confirme"),
        )
        if aberta("Confirme"):
            pergunta = esperar_janela("Confirme")
            comeco = time.perf_counter()
            nao = achar(pergunta, "No", "Não")
            print(f"     ler a pergunta: {time.perf_counter() - comeco:.2f}s")
            alto = topo_de(pergunta)
            tentar(
                f"Pergunta do Windows, o Não, {jeito}",
                lambda f=fazer, n=nao, a=alto: f(a, *meio(n)),
                lambda: not aberta("Confirme"),
            )
            if aberta("Confirme"):
                tentar(
                    "  o Não por BM_CLICK", lambda n=nao, a=alto: bm_click(a, *meio(n)), lambda: not aberta("Confirme")
                )
        por_tras(j)
        arquivo.unlink(missing_ok=True)
        gravar = achar(j, "Gravar itens")
        tentar(f"Forms, botão comum, {jeito}", lambda f=fazer, n=gravar: f(topo, *meio(n)), arquivo.exists)


def erp(por_tras):
    j, diario = esperar_janela("Contas a Receber"), PASTA / "erp.jsonl"
    topo, b = topo_de(j), j["bounds"]
    linhas = lambda: diario.read_text(encoding="utf-8").count("\n") if diario.exists() else 0  # noqa: E731
    por_tras(j)
    tinha = linhas()
    tentar(
        "Forms, botão que é só desenho, mensagem",
        lambda: mensagem(topo, b["x"] + 8 + 20 + 70, b["y"] + 31 + 60 + 58),
        lambda: linhas() > tinha,
    )
    por_tras(j)
    movimento = achar(j, "Movimento")

    def abriu():
        solta = any(not k.get("title") and k["pid"] == j["pid"] for k in mao.janelas())
        return solta or any("Incluir" in nome_de(n) for n in nos(j))

    tentar("Forms, menu de cima, mensagem", lambda: mensagem(topo, *meio(movimento)), abriu)
    incluir = achar(j, "Incluir")
    if incluir:
        print("     item do menu em", incluir.get("bounds"))
    mao.trazer_para_frente(j["id"])
    for _ in range(2):
        mao.teclas("escape", j["id"], trazer=False)


def antigo(por_tras):
    j = esperar_janela("Sistema Comercial")
    topo = topo_de(j)
    por_tras(j)
    tudo = nos(j)
    campos = [n for n in tudo if str(n.get("role")) in ("textfield", "edit", "textbox") and n.get("bounds")]
    print("     campos:", len(campos), "papéis:", sorted({str(n.get("role")) for n in tudo}))
    campos.sort(key=lambda n: n["bounds"]["y"])
    numero, codigo, cliente = campos[:3]

    def valor(n):
        return next((str(k.get("value") or "") for k in nos(j) if k.get("bounds") == n["bounds"]), "")

    h, *_ = filho(topo, *meio(codigo))
    for texto, espera, vk, nome in (("10", "Bar do Porto", 0x09, "Tab"), ("20", "Padaria Sol", 0x0D, "Enter")):
        por_tras(j)
        tentar(
            f"Antigo, clicar no campo, mensagem ({classe(h)[:28]})", lambda: mensagem(topo, *meio(codigo)), lambda: True
        )
        time.sleep(0.1)
        tentar(
            f"Antigo, digitar {texto} e sair com {nome}, mensagem",
            lambda t=texto, k=vk: (escrever_mensagem(h, t), time.sleep(0.05), tecla_mensagem(h, k)) and None,
            lambda e=espera: e in valor(cliente),
        )
        print("     código:", valor(codigo), "| cliente:", valor(cliente))
    por_tras(j)
    if novo := achar(j, "Novo"):
        tentar("Antigo, botão da barra, mensagem", lambda: mensagem(topo, *meio(novo)), lambda: valor(numero) != "")


def salvar_como(por_tras):
    """A janela do próprio Windows, que é por onde passa quem exporta um relatório."""
    guardou = PASTA / "salvou.txt"
    salvar = (
        "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.SaveFileDialog; "
        "$d.Title = 'Guardar teste'; $d.FileName = 'a'; $d.InitialDirectory = $env:PIKO_PASTA; "
        '$r = $d.ShowDialog(); [IO.File]::WriteAllText("$env:PIKO_PASTA\\salvou.txt", "$r $($d.FileName)")'
    )
    for vez, (jeito, fazer) in enumerate((("BM_CLICK", bm_click), ("mensagem", mensagem))):
        guardou.unlink(missing_ok=True)
        programas.append(subprocess.Popen(["powershell", "-STA", "-Command", salvar]))
        j = esperar_janela("Guardar teste")
        time.sleep(1)
        if not vez:
            comparar_leituras("Salvar como", j, "File name:", "Save", "Cancel", "Save as type:")
            comparar_fotos("salvar", j)
        por_tras(j)
        no = achar(j, "Save", "Salvar")
        tentar(f"Salvar como, {jeito}", lambda f=fazer, n=no, k=j: f(topo_de(k), *meio(n)), guardou.exists)
        if not guardou.exists():
            tentar("  Salvar como, BM_CLICK", lambda n=no, k=j: bm_click(topo_de(k), *meio(n)), guardou.exists)
        programas[-1].kill()


class H(BaseHTTPRequestHandler):
    recebidos = []

    def log_message(self, *_): ...

    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((AQUI / "pagina.html").read_bytes())

    def do_POST(self):
        self.recebidos.append(self.rfile.read(int(self.headers["content-length"])))
        self.send_response(204)
        self.end_headers()


def site(por_tras):
    j = esperar_janela("Piko Teste Web")
    topo = topo_de(j)
    por_tras(j)
    enviar = achar(j, "Salvar pedido")
    print("     botão:", enviar and nome_de(enviar), "| classe no ponto:", classe(filho(topo, *meio(enviar))[0]))
    for jeito, fazer in (
        ("mensagem", lambda: mensagem(topo, *meio(enviar))),
        ("acessibilidade", lambda: mao.clicar(enviar["ref_id"])),
    ):
        por_tras(j)
        antes = len(H.recebidos)
        tentar(f"Site no Chrome, {jeito}", fazer, lambda a=antes: len(H.recebidos) > a)


def rodar(nome, cenario, *dados):
    print(f"\n=== {nome}", flush=True)
    try:
        cenario(*dados)
    except Exception as erro:  # um cenário que falha não esconde o resultado dos outros
        traceback.print_exc(file=sys.stdout)
        print("CENÁRIO FALHOU:", type(erro).__name__, erro, flush=True)


try:
    tampa = (
        "Add-Type -AssemblyName System.Windows.Forms; $f = New-Object Windows.Forms.Form; $f.Text = 'Tampa do teste'; "
        "$f.StartPosition = 'Manual'; $f.Left = 1500; $f.Top = 800; $f.Width = 300; $f.Height = 200; "
        "[void]$f.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", tampa]))
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    opcoes = [f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--disable-sync"]
    opcoes += ["--disable-background-networking", "--window-size=1200,760", "--window-position=20,20"]
    programas.append(subprocess.Popen([CHROME, *opcoes, f"http://127.0.0.1:{servidor.server_port}/"]))
    grade = abrir("grade_windows.ps1", "Itens do Pedido", str(PASTA / "grade.json"))
    abrir("erp_windows.ps1", "Contas a Receber", str(PASTA / "erp.jsonl"))
    comercial = abrir("antigo_windows.ps1", "Sistema Comercial", str(PASTA / "antigo.jsonl"))
    outra = esperar_janela("Tampa do teste")
    mao.trazer_para_frente(comercial["id"])
    time.sleep(0.5)
    for tecla in ("alt+m", "p"):  # Movimento > Pedido de venda
        mao.teclas(tecla, comercial["id"], trazer=False)
        time.sleep(0.4)
    navegador = esperar_janela("Piko Teste Web")
    for nome, j in (("forms", grade), ("antigo", comercial), ("chrome", navegador)):
        rodar(f"FOTOS E LEITURAS, {nome}", lambda n=nome, k=j: (comparar_fotos(n, k), comparar_leituras(n, k)))
    for lugar in ("ATRÁS", "NA FRENTE"):

        def por_tras(j, lugar=lugar):
            with contextlib.suppress(ErroMao):
                mao.trazer_para_frente(outra["id"] if lugar == "ATRÁS" else j["id"])
            time.sleep(0.2)

        for cenario in (forms, erp, antigo, salvar_como, site):
            rodar(f"{cenario.__name__}, com a janela {lugar}", cenario, por_tras)
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
    sys.stdout.flush()
    os._exit(0)
