"""A tarefa inteira de quem trabalha num escritório, no Windows de verdade: abre o Chrome, entra no sistema da empresa,
exporta a base, abre o arquivo, muda e salva. O Piko olha, guarda os passos e repete sozinho, até com outro nome.

Uso: python tests/e2e/passo_a_passo_windows.py
"""

import ctypes
import faulthandler
import json
import logging
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

AQUI = Path(__file__).parent
sys.path[:0] = [str(AQUI.parent.parent / "src"), str(AQUI.parent)]

from anthropic import Anthropic  # noqa: E402
from claude_falso import servir  # noqa: E402
from PySide6.QtCore import QPoint, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from piko import arquivos, teclado  # noqa: E402
from piko.assistente.app import Assistente  # noqa: E402
from piko.licoes import etapas  # noqa: E402
from piko.mao import Mao  # noqa: E402
from piko.texto import normalizar  # noqa: E402

faulthandler.dump_traceback_later(480, exit=True)  # se travar, mostra onde
FOTOS = Path(os.environ.get("FOTOS", "."))
logging.getLogger("piko.aula").addHandler(logging.StreamHandler(sys.stdout))
logging.getLogger("piko.aula").setLevel(logging.DEBUG)
DOWNLOADS = arquivos.pastas_da_pessoa()["Downloads"]
HOJE = time.strftime("%d/%m/%Y")
DE = time.strftime("01/%m/%Y")

# --- o sistema da empresa ---

ESTILO = """<style>body{font:16px sans-serif;margin:0}.menu{background:#234;color:#fff;display:flex}
.menu div,.menu span{padding:14px 18px;cursor:pointer}main{padding:24px}
input{font:inherit;padding:6px;margin:4px 16px 4px 4px}button{font:inherit;padding:8px 14px}
#sub{display:none;background:#345;color:#fff;padding:12px 18px;cursor:pointer}</style>"""
LOGIN = """<title>Saibweb - Login</title><main><h2>Entrar</h2><form method=post action=/login>
<label>Usuário <input name=usuario></label><label>Senha <input name=senha type=password></label>
<button>Entrar</button></form></main>"""
# Como em muito sistema: o menu é feito de blocos soltos, que não dizem ser botões.
DENTRO = """<title>Saibweb - {titulo}</title><div class=menu><div>Cadastros</div>
<div onclick="document.getElementById('sub').style.display='block'">Relatórios</div></div>
<div id=sub><span id=base>Base de vendas</span></div><main>{corpo}</main>
<script>document.getElementById('sub').addEventListener('click',()=>location.href='/vendas')</script>"""
# E a lista é desenhada pelo site: escrever nela não escolhe nada, e abrir é clicar longe de onde se escreve.
LISTA, MODULO = "Escolha um módulo do sistema", "Faturamento"
SCRIPT = "59 - RELATORIO DE VENDAS COM IMPOSTOS"
VENDAS = f"""<h2>Base de vendas</h2><script src=/listas.js></script><div id=lista></div>
<p><button id=escolher>ESCOLHER SCRIPT</button> <b id=escolhido></b></p>
<div id=scripts role=dialog hidden style="position:fixed;left:80px;top:120px;background:#fff;border:2px solid #234">
<table cellpadding=10></table></div>
<form action=/exportar><input type=hidden name=modulo id=modulo><input type=hidden name=script id=script>
<label>De <input name=de></label><label>Até <input name=ate></label><button>Exportar para Excel</button>
<p><label>Emissão <input name=emissao value="{HOJE}"></label><label><input type=checkbox> Com juros</label></p></form>
<script>const em = (id) => document.getElementById(id);
comTextoSolto(em("lista"), "{LISTA}", ["Cadastro", "Financeiro", "Estoque", "{MODULO}"], (o) => em("modulo").value = o);
// Sem o módulo escolhido, o botão não faz nada, e não avisa.
em("escolher").onclick = () => setTimeout(() => em("scripts").hidden = !em("modulo").value, 600);
for (const nome of ["12 - POSICAO DE ESTOQUE", "58 - VENDAS SEM IMPOSTOS", "{SCRIPT}", "60 - COMISSOES"]) {{
  const linha = em("scripts").firstElementChild.insertRow();
  linha.insertCell().textContent = nome;
  linha.onclick = () => {{ em("script").value = em("escolhido").textContent = nome; em("scripts").hidden = true; }};
}}</script>"""
exportados, sessoes = [], set()


class H(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def responder(self, corpo, codigo=200, content_type="text/html; charset=utf-8", **cabecalhos):
        self.send_response(codigo)
        for nome, valor in {"content_type": content_type, **cabecalhos}.items():
            self.send_header(nome.replace("_", "-"), valor)
        self.end_headers()
        self.wfile.write(corpo.encode())

    def do_POST(self):
        dados = parse_qs(self.rfile.read(int(self.headers["content-length"])).decode())
        if dados.get("senha") == ["segredo"]:
            sessoes.add("ok")
            self.responder("", 303, location="/inicio", set_cookie="s=ok; Max-Age=9999; Path=/")
        else:
            self.responder("", 303, location="/login")

    def do_GET(self):
        partes = urlsplit(self.path)
        dentro = "s=ok" in (self.headers.get("cookie") or "") and "ok" in sessoes
        if partes.path == "/login" or not dentro:
            corpo = LOGIN if partes.path == "/login" else ""
            return self.responder(ESTILO + corpo) if corpo else self.responder("", 303, location="/login")
        if partes.path == "/exportar":
            pedido = parse_qs(partes.query)
            exportados.append(tuple(pedido.get(nome, [""])[0] for nome in ("modulo", "script", "de", "ate")))
            nome = f"base_vendas_{int(time.time())}.txt"
            return self.responder(
                "Produto;Valor\r\nAgua 20L;12,50\r\n", content_disposition=f'attachment; filename="{nome}"',
                content_type="text/plain",
            )  # fmt: skip
        if partes.path == "/vendas":
            time.sleep(1.5)  # demora, e já traz a emissão preenchida: isso não é passo de ninguém
            return self.responder(ESTILO + DENTRO.format(titulo="Base de vendas", corpo=VENDAS))
        if partes.path == "/listas.js":
            return self.responder((AQUI / "listas.js").read_text(encoding="utf-8"), content_type="text/javascript")
        if partes.path == "/favicon.ico":
            return self.responder("", 404)
        self.responder(ESTILO + DENTRO.format(titulo="Início", corpo="<h2>Bem-vindo</h2>"))


servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=servidor.serve_forever, daemon=True).start()
SITE = f"127.0.0.1:{servidor.server_port}"

# --- a pessoa ---

mao = Mao()
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
endereco, _ = servir(lambda n, corpo: [{"type": "text", "text": "Isto não devia ter ido para a IA."}])
a = Assistente(cliente=Anthropic(api_key="x", base_url=endereco, max_retries=0))
a.config.falar = False
a.mostrar()
f = a._ferramentas()
dito, problemas, cartoes = [], [], []
a.respondeu.connect(lambda t: (print("  RESPONDEU:", t, flush=True), dito.append(t)))
a.falhou.connect(lambda t: (print("  FALHOU:", t, flush=True), dito.append(t)))
a.pergunta.connect(lambda t, d, s: (print("  CARTÃO:", t, d, flush=True), cartoes.append(t)))


def conferir(nome, certo, extra=""):
    print(f"  {'ok  ' if certo else 'FALHA'} {nome} {'' if certo else extra}", flush=True)
    if not certo:
        problemas.append(nome)


def foto(nome):
    QTimer.singleShot(
        0, app, lambda: app.primaryScreen().grabWindow(0).save(str(FOTOS / f"passos-{nome}.jpg"), "JPG", 80)
    )
    time.sleep(0.6)


def esperar(teste, prazo=20):
    limite = time.time() + prazo
    while time.time() < limite:
        if achado := teste():
            return achado
        time.sleep(0.1)
    return None


def soltas():
    """Todas as janelas à vista, até as que o Piko não lista: o que tapou o clique está entre elas."""
    import win32gui

    achadas = []

    def visitar(h, _):
        if win32gui.IsWindowVisible(h):
            achadas.append((h, win32gui.GetClassName(h), win32gui.GetWindowText(h), win32gui.GetWindowRect(h)))

    win32gui.EnumWindows(visitar, None)
    return achadas


def avisos_do_windows():
    """O que ele mostrou no canto da tela. Um desses fica por cima de tudo, até do Piko, e não está em `soltas`."""
    guardados = Path(os.environ["LOCALAPPDATA"], "Microsoft/Windows/Notifications")
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as aqui:
            for arquivo in guardados.glob("wpndatabase.db*"):
                shutil.copy(arquivo, aqui)
            banco = sqlite3.connect(Path(aqui, "wpndatabase.db"))
            linhas = banco.execute(
                "SELECT h.PrimaryId, n.Type, n.Payload FROM Notification n JOIN NotificationHandler h "
                "ON h.RecordId = n.HandlerId ORDER BY n.ArrivalTime DESC LIMIT 6"
            ).fetchall()
            banco.close()
        return [
            (de, tipo, re.sub(r"<[^>]+>|\s+", " ", bytes(dito).decode(errors="replace"))) for de, tipo, dito in linhas
        ]
    except (OSError, sqlite3.Error, TypeError) as erro:
        return [erro]


def janela(trecho, prazo=30):
    j = esperar(lambda: next((j for j in mao.janelas() if trecho in j.get("title", "")), None), prazo)
    if not j:
        print("  à vista:", *soltas(), sep="\n    ", flush=True)
        raise RuntimeError(f"{trecho} não abriu. Abertas: {[j.get('title') for j in mao.janelas()]}")
    return j


def clicar(x, y):
    """Como uma pessoa: leva o mouse, para e aperta."""
    u = ctypes.windll.user32
    with teclado._pixels_reais():
        u.SetCursorPos(round(x), round(y))
        time.sleep(0.25)
        u.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.08)
        u.mouse_event(4, 0, 0, 0, 0)
    time.sleep(1)


def com_ctrl(letra):
    """No ritmo de gente. Um toque de um milésimo de segundo cabe entre duas olhadas do Piko, e ninguém digita assim."""
    for tecla, solta in ((0x11, 0), (ord(letra), 0), (ord(letra), 2), (0x11, 2)):
        ctypes.windll.user32.keybd_event(tecla, 0, solta, 0)
        time.sleep(0.07)


def meio(j, nome, prazo=15):
    """O meio de um botão, campo ou texto da janela."""

    def achar():
        tela = f._ler(j["id"])
        c = next(
            (c for c in (*tela.botoes, *tela.campos) if normalizar(c.rotulo) == normalizar(nome) and c.caixa), None
        )
        return c.caixa if c else tela.onde_esta_escrito(nome)

    caixa = esperar(achar, prazo)
    if not caixa:
        raise RuntimeError(f"não achei {nome} em {j['title']}: {f._ler(j['id'])}")
    return caixa.x + caixa.largura / 2, caixa.meio


def no_painel(botao):
    """Clique de mouse de verdade num botão da lista."""
    b = getattr(a.painel, botao) if isinstance(botao, str) else botao
    p = b.mapToGlobal(QPoint(b.width() // 2, b.height() // 2)) * app.primaryScreen().devicePixelRatio()
    dono = ctypes.windll.user32.WindowFromPoint(wintypes.POINT(round(p.x()), round(p.y())))
    raiz = ctypes.windll.user32.GetAncestor(dono, 2)
    if int(a.painel.winId()) != raiz:
        import win32gui

        por_cima = win32gui.GetClassName(raiz), win32gui.GetWindowText(raiz), win32gui.GetWindowRect(raiz)
        por_cima += (teclado._dono(raiz),)
        print(f"  o painel está tapado em {p.x()}, {p.y()}, por", raiz, *por_cima, a.painel.geometry(), flush=True)
        print("  à vista:", *soltas(), sep="\n    ", flush=True)
        print("  avisos do Windows:", *avisos_do_windows(), sep="\n    ", flush=True)
    mao.clicar_no_ponto(p.x(), p.y())


def no_balao(nome):
    b = getattr(a.balao, nome)
    p = b.mapToGlobal(QPoint(b.width() // 2, b.height() // 2)) * app.primaryScreen().devicePixelRatio()
    mao.clicar_no_ponto(p.x(), p.y())


def pedir(texto):
    a.escrever.enviado.emit(texto)


def abrir_o_chrome():
    os.startfile("chrome.exe")


def fechar(trecho):
    for j in mao.janelas():
        if trecho in j.get("title", ""):
            ctypes.windll.user32.PostMessageW(int(j["id"].removeprefix("w-")), 0x10, 0, 0)
    esperar(lambda: not any(trecho in j.get("title", "") for j in mao.janelas()), 10)


def entrar(j):
    """Quem digita a senha é sempre a pessoa."""
    clicar(*meio(j, "Usuário"))
    teclado.digitar("gabriel", j["pid"])
    time.sleep(0.4)
    teclado.tecla("tab", j["pid"])
    time.sleep(0.3)
    teclado.digitar("segredo", j["pid"])
    time.sleep(0.4)
    clicar(*meio(j, "Entrar"))
    if not esperar(lambda: not any("Saibweb - Login" in k.get("title", "") for k in mao.janelas()), 5):
        print("  a lista de nomes já usados ficou por cima do botão: tenta de novo", flush=True)
        clicar(*meio(j, "Entrar"))
    nao_salvar_a_senha(j)


def nao_salvar_a_senha(j):
    """O balão do Chrome fica por cima da página, e a pessoa se livra dele. Não faz parte da tarefa."""
    balao = esperar(lambda: next((s for s in soltas() if "password" in s[2].lower() or "senha" in s[2].lower()), 0), 6)
    if not balao:
        return
    alca, _, titulo, (x, y, *_) = balao
    print("  o Chrome perguntou:", titulo, flush=True)
    time.sleep(1)
    clicar(x + 60, y + 45)
    for solta in (0, 2):
        ctypes.windll.user32.keybd_event(0x1B, 0, solta, 0)
    if not esperar(lambda: not any(s[0] == alca for s in soltas()), 5):
        print("  o balão do Chrome continua lá", flush=True)
        foto("balao-do-chrome")


def ultimo_arquivo():
    achados = sorted(DOWNLOADS.glob("base_vendas_*.txt"), key=lambda p: p.stat().st_mtime)
    return achados[-1] if achados else None


def a_pessoa_exporta():
    abrir_o_chrome()
    j = janela("Google Chrome")
    time.sleep(2.5)
    foto("1-chrome")
    com_ctrl("L")
    time.sleep(0.3)
    teclado.digitar(SITE, j["pid"])
    time.sleep(0.5)
    teclado.tecla("enter", j["pid"])
    j = janela("Saibweb - Login")
    time.sleep(1.5)
    entrar(j)
    janela("Saibweb - Início")
    time.sleep(1)
    clicar(*meio(j, "Relatórios"))
    clicar(*meio(j, "Base de vendas"))
    janela("Saibweb - Base de vendas")
    time.sleep(0.8)
    x, y = meio(j, "Selecione...")
    clicar(x + 200, y)
    foto("2-lista")
    opcao = esperar(lambda: next((o for o in f._ler(j["id"]).abertas if o.rotulo == MODULO), None))
    clicar(opcao.caixa.x + 60, opcao.caixa.meio)
    clicar(*meio(j, "ESCOLHER SCRIPT"))
    time.sleep(0.5)
    foto("2-tabela")
    clicar(*meio(j, SCRIPT))
    clicar(*meio(j, "De"))
    teclado.digitar(DE, j["pid"])
    time.sleep(0.3)
    teclado.tecla("tab", j["pid"])
    time.sleep(0.3)
    teclado.digitar(HOJE, j["pid"])
    time.sleep(0.6)
    foto("2-sistema")
    clicar(*meio(j, "Exportar para Excel"))
    baixado = esperar(ultimo_arquivo, 20)
    print("  baixou:", baixado, flush=True)
    time.sleep(1.5)
    os.startfile(str(baixado))  # dois cliques nele, na pasta
    nota = janela(baixado.name)
    time.sleep(2)
    clicar(nota["bounds"]["x"] + 200, nota["bounds"]["y"] + 200)
    com_ctrl("A")
    time.sleep(0.2)
    teclado.digitar("conferido", nota["pid"])
    time.sleep(0.8)
    com_ctrl("S")
    time.sleep(1.5)
    foto("3-arquivo")
    return baixado


def chrome_sem_boas_vindas():
    """Na primeira vez num computador, o Chrome abre uma janela de apresentação no lugar da página."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"Software\Policies\Google\Chrome") as chave:
        for nome in (
            "BrowserSignin",
            "PromotionalTabsEnabled",
            "DefaultBrowserSettingEnabled",
            "PrivacySandboxPromptEnabled",
        ):
            winreg.SetValueEx(chave, nome, 0, winreg.REG_DWORD, 0)
    pasta = Path(os.environ["LOCALAPPDATA"], "Google/Chrome/User Data")
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "First Run").touch()


def pessoa():
    try:
        chrome_sem_boas_vindas()
        print("1. Ensina, e a lista vai se enchendo", flush=True)
        pedir("vou te ensinar a exportar a base de vendas")
        conferir("a lista abriu", esperar(lambda: a.ensinando and a.painel.isVisible()))
        time.sleep(1.5)
        baixado = a_pessoa_exporta()
        time.sleep(2)
        print(
            "  NA LISTA:", [(n, [a.painel.passos[i].descrever_agora() for i in q]) for n, q in etapas(a.painel.passos)]
        )
        foto("4-lista")
        no_painel("sim")
        conferir("mostrou para conferir", esperar(lambda: a.painel.modo == "conferindo", 60))
        time.sleep(0.5)
        foto("5-conferir")
        fixar = [b for b in a.painel.findChildren(QPushButton) if b.text() == "Fixar" and b.isVisible()]
        print("  mudam a cada vez:", len(fixar), flush=True)
        if fixar:  # o texto da nota é comprido, e ele achou que mudava
            no_painel(fixar[-1])
            time.sleep(0.6)
        no_painel("sim")
        conferir("aprendeu", esperar(lambda: dito and "Aprendi" in dito[-1]), str(dito))
        (licao,) = f.licoes.lista
        print(Path(licao.arquivo).read_text(encoding="utf-8"), flush=True)
        nomes = [nome for nome, _ in etapas(licao.passos)]
        conferir(
            "as etapas são as que ela fez",
            nomes[:4] == ["Abrir o Chrome", "Abrir o Saibweb", "Entrar no Saibweb", "No Saibweb"],
            str(nomes),
        )
        resumo = [(p.acao, p.alvo) for p in licao.passos if not p.entrar]
        certos = [
            ("abrir", "Chrome"),
            ("abrir", "Saibweb"),
            ("clicar", "Relatórios"),
            ("clicar", "Base de vendas"),
            ("escrever", LISTA),
            ("clicar", "ESCOLHER SCRIPT"),
            ("clicar", SCRIPT),
            ("escrever", "De"),
            ("escrever", "Até"),
            ("clicar", "Exportar para Excel"),
            ("abrir", baixado.name),
        ]
        conferir(
            "os passos são os que ela fez", resumo[:11] == certos and resumo[-1] == ("teclas", "ctrl+s"), str(resumo)
        )
        conferir("nada muda sozinho", not licao.muda, licao.descrever())
        conferir("a senha não ficou guardada", "segredo" not in Path(licao.arquivo).read_text(encoding="utf-8"))

        print("2. Outro dia, com tudo fechado e com outro nome", flush=True)
        fechar(baixado.name)
        fechar("Google Chrome")
        dito.clear()
        cartoes.clear()
        antes = len(exportados)
        pedir("exportar relatório do SabWeb")
        conferir("perguntou se é a mesma tarefa", esperar(lambda: cartoes and "É a tarefa" in cartoes[0]), str(cartoes))
        time.sleep(0.6)
        foto("6-apelido")
        no_balao("sim")
        inicio = time.time()
        conferir("a lista mostra o andamento", esperar(lambda: a.painel.modo == "repetindo" and a.painel.isVisible()))
        time.sleep(4)
        foto("7-repetindo")
        while not dito and time.time() - inicio < 150:
            if a.balao.perguntando and a.balao.isVisible():
                time.sleep(0.7)
                foto(f"8-cartao-{len(cartoes)}")
                no_balao("sim")
                time.sleep(1)
            time.sleep(0.2)
        print(f"  {time.time() - inicio:.0f} s", flush=True)
        foto("9-fim")
        conferir("fez tudo de novo", dito and "Pronto" in dito[-1], str(dito))
        conferir("exportou o que ela escolheu", exportados[antes:] == [(MODULO, SCRIPT, DE, HOJE)], str(exportados))
        novo = ultimo_arquivo()
        conferir("abriu o arquivo novo, e não o de antes", novo != baixado, f"{novo} {baixado}")
        conferir(
            "mudou e salvou", novo.read_text(encoding="utf-8").strip() == "conferido", novo.read_text(encoding="utf-8")
        )
        (licao,) = f.licoes.lista
        conferir("aprendeu o apelido", "exportar relatório do SabWeb" in licao.quando, str(licao.quando))

        print("3. A sessão venceu: a senha é com ela", flush=True)
        fechar(novo.name)
        fechar("Google Chrome")
        sessoes.clear()
        dito.clear()
        cartoes.clear()
        antes = len(exportados)
        pedir("exportar relatório do SabWeb")
        j = janela("Saibweb - Login", 60)
        conferir("não perguntou de novo", not any("É a tarefa" in c for c in cartoes), str(cartoes))
        time.sleep(3)
        foto("10-login")
        entrar(j)
        inicio = time.time()
        while not dito and time.time() - inicio < 150:
            if a.balao.perguntando and a.balao.isVisible():
                time.sleep(0.7)
                no_balao("sim")
                time.sleep(1)
            time.sleep(0.2)
        certo = exportados[antes:] == [(MODULO, SCRIPT, DE, HOJE)]
        conferir("continuou sozinho depois do login", certo, f"{exportados} {dito}")

        print("4. Abre o sistema pelo nome", flush=True)
        esperar(lambda: not a.ocupado)
        fechar("Google Chrome")
        dito.clear()
        pedir("abre o Saibweb")
        conferir("abriu", esperar(lambda: dito and "Abri" in dito[-1], 60), str(dito))
        foto("11-abre")
    except Exception as erro:
        import traceback

        traceback.print_exc()
        problemas.append(f"parou: {type(erro).__name__}: {erro}")
        foto("erro")
    print("PROBLEMAS:", json.dumps(problemas, ensure_ascii=False) if problemas else "nenhum", flush=True)
    os._exit(bool(problemas))


threading.Thread(target=pessoa, daemon=True).start()
app.exec()
