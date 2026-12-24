"""O que o Piko pergunta direto ao Windows tem de sair igual ao que o agent-desktop conta, e bem mais rápido: a lista
das janelas, e cada parte de dentro delas. E o que ele faz nelas tem de valer, sem o agent-desktop.

Uso: python tests/e2e/leitura_windows.py CAMINHO_DO_NAVEGADOR
"""

import csv
import os
import re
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
from navegadores import comando, fechar  # noqa: E402

from piko import direto, leitura  # noqa: E402
from piko.mao import ErroMao, Mao  # noqa: E402
from piko.tela import ler  # noqa: E402

DITOS = ("role", "name", "value", "subrole", "role_description")
ESTADOS = {"disabled", "secure", "offscreen", "focused", "checked", "indeterminate", "expanded", "collapsed"}
ESTADOS |= {"selected", "readonly"}  # os que o Piko usa
LADOS = ("x", "y", "width", "height")
DA_JANELA = ("id", "title", "app_name", "pid", "bounds", "is_focused", "minimized")
PAGINAS = {  # o título, os campos e os botões de cada uma
    "/": (
        "Piko Teste Web",
        ["Cliente", "Digite uma mensagem", "Quantidade", "Frete", "Urgente", "Produto 1", "Qtd 1", "Preço 1"],
        ["Salvar pedido", "Novo", "Enviar"],
    ),
    "/listas": ("Execução de Scripts", ["Escolha um módulo do sistema", "Período", "Formato", "Filial"], []),
    "/relatorio": ("Piko Relatório", [], ["Exportar"]),
}
mao, programas, navegadores, problemas, pedidos = Mao(), [], [], [], []
chamar = mao.chamar
mao.chamar = lambda *a, **resto: pedidos.append(" ".join(a[:2])) or chamar(*a, **resto)


def conferir(o_que, certo, detalhe=""):
    print("  certo:" if certo else "  ERRADO:", o_que, "" if certo else detalhe, flush=True)
    if not certo:
        problemas.append(o_que)


def achatar(no, fundo=0):
    codigo, lugar = (no.get("native_id") or {}).get("value"), no.get("bounds") or {}
    lugar = tuple(lugar.get(lado) for lado in LADOS)
    estados = sorted(ESTADOS & set(no.get("states") or []))
    ditos = (re.sub(r"\d+:\d\d", "0:00", str(no.get(d) or "")) for d in DITOS)  # numa das páginas, um relógio anda
    yield (fundo, *ditos, estados, codigo or "", bool(no.get("ref_id")), lugar)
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
    for _ in range(3):  # o computador dos testes engasga de vez em quando: vale a melhor marca de cada uma
        if levou < demorou:
            break
        levou = min(levou, medido(lambda: leitura.ler(id_))[1])
        demorou = min(demorou, medido(lambda: mao._arvore_dele(id_))[1])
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
            quantas = self.path.rpartition("/")[2]
            linhas = "".join(
                f"<tr><td>{i}<td>Cliente número {i}<td><a href='#{i}'>Pedido {i}</a><td>{i},00<td><button>Ver</button>"
                for i in range(int(quantas) if quantas.isdigit() else 0)
            )
            corpo = f"<!doctype html><meta charset=utf-8><title>Piko Grande</title><table>{linhas}</table>".encode()
        self.send_response(200)
        self.send_header("content-type", "text/javascript" if self.path.endswith(".js") else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(corpo)


def navegador(caminho, titulo):
    endereco = f"http://127.0.0.1:{servidor.server_port}{caminho}"
    navegadores.append(subprocess.Popen(comando(sys.argv[1], endereco, (20, 20, 1200, 760))))
    id_ = esperar_janela(titulo)
    print(f"\n== página {caminho}", flush=True)
    comeco = time.monotonic()
    while time.monotonic() - comeco < 30:  # ele ainda dorme, e a primeira leitura é que o acorda
        try:
            primeira, levou = medido(lambda: ler(mao.arvore(id_)))
            if primeira.pagina and (primeira.campos or primeira.botoes or primeira.textos):
                break
        except ErroMao as erro:
            print("  ", erro, flush=True)
        time.sleep(0.2)
    print(f"  a primeira que trouxe algo levou {levou:.0f} ms, {time.monotonic() - comeco:.1f} s depois", flush=True)
    time.sleep(3)
    nomes = [[x.rotulo for x in (*tela.campos, *tela.botoes)] for tela in (primeira, ler(mao.arvore(id_)))]
    conferir("a primeira leitura já veio inteira", nomes[0] == nomes[1], str(nomes))
    return id_


def pagina(caminho, titulo, campos, botoes):
    """A mesma página dá os mesmos campos e botões em qualquer navegador."""
    id_ = navegador(caminho, titulo)
    tela = comparar(f"página {caminho}", id_)
    # Bloco clicável é palpite: o Firefox conta as células de qualquer tabela, e o Chrome só as de uma com títulos.
    achados = [c.rotulo for c in tela.campos], [b.rotulo for b in tela.botoes if b.papel != "clicavel"]
    conferir(f"os campos de {caminho}", achados[0] == campos, str(achados[0]))
    conferir(f"os botões de {caminho}", achados[1] == botoes, str(achados[1]))
    conferir(f"o endereço de {caminho}", tela.pagina and tela.site.endswith(caminho), f"{tela.site} {tela.endereco}")
    if caminho == "/listas":
        lista_aberta(id_, next(c for c in tela.campos if c.rotulo == "Filial").caixa)


def lista_aberta(id_, caixa):
    """A do próprio navegador, que abre por cima da página."""
    mao.trazer_para_frente(id_)
    mao.clicar_no_ponto(caixa.x + 20, caixa.meio)
    time.sleep(1.5)
    arvore = mao.arvore(id_)
    abertas = [o.rotulo for o in ler(arvore).abertas]
    conferir("mostra as opções da lista aberta", abertas == ["Matriz", "Recife", "Natal"], str(abertas))
    if not abertas:
        for parte in achatar(arvore["tree"]):
            print("   ", " " * parte[0], parte[1:], flush=True)


def pagina_grande():
    """O agent-desktop desiste de uma página com milhares de links. É o caso de um relatório comprido."""
    id_ = navegador("/linhas/700", "Piko Grande")
    nossa, levou = medido(lambda: leitura.ler(id_))
    pronta, preparo = medido(lambda: ler(nossa))
    print(f"  lida em {levou:.0f} ms, e virou campos e botões em {preparo:.0f} ms", flush=True)
    achados = [b.rotulo for b in pronta.botoes if b.rotulo.startswith("Pedido")]
    conferir("página grande: leu até o fim", "Pedido 699" in achados and len(achados) == 700, str(len(achados)))


def powershell(arquivo, titulo):
    comando = ["powershell", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / arquivo)]
    programas.append(subprocess.Popen([*comando, str(Path(tempfile.mkdtemp()) / "s.jsonl")]))
    id_ = esperar_janela(titulo)
    time.sleep(1)
    ler(mao.arvore(id_))  # a primeira de todas também liga o leitor do Windows
    comparar(arquivo, id_)
    return id_


class Aberta:
    """Uma janela e o que se faz nela pelo endereço de cada parte."""

    def __init__(self, id_):
        self.id, self.tela, self.partes = id_, None, {}
        self.ler()

    def ler(self):
        self.tela = ler(mao.arvore(self.id))
        self.partes = next(reversed(mao.lidas.values())).partes  # endereço -> quem é
        return self

    def campo(self, nome):
        return next(c for c in self.tela.campos if c.rotulo == nome)

    def endereco(self, nome):
        return next(ref for ref, quem in self.partes.items() if nome in quem[1:3])  # a senha só tem o código

    def faz(self, o_que, nome, *dados):
        """Só com o que é nosso. E a janela de trás continua atrás."""
        pedidos.clear()
        frente, ref = [j["id"] for j in direto.janelas() if j["is_focused"]], self.campo(nome).ref
        _, levou = medido(lambda: getattr(mao, o_que)(ref, *dados))
        print(f"  {o_que} {nome}: {levou:.0f} ms", flush=True)
        conferir(f"{o_que} {nome}, sem o agent-desktop", not pedidos, str(pedidos))
        if o_que != "focar":
            conferir("não mudou a janela da frente", frente == [j["id"] for j in direto.janelas() if j["is_focused"]])
        time.sleep(0.2)
        self.ler()

    def recusa(self, o_que, nome, *dados):
        antes = [c.valor for c in self.tela.campos]
        aceitou = mao._direto(getattr(leitura, o_que), self.endereco(nome), *dados)
        self.ler()
        ficou = [c.valor for c in self.tela.campos]
        conferir(f"não consegue {o_que} em {nome}", not aceitou and antes == ficou, f"{aceitou} {ficou}")


def formulario():
    """Controles do próprio Windows."""
    aberta = Aberta(powershell("formulario_windows.ps1", "Pedido de Venda"))
    mao.trazer_para_frente(aberta.id)
    aberta.faz("focar", "Quantidade")
    conferir("o cursor está nela", aberta.tela.foco == ("textfield", "Quantidade"), str(aberta.tela.foco))
    aberta.faz("focar", "Produto")
    conferir("o cursor está na lista", aberta.tela.foco == ("combobox", "Produto"), str(aberta.tela.foco))
    aberta.recusa("escolher", "Produto", "Água 30L")
    aberta.recusa("escolher", "Cliente", "Água 20L")

    ref, quem = aberta.campo("Cliente").ref, aberta.partes[aberta.campo("Cliente").ref]
    for outro in (("textfield", "Fornecedor", *quem[2:]), (*quem[:3], (1.0, 2.0, 3.0, 4.0))):
        aberta.partes[ref] = outro
        conferir("não mexe no que já é outra coisa", not mao._direto(leitura.escrever, ref, "errado"))
    aberta.partes[ref] = ("textfield", "Fornecedor", "", (1.0, 2.0, 3.0, 4.0))
    try:
        mao.escrever(ref, "errado")
        conferir("nem o agent-desktop", False)
    except ErroMao as erro:
        conferir("nem o agent-desktop", erro.codigo == "STALE_REF" and erro.pode_repetir, str(erro))
    aberta.ler()
    conferir("Cliente ficou como estava", aberta.campo("Cliente").valor == "", aberta.campo("Cliente").valor)
    conferir("endereço velho não vale", not mao._direto(leitura.escrever, ref, "errado"))
    mao.clicar(aberta.tela.botao("Salvar").ref)  # este é só do agent-desktop
    conferir("e ele entende o nosso endereço", "Erro: informe o cliente" in aberta.ler().tela.textos)
    return aberta


def agir():
    """Sem trazer para a frente a janela em que se escreve."""
    antiga = formulario()
    moderna = Aberta(powershell("moderno_windows.ps1", "Cadastro Moderno"))  # abriu por cima
    antiga.faz("escrever", "Cliente", "São João & filhos")
    antiga.faz("escrever", "Quantidade", "50")
    antiga.faz("escrever", "Quantidade", "")
    antiga.faz("escolher", "Produto", "Água 500ml")
    ditos = {c.rotulo: c.valor for c in antiga.tela.campos}
    esperado = {"Cliente": "São João & filhos", "CNPJ": "", "Produto": "Água 500ml", "Quantidade": ""}
    conferir("ficou como pedido", {n: ditos[n] for n in esperado} == esperado, str(ditos))

    mao.trazer_para_frente(antiga.id)
    moderna.faz("escrever", "Nome", "Padaria “Sol”, 2ª loja")
    conferir("o programa soube", "escreveram: Padaria “Sol”, 2ª loja" in moderna.tela.textos, str(moderna.tela.textos))
    moderna.faz("marcar", "Urgente", True)
    conferir("o programa soube que marcaram", "marcaram" in moderna.tela.textos, str(moderna.tela.textos))
    moderna.faz("marcar", "Urgente", True)
    conferir("continua marcada", moderna.campo("Urgente").valor == "sim", moderna.campo("Urgente").valor)
    moderna.faz("marcar", "Urgente", False)
    conferir("desmarcou", moderna.campo("Urgente").valor == "não", moderna.campo("Urgente").valor)
    for ligado in (True, False):
        moderna.faz("marcar", "Talvez", ligado)
        valor = moderna.campo("Talvez").valor
        conferir(f"a de três estados ficou {valor}", valor == ("sim" if ligado else "não"))
    for nome in ("Fixo", "Travado", "Chave"):
        moderna.recusa("escrever", nome, "errado")
    mao.trazer_para_frente(moderna.id)
    moderna.faz("focar", "Nome")
    conferir("o cursor está em Nome", moderna.tela.foco == ("textfield", "Nome"), str(moderna.tela.foco))
    comparar("moderno_windows.ps1, depois de tudo", moderna.id)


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
    rodar(agir)
    rodar(janelas)
    rodar(programas_de_todos)
    rodar(powershell, "antigo_windows.ps1", "Sistema Comercial")
    rodar(do_windows)
    rodar(janelas)
    for caminho, dados in PAGINAS.items():
        rodar(pagina, caminho, *dados)
    rodar(pagina_grande)
finally:
    for p in navegadores:
        fechar(p)
    for p in programas:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], check=False, capture_output=True)
print("PROBLEMAS:", problemas, "\nLEITURA", "FALHOU" if problemas else "PASSOU", flush=True)
os._exit(1 if problemas else 0)
