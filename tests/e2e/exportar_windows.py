"""O caso que falhou com gente de verdade: exportar um relatório, trocar o nome no “Salvar como” e salvar.

A página demora a responder, e o “Salvar como” é do sistema: outra janela, de outro processo, por cima do navegador.
Na segunda vez, ele só abre depois que a resposta do clique já foi para a IA.

Uso: python tests/e2e/exportar_windows.py CAMINHO_DO_NAVEGADOR
Sem o caminho, exporta de um programa instalado.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from piko import direto  # noqa: E402
from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.mao import Mao  # noqa: E402
from piko.teclado import bloqueada, dona  # noqa: E402
from piko.visao import carregou, mudou  # noqa: E402

recebidos, cartoes, problemas, linhas = [], [], [], threading.Event()


class H(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == "/linhas":  # o resto da tabela
            linhas.wait(60)
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((AQUI / "relatorio.html").read_bytes())

    def do_POST(self):
        recebidos.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        self.send_response(204)
        self.end_headers()


def autorizar(titulo, detalhes, sempre=""):
    cartoes.append(titulo)
    print("  CARTÃO:", titulo, str(detalhes)[:300], flush=True)
    return True


servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=servidor.serve_forever, daemon=True).start()
opcoes = [f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--disable-sync"]
opcoes += ["--disable-background-networking", "--disable-component-update", "--disable-default-apps"]
opcoes += ["--disable-features=Translate,AutofillServerCommunication,OptimizationHints,MediaRouter"]
if sys.platform == "linux":
    opcoes += ["--no-sandbox", "--force-renderer-accessibility", "--window-size=1200,760", "--window-position=20,20"]
else:
    opcoes += ["--start-maximized"]
f = Ferramentas(Mao(), autorizar, avisar=lambda t: print("  aviso:", t))
f.pode_ver = lambda: True
abertos, diretos, com_o_mouse = [], [], []


def anotar(dono, nome, onde):
    """Guarda em `onde` o que foi pedido por ali, para saber se foi mesmo sem usar o mouse."""
    fazer = getattr(dono, nome)

    def com_nota(*dados, **resto):
        volta = fazer(*dados, **resto)
        if volta is not False:
            onde.append((nome, dados[-1]))
        return volta

    setattr(dono, nome, com_nota)


for direta in ("apertar", "acionar", "escrever"):
    anotar(direto, direta, diretos)
anotar(f.mao, "clicar_no_ponto", com_o_mouse)


def usar(nome, **dados):
    t = time.perf_counter()
    texto, erro = f.usar(nome, dados)
    print(f"{nome} {time.perf_counter() - t:.2f}s {'ERRO ' if erro else ''}{texto[:900]}", flush=True)
    return json.loads(texto)


def conferir(o_que, certo):
    print(("  certo: " if certo else "  ERRADO: ") + o_que, flush=True)
    if not certo:
        problemas.append(o_que)


def esperar(condicao, segundos=15):
    limite = time.monotonic() + segundos
    while not (achado := condicao()) and time.monotonic() < limite:
        time.sleep(0.2)
    return achado


def ponto(janela, nome):
    c, foto = f.telas[janela].botao(nome).caixa, f.fotos[janela]
    return {"x": (c.x + c.largura / 2 - foto.x) * foto.escala, "y": (c.meio - foto.y) * foto.escala}


def pagina_pronta(titulo):
    """A janela, quando o botão Exportar já aparece nela."""
    for j in json.loads(f.usar("listar_janelas", {})[0])["janelas"]:
        if titulo in j["titulo"] and not f.usar("ler_tela", {"janela": j["id"], "procurar": ""})[1]:
            return j["id"] if f.telas[j["id"]].botao("Exportar") else None


def janelas():
    for k in f.mao.janelas():
        print("  janela", k["id"], k.get("pid"), k.get("app_name"), k["title"][:50], "dona:", dona(k["id"]), end=" ")
        print("travada" if bloqueada(k["id"]) else "livre", "na frente" if k.get("is_focused") else "", flush=True)


def por_dentro(janela):
    """Como o Windows descreve os campos do “Salvar como”, para saber o que mudou se um dia ele mudar."""

    nos = []

    def visitar(no):
        if no.get("role") in ("combobox", "textfield", "listitem"):
            nos.append({k: v for k, v in no.items() if k not in ("children", "bounds", "available_actions")})
        for filho in no.get("children") or []:
            visitar(filho)

    visitar(f.mao.arvore(f.apelidos[janela]).get("tree") or {})
    print(f"  {len(nos)} nós:", *nos[:12], *nos[12:][-8:], sep="\n    ", flush=True)


def foto(nome):
    if os.environ.get("FOTOS") and f.imagem:
        Path(os.environ["FOTOS"], f"exportar-{nome}.jpg").write_bytes(base64.b64decode(f.imagem))


def sem_mouse(*esperados):
    print("  direto:", diretos, "pelo mouse:", len(com_o_mouse), flush=True)
    conferir(f"foi sem usar o mouse: {', '.join(d for _, d in esperados)}", diretos == [*esperados] and not com_o_mouse)
    diretos.clear()
    com_o_mouse.clear()


def salvar_com_o_nome(dialogo, campos, nome):
    por_dentro(dialogo)
    print("  campos:", campos, "botões:", [b.rotulo for b in f.telas[dialogo].botoes][:40], flush=True)
    conferir("os arquivos da pasta não viraram campos", len(campos) <= 8)
    campo = next((c for c in campos if re.search("file name|nome", c["nome"], re.I)), None)
    conferir("achou o campo do nome, e ele aceita texto", bool(campo) and campo["tipo"] == "texto")
    r = usar("preencher", janela=dialogo, campos=[{"campo": campo["id"], "valor": nome}])
    conferir("trocou o nome", all(c["conferido"] for c in r.get("campos") or [{"conferido": False}]))
    salvar = next(b.rotulo for b in f.telas[dialogo].botoes if b.rotulo in ("Save", "Salvar"))
    com_o_mouse.clear()
    diretos[:] = [d for d in diretos if d[0] == "escrever"]
    r = usar("clicar", janela=dialogo, botao=salvar)
    sem_mouse(("escrever", nome), ("apertar", salvar))
    return r


def nome_que_ja_existe(dialogo, campos, nome):
    """O Windows pergunta se troca o arquivo, numa janela por cima do “Salvar como”. Aqui a resposta é não."""
    r = salvar_com_o_nome(dialogo, campos, nome)
    conferir("a resposta já trouxe a pergunta do Windows", "janela_nova" in r)
    if "janela_nova" in r:
        pergunta = r["janela_nova"]["janela"]
        nao = next((b.rotulo for b in f.telas[pergunta].botoes if b.rotulo in ("No", "Não")), "")
        conferir("dá para responder que não", bool(nao))
        usar("clicar", janela=pergunta, botao=nao)
        sem_mouse(("apertar", nao))


def conferir_cartoes(licencas):
    pedidas = sum(c.startswith("Usar o mouse") for c in cartoes)
    conferir(f"licenças pedidas: {licencas}", pedidas == licencas)
    conferir("salvar teve cartão próprio", any(c.startswith("Clicar em") for c in cartoes))


def do_programa():
    saida, pasta = Path(tempfile.mkdtemp()) / "saida.json", Path(tempfile.mkdtemp())
    for i in range(60):  # uma pasta cheia, como a de quem usa o computador todo dia
        (pasta / f"vendas {i:03}.csv").write_text("cliente;valor", encoding="utf-8")
    roteiro = ["powershell", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(AQUI / "relatorio_windows.ps1")]
    abertos.append(subprocess.Popen([*roteiro, str(saida), str(pasta)]))
    f.novo_pedido("exporta as vendas do dia, com o nome Vendas do programa, e salva")
    achar = lambda: next((k for k in f.mao.janelas() if k.get("title") == "Vendas do dia"), None)  # noqa: E731
    assert esperar(achar, 60), "o programa não abriu"
    abertas = json.loads(f.usar("listar_janelas", {})[0])["janelas"]
    j = next(k["id"] for k in abertas if k["titulo"] == "Vendas do dia")
    usar("ler_tela", janela=j, procurar="")
    r = usar("clicar", janela=j, botao="Exportar")
    sem_mouse(("apertar", "Exportar"))
    if "janela_nova" not in r:
        time.sleep(2)  # a IA pensa, e o “Salvar como” abre nesse meio-tempo
        r = usar("esperar", segundos=10)
    janelas()
    conferir("a resposta já trouxe o que há no “Salvar como”", "janela_nova" in r)
    if "janela_nova" in r:
        nova = r["janela_nova"]
        de_novo = usar("clicar", janela=j, botao="Exportar")
        conferir("não mexeu na janela de trás", "por cima" in de_novo.get("erro", ""))
        arquivos = nova["conteudo_da_tela"].get("celulas_de_tabela") or []
        conferir("sabe o que há na pasta", any(a.startswith("vendas 0") for a in arquivos))
        nome_que_ja_existe(nova["janela"], nova["conteudo_da_tela"]["campos"], "vendas 001")
        de_novo = usar("ler_tela", janela=nova["janela"], procurar="")
        salvar_com_o_nome(nova["janela"], de_novo["conteudo_da_tela"]["campos"], "Vendas do programa")
        esperar(saida.exists)
        salvo = json.loads(saida.read_text(encoding="utf-8")) if saida.exists() else {}
        conferir("salvou com o nome novo", salvo == {"nome": "Vendas do programa.csv"})
        conferir(
            "não trocou o que já existia", (pasta / "vendas 001.csv").read_text(encoding="utf-8") == "cliente;valor"
        )
        conferir_cartoes(2)  # este programa roda no PowerShell, e janela de terminal pergunta sempre: a do “não” também
        saida.unlink(missing_ok=True)
        numa_volta_so(j, de_novo["conteudo_da_tela"]["campos"], saida)


def numa_volta_so(j, campos, saida):
    """O mesmo, com a IA mandando tudo de uma vez, sem ter visto o “Salvar como”."""
    print("\n== numa volta só", flush=True)
    cartoes.clear()
    campo = next(c["nome"] for c in campos if re.search("file name|nome", c["nome"], re.I))
    salvar = "Save" if campo == "File name" else "Salvar"
    passos = [
        {"ferramenta": "clicar", "dados": {"janela": j, "botao": "Exportar"}},
        {"ferramenta": "preencher", "dados": {"janela": "nova", "campos": [{"campo": campo, "valor": "Numa volta"}]}},
        {"ferramenta": "clicar", "dados": {"janela": "nova", "botao": salvar}},
    ]
    r = usar("fazer_varios", passos=passos)
    conferir("fez os três passos", r.get("feitos") == 3)
    esperar(saida.exists)
    salvo = json.loads(saida.read_text(encoding="utf-8")) if saida.exists() else {}
    conferir("salvou com o nome pedido", salvo == {"nome": "Numa volta.csv"})
    conferir("e o cartão de salvar abriu", any(c.startswith(f"Clicar em “{salvar}”") for c in cartoes))
    sem_mouse(("apertar", "Exportar"), ("escrever", "Numa volta"), ("apertar", salvar))


def exportar(demora):
    nome = f"Vendas {Path(sys.argv[1]).stem} {demora}.csv"
    print(f"\n== “Salvar como” abre em {demora / 1000:.1f} s", flush=True)
    f.novo_pedido(f"exporta o relatório em Excel, troca o nome para {nome} e salva")
    cartoes.clear()
    linhas.clear()
    endereco = f"http://127.0.0.1:{servidor.server_port}/?demora={demora}&resposta=1200"
    abertos.append(subprocess.Popen([sys.argv[1], *opcoes, endereco]))
    j = esperar(lambda: pagina_pronta(f"Piko Relatório {demora}"), 60)
    assert j, "a página não abriu"

    usar("olhar", janela=j)
    antes = ponto(j, "Exportar")
    linhas.set()
    time.sleep(1.5)  # a IA pensa. Enquanto isso, o relógio da página anda e a tabela acaba de carregar
    vista, antes_do_clique = f.fotos[j], f._fotografar(j)
    f.nova_volta()  # a IA viu essa imagem e mandou dois cliques de uma vez
    usar("clicar_em", janela=j, **antes, descricao="botão Exportar", tipo="simples")
    resposta = f.fotos[j]
    segundo = usar("clicar_em", janela=j, **antes, descricao="tipo do relatório", tipo="simples")
    conferir("não repetiu o clique no lugar de antes", "a tela mudou" in segundo.get("erro", ""))
    f.nova_volta()
    usar("ler_tela", janela=j, procurar="")
    conferir("a tabela carregou enquanto a IA pensava", carregou(vista, antes_do_clique))
    conferir("a tela nova apareceu", bool(f.telas[j].botao("Excel")))
    agora = f._fotografar(j)
    conferir("a imagem do primeiro clique já era a da tela nova", not mudou(resposta, agora, (antes["x"], antes["y"])))
    r = usar("clicar_em", janela=j, **ponto(j, "Excel"), descricao="Excel", tipo="simples")
    foto(f"{demora}-depois-do-excel")
    if "janela_nova" not in r:
        r = usar("esperar", segundos=10)
    janelas()
    conferir("a resposta já trouxe o que há no “Salvar como”", "janela_nova" in r)
    if "janela_nova" not in r:
        return
    dialogo = r["janela_nova"]["janela"]

    if j in f.fotos:  # a IA ainda tem a imagem do navegador, onde o “Salvar como” não aparece
        b, ft = next(k["bounds"] for k in f.mao.janelas() if k["id"] == f.apelidos[dialogo]), f.fotos[j]
        meio = {"x": (b["x"] + b["width"] / 2 - ft.x) * ft.escala, "y": (b["y"] + b["height"] / 2 - ft.y) * ft.escala}
        f.nova_volta()
        r = usar("clicar_em", janela=j, **meio, descricao="Excel", tipo="simples")
        conferir("não clicou através do “Salvar como”", "por cima" in r.get("erro", "") and "janela_nova" in r)

    salvar_com_o_nome(dialogo, r["janela_nova"]["conteudo_da_tela"]["campos"], nome)
    conferir("salvou com o nome novo", bool(esperar(lambda: {"tipo": "arquivo", "nome": nome} in recebidos)))
    usar("olhar", janela=j)
    foto(f"{demora}-fim")
    conferir("não clicou no que apareceu no lugar", {"tipo": "excluiu"} not in recebidos)
    conferir_cartoes(1)


try:
    if len(sys.argv) < 2:
        do_programa()
    for demora in (500, 4000) if len(sys.argv) > 1 else ():
        exportar(demora)
except Exception as erro:
    janelas()
    problemas.append(f"parou: {type(erro).__name__}: {erro}")
finally:
    for programa in abertos:
        programa.kill()
    servidor.shutdown()
print("PROBLEMAS:", problemas or "nenhum")
os._exit(bool(problemas))
