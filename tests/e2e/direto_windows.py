"""Mede, em janelas de verdade, o que dá para perguntar e pedir ao Windows sem abrir outro programa.

Uso: python tests/e2e/direto_windows.py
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

import pythoncom
from PIL import Image, ImageChops

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko.mao import ErroMao, Mao  # noqa: E402

u, g, dwm = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.dwmapi
P, UI = ctypes.c_void_p, wintypes.UINT
u.ChildWindowFromPointEx.argtypes, u.ChildWindowFromPointEx.restype = [P, wintypes.POINT, UI], P
u.ScreenToClient.argtypes = u.GetWindowRect.argtypes = [P, P]
u.PostMessageW.argtypes = [P, UI, ctypes.c_size_t, ctypes.c_ssize_t]
u.SendMessageTimeoutW.argtypes = [P, UI, ctypes.c_size_t, P, UI, UI, P]
u.GetForegroundWindow.restype = u.GetDC.restype = P
u.GetDC.argtypes, u.ReleaseDC.argtypes, u.PrintWindow.argtypes = [P], [P, P], [P, P, UI]
u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = [P], P
u.GetWindowTextW.argtypes = u.GetClassNameW.argtypes = [P, ctypes.c_wchar_p, ctypes.c_int]
u.IsWindowVisible.argtypes = u.IsIconic.argtypes = [P]
u.GetWindowThreadProcessId.argtypes = [P, P]
g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [P], P
g.CreateCompatibleBitmap.argtypes, g.CreateCompatibleBitmap.restype = [P, ctypes.c_int, ctypes.c_int], P
g.SelectObject.argtypes, g.SelectObject.restype = [P, P], P
g.GetDIBits.argtypes = [P, P, UI, UI, P, P, UI]
g.DeleteObject.argtypes = g.DeleteDC.argtypes = [P]
dwm.DwmGetWindowAttribute.argtypes = [P, wintypes.DWORD, P, wintypes.DWORD]
u.SetThreadDpiAwarenessContext(P(-4))
pythoncom.CoInitialize()
PASTA = Path(os.environ["PIKO_PASTA"])
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
mao, programas = Mao(), []


def medir(rotulo, fazer, vezes=5):
    tempos, volta = [], None
    for _ in range(vezes):
        comeco = time.perf_counter()
        volta = fazer()
        tempos.append((time.perf_counter() - comeco) * 1000)
    print(f"     {rotulo:58s} {statistics.median(tempos):7.1f} ms, maior {max(tempos):7.1f}", flush=True)
    return volta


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


def nos(j, fundo=128):
    dados = mao.chamar("snapshot", "--window-id", j["id"], "--include-bounds", "--compact", "--max-depth", str(fundo))
    pilha, achados = [(dados.get("tree") or dados, 0)], []
    while pilha:
        no, nivel = pilha.pop()
        achados.append({**no, "fundo": nivel})
        pilha += [(f, nivel + 1) for f in no.get("children") or []]
    return achados, dados.get("complete")


def nome_de(no):
    return str(no.get("name") or no.get("value") or "").strip()


def achar(j, *nomes):
    return next((n for n in nos(j)[0] if nome_de(n) in nomes and n.get("ref_id")), None)


def meio(no):
    b = no["bounds"]
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def classe(h):
    texto = ctypes.create_unicode_buffer(200)
    u.GetClassNameW(P(h), texto, 200)
    return texto.value


def filho(topo, x, y):
    atual = topo
    while True:
        p = wintypes.POINT(round(x), round(y))
        u.ScreenToClient(atual, ctypes.byref(p))
        achado = u.ChildWindowFromPointEx(atual, p, 1 | 2 | 4)
        if not achado or achado == atual:
            return atual
        atual = achado


# --- a lista de janelas ---

VISITA = ctypes.WINFUNCTYPE(wintypes.BOOL, P, P)
u.EnumWindows.argtypes = [VISITA, P]


def marca():
    achadas = []

    def visitar(h, _):
        if u.IsWindowVisible(h):
            titulo, r, pid, some = (
                ctypes.create_unicode_buffer(300),
                wintypes.RECT(),
                wintypes.DWORD(),
                wintypes.DWORD(),
            )
            u.GetWindowTextW(h, titulo, 300)
            u.GetWindowRect(h, ctypes.byref(r))
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(some), 4)  # DWMWA_CLOAKED
            achadas.append((h, pid.value, u.IsIconic(h), some.value, titulo.value, r.left, r.top, r.right, r.bottom))
        return True

    u.EnumWindows(VISITA(visitar), None)
    return u.GetForegroundWindow(), tuple(achadas)


def lista_de_janelas(*_):
    medir("list-windows", mao.janelas)
    antes = medir("a marca das janelas, direto", marca, 20)
    time.sleep(1)
    print("     parada, a marca é a mesma:", antes == marca(), "|", len(antes[1]), "janelas visíveis")


# --- a foto ---


def foto_direta(h):
    r, v = wintypes.RECT(), wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(v), ctypes.sizeof(v))
    largura, altura = r.right - r.left, r.bottom - r.top
    tela = u.GetDC(None)
    dc, papel = g.CreateCompatibleDC(tela), g.CreateCompatibleBitmap(tela, largura, altura)
    antes = g.SelectObject(dc, papel)
    try:
        foi = u.PrintWindow(h, dc, 2)
        g.SelectObject(dc, antes)
        cabeca = (ctypes.c_uint32 * 11)(40, largura, 0x100000000 - altura, 1 | 32 << 16, 0, 0, 0, 0, 0, 0, 0)
        dados = ctypes.create_string_buffer(largura * altura * 4)
        linhas = g.GetDIBits(dc, papel, 0, altura, dados, cabeca, 0)
    finally:
        g.DeleteObject(papel)
        g.DeleteDC(dc)
        u.ReleaseDC(None, tela)
    if not foi or linhas != altura:
        return None
    imagem = Image.frombuffer("RGB", (largura, altura), dados, "raw", "BGRX", 0, 1)
    return imagem.crop((v.left - r.left, v.top - r.top, v.right - r.left, v.bottom - r.top))


def diferentes(a, b):
    return sum(ImageChops.difference(a.convert("L"), b.convert("L")).histogram()[32:]) if a.size == b.size else -1


# --- o que há no ponto, e a ação dele ---


def _objeto(ponteiro, filho_):
    controle = pythoncom.ObjectFromAddress(ponteiro.value, pythoncom.IID_IDispatch)
    qual = ctypes.c_long.from_buffer(filho_, 8).value if ctypes.c_ushort.from_buffer(filho_).value == 3 else 0
    return controle, qual


def no_ponto(x, y):
    ler = ctypes.oledll.oleacc.AccessibleObjectFromPoint
    ler.argtypes = [wintypes.POINT, P, P]
    objeto, filho_ = P(), (ctypes.c_byte * 24)()
    ler(wintypes.POINT(round(x), round(y)), ctypes.byref(objeto), ctypes.byref(filho_))
    return _objeto(objeto, filho_)


def na_janela(h, x, y):
    """O mesmo, perguntando à janela: não importa se há outra por cima."""
    ler = ctypes.oledll.oleacc.AccessibleObjectFromWindow
    ler.argtypes = [P, wintypes.DWORD, P, P]
    guid = (ctypes.c_byte * 16)()
    ctypes.windll.ole32.IIDFromString("{00020400-0000-0000-C000-000000000046}", ctypes.byref(guid))
    objeto = P()
    ler(h, 0xFFFFFFFC, ctypes.byref(guid), ctypes.byref(objeto))
    controle, qual = pythoncom.ObjectFromAddress(objeto.value, pythoncom.IID_IDispatch), 0
    for _ in range(40):
        achado = controle.Invoke(-5017, 0, pythoncom.DISPATCH_METHOD, True, round(x), round(y))  # accHitTest
        if achado is None or isinstance(achado, int):
            return controle, achado or 0
        controle = achado
    return controle, qual


def dizer(par, o_que):
    controle, qual = par
    return controle.Invoke(o_que, 0, pythoncom.DISPATCH_PROPERTYGET, True, qual)


def descrever(par):
    pedacos = []
    for nome, o_que in (("nome", -5003), ("papel", -5006), ("estado", -5007), ("acao", -5013)):
        try:
            pedacos.append(f"{nome}={dizer(par, o_que)!r}")
        except Exception as erro:
            pedacos.append(f"{nome}=ERRO {type(erro).__name__} {erro}")
    return " ".join(pedacos)


def lugar(par):
    inteiro = (16387, 2)  # VT_BYREF | VT_I4, de saída
    tipos = (inteiro, inteiro, inteiro, inteiro, (12, 1))
    return par[0].InvokeTypes(-5015, 0, pythoncom.DISPATCH_METHOD, (24, 0), tipos, 0, 0, 0, 0, par[1])  # accLocation


def familia(par):
    """O nome e o papel de quem está em volta, do mais perto ao mais longe."""
    if par[1]:
        par = (par[0], 0)
        achados = [descrever(par)]
    else:
        achados = []
    for _ in range(4):
        pai = par[0].Invoke(-5000, 0, pythoncom.DISPATCH_PROPERTYGET, True)  # accParent
        if pai is None:
            break
        par = (pai, 0)
        achados.append(descrever(par))
    return achados


def agir(par):
    par[0].Invoke(-5018, 0, pythoncom.DISPATCH_METHOD, False, par[1])  # accDoDefaultAction


def focar(par):
    par[0].Invoke(-5014, 0, pythoncom.DISPATCH_METHOD, False, 1, par[1])  # accSelect, SELFLAG_TAKEFOCUS


def tentar(rotulo, fazer, viu, segundos=2.5):
    antes, comeco = u.GetForegroundWindow(), time.perf_counter()
    try:
        dito = fazer()
    except Exception as erro:
        dito = f"{type(erro).__name__} {erro}"
    voltou, efeito = time.perf_counter() - comeco, None
    while time.perf_counter() - comeco < segundos + voltou:
        if viu():
            efeito = round(time.perf_counter() - comeco, 3)
            break
        time.sleep(0.01)
    frente = "" if antes == u.GetForegroundWindow() else "(veio para a frente)"
    print(f"{'OK  ' if efeito else 'NADA'} {rotulo:58s} voltou {voltou:6.3f} efeito {efeito} {frente} {dito or ''}")


# --- os cenários ---


class Ligado:
    """O agent-desktop que fica aberto, atendendo um pedido por linha."""

    def __init__(self):
        self.p = subprocess.Popen([mao.programa, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        programas.append(self.p)
        self.n = 0
        self.pedir(
            "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "p", "version": "1"}
        )
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()

    def pedir(self, metodo, **dados):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": metodo, "params": dados}) + "\n")
        self.p.stdin.flush()
        while True:
            volta = json.loads(self.p.stdout.readline())
            if volta.get("id") == self.n:
                return volta.get("result") or volta


def ligado(j):
    dele = medir("ligar o agent-desktop que fica aberto", Ligado, 1)
    ferramentas = {f["name"]: f for f in dele.pedir("tools/list")["tools"]}
    nome = next(n for n in ferramentas if n.endswith("snapshot"))
    print("     ferramentas:", sorted(ferramentas)[:60])
    print("     ", nome, json.dumps(ferramentas[nome]["inputSchema"])[:1500])
    campos = ferramentas[nome]["inputSchema"]["properties"]
    dados = {c: v for c, v in {"window_id": j["id"], "include_bounds": True, "compact": True}.items() if c in campos}
    for _ in range(5):
        volta = medir("ler com ele ligado", lambda: dele.pedir("tools/call", name=nome, arguments=dados), 1)
    print("     ", json.dumps(volta, ensure_ascii=False)[:300])


def salvar_como(*_):
    guardou = PASTA / "salvou.txt"
    cheia = PASTA / "cheia"
    cheia.mkdir(exist_ok=True)
    for i in range(60):
        (cheia / f"vendas {i:03}.csv").write_text("a;b", encoding="utf-8")
    salvar = (
        "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.SaveFileDialog; "
        "$d.Title = 'Guardar teste'; $d.FileName = 'a'; $d.InitialDirectory = \"$env:PIKO_PASTA\\cheia\"; "
        '$r = $d.ShowDialog(); [IO.File]::WriteAllText("$env:PIKO_PASTA\\salvou.txt", "$r $($d.FileName)")'
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", salvar]))
    j = esperar_janela("Guardar teste")
    time.sleep(1.5)
    procurados = ("File name:", "Save", "Cancel", "Save as type:")
    for fundo in (128, 5):
        (lidos, inteira) = medir(f"até {fundo} de fundo", lambda f=fundo: nos(j, f), 3)
        tem = [p for p in procurados if any(nome_de(n) == p for n in lidos)]
        arquivos = [n["fundo"] for n in lidos if "vendas" in nome_de(n)]
        print(f"       {len(lidos)} nós, inteira {inteira}, tem {tem}, arquivos {len(arquivos)} em {set(arquivos)}")
    tudo, _ = nos(j)
    campo = next(n for n in tudo if nome_de(n) == "File name:" or n.get("name") == "File name:")
    h = filho(topo_de(j), *meio(campo))
    print("     no lugar do nome há um", classe(h))

    def escrever():
        volta, texto = ctypes.c_size_t(), ctypes.create_unicode_buffer("nome direto")
        u.SendMessageTimeoutW(h, 0x00B1, 0, P(-1), 2, 1000, ctypes.byref(volta))  # EM_SETSEL, tudo
        foi = u.SendMessageTimeoutW(h, 0x00C2, 1, ctypes.cast(texto, P), 2, 1000, ctypes.byref(volta))  # EM_REPLACESEL
        return f"EM_REPLACESEL foi {foi}"

    def escrito():
        texto = ctypes.create_unicode_buffer(300)
        volta = ctypes.c_size_t()
        u.SendMessageTimeoutW(h, 0x000D, 300, ctypes.cast(texto, P), 2, 1000, ctypes.byref(volta))
        return texto.value

    print("     tinha:", repr(escrito()))
    tentar("Salvar como, escrever o nome direto", escrever, lambda: escrito() == "nome direto")
    ligado(j)
    medir("a lista de janelas, para comparar", mao.janelas)
    botao = next(n for n in tudo if nome_de(n) == "Save" and n.get("role") == "button")
    h2 = filho(topo_de(j), *meio(botao))
    tentar(f"Salvar como, BM_CLICK em {classe(h2)}", lambda: u.PostMessageW(h2, 0x00F5, 0, 0) and None, guardou.exists)
    print("     salvou:", guardou.read_text(encoding="utf-8") if guardou.exists() else "não")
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


def site(por, lugar):
    j = esperar_janela("Piko Teste Web")
    topo = topo_de(j)
    achar(j, "Salvar pedido")
    time.sleep(1)  # a primeira leitura só acorda a acessibilidade do navegador
    enviar, cliente = achar(j, "Salvar pedido"), achar(j, "Cliente")
    por(j)
    dentro = []

    def visitar(h, _):
        dentro.append((h, classe(h)))
        return True

    u.EnumChildWindows.argtypes = [P, VISITA, P]
    u.EnumChildWindows(topo, VISITA(visitar), None)
    print("     janelas dentro do Chrome:", [c for _, c in dentro])
    pagina = next((h for h, c in dentro if "RenderWidget" in c), topo)
    jeitos = [("pela janela de cima", lambda no: na_janela(topo, *meio(no)))]
    jeitos += [("pela da página", lambda no: na_janela(pagina, *meio(no)))]
    if lugar == "NA FRENTE":
        jeitos.insert(0, ("pelo ponto", lambda no: no_ponto(*meio(no))))
    for nome, achar_ali in jeitos:
        for no in (enviar, cliente):
            try:
                par = medir(f"achar {nome_de(no)}, {nome}", lambda n=no, a=achar_ali: a(n))
                print(f"     {nome}:", descrever(par), "lugar", lugar(par), "na árvore", no.get("bounds"))
                print("       em volta:", *familia(par), sep="\n         ")
            except Exception as erro:
                print(f"     {nome}: ERRO {type(erro).__name__} {erro}")
        por(j)
        antes = len(H.recebidos)
        tentar(
            f"Site, ação do botão, {nome}", lambda a=achar_ali: agir(a(enviar)), lambda n=antes: len(H.recebidos) > n
        )

        def com_foco():
            return any("focused" in (n.get("states") or []) and nome_de(n) == "Cliente" for n in nos(j)[0])

        tentar(f"Site, entrar no campo, {nome}", lambda a=achar_ali: focar(a(cliente)), com_foco)
        por(j)
    medir("ler a página", lambda: nos(j), 3)
    if lugar == "TAPADA":
        ligado(j)
    fotos = []
    for _ in range(6):
        fotos.append(foto_direta(topo))
        time.sleep(0.25)
    print("     parado, com o cursor no campo, pixels diferentes:", [diferentes(fotos[0], f) for f in fotos[1:]])
    fotos[0].save(PASTA / f"site-{lugar[:2]}.png")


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
        "$f.StartPosition = 'Manual'; $f.Left = 0; $f.Top = 0; $f.Width = 1400; $f.Height = 900; "
        "[void]$f.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", tampa]))
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    opcoes = [f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--disable-sync"]
    opcoes += ["--disable-background-networking", "--window-size=1200,760", "--window-position=20,20"]
    programas.append(subprocess.Popen([CHROME, *opcoes, f"http://127.0.0.1:{servidor.server_port}/"]))
    outra = esperar_janela("Tampa do teste")
    esperar_janela("Piko Teste Web")
    time.sleep(2)
    rodar("LISTA DE JANELAS", lista_de_janelas)
    for lugar in ("NA FRENTE", "TAPADA"):

        def por(j, lugar=lugar):
            with contextlib.suppress(ErroMao):
                mao.trazer_para_frente(outra["id"] if lugar == "TAPADA" else j["id"])
            time.sleep(0.2)

        rodar(f"SITE, com a janela {lugar}", site, por, lugar)
    rodar("SALVAR COMO", salvar_como)
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
    sys.stdout.flush()
    os._exit(0)
