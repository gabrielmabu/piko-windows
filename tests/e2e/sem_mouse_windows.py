"""Compara os jeitos de clicar e de digitar sem tomar o mouse nem trazer a janela para a frente, em programas de
verdade, e quanto custa cada comando do agent-desktop.

Uso: python tests/e2e/sem_mouse_windows.py
"""

import ctypes
import json
import os
import statistics
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko import teclado  # noqa: E402
from piko.mao import ErroMao, Mao, achar_programa  # noqa: E402

u = ctypes.windll.user32
P, UI = ctypes.c_void_p, wintypes.UINT
u.ChildWindowFromPointEx.argtypes, u.ChildWindowFromPointEx.restype = [P, wintypes.POINT, UI], P
u.ScreenToClient.argtypes = [P, P]
u.PostMessageW.argtypes = [P, UI, ctypes.c_size_t, ctypes.c_ssize_t]
u.GetForegroundWindow.restype = P
u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = [P], P
u.SetThreadDpiAwarenessContext(P(-4))
PASTA = Path(os.environ["PIKO_PASTA"])
mao, programas = Mao(), []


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


def por_mensagem(topo, x, y):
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


def nos(j):
    dados = mao.arvore(j["id"])
    pilha, achados = [dados.get("tree") or dados], []
    while pilha:
        no = pilha.pop()
        if isinstance(no, dict):
            achados.append(no)
            pilha += no.get("children") or []
    return achados


def nome_de(no):
    return str(no.get("name") or no.get("value") or "")


def achar(j, nome, papel=""):
    for no in nos(j):
        if nome_de(no).strip() == nome and (not papel or papel in str(no.get("role"))):
            return no
    return None


def ref(no):
    return no.get("ref_id") or no.get("ref")


def meio(no):
    b = no["bounds"]
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def textos(j):
    return " | ".join(filter(None, (nome_de(n) for n in nos(j))))


def frente():
    return u.GetForegroundWindow()


def tentar(rotulo, fazer, viu, segundos=3.0):
    """Faz, e diz em quanto tempo voltou, em quanto tempo o efeito apareceu, e se o mouse ou a frente mudaram."""
    antes, rato, comeco = frente(), teclado.mouse_em(), time.perf_counter()
    try:
        como = fazer()
    except ErroMao as erro:
        como = f"ErroMao {erro} repetir={erro.pode_repetir}"
    voltou, efeito = time.perf_counter() - comeco, None
    while time.perf_counter() - comeco < segundos + voltou:
        if viu():
            efeito = time.perf_counter() - comeco
            break
        time.sleep(0.03)
    mudou = [n for n, m in (("mouse", rato != teclado.mouse_em()), ("frente", antes != frente())) if m]
    como = json.dumps(como, ensure_ascii=False)[:230] if como is not None else ""
    print(
        f"{'OK    ' if efeito else 'NADA  '} {rotulo:46s} voltou {voltou:5.2f}s efeito "
        f"{efeito if efeito is None else round(efeito, 2)} mudou={mudou} {como}",
        flush=True,
    )
    return efeito is not None


def menu_aberto(j):
    solta = any(not k.get("title") and k["pid"] == j["pid"] for k in mao.janelas())
    return solta or any("Incluir" in nome_de(n) for n in nos(j))


def titulo_aberto(titulo):
    return lambda: any(titulo == j.get("title") for j in mao.janelas())


def medir(rotulo, fazer, vezes=8):
    tempos = []
    for _ in range(vezes):
        comeco = time.perf_counter()
        fazer()
        tempos.append((time.perf_counter() - comeco) * 1000)
    print(f"{rotulo:44s} mediana {statistics.median(tempos):7.1f} ms  maior {max(tempos):7.1f} ms", flush=True)


class Ligado:
    """O agent-desktop aberto o tempo todo, conversando por mensagens."""

    def __init__(self, *opcoes):
        self.p = subprocess.Popen(
            [achar_programa(), *opcoes, "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.n = 0
        self.pedir(
            "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "p", "version": "1"}
        )
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()

    def pedir(self, metodo, **params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": metodo, "params": params}) + "\n")
        self.p.stdin.flush()
        while True:
            r = json.loads(self.p.stdout.readline())
            if r.get("id") == self.n:
                return r

    def usar(self, nome, **dados):
        r = self.pedir("tools/call", name=f"desktop_{nome}", arguments=dados)
        return json.loads(r["result"]["content"][0]["text"])


def parte_dos_tempos(j):
    print("\n=== QUANTO CUSTA CADA COMANDO", flush=True)
    comeco = time.perf_counter()
    ligado = Ligado()
    print(f"ligar o modo contínuo: {(time.perf_counter() - comeco) * 1000:.0f} ms")
    medir("version, um programa por comando", lambda: mao.chamar("version"))
    medir("version, ligado", lambda: ligado.usar("version"))
    medir("list-windows, um programa por comando", mao.janelas)
    medir("list-windows, ligado", lambda: ligado.usar("list_windows"))
    medir("snapshot do formulário, um por comando", lambda: mao.arvore(j["id"]))
    dados = {"window_id": j["id"], "include_bounds": True, "compact": True, "max_depth": 128, "timeout_ms": 15000}
    medir("snapshot do formulário, ligado", lambda: ligado.usar("snapshot", **dados))
    iguais = json.dumps(ligado.usar("snapshot", **dados).get("data", {}).get("tree"), sort_keys=True)
    um = json.dumps(mao.arvore(j["id"]).get("tree"), sort_keys=True)
    sem = lambda t: "".join(c for c in t if not c.isdigit())  # noqa: E731
    print("a leitura é a mesma nos dois?", len(iguais), len(um), sem(iguais)[:80] == sem(um)[:80])
    n = [0]

    def foto(ligar):
        n[0] += 1
        destino = str(PASTA / f"f{n[0]}.png")
        if ligar:
            ligado.usar("screenshot", output_path=destino, window_id=j["id"])
        else:
            mao.foto(j["id"], destino)

    medir("screenshot da janela, um por comando", lambda: foto(False))
    medir("screenshot da janela, ligado", lambda: foto(True))
    from PIL import ImageGrab

    b = j["bounds"]
    caixa = (b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"])
    medir("a mesma foto, direto do Windows", lambda: ImageGrab.grab(caixa, all_screens=True))
    medir("focus-window, um por comando", lambda: mao.trazer_para_frente(j["id"]))
    medir("press home, um por comando", lambda: mao.teclas("home", j["id"], trazer=False))
    com_mao = Ligado("--headed")
    medir("focus-window, ligado", lambda: com_mao.usar("focus_window", window_id=j["id"]))
    medir("press home, ligado", lambda: com_mao.usar("press", combo="home", window_id=j["id"]))
    print(json.dumps(com_mao.usar("press", combo="home", window_id=j["id"]))[:300])
    for lig in (ligado, com_mao):
        lig.p.stdin.close()
        lig.p.wait(5)


def parte_dos_cliques(atras):
    print(f"\n=== CLIQUES, com a janela {'ATRÁS' if atras else 'NA FRENTE'}", flush=True)
    tampa = esperar_janela("Tampa do teste") if atras else None

    def por_tras(j):
        mao.trazer_para_frente(tampa["id"] if tampa else j["id"])
        time.sleep(0.2)

    # --- Windows Forms: botões comuns, pergunta e grade ---
    j = esperar_janela("Itens do Pedido")
    topo = int(j["id"].removeprefix("w-"))
    for jeito in ("acessibilidade", "BM_CLICK", "mensagem do mouse"):
        por_tras(j)
        no = achar(j, "Excluir tudo")
        fazer = {
            "acessibilidade": lambda no=no: mao.clicar(ref(no)),
            "BM_CLICK": lambda no=no: bm_click(topo, *meio(no)),
            "mensagem do mouse": lambda no=no: por_mensagem(topo, *meio(no)),
        }[jeito]
        abriu = tentar(f"Forms, botão que pergunta, {jeito}", fazer, titulo_aberto("Confirme"))
        if abriu:
            pergunta = esperar_janela("Confirme")
            comeco = time.perf_counter()
            nao = achar(pergunta, "No") or achar(pergunta, "Não") or achar(pergunta, "&No")
            print(f"       ler a pergunta: {time.perf_counter() - comeco:.2f}s, botões {textos(pergunta)[:80]}")
            alto = int(pergunta["id"].removeprefix("w-"))
            fechar = {
                "acessibilidade": lambda nao=nao: mao.clicar(ref(nao)),
                "BM_CLICK": lambda nao=nao, alto=alto: bm_click(alto, *meio(nao)),
                "mensagem do mouse": lambda nao=nao, alto=alto: por_mensagem(alto, *meio(nao)),
            }[jeito]
            fechou = tentar(f"Forms, o Não da pergunta, {jeito}", fechar, lambda: not titulo_aberto("Confirme")())
            if not fechou:
                mao.trazer_para_frente(pergunta["id"])
                mao.teclas("escape", pergunta["id"], trazer=False)
                time.sleep(0.5)
    for jeito, fazer in (
        ("acessibilidade", lambda no: mao.clicar(ref(no))),
        ("BM_CLICK", lambda no: bm_click(topo, *meio(no))),
        ("mensagem do mouse", lambda no: por_mensagem(topo, *meio(no))),
    ):
        por_tras(j)
        arquivo = PASTA / "grade.json"
        arquivo.unlink(missing_ok=True)
        no = achar(j, "Gravar itens")
        tentar(f"Forms, botão comum, {jeito}", lambda no=no, fazer=fazer: fazer(no), arquivo.exists)

    # --- ERP: menu, botão desenhado e o campo que só busca quando a pessoa sai dele ---
    j = esperar_janela("Contas a Receber")
    topo, diario = int(j["id"].removeprefix("w-")), PASTA / "erp.jsonl"
    linhas = lambda: diario.read_text(encoding="utf-8").count("\n") if diario.exists() else 0  # noqa: E731
    por_tras(j)
    b = j["bounds"]
    tinha = linhas()
    tentar(
        "Forms, botão que é só desenho, mensagem do mouse",
        lambda: por_mensagem(topo, b["x"] + 8 + 20 + 70, b["y"] + 31 + 60 + 58),
        lambda: linhas() > tinha,
    )
    for jeito, fazer in (
        ("acessibilidade", lambda no: mao.clicar(ref(no))),
        ("mensagem do mouse", lambda no: por_mensagem(topo, *meio(no))),
    ):
        por_tras(j)
        no = achar(j, "Movimento")
        tentar(f"Forms, menu de cima, {jeito}", lambda no=no, fazer=fazer: fazer(no), lambda j=j: menu_aberto(j))
        print("       itens:", [nome_de(n) for n in nos(j) if "menu" in str(n.get("role"))][:8])
        mao.trazer_para_frente(j["id"])
        for _ in range(2):
            mao.teclas("escape", j["id"], trazer=False)
        time.sleep(0.3)

    # --- programa antigo: menu do Windows, tela dentro da tela, barra de botões e campos ---
    j = esperar_janela("Sistema Comercial")
    topo = int(j["id"].removeprefix("w-"))
    por_tras(j)
    campos = [n for n in nos(j) if str(n.get("role")) in ("textfield", "edit", "textbox") and n.get("bounds")]
    if not campos:
        print("       papéis:", sorted({str(n.get("role")) for n in nos(j)}))
    campos.sort(key=lambda n: n["bounds"]["y"])
    if len(campos) > 3:
        codigo, cliente = campos[1], campos[2]
        valor = lambda n: next(  # noqa: E731
            (
                str(k.get("value") or "")
                for k in nos(j)
                if k.get("bounds") == n["bounds"] and k.get("role") == n["role"]
            ),
            "",
        )
        h, *_ = filho(topo, *meio(codigo))
        por_mensagem(topo, *meio(codigo))
        time.sleep(0.1)
        tentar(
            f"Antigo, digitar o código e sair, mensagem ({classe(h)[:30]})",
            lambda: (escrever_mensagem(h, "10"), time.sleep(0.05), tecla_mensagem(h, 0x09)) and None,
            lambda: "Bar do Porto" in valor(cliente),
        )
        print("       código:", valor(codigo), "| cliente:", valor(cliente))
        por_tras(j)
        por_mensagem(topo, *meio(codigo))
        time.sleep(0.1)
        tentar(
            "Antigo, trocar o código e sair com Enter, mensagem",
            lambda: (escrever_mensagem(h, "20"), time.sleep(0.05), tecla_mensagem(h, 0x0D)) and None,
            lambda: "Padaria Sol" in valor(cliente),
        )
        print("       código:", valor(codigo), "| cliente:", valor(cliente))
    por_tras(j)
    novo = achar(j, "Novo")
    if novo:
        numero = campos[0]
        tentar(
            "Antigo, botão da barra (Novo), mensagem do mouse",
            lambda: por_mensagem(topo, *meio(novo)),
            lambda: valor(numero) != "",
        )


def parte_do_salvar_como():
    """A janela Salvar como do próprio Windows, que é onde a rotina de exportar passa."""
    print("\n=== SALVAR COMO", flush=True)
    salvar = (
        "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.SaveFileDialog; "
        "$d.Title = 'Guardar teste'; $d.FileName = 'a'; $d.InitialDirectory = $env:PIKO_PASTA; "
        '$r = $d.ShowDialog(); [IO.File]::WriteAllText("$env:PIKO_PASTA\\salvou.txt", "$r $($d.FileName)")'
    )
    for jeito, fazer in (
        ("acessibilidade", lambda topo, no: mao.clicar(ref(no))),
        ("BM_CLICK", lambda topo, no: bm_click(topo, *meio(no))),
        ("mensagem do mouse", lambda topo, no: por_mensagem(topo, *meio(no))),
    ):
        (PASTA / "salvou.txt").unlink(missing_ok=True)
        programas.append(subprocess.Popen(["powershell", "-STA", "-Command", salvar]))
        j = esperar_janela("Guardar teste")
        time.sleep(1)
        comeco = time.perf_counter()
        no = achar(j, "Save") or achar(j, "&Save") or achar(j, "Salvar")
        print(f"       ler o Salvar como: {time.perf_counter() - comeco:.2f}s")
        topo = int(j["id"].removeprefix("w-"))
        tentar(f"Salvar como, {jeito}", lambda t=topo, n=no, fz=fazer: fz(t, n), (PASTA / "salvou.txt").exists)
        programas[-1].kill()


try:
    tampa = (
        "Add-Type -AssemblyName System.Windows.Forms; $f = New-Object Windows.Forms.Form; $f.Text = 'Tampa do teste'; "
        "$f.StartPosition = 'Manual'; $f.Left = 1300; $f.Top = 700; $f.Width = 300; $f.Height = 200; "
        "[void]$f.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", tampa]))
    abrir("grade_windows.ps1", "Itens do Pedido", str(PASTA / "grade.json"))
    abrir("erp_windows.ps1", "Contas a Receber", str(PASTA / "erp.jsonl"))
    antigo = abrir("antigo_windows.ps1", "Sistema Comercial", str(PASTA / "antigo.jsonl"))
    mao.trazer_para_frente(antigo["id"])
    time.sleep(0.5)
    for tecla in ("alt+m", "p"):  # Movimento > Pedido de venda
        mao.teclas(tecla, antigo["id"], trazer=False)
        time.sleep(0.4)
    partes = [
        lambda: parte_dos_tempos(esperar_janela("Itens do Pedido")),
        lambda: parte_dos_cliques(atras=False),
        lambda: parte_dos_cliques(atras=True),
        parte_do_salvar_como,
    ]
    for parte in partes:
        try:
            parte()
        except Exception as erro:  # uma parte que falha não esconde o resultado das outras
            import traceback

            traceback.print_exc()
            print("PARTE FALHOU:", type(erro).__name__, erro, flush=True)
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
