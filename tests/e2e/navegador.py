"""Site de verdade no navegador: formulário, conversa, grade de itens, colar tabela e imagem.

Uso: python tests/e2e/navegador.py CAMINHO_DO_NAVEGADOR
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent.parent / "src"))
from navegadores import comando, fechar  # noqa: E402

from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.mao import Mao  # noqa: E402

recebidos, cartoes = [], []


class H(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((AQUI / "pagina.html").read_bytes())

    def do_POST(self):
        recebidos.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        self.send_response(204)
        self.end_headers()


def autorizar(titulo, detalhes, sempre=""):
    cartoes.append((titulo, detalhes))
    print("  CARTÃO:", titulo, detalhes, flush=True)
    return True


# Um fio por conexão: o Chrome abre conexões de reserva, que prenderiam um servidor de um fio só.
servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=servidor.serve_forever, daemon=True).start()
if sys.platform == "linux":
    os.environ["ACCESSIBILITY_ENABLED"] = "1"
    for nome in ("IsEnabled", "ScreenReaderEnabled"):  # o que um leitor de tela faz ao abrir
        alvo = ["--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus"]
        metodo = ["--method", "org.freedesktop.DBus.Properties.Set", "org.a11y.Status", nome, "<true>"]
        subprocess.run(["gdbus", "call", "--session", *alvo, *metodo], check=False, stdout=subprocess.DEVNULL)
navegador = subprocess.Popen(comando(sys.argv[1], f"http://127.0.0.1:{servidor.server_port}/"))

f = Ferramentas(Mao(), autorizar, avisar=lambda t: print("  aviso:", t))
f.pode_ver = lambda: True
f.novo_pedido("lança 50 pro Mercado São João, urgente, e salva. Depois manda a mensagem")
problemas = []


def usar(nome, **dados):
    t = time.perf_counter()
    texto, erro = f.usar(nome, dados)
    print(f"{nome} {time.perf_counter() - t:.2f}s {'ERRO ' if erro else ''}{texto[:600]}", flush=True)
    return json.loads(texto)


def conferir(o_que, certo):
    print(("  certo: " if certo else "  ERRADO: ") + o_que, flush=True)
    if not certo:
        problemas.append(o_que)


def igual(a, b):
    # O teclado de mentira do Linux perde a maiúscula acentuada. No Windows a comparação é exata.
    if sys.platform == "linux":
        return json.dumps(a, ensure_ascii=False).casefold() == json.dumps(b, ensure_ascii=False).casefold()
    return a == b


def esperar(condicao, segundos=8):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicao():
            return True
        time.sleep(0.2)
    return False


def achar_janela():
    for _ in range(60):
        for j in json.loads(f.usar("listar_janelas", {})[0])["janelas"]:
            if "Piko Teste Web" in j["titulo"]:
                return j["id"]
        time.sleep(1)


try:
    j = achar_janela()
    assert j, "o navegador não abriu"
    tela = {}
    for _ in range(12):
        tela = usar("ler_tela", janela=j, procurar="")
        campos = {c["nome"]: c for c in tela.get("conteudo_da_tela", {}).get("campos", [])}
        if "Cliente" in campos:
            break
        time.sleep(1)
    print(
        "  campos:",
        list(campos),
        "abas:",
        tela["conteudo_da_tela"].get("abas"),
        "botoes:",
        tela["conteudo_da_tela"]["botoes"],
    )
    conferir("achou os campos do site", {"Cliente", "Quantidade", "Frete", "Urgente"} <= set(campos))
    conferir("não leu a senha", "segredo123" not in json.dumps(tela))
    valores = {"Cliente": "Mercado São João", "Quantidade": "50", "Frete": "Entrega", "Urgente": "sim"}
    r = usar(
        "preencher",
        janela=j,
        campos=[{"campo": campos[k]["id"], "valor": v} for k, v in valores.items() if k in campos],
    )
    conferir("conferiu todos os campos", all(c["conferido"] for c in r.get("campos", [{"conferido": False}])))

    tela = usar("ler_tela", janela=j, procurar="")
    campos = {c["nome"]: c for c in tela["conteudo_da_tela"]["campos"]}
    if "Produto 1" in campos:
        foto = usar("olhar", janela=j)
        c = next(c for c in f.telas[j].campos if c.rotulo == "Produto 1").caixa
        ft = f.fotos[j]
        x, y = (c.x + c.largura / 2 - ft.x) * ft.escala, (c.meio - ft.y) * ft.escala
        usar("clicar_em", janela=j, x=x, y=y, descricao="primeiro produto", tipo="simples")
        usar(
            "digitar_tabela",
            janela=j,
            linhas=[["Água 20L", "50", "12,50"], ["Água 500ml", "10", "1,20"], ["Copo", "3", "4,00"]],
            fim_da_linha="tab",
        )
    usar("clicar", janela=j, botao="Salvar pedido")
    conferir("o site recebeu o pedido", esperar(lambda: any(p["tipo"] == "pedido" for p in recebidos)))
    pedido = next((p for p in recebidos if p["tipo"] == "pedido"), {})
    print("  RECEBIDO:", json.dumps(pedido, ensure_ascii=False))
    conferir(
        "os valores chegaram certos",
        (pedido.get("cliente"), pedido.get("quantidade"), pedido.get("frete"), pedido.get("urgente"))
        == ("Mercado São João", "50", "Entrega", True),
    )
    conferir(
        "a grade chegou certa",
        igual(
            pedido.get("itens", [])[:3],
            [["Água 20L", "50", "12,50"], ["Água 500ml", "10", "1,20"], ["Copo", "3", "4,00"]],
        ),
    )
    conferir("salvar abriu cartão", any("Salvar pedido" in t for t, _ in cartoes))

    # Conversa: clica na caixa, digita com acento e emoji, e o Enter só vai com autorização.
    usar("ler_tela", janela=j, procurar="")
    caixa = next((c for c in f.telas[j].campos if "Digite uma mensagem" in c.rotulo), None)
    conferir("achou a caixa de mensagem", bool(caixa))
    usar("olhar", janela=j)
    ft = f.fotos[j]
    x, y = (caixa.caixa.x + 40 - ft.x) * ft.escala, (caixa.caixa.meio - ft.y) * ft.escala
    usar("clicar_em", janela=j, x=x, y=y, descricao="caixa de mensagem", tipo="simples")
    antes = len(cartoes)
    mensagem = "Oi, Ana! Amanhã às 9h está ótimo. São 50 galões" + (" 👍" if sys.platform == "win32" else "")
    r = usar("digitar", janela=j, texto=mensagem, enter=True)
    conferir("a mensagem chegou inteira", esperar(lambda: any(mensagem in p["mensagens"] for p in recebidos)))
    print("  MENSAGENS:", [p["mensagens"] for p in recebidos if p["tipo"] == "mensagem"])
    conferir("o Enter abriu cartão com o texto", any("Enter" in t and mensagem in str(d) for t, d in cartoes[antes:]))

    # Arquivo anexado do jeito que o WhatsApp Web e o Gmail aceitam: colado na caixa da mensagem.
    if sys.platform == "win32":
        contrato = Path(tempfile.mkdtemp()) / "Contrato São João.txt"
        contrato.write_text("prazo de um ano", encoding="utf-8")
        usar("ler_tela", janela=j, procurar="")  # a mensagem enviada empurrou a caixa para baixo
        caixa = next(c for c in f.telas[j].campos if "Digite uma mensagem" in c.rotulo).caixa
        usar("olhar", janela=j)
        ft = f.fotos[j]
        x, y = (caixa.x + 40 - ft.x) * ft.escala, (caixa.meio - ft.y) * ft.escala
        usar("clicar_em", janela=j, x=x, y=y, descricao="caixa de mensagem", tipo="simples")
        r = usar("anexar_arquivo", arquivo=f._codigo(contrato), janela=j)
        conferir("viu o anexo na tela", r.get("apareceu") is True)
        conferir("o site recebeu o anexo", esperar(lambda: any(p["tipo"] == "anexo" for p in recebidos)))
        anexos = next((p["anexos"] for p in recebidos if p["tipo"] == "anexo"), None)
        conferir("chegou o arquivo certo", anexos == [{"nome": contrato.name, "texto": "prazo de um ano"}])
        conferir("anexar abriu cartão e não enviou", cartoes[-1][0] == "Anexar este arquivo?" and not r.get("enviado"))

    # Tabela colada de uma vez, como no Planilhas Google.
    usar("ler_tela", janela=j, procurar="")
    caixa = next(c for c in f.telas[j].campos if "Digite uma mensagem" in c.rotulo)
    usar("olhar", janela=j)
    ft = f.fotos[j]
    print("  FOTO", len(f.imagem))
    if os.environ.get("FOTOS"):
        import base64

        Path(os.environ["FOTOS"], "navegador.jpg").write_bytes(base64.b64decode(f.imagem))
    y = (caixa.caixa.base - ft.y) * ft.escala + 100
    usar("clicar_em", janela=j, x=x, y=y, descricao="primeira célula", tipo="simples")
    usar("colar_tabela", janela=j, linhas=[["Mês", "Galões"], ["Outubro", "1.200"], ["Novembro", "1.350"]])
    conferir("a tabela foi colada", esperar(lambda: any(p["tipo"] == "colado" for p in recebidos)))
    conferir(
        "a tabela caiu nas células certas",
        next((p["celulas"][:3] for p in recebidos if p["tipo"] == "colado"), None)
        == [["Mês", "Galões", ""], ["Outubro", "1.200", ""], ["Novembro", "1.350", ""]],
    )
    usar("rolar", janela=j, direcao="baixo", quanto="pagina")
    usar("rolar", janela=j, direcao="cima", quanto="tudo")
    colado = next((p["celulas"][:3] for p in recebidos if p["tipo"] == "colado"), None)
    print("  COLADO:", colado)
finally:
    fechar(navegador)
    servidor.shutdown()
print("PROBLEMAS:", problemas or "nenhum")
sys.exit(bool(problemas))
