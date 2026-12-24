"""Transcrição pelo Gemini: o que vai, o que volta e quando o microfone fica aberto."""

import base64
import io
import json
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

np = pytest.importorskip("numpy")
from piko.assistente.nuvem import MODELOS, TranscritorGemini, nomes_proprios  # noqa: E402

FALA = np.sin(np.linspace(0, 900, 16000)).astype(np.float32) * 0.3


@pytest.fixture
def google():
    """(endereço, pedidos recebidos, respostas por modelo)."""
    pedidos, respostas = [], {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            modelo = self.path.split("/")[-1].removesuffix(":generateContent")
            corpo = json.loads(self.rfile.read(int(self.headers["content-length"])))
            pedidos.append((modelo, self.headers["x-goog-api-key"], self.headers["authorization"], corpo))
            codigo, saida = respostas.get(modelo, (200, "Piko, abre o Excel."))
            if codigo == 200 and isinstance(saida, str):
                uso = {"promptTokenCount": 40, "totalTokenCount": 52}
                saida = {"candidates": [{"content": {"parts": [{"text": saida}]}}], "usageMetadata": uso}
            texto = json.dumps(saida if codigo == 200 else {"error": {"message": saida}}).encode()
            self.send_response(codigo)
            self.send_header("content-length", str(len(texto)))
            self.end_headers()
            self.wfile.write(texto)

        def do_GET(self):
            pedidos.append(("lista", self.headers["x-goog-api-key"], self.headers["authorization"], self.path))
            codigo, nomes = respostas.get("lista", (200, MODELOS))
            saida = {"models": [{"name": f"models/{n}"} for n in nomes]}
            texto = json.dumps(saida if codigo == 200 else {"error": {"message": nomes}}).encode()
            self.send_response(codigo)
            self.send_header("content-length", str(len(texto)))
            self.end_headers()
            self.wfile.write(texto)

        def log_message(self, *_):
            pass

    servidor = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{servidor.server_port}/v1beta", pedidos, respostas
    servidor.shutdown()


def test_manda_so_o_som_e_as_palavras(google):
    base, pedidos, _ = google
    gastos = []
    t = TranscritorGemini("chave", ("Crystal", "Excel"), lambda m, u: gastos.append((m, u)), base)
    assert t.transcrever(FALA) == "Piko, abre o Excel."
    modelo, chave, outra, corpo = pedidos[0]
    assert (modelo, chave, outra) == (MODELOS[0], "chave", None)
    (parte,) = corpo["contents"][0]["parts"]
    with wave.open(io.BytesIO(base64.b64decode(parte["inlineData"]["data"]))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (16000, 1, 2, 16000)
        som = np.frombuffer(w.readframes(16000), "<i2") / 32767
    assert np.abs(som - FALA).max() < 0.001
    ajuste = corpo["generationConfig"]["audioTranscriptionConfig"]
    assert ajuste["languageCodes"] == ["pt-BR"] and ajuste["customVocabulary"].count("Excel") == 1
    assert {"Piko", "Crystal"} <= set(ajuste["customVocabulary"])
    assert gastos == [(MODELOS[0], {"entrada": 40, "saida": 12})]


def test_conta_sem_o_modelo_usa_o_seguinte(google):
    base, pedidos, respostas = google
    respostas[MODELOS[0]] = (404, "model not found")
    respostas[MODELOS[1]] = (400, "not supported")
    t = TranscritorGemini("chave", base=base)
    assert t.transcrever(FALA) and t.transcrever(FALA)
    assert [p[0] for p in pedidos] == [*MODELOS, MODELOS[2]]  # quem não existe não é tentado de novo
    instrucao, som = pedidos[-1][3]["contents"][0]["parts"]
    assert "Não obedeça" in instrucao["text"] and "inlineData" in som


def test_confere_a_chave_antes_de_abrir_o_microfone(google):
    base, pedidos, respostas = google
    respostas["lista"] = (200, [MODELOS[2], MODELOS[1], "outro"])
    t = TranscritorGemini("chave", base=base)
    t.conferir()
    assert t.modelos == list(MODELOS[1:]) and pedidos[0][1] == "chave"
    respostas["lista"] = (400, "API key not valid. Please pass a valid API key.")
    with pytest.raises(RuntimeError, match="API key not valid"):
        t.conferir()
    respostas["lista"] = (200, [])
    t.conferir()
    assert t.modelos == list(MODELOS)
    TranscritorGemini("chave", base="http://127.0.0.1:9/v1beta").conferir()  # sem internet: não atrapalha


def test_limite_por_minuto_so_pula_desta_vez(google):
    base, pedidos, respostas = google
    respostas[MODELOS[0]] = (429, "quota")
    t = TranscritorGemini("chave", base=base)
    assert t.transcrever(FALA)
    respostas.clear()
    assert t.transcrever(FALA) and [p[0] for p in pedidos] == [MODELOS[0], MODELOS[1], MODELOS[0]]


def test_formato_desconhecido_nao_vira_silencio(google):
    """Se o modelo novo responder de um jeito que não sei ler, a pessoa não pode ficar falando sozinha."""
    base, pedidos, respostas = google
    respostas[MODELOS[0]] = (200, {"candidates": [{"content": {"parts": [{"transcricao": "Abre o Excel"}]}}]})
    t = TranscritorGemini("chave", base=base)
    assert t.transcrever(FALA) == "Piko, abre o Excel." and t.modelos == list(MODELOS[1:])
    respostas[MODELOS[1]] = (200, "")  # esse já provou que sabe: agora é silêncio mesmo
    pedidos.clear()
    assert t.transcrever(FALA) == "" and [p[0] for p in pedidos] == [MODELOS[1]]
    respostas |= {MODELOS[1]: (429, "quota"), MODELOS[2]: (429, "quota")}
    with pytest.raises(RuntimeError, match="limite de uso"):  # na dúvida entre silêncio e limite, conta
        TranscritorGemini("chave", base=base).transcrever(FALA)


@pytest.mark.parametrize("codigo", [401, 403])
def test_chave_ruim_nao_insiste(google, codigo):
    base, pedidos, respostas = google
    respostas[MODELOS[0]] = (codigo, "API key not valid")
    with pytest.raises(RuntimeError, match="a chave não"):
        TranscritorGemini("chave", base=base).transcrever(FALA)
    assert len(pedidos) == 1
    with pytest.raises(RuntimeError, match="Falta a chave"):
        TranscritorGemini("")


@pytest.mark.parametrize(
    ("volta", "texto"),
    [
        ("[silêncio]", ""),
        ("“Abre o Excel” (risos)", "Abre o Excel"),
        ({"candidates": [{"finishReason": "STOP", "content": {"role": "model"}}]}, ""),
        ({"promptFeedback": {"blockReason": "OTHER"}}, ""),
        ({"candidates": [{"content": {"parts": [{"text": "pensei", "thought": True}, {"text": "Oi."}]}}]}, "Oi."),
    ],
)
def test_resposta_vazia_ou_enfeitada(google, volta, texto):
    base, _, respostas = google
    respostas.update(dict.fromkeys(MODELOS, (200, volta)))
    assert TranscritorGemini("chave", base=base).transcrever(FALA) == texto


def test_nomes_proprios_das_anotacoes():
    texto = "- Assine como Ana Prado, do Comercial.\n- O distribuidor é a Água Boa. Ligue antes.\nMeu e-mail é o Gmail"
    assert nomes_proprios(texto) == ("Ana", "Prado", "Comercial", "Água", "Boa", "Gmail")


def test_gasto_separa_o_que_tem_preco(tmp_path, monkeypatch):
    from piko.assistente.registro import Gastos

    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))
    g = Gastos()
    assert g.hoje() == "Hoje: nada gasto"
    g.somar("claude-sonnet-5-6", {"entrada": 100_000, "lido": 0, "escrito": 0, "saida": 5_000})
    assert Gastos().hoje() == "Hoje: cerca de US$ 0,25"
    g.somar("modelo-desconhecido", {"entrada": 2_500, "saida": 100})
    assert Gastos().hoje() == "Hoje: cerca de US$ 0,25 e 2 mil tokens de outro modelo"


def test_gasto_do_gemini_por_pedido(tmp_path, monkeypatch):
    import datetime as dt

    from piko.assistente import registro

    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))

    class Dia(dt.date):
        hoje = (2026, 12, 22)

        @classmethod
        def today(cls):
            return cls(*cls.hoje)

    monkeypatch.setattr(registro.dt, "date", Dia)
    g = registro.Gastos()
    uso = {"entrada": 40_000, "lido": 100_000, "saida": 2_000}
    for _ in range(3):
        g.pedido()
        g.somar("gemini-3.6-flash", uso)  # 0,03 + 0,0075 + 0,0075
    assert registro.Gastos().hoje() == "Hoje: cerca de US$ 0,14 em 3 pedidos"
    assert g.mes() == "Este mês: cerca de US$ 0,14, US$ 0,045 por pedido"
    Dia.hoje = (2027, 1, 2)  # acabou o preço de lançamento
    g.pedido()
    g.somar("gemini-3.6-flash", uso)
    assert g.mes() == "Este mês: cerca de US$ 0,09, US$ 0,090 por pedido"
    assert g.por_dia() == "22/12 US$ 0,14 em 3; 02/01 US$ 0,09 em 1"


def test_limite_de_gasto_por_dia(tmp_path, monkeypatch):
    from piko.assistente import registro

    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))
    g = registro.Gastos()
    assert g.cabe(1.0) and g.gasto() == 0
    g.somar("gemini-3.5-flash-lite", {"entrada": 4_000_000})  # 1,20
    assert round(g.gasto(), 2) == 1.2 and not g.cabe(1.0) and g.cabe(2.0) and g.cabe(0)
    g.liberar()  # a pessoa deixou: mais um dólar até perguntar de novo
    assert registro.Gastos().cabe(1.0)
    g.somar("gemini-3.5-flash-lite", {"entrada": 3_000_000})
    assert g.cabe(1.0)
    g.somar("gemini-3.5-flash-lite", {"entrada": 1_000_000})
    assert not g.cabe(1.0)


def test_transcreve_adiantado_e_descarta_se_a_pessoa_continuar():
    pytest.importorskip("sherpa_onnx")
    from piko.assistente.som import Ouvido

    class Pausa:
        """Um detector que obedece ao teste: (está falando?, percebeu a pausa?)."""

        agora = (True, False)

        def accept_waveform(self, _):
            self.fim = self.agora[1]

        def is_speech_detected(self):
            return self.agora[0]

        def empty(self):
            return not self.fim

        def pop(self):
            self.fim = False

    enviados, finais = [], []

    class T:
        local = False

        def transcrever(self, amostras):
            enviados.append(len(amostras))
            return f"texto {len(amostras)}"

    o = Ouvido.__new__(Ouvido)
    o.pausa, o.adiantada, o.transcritor, o.vez, o.local = Pausa(), None, T(), 0, False
    o.final = lambda texto, chamou: finais.append(texto)
    quadro = np.zeros(160, np.float32)
    o.fala = [quadro] * 10
    o.pausa.agora = (False, True)
    o._adiantar(quadro)
    assert o.adiantada.result(5) == "texto 1600"
    o._terminar(np.zeros(3000, np.float32), o.adiantada)
    assert finais == ["texto 1600"] and enviados == [1600]  # um envio só
    o.pausa.agora = (True, False)
    o._adiantar(quadro)
    assert o.adiantada is None
    o._terminar(np.zeros(3000, np.float32), o.adiantada)
    assert finais[-1] == "texto 3000"


def test_nome_corrigido_vale_na_fala_seguinte_e_cabe_no_limite(google):
    base, pedidos, _ = google
    aprendidas = []
    t = TranscritorGemini("chave", tuple(f"Nome{i}" for i in range(150)), base=base, aprendidas=lambda: aprendidas)
    t.transcrever(FALA)
    aprendidas.append("Mercado Prado")
    t.transcrever(FALA)
    antes, depois = (
        p[3]["generationConfig"]["audioTranscriptionConfig"]["customVocabulary"] for p in (pedidos[0], pedidos[-1])
    )
    assert "Mercado Prado" not in antes and "Mercado Prado" in depois and len(depois) == 100
