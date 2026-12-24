"""O que o Piko pergunta direto ao Windows tem de sair igual ao que o agent-desktop conta, e bem mais rápido: a lista
das janelas, e cada parte de dentro delas.

Uso: python tests/e2e/leitura_windows.py CAMINHO_DO_NAVEGADOR
"""

import csv
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko import direto, leitura  # noqa: E402
from piko.mao import ErroMao, Mao  # noqa: E402
from piko.tela import ler  # noqa: E402

DITOS = ("role", "name", "value", "subrole", "role_description")
ESTADOS = {"disabled", "secure", "offscreen", "focused", "checked", "indeterminate", "expanded", "collapsed"}
ESTADOS |= {"selected", "readonly"}  # os que o Piko usa
LADOS = ("x", "y", "width", "height")
DA_JANELA = ("id", "title", "app_name", "pid", "bounds", "is_focused", "minimized")
mao, programas, problemas = Mao(), [], []


def conferir(o_que, certo, detalhe=""):
    print("  certo:" if certo else "  ERRADO:", o_que, "" if certo else detalhe, flush=True)
    if not certo:
        problemas.append(o_que)


def achatar(no, fundo=0):
    codigo, lugar = (no.get("native_id") or {}).get("value"), no.get("bounds") or {}
    lugar = tuple(lugar.get(lado) for lado in LADOS)
    estados = sorted(ESTADOS & set(no.get("states") or []))
    yield (fundo, *(no.get(d) or "" for d in DITOS), estados, codigo or "", bool(no.get("ref_id")), lugar)
    for filho in no.get("children") or []:
        yield from achatar(filho, fundo + 1)


def esperar_janela(titulo, segundos=60):
    limite = time.time() + segundos
    while time.time() < limite:
        for j in mao.janelas():
            if titulo in j.get("title", ""):
                return j["id"]
        time.sleep(0.3)
    raise AssertionError(f"não abriu {titulo}")


def medido(fazer):
    comeco = time.perf_counter()
    return fazer(), (time.perf_counter() - comeco) * 1000


def comparar(nome, id_):
    print(f"\n== {nome}", flush=True)
    diferentes = [("", "nem tentou")]
    for _ in range(4):  # a janela pode mudar sozinha entre uma leitura e outra
        nossa, levou = medido(lambda: leitura.ler(id_))
        if not nossa:
            diferentes = [("", "não leu")]
            time.sleep(1)
            continue
        dele, demorou = medido(lambda: mao._arvore_dele(id_))
        a, b = list(achatar(nossa["tree"])), list(achatar(dele["tree"]))
        diferentes = [(x, y) for x, y in zip(a, b, strict=False) if x != y]
        if len(a) != len(b):
            diferentes.append((f"{len(a)} partes", f"{len(b)} partes"))
        if not diferentes:
            break
        time.sleep(1)
    if nossa:
        print(f"  {len(a)} partes. Nossa: {levou:.0f} ms. Do agent-desktop: {demorou:.0f} ms", flush=True)
    for x, y in diferentes[:12]:
        print("    nossa:", x, "\n    dele: ", y, flush=True)
    conferir(f"{nome}: as duas leituras são iguais", not diferentes, f"{len(diferentes)} partes diferentes")
    if not nossa:
        return None
    conferir(f"{nome}: a janela é a mesma", nossa["window"] == dele["window"], f"{nossa['window']} {dele['window']}")
    pronta, preparo = medido(lambda: ler(nossa))
    print(f"  virou campos e botões em {preparo:.0f} ms: {len(pronta.campos)} campos, {len(pronta.botoes)} botões")
    conferir(f"{nome}: é mais rápida", levou < demorou, f"{levou:.0f} {demorou:.0f}")
    return pronta


def janelas():
    print("\n== as janelas abertas", flush=True)
    for _ in range(5):  # uma pode abrir ou mudar entre as duas listas
        nossa, levou = medido(direto.janelas)
        dele, demorou = medido(lambda: mao.chamar("list-windows"))
        a, b = ([tuple(j[k] for k in DA_JANELA) for j in lista] for lista in (nossa, dele))
        if a == b:
            break
        time.sleep(1)
    print(f"  {len(a)} janelas. Nossa: {levou:.1f} ms. Do agent-desktop: {demorou:.0f} ms", flush=True)
    for x in (*(x for x in a if x not in b), "do agent-desktop:", *(x for x in b if x not in a)) if a != b else a:
        print("   ", x, flush=True)
    conferir("as duas listas são iguais", a == b)
    conferir("a lista direta é mais rápida", levou < demorou, f"{levou:.0f} {demorou:.0f}")


def programas_de_todos():
    """O nome do programa decide em que o Piko não mexe. Tem de sair certo até do que não se deixa abrir."""
    dito = subprocess.run(["tasklist", "/fo", "csv", "/nh"], check=True, capture_output=True, text=True).stdout
    todos = [(linha[0], int(linha[1])) for linha in csv.reader(dito.splitlines()) if linha and linha[1] != "0"]
    abrir = direto._k.OpenProcess
    for jeito, como in (("abrindo cada um", abrir), ("pela lista de todos", lambda *_: None)):
        direto._k.OpenProcess = como
        try:
            errados = [(n, direto._programa_de(p)) for n, p in todos if direto._programa_de(p) not in (n, "")]
            vazios = sum(not direto._programa_de(p) for _, p in todos)
        finally:
            direto._k.OpenProcess = abrir
        conferir(f"o nome dos {len(todos)} programas, {jeito}", not errados and vazios < 5, f"{errados} {vazios}")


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
                f"<tr><td>{i}<td>Cliente número {i}<td><a href='#{i}'>Pedido {i}</a><td>{i},00<td><button>Ver</button>"
                for i in range(int(self.path.rpartition("/")[2] or 0))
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
    primeira, levou = medido(lambda: ler(mao.arvore(id_)))  # ele ainda dorme: quem lê é o agent-desktop, e o acorda
    print(f"\na primeira leitura de {caminho} levou {levou:.0f} ms e trouxe {len(primeira.botoes)} botões", flush=True)
    time.sleep(3)
    return id_


def pagina(caminho, titulo):
    id_ = navegador(caminho, titulo)
    comparar(f"página {caminho}", id_)
    return id_


def pagina_grande():
    """O agent-desktop desiste de uma página com milhares de links. É o caso de um relatório comprido."""
    id_ = navegador("/linhas/700", "Piko Grande")
    nossa, levou = medido(lambda: leitura.ler(id_))
    pronta, preparo = medido(lambda: ler(nossa))
    print(f"  lida em {levou:.0f} ms, e virou campos e botões em {preparo:.0f} ms", flush=True)
    achados = [b.rotulo for b in pronta.botoes if b.rotulo.startswith("Pedido")]
    conferir("página grande: leu até o fim", "Pedido 699" in achados and len(achados) == 700, str(len(achados)))


def powershell(arquivo, titulo, *resto):
    comando = ["powershell", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / arquivo)]
    programas.append(subprocess.Popen([*comando, str(Path(tempfile.mkdtemp()) / "s.jsonl"), *resto]))
    id_ = esperar_janela(titulo)
    time.sleep(1)
    comparar(arquivo, id_)
    return id_


def formulario():
    """E os endereços da nossa leitura servem para o agent-desktop agir."""
    id_ = powershell("formulario_windows.ps1", "Pedido de Venda")
    tela = ler(mao.arvore(id_))
    campo = next(c for c in tela.campos if c.tipo == "texto" and not c.travado)
    mao.escrever(campo.ref, "teste 123")
    depois = ler(mao.arvore(id_))
    conferir("escreveu pelo endereço nosso", "teste 123" in [c.valor for c in depois.campos], str(depois.campos))
    velho = next(iter(mao.lidas))
    lida = mao.lidas[velho]
    ref, quem = next(iter(lida.partes.items()))
    lida.partes[ref] = (quem[0], "outro nome", "", (1, 2, 3, 4))
    try:
        mao.clicar(ref)
        conferir("não mexe no que já não está lá", False)
    except ErroMao as erro:
        conferir("não mexe no que já não está lá", erro.codigo == "STALE_REF" and erro.pode_repetir, str(erro))


def do_windows():
    cheia = Path(tempfile.mkdtemp())
    for i in range(60):
        (cheia / f"vendas {i:03}.csv").write_text("a;b", encoding="utf-8")
    salvar = (
        "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object Windows.Forms.SaveFileDialog; "
        f"$d.Title = 'Guardar teste'; $d.FileName = 'a'; $d.InitialDirectory = '{cheia}'; [void]$d.ShowDialog()"
    )
    programas.append(subprocess.Popen(["powershell", "-STA", "-Command", salvar]))
    programas.append(subprocess.Popen(["notepad.exe"]))
    programas.append(subprocess.Popen(["charmap.exe"]))
    subprocess.Popen(["explorer.exe", str(cheia)])
    for nome, titulo in (("Salvar como", "Guardar teste"), ("Bloco de notas", "Notepad"),
                         ("Mapa de caracteres", "Character Map"), ("pasta", cheia.name)):  # fmt: skip
        try:
            id_ = esperar_janela(titulo, 20)
        except AssertionError as erro:
            print("\n==", nome, erro, flush=True)
            continue
        time.sleep(2)
        comparar(nome, id_)


def rodar(cenario, *dados):
    try:
        return cenario(*dados)
    except Exception as erro:
        traceback.print_exc(file=sys.stdout)
        conferir(f"{cenario.__name__} {dados} foi até o fim", False, str(erro))


try:
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    rodar(formulario)
    rodar(janelas)
    rodar(programas_de_todos)
    rodar(powershell, "antigo_windows.ps1", "Sistema Comercial")
    rodar(do_windows)
    rodar(janelas)
    rodar(pagina, "/", "Piko Teste Web")
    rodar(pagina, "/listas", "Execução de Scripts")
    rodar(pagina, "/relatorio", "Piko Relatório")
    rodar(pagina_grande)
finally:
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
print("PROBLEMAS:", problemas, "\nLEITURA", "FALHOU" if problemas else "PASSOU", flush=True)
os._exit(1 if problemas else 0)
