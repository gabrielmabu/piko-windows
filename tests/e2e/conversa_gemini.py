"""O programa inteiro com o Gemini ouvindo: toque, fala, pedido, resposta e microfone que abre e fecha na hora certa.

O microfone é de mentira e toca uma voz gerada aqui. O servidor do Google também: ele transcreve com a escuta local.
"""

import base64
import io
import json
import os
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

AQUI = Path(__file__).parent
sys.path[:0] = [str(AQUI.parent), str(AQUI.parent.parent / "src")]
if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import anthropic  # noqa: E402
import sounddevice  # noqa: E402
from claude_falso import servir  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from piko.assistente import app as modulo  # noqa: E402
from piko.assistente import modelos, nuvem  # noqa: E402
from piko.assistente.som import Transcritor, Voz  # noqa: E402

modelos.baixar(lambda _: None)
casa = modelos.pasta()
modelos.pasta = lambda: casa  # os modelos já baixados, e os ajustes numa pasta nova
os.environ["PIKO_PASTA"] = tempfile.mkdtemp()
local, voz = Transcritor(), Voz(0, lambda _: None, lambda: None, None)
inicio, linha = time.monotonic(), []
problemas = []


def marca(*o_que):
    linha.append((round(time.monotonic() - inicio, 1), *o_que))
    print(f"  {linha[-1][0]:5.1f}s", *o_que, flush=True)


def conferir(o_que, certo):
    print(("  certo: " if certo else "  ERRADO: ") + o_que, flush=True)
    if not certo:
        problemas.append(o_que)


def falar(frase):
    amostras, taxa = voz.gerar(frase)
    n = int(len(amostras) * 16000 / taxa)
    return np.interp(np.arange(n) * taxa / 16000, np.arange(len(amostras)), amostras).astype(np.float32) * 0.5


class Sala:
    """O som em volta. Quem estiver com o microfone aberto ouve; o resto se perde."""

    fila = np.zeros(0, np.float32)
    trava = threading.Lock()
    ruido = np.random.default_rng(1)

    @classmethod
    def tocar(cls, som):
        with cls.trava:
            cls.fila = np.concatenate([cls.fila, som])

    @classmethod
    def quadro(cls):
        with cls.trava:
            som, cls.fila = cls.fila[:160], cls.fila[160:]
        return np.pad(som, (0, 160 - len(som))) + cls.ruido.normal(0, 0.002, 160).astype(np.float32)


class Microfone:
    latency = 0.05
    aberto = None

    def __init__(self, callback, **_):
        self.callback = callback

    def start(self):
        Microfone.aberto = self
        marca("microfone ABRIU")

    def close(self):
        if Microfone.aberto is self:
            Microfone.aberto = None
            marca("microfone FECHOU")


def relogio():
    proximo = time.monotonic()
    while True:
        proximo += 0.01
        quadro = Sala.quadro()
        if microfone := Microfone.aberto:
            microfone.callback(quadro.reshape(-1, 1))
        time.sleep(max(0, proximo - time.monotonic()))


sounddevice.InputStream = Microfone
threading.Thread(target=relogio, daemon=True).start()
mandou = []


class Google(BaseHTTPRequestHandler):
    def do_GET(self):
        self.responder({"models": [{"name": f"models/{m}"} for m in nuvem.MODELOS]})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
        som = base64.b64decode(corpo["contents"][0]["parts"][0]["inlineData"]["data"])
        with wave.open(io.BytesIO(som)) as w:
            recebido = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        texto = local.transcrever(recebido)
        mandou.append((round(len(recebido) / 16000, 1), texto))
        marca("Google recebeu", mandou[-1])
        self.responder({"candidates": [{"content": {"parts": [{"text": texto}]}}]})

    def responder(self, dados):
        saida = json.dumps(dados).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(saida)))
        self.end_headers()
        self.wfile.write(saida)

    def log_message(self, *_):
        pass


google = ThreadingHTTPServer(("127.0.0.1", 0), Google)
threading.Thread(target=google.serve_forever, daemon=True).start()
aqui = f"http://127.0.0.1:{google.server_port}/v1beta"
iniciar = nuvem.TranscritorGemini.__init__
iniciar.__defaults__ = tuple(aqui if padrao == nuvem.BASE else padrao for padrao in iniciar.__defaults__)


def claude(n, corpo):
    marca("IA recebeu", str(corpo["messages"][-1]["content"])[:90])
    time.sleep(7 if n == 1 else 1)  # trabalho demorado: a sala não pode ser ouvida
    return [{"type": "text", "text": "São 50 galões, para amanhã. Quer que eu avise alguém?" if n == 1 else "Avisei."}]


class MaoFalsa:
    def janelas(self):
        return []


url, pedidos = servir(claude)
modulo.ler_chave = lambda conta="anthropic": "abc"
qt = QApplication([])
a = modulo.Assistente(cliente=anthropic.Anthropic(api_key="teste", base_url=url), mao=MaoFalsa())
a.config.escuta, a.config.apresentado, a.config.falar, a.config.microfone_ligado = "gemini", True, False, True
a._ha_microfone = lambda: True  # neste computador não há nenhum
a._ajustar_atencao()
a.respondeu.connect(lambda t: marca("Piko respondeu", t))
a.mostrar()


def roteiro():
    colega = falar("Você viu o jogo ontem? Foi muito bom, o time jogou demais.")
    pedido = falar("Lança cinquenta galões de água pro Mercado Bom Preço, entrega amanhã.")
    outro = falar("Quero, avisa a Ana que o pedido saiu.")
    yield 3
    conferir("ficou pronto com o microfone fechado", a._acordado() and not Microfone.aberto)
    Sala.tocar(colega)
    yield len(colega) / 16000 + 1.5
    conferir("conversa da sala não foi para o Google", not mandou)
    marca("a pessoa toca no mascote")
    a.tocar()
    yield 0.6
    Sala.tocar(pedido)
    yield len(pedido) / 16000 + 3
    conferir("o pedido chegou inteiro", len(mandou) == 1 and "gal" in mandou[0][1].lower() and len(pedidos) == 1)
    yield 3
    conferir("enquanto trabalha, o microfone fica fechado", not Microfone.aberto and a.ocupado)
    for _ in range(40):
        if Microfone.aberto:
            break
        yield 0.2
    conferir("reabriu porque ele fez uma pergunta", bool(Microfone.aberto) and a.avatar.estado == "ouvindo")
    Sala.tocar(outro)
    yield len(outro) / 16000 + 4
    conferir("ouviu a resposta sem novo toque", len(pedidos) == 2 and "Ana" in mandou[-1][1])
    conferir("avisou a IA de que ninguém disse o nome", "sem o seu nome" in str(pedidos[1]["messages"][-1]["content"]))
    Sala.tocar(colega)
    yield len(colega) / 16000 + 2
    conferir("não reabriu depois de uma resposta comum", not Microfone.aberto and a.avatar.estado == "repouso")
    falado = (len(pedido) + len(outro)) / 16000
    conferir(f"mandou {sum(m[0] for m in mandou):.1f}s para {falado:.1f}s de fala", len(mandou) == 2)


passos = roteiro()


def seguir():
    try:
        espera = next(passos)
    except StopIteration:
        print("PROBLEMAS:", problemas or "nenhum", flush=True)
        os._exit(bool(problemas))
    QTimer.singleShot(int(espera * 1000), seguir)


QTimer.singleShot(500, seguir)
QTimer.singleShot(120_000, lambda: (print("DEMOROU", linha), os._exit(2)))
qt.exec()
