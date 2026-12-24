"""O programa sem tela: de quem é a vez de falar, quem ouve e quando um aviso aparece."""

import os
import re

import pytest


class OuvidoFalso:
    local = False
    eco = None
    transcritor = type("T", (), {"modelos": ["de mentira"]})

    def __init__(self):
        self.vivo = self.em_fala = self.largou = False
        self.vezes = 0

    def ligar(self):
        self.vivo, self.vezes = True, self.vezes + 1

    def desligar(self, largar=True):
        self.vivo, self.largou = False, largar


@pytest.fixture
def app(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))
    try:
        from PySide6.QtWidgets import QApplication

        from piko.assistente.app import Assistente
    except ImportError as erro:
        pytest.skip(f"sem tela: {erro}")
    QApplication.instance() or QApplication([])
    a = Assistente(cliente=object())
    a.config.escuta, a.config.microfone_ligado, a.config.falar = "gemini", True, False
    a._ajustar_atencao()
    a.ouvido, a.relogio, a.pedidos = OuvidoFalso(), [100.0], []
    a.atencao.relogio = lambda: a.relogio[0]
    a.fila.put = lambda par: a.pedidos.append(par[0])
    a._ha_microfone = lambda: True

    def passar(segundos):
        a.relogio[0] += segundos
        a._porta()

    a.passar = passar
    yield a
    a.porteiro.stop()
    a.vigia.stop()


def test_microfone_fechado_ate_a_pessoa_chamar(app):
    app.passar(1)
    assert not app.ouvido.vivo and app._acordado()
    app.tocar()
    assert app.ouvido.vivo and app.avatar.estado == "ouvindo"
    app.passar(9)  # ninguém falou
    assert not app.ouvido.vivo and not app.conversa and app.avatar.estado == "repouso"
    app.tocar()
    app.tocar()  # o segundo toque fecha
    assert not app.ouvido.vivo


def test_frase_comprida_nao_e_cortada_e_vira_um_pedido_so(app):
    app.tocar()
    app.ouvido.em_fala = True
    app._parcial("…")
    app.passar(20)
    assert app.ouvido.vivo  # começou a falar no prazo: termina a frase
    app.ouvido.em_fala = False
    app._final("abre o Excel e cria uma tabela", True)
    assert app.pedidos == ["abre o Excel e cria uma tabela"] and app.ocupado
    app.passar(3)
    assert app.ouvido.vivo  # quem fez uma pausa no meio ainda completa
    app.passar(2)
    assert not app.ouvido.vivo and app.conversa  # trabalhando, não ouve a sala
    assert not app.ouvido.largou  # fechou sozinho: a frase que ainda estava na internet vale


def test_so_reabre_se_a_resposta_for_uma_pergunta(app):
    app.tocar()
    app._final("lança o pedido da Ana", True)
    app.passar(5)
    assert not app.ouvido.vivo
    app._respondeu("Achei duas. É a Ana Prado ou a Ana Lima?")
    app.passar(0.2)
    assert app.ouvido.vivo and app.ouvido.vezes == 2
    app._final("a Prado", True)
    app.passar(5)
    app._respondeu("Pronto, lancei.")
    app.passar(0.2)
    assert not app.ouvido.vivo and not app.conversa and app.ouvido.vezes == 2


def test_conversa_da_sala_nao_vira_resposta(app):
    """Sem o nome, a IA fica sabendo que pode não ser com ela, e o silêncio dela não aparece nem é falado."""
    certezas, falou = [], []
    app.fila.put = certezas.append
    app.tocar()
    app._final("lança o pedido da Ana", True)
    app._respondeu("De qual Ana?")
    app._final("você viu o jogo ontem", True)
    app._respondeu("")
    app.tocar()
    app._final("Piko, que horas são?", False)
    assert certezas == [("lança o pedido da Ana", True), ("você viu o jogo ontem", False), ("que horas são?", True)]

    class Voz:
        falando = False
        falar = falou.append

        def parar(self):
            pass

    app.voz, app.config.falar, app.resposta = Voz(), True, ""
    app.balao.mostrar("você viu o jogo", "")
    for pedaco in ("[na", "da]"):
        app._pedaco(pedaco)
    app._falar("[nada]")
    assert app.balao.texto.text() == "" and not falou
    app._respondeu("[nada]")
    assert app.balao.isHidden() and not app.atencao.aberta
    app.resposta = ""
    app._pedaco("Pronto.")
    app._falar("Pronto.")
    assert app.balao.texto.text() == "Pronto." and falou == ["Pronto."]


def test_enquanto_ele_fala_o_microfone_fica_fechado(app):
    class Voz:
        falando = True

        def parar(self):
            self.falando = False

    app.voz = Voz()
    app.conversa = True
    app.atencao.prolongar()
    app._porta()
    assert not app.ouvido.vivo and app.conversa
    app.voz.falando = False
    app._porta()
    assert app.ouvido.vivo


def test_cartao_abre_o_microfone_so_se_aceita_voz(app):
    app.tocar()
    app._final("salva o pedido", True)
    app.passar(6)
    app._perguntar("Clicar em Excluir?", [], "")
    app.passar(0.2)
    assert not app.ouvido.vivo  # só com clique: não há por que ouvir
    app.decidir("nao")
    app._perguntar("Clicar em Salvar pedido?", [], "")
    app.passar(0.2)
    assert app.ouvido.vivo
    app._final("Sim.", True)
    assert app._sim is True
    app.passar(0.2)
    assert not app.ouvido.vivo and app.pedidos == ["salva o pedido"]


def test_pedido_escrito_nao_abre_o_microfone(app):
    app.pedir("abre o Excel")
    app._perguntar("Clicar em Salvar?", [], "")
    app.passar(0.2)
    app.decidir("sim")
    app._respondeu("Pronto.")
    app.passar(0.2)
    assert app.ouvido.vezes == 0


def test_atalho_serve_para_falar_e_para_escrever(app):
    app._atalho()
    assert app.escrever.isVisible() and app.ouvido.vivo and "Fale" in app.escrever.linha.placeholderText()
    app._parcial("…")  # começou a falar: a caixa sai da frente
    assert not app.escrever.isVisible() and app.balao.isVisible()
    app._final("que horas são", True)
    app._respondeu("São três horas.")
    app._atalho()
    app.escrever.linha.setText("abre o Excel")
    app.escrever.digitou.emit()  # começou a escrever: o microfone fecha
    assert not app.ouvido.vivo and not app.conversa and app.escrever.isVisible()
    app.escrever._enviar()
    assert app.pedidos == ["que horas são", "abre o Excel"] and not app.escrever.isVisible()
    app._acabou()
    app.config.microfone_ligado = False
    app._atalho()
    assert app.escrever.isVisible() and not app.ouvido.vivo and "Fale" not in app.escrever.linha.placeholderText()
    app.escrever.hide()


def test_chave_recusada_e_pedida_de_novo(app, monkeypatch):
    from piko.assistente import app as modulo
    from piko.assistente.compativel import Ocupado, Recusado

    chaves, pediu = {"gemini": "errada"}, []
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo, "apagar_chave", lambda conta: chaves.pop(conta))
    monkeypatch.setattr(app, "_pedir_chave", lambda texto, conta: pediu.append(conta))
    app.ouvido = None
    app._voz_pronta(Ocupado("cheio", 3))
    assert chaves  # não foi culpa da chave
    app._voz_pronta(Recusado("o modelo recusou o pedido (API key not valid)", 400))
    assert not chaves and "colar outra chave" in app.balao.texto.text()
    app.tocar()
    assert pediu == ["gemini"] and not app.preparando


def test_nvidia_confere_a_chave_de_verdade_e_fica_fora_do_limite(app, monkeypatch):
    import time

    from PySide6.QtWidgets import QApplication

    from piko.assistente import app as modulo
    from piko.assistente import compativel
    from piko.assistente.compativel import NVIDIA, Recusado

    chaves, envios, coladas, cartoes = {}, [], ["errada", "boa"], []

    def pedir(url, chave, corpo=None, prazo=0):
        envios.append((url, corpo["max_tokens"]))
        if chave != "boa":
            raise Recusado("a chave não foi aceita", 401)
        return {}

    monkeypatch.setattr(compativel, "pedir", pedir)

    def colar(texto, conta):
        assert "não para o trabalho de todo dia" in texto
        chaves[conta] = coladas.pop(0)
        return True

    def escolher():
        assert app.usar_nvidia()
        fim = time.monotonic() + 5
        while "Conferindo" in app.balao.texto.text() and time.monotonic() < fim:
            QApplication.processEvents()
            time.sleep(0.01)
        return app.balao.texto.text()

    monkeypatch.setattr(modulo, "pedir", pedir)
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo, "apagar_chave", lambda conta: chaves.pop(conta))
    monkeypatch.setattr(app, "_pedir_chave", colar)
    monkeypatch.setattr(app, "autorizar", lambda *a: cartoes.append(a) or False)
    assert "Modelo > NVIDIA" in escolher() and not chaves  # a errada foi esquecida
    assert "Tudo certo" in escolher() and chaves == {"nvidia": "boa"}
    assert "Tudo certo" in escolher() and not coladas  # guardada: não pede outra vez
    assert envios[0] == (NVIDIA[1] + "/chat/completions", 1)
    assert (modulo.Config.ler().modelo, modulo.Config.ler().url) == NVIDIA and app._para_onde() == "NVIDIA"
    app.gastos.somar("gemini-3.8-flash", {"entrada": 10_000_000})
    assert app._cabe_no_limite() and not cartoes  # é de graça
    app.config.url = modulo.GEMINI[1]
    assert not app._cabe_no_limite() and cartoes


def test_nvidia_e_gemini_juntos(app, monkeypatch):
    import time

    from PySide6.QtWidgets import QApplication

    from piko.assistente import app as modulo
    from piko.assistente import compativel
    from piko.assistente.compativel import JUNTOS, LIGEIROS, NVIDIA, RESERVA, Demorou, Recusado
    from piko.assistente.juntos import AgenteJunto

    chaves, pediu, erros = {}, [], {}

    def pedir(url, chave, corpo=None, prazo=0):
        conta = "nvidia" if url.startswith(NVIDIA[1]) else "gemini"
        modelo = (corpo or {}).get("model")
        assert chave == chaves[conta] and modelo in (NVIDIA[0], RESERVA, LIGEIROS[0][0], None)
        if conta in erros and modelo != RESERVA:
            raise erros[conta]
        return {"data": [{"id": "models/gemini-3.5-flash-lite"}]}

    def escolher():
        pediu.clear()
        assert app.usar_juntos()
        fim = time.monotonic() + 5
        while "Conferindo" in app.balao.texto.text() and time.monotonic() < fim:
            QApplication.processEvents()
            time.sleep(0.01)
        return app.balao.texto.text()

    monkeypatch.setattr(modulo, "pedir", pedir)
    monkeypatch.setattr(compativel, "pedir", pedir)
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo, "apagar_chave", lambda conta: chaves.pop(conta))
    monkeypatch.setattr(
        app, "_pedir_chave", lambda texto, conta: pediu.append(conta) or bool(chaves.setdefault(conta, "k"))
    )
    assert "Tudo certo" in escolher() and pediu == ["nvidia", "gemini"]
    assert (modulo.Config.ler().modelo, modulo.Config.ler().url) == (JUNTOS, modulo.GEMINI[1])
    assert app._para_onde() == JUNTOS and any(a.isChecked() and "juntos" in a.text() for a in _itens(app._menu()))
    erros["nvidia"] = Demorou("a NVIDIA não respondeu em 20 segundos")  # a fila deles emperra: o Gemini atende
    dito = escolher()
    assert "Tudo certo" in dito and "Por enquanto, quem atende é o Gemini" in dito and not pediu and len(chaves) == 2
    del erros["nvidia"]
    erros["gemini"] = Recusado("a chave não foi aceita", 401)
    dito = escolher()
    assert dito.startswith("Gemini: A chave não foi aceita.") and "Modelo > NVIDIA e Gemini juntos" in dito
    assert list(chaves) == ["nvidia"]  # só a errada foi esquecida
    erros.clear()
    assert "Tudo certo" in escolher() and pediu == ["gemini"]
    app.mao = type("Mao", (), {"janelas": lambda self: []})()
    agente = app._agente()
    assert isinstance(agente, AgenteJunto)
    # O que saiu de graça aparece na conta do dia.
    vezes = iter([(0, "abri"), (2, "lancei")])

    def conversar(pedido):
        agente.pagas, dito = next(vezes)
        agente.porque = "há itens para uma tabela" if agente.pagas else ""
        return dito

    monkeypatch.setattr(agente, "conversar", conversar)
    app.gastos.somar("gemini-3.5-flash-lite", {"entrada": 100_000})  # 0,03
    app._atender("monta um resumo disso", True)
    assert app._atender("lança estes produtos no pedido", True)[1].endswith("porque há itens para uma tabela")
    assert app.gastos.hoje().endswith("em 2 pedidos, 1 de graça")
    chaves.pop("nvidia")
    app.agente = None
    assert not isinstance(app._agente(), AgenteJunto)  # sem a chave dela, o Gemini atende tudo


def test_quem_acha_o_botao_na_tela(app, monkeypatch):
    from piko.assistente import app as modulo
    from piko.assistente.compativel import AUTOMATICO, JUNTOS, NVIDIA, RESERVA, Demorou

    chaves, quem = {"nvidia": "n", "gemini": "g"}, []
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo, "escolher", lambda chave, *a: quem.append(chave) or (0, 1.0))
    usou = []
    monkeypatch.setattr(
        modulo, "escolher_de_graca", lambda chave, *a: usou.append(a[-1]) or quem.append(chave) or (0, 0.85)
    )

    class Ferramentas:
        def no_alvo(self, pedido, acao, nome, decidir):
            if decidir:
                decidir("Qual?", ["Salvar"])
            return ""

    monkeypatch.setattr(app, "_ferramentas", Ferramentas)

    def usado(modelo, url, acao="apontar"):
        quem.clear()
        app.config.modelo, app.config.url = modelo, url
        app._no_alvo("onde eu gravo?", acao, "gravar")
        return quem

    google = modulo.GEMINI[1]
    assert usado(*NVIDIA) == ["n"] and usado(JUNTOS, google) == ["n"]
    assert usado(AUTOMATICO, google) == ["g"] and usado("claude-opus-5-6", "") == []
    assert usado(*NVIDIA, "clicar") == [] and usado(JUNTOS, google, "clicar") == []
    assert usado(AUTOMATICO, google, "clicar") == ["g"]
    assert usou == [NVIDIA[0]] * 2
    app.lotacao.emperrou()  # a NVIDIA não está respondendo: o Gemini acha, por quase nada
    assert usado(JUNTOS, google) == ["g"] and usado(JUNTOS, google, "clicar") == ["g"]
    assert usado(*NVIDIA) == ["n"] and usou[2:] == [RESERVA]  # só com ela, acha o reserva
    app.lotacao = modulo.Lotacao()

    def emperrada(chave, *a):
        raise Demorou("a NVIDIA não respondeu em 6 segundos")

    monkeypatch.setattr(modulo, "escolher_de_graca", emperrada)
    with pytest.raises(Demorou):  # quem chama segue para a IA, que já não espera de novo pelo principal
        usado(*NVIDIA)
    assert app.lotacao.cheia


def test_a_troca_avisa_que_nao_ha_credito_ou_que_a_fila_esta_cheia(app, monkeypatch):
    """A lista de modelos do Google vem até sem crédito: dizia “Tudo certo”, e o primeiro pedido falhava."""
    from piko.assistente import app as modulo
    from piko.assistente import compativel
    from piko.assistente.compativel import LIGEIROS, NVIDIA, RESERVA, Demorou, Ocupado, Recusado

    gemini, principal = LIGEIROS[0][0], NVIDIA[0]
    chaves, falha = {"nvidia": "n", "gemini": "g"}, {}

    def pedir(url, chave, corpo=None, prazo=0):
        modelo = (corpo or {}).get("model")
        assert not corpo or corpo["max_tokens"] == 1  # no Gemini, não chega a um milésimo de centavo
        if erro := falha.get(modelo):
            raise erro
        return {"data": []}

    def escolher(quem):
        assert quem()
        assert _ate(lambda: "Conferindo" not in app.balao.texto.text())
        return app.balao.texto.text()

    monkeypatch.setattr(modulo, "pedir", pedir)
    monkeypatch.setattr(compativel, "pedir", pedir)
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo, "apagar_chave", lambda conta: chaves.pop(conta))
    falha[gemini] = Recusado("acabou o crédito do Gemini. Recarregue em aistudio.google.com", 402)
    assert escolher(app.usar_gemini) == "Acabou o crédito do Gemini. Recarregue em aistudio.google.com."
    dito = escolher(app.usar_juntos)
    assert dito.startswith("Acabou o crédito do Gemini.") and dito.endswith("Até lá, só faço o que a NVIDIA consegue.")
    falha[principal] = Demorou("a NVIDIA não respondeu em 8 segundos")  # os dois de uma vez, como numa manhã de verdade
    dito = escolher(app.usar_juntos)
    assert dito.endswith("só faço o que a NVIDIA consegue, e ela está lenta agora.") and "quem atende é" not in dito
    assert len(chaves) == 2  # as chaves são boas: não é para pedir outra
    for outro in (Ocupado("cheio", 3), Demorou("demorou"), Recusado("não achei esse modelo", 404)):
        falha[gemini] = outro  # há outros modelos na fila
        assert escolher(app.usar_gemini).startswith("Tudo certo")
    dito = escolher(app.usar_nvidia)
    assert dito.startswith("Tudo certo") and "atende o reserva, que acerta menos" in dito and app.lotacao.cheia
    falha[RESERVA] = Demorou("a NVIDIA não respondeu em 20 segundos")
    assert "Tente mais tarde, ou troque em Modelo" in escolher(app.usar_nvidia)
    falha[RESERVA] = Recusado("não achei esse modelo", 404)  # esta conta não tem o reserva
    assert escolher(app.usar_nvidia).endswith("Só que o principal da NVIDIA está cheio agora.")
    del falha[principal]
    dito = escolher(app.usar_nvidia)
    assert dito.startswith("Tudo certo") and "cheio" not in dito and not app.lotacao.cheia
    falha[principal] = Ocupado("cheio", 3)
    falha[RESERVA] = Recusado("a chave da NVIDIA não foi aceita", 401)  # a fila cheia não esconde a chave errada
    assert "Modelo > NVIDIA" in escolher(app.usar_nvidia) and "nvidia" not in chaves


def test_sem_credito_no_gemini_a_nvidia_segue_sozinha(app, monkeypatch):
    """Com os dois juntos, o crédito acabado e a fila da NVIDIA cheia, todo pedido falhava."""
    from test_assistente import preparar

    from piko.assistente import app as modulo
    from piko.assistente import compativel
    from piko.assistente.compativel import JUNTOS, LIGEIROS, NVIDIA, RESERVA, Ocupado, Recusado

    _, f, _ = preparar()
    chaves, idas, avisos, gemini = {"nvidia": "n", "gemini": "g"}, [], [], LIGEIROS[0][0]
    fila = {gemini: Recusado("acabou o crédito do Gemini. Recarregue em aistudio.google.com", 402)}
    fila[NVIDIA[0]] = Ocupado("o servidor da NVIDIA está cheio agora", 30)

    def pedir(url, chave, corpo=None, prazo=0, google=False, metodo=""):
        if google:
            raise fila[gemini]
        idas.append(corpo["model"])
        if isinstance(saida := fila.get(corpo["model"], "Oi!"), Exception):
            raise saida
        return {"choices": [{"message": {"role": "assistant", "content": saida}}]}

    relogio = [1000.0]
    monkeypatch.setattr(compativel, "pedir", pedir)
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(modulo.time, "monotonic", lambda: relogio[0])
    app.config.modelo, app.config.url, app.ferramentas, f.avisar = JUNTOS, modulo.GEMINI[1], f, avisos.append
    monkeypatch.setattr(app, "_ferramentas", lambda: f)
    dito, quem = app._atender("tudo bem por aí?", True)
    assert dito == "Oi!" and idas == [NVIDIA[0], gemini, RESERVA] and quem.startswith(RESERVA)
    assert "crédito do Gemini" in avisos[0] and "aistudio.google.com" in avisos[0]
    assert app._quem_pensa() == "A NVIDIA" and app.gastos.gasto() == 0
    idas.clear()
    assert app._atender("e agora?", True)[0] == "Oi!" and idas == [RESERVA] and len(avisos) == 2  # não insiste
    relogio[0] += modulo.SEM_CREDITO + 1  # a pessoa pode ter recarregado
    fila[gemini] = "Voltei."
    idas.clear()
    assert app._atender("e agora?", True)[0] == "Voltei." and gemini in idas
    fila[gemini] = Recusado("acabou o crédito do Gemini", 402)
    monkeypatch.setattr(f, "novo_pedido", lambda pedido: f.agiu.add("preencher"))
    with pytest.raises(RuntimeError, match="crédito do Gemini"):  # já mexeu na tela: começar de novo repetiria
        app._atender("lança 50 de Água 20L e 10 de Água 500ml", True)


def _itens(menu):
    for a in menu.actions():
        yield a
        if a.menu():
            yield from _itens(a.menu())


def test_escolher_quem_ouve(app, monkeypatch):
    from piko.assistente import app as modulo

    chaves = {}
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="anthropic": chaves.get(conta, ""))
    monkeypatch.setattr(app, "_pedir_chave", lambda texto, conta: bool(chaves.setdefault(conta, "abc")))
    ligou = []
    monkeypatch.setattr(app, "ligar_microfone", lambda: ligou.append(app.config.escuta))
    app._trocar_escuta("local")
    assert app.ouvido is None and app.config.escuta == "local" and app.atencao.segundos == 12
    app._trocar_escuta("gemini")
    assert ligou == ["local", "gemini"] and chaves == {"gemini": "abc"} and app.atencao.segundos == 8
    assert modulo.Config.ler().escuta == "gemini"


def test_aviso_espera_o_que_esta_em_curso(app, monkeypatch):
    from piko.assistente import app as modulo

    depois = []
    monkeypatch.setattr(modulo.QTimer, "singleShot", lambda *a: depois.append(a[-1]))
    app.ocupado = True
    app._tocar_aviso("ligar pra Ana")
    assert app.balao.texto.text() != "ligar pra Ana" and len(depois) == 1
    app.ocupado = False
    app._perguntar("Clicar em Salvar?", [], "")
    depois.pop()()
    assert len(depois) == 1  # o cartão continua na frente
    app.decidir("sim")
    depois.pop()()
    assert app.balao.texto.text() == "ligar pra Ana" and app.avatar.estado == "falando"
    depois.pop()()
    assert app.avatar.estado == "repouso"


def test_lembrete_falado_vira_aviso_guardado(app):
    class Mao:
        def janelas(self):
            return []

    app.mao = Mao()
    try:
        assert app._na_hora("lembrar", "10|ligar pra Ana Conceição").startswith("Combinado, às ")
        assert "ligar pra Ana Conceição" in app._arquivo_de_avisos().read_text(encoding="utf-8")
        assert app._na_hora("avisos", "").endswith("ligar pra Ana Conceição")
        assert any("Avisos combinados" in a.text() for a in app._menu().actions())
        assert app._na_hora("avisos", "todos") == "Cancelei os avisos."
    finally:
        app.ferramentas.avisos.tirar()


def test_tour_por_escrito(app, monkeypatch):
    app.config.escuta = "local"
    app.comecar_tour()
    assert "função" in app.balao.texto.text() and app.escrever.isVisible() and app.balao.ouvido.text() == "1 de 4"
    assert app.balao.folga > 0  # o balão sobe para dar lugar à caixa
    for resposta in ("Coordenador comercial", "ERP e Excel", "lançar pedido", "ERP, todo dia", "não"):
        app._enviou(resposta)
    assert app.config.rotina["tarefas"] == [{"nome": "lançar pedido", "onde": "ERP, todo dia"}]  # já ficou guardado
    app._enviou("não")
    assert app.tour is None and not app.escrever.isVisible() and app.pedidos == []
    assert "Coordenador comercial" in app.config.pessoal() and "lançar pedido" in app.balao.texto.text()
    app.balao.respondido.emit("sim")
    assert app.pedidos == ["vou te ensinar a lançar pedido"]


def test_tour_para_no_meio_e_continua_depois(app):
    app.comecar_tour()
    app._enviou("Coordenador comercial")
    app._enviou("depois")
    assert app.tour is None and app.config.rotina["funcao"] == "Coordenador comercial"
    app._enviou("abre o Excel")
    assert app.pedidos == ["abre o Excel"]


def test_depois_do_tour_a_ia_pergunta_o_que_falta(app, monkeypatch):
    ligados = []
    monkeypatch.setattr(app, "_observar", ligados.append)
    app.comecar_tour()
    for resposta in ("Vendas", "ERP", "lançar pedido", "ERP", "não", "não"):
        app._enviou(resposta)
    app.balao.respondido.emit("nao")
    assert "observar" in app.balao.texto.text()
    app.balao.respondido.emit("sim")
    assert ligados == [True] and "o que falta" in app.pedidos[0] and "Lendo" in app.balao.ouvido.text()


def test_pergunta_da_ia_abre_a_caixa_de_resposta(app):
    app.pedir("lança água pro Bar do Porto")
    app._respondeu("Quantos galões?")
    assert app.escrever.isVisible() and "Responda aqui" in app.escrever.linha.placeholderText()
    app._acabou()
    app.escrever.linha.setText("cinquenta")
    app.escrever._enviar()
    assert app.pedidos[-1] == "cinquenta" and not app.escrever.isVisible() and app.balao.folga == 0
    app._respondeu("Pronto, lancei.")
    assert not app.escrever.isVisible()


def test_pergunta_lida_em_voz_alta_continua_na_tela(app):
    app.comecar_tour()
    app._descansar()
    assert app.balao.isVisible() and not app.balao.some.isActive()  # acabou de falar: a pergunta espera a resposta
    app._acabar_tour("")
    app.pedir("lança água pro Bar do Porto")
    app._respondeu("Quantos galões?")
    app._acabou()
    app._descansar()
    assert app.balao.some.remainingTime() > 60_000
    app.balao.some.timeout.emit()
    assert not app.escrever.isVisible()  # o balão saiu, e a caixa vazia sai junto
    app.balao.mostrar("", "Pronto, lancei.", 9)
    app.escrever.abrir(app.avatar)  # esta a pessoa abriu para pedir outra coisa
    app.balao.some.timeout.emit()
    assert app.escrever.isVisible()


def test_sugestao_espera_a_pessoa_parar_e_nao_insiste(app, monkeypatch):
    from piko.assistente import app as modulo
    from piko.assistente.sugestoes import BomSenso, Sugestao

    class Obs:
        senso = BomSenso()

    app.observador = Obs()
    s = Sugestao("repetiu", "repetiu:x", "Vi você repetir 3 vezes.", passos=("Localizar", "Baixar", "Confirmar"))
    monkeypatch.setattr(modulo, "parada_ha", lambda: 0.1)
    app._sugerir(s, 0)
    assert not app.balao.perguntando  # ela está no meio de algo
    monkeypatch.setattr(modulo, "parada_ha", lambda: 5)
    app._sugerir(s)
    assert app.balao.perguntando
    app.balao.respondido.emit("nao")
    assert app.config.recusadas == {"repetiu:x": 1}
    monkeypatch.setattr(modulo, "pedir_texto", lambda *_: "dar baixa")
    app._sugerir(s)
    app.pedir("que horas são")  # pediu outra coisa: a oferta sai, e não conta como recusa
    assert not app.balao.perguntando and app.config.recusadas == {"repetiu:x": 1}
    app._acabou()
    app._sugerir(s)
    app.balao.respondido.emit("sim")
    assert app.pedidos == ["que horas são", "vou te ensinar a dar baixa"]


class FerramentasFalsas:
    def __init__(self):
        from piko.licoes import Licoes

        self.ultimo_alvo, self.aulas, self.licoes, self.parada = None, [], Licoes(prontas=None), None

    def novo_pedido(self, texto):
        pass

    def ensinar_como(self, nome):
        self.aulas.append(("como", nome))

    def ensinar_onde(self, nome):
        self.aulas.append(("onde", nome))


def test_errou_abre_a_aula_certa(app):
    app.ferramentas = f = FerramentasFalsas()
    assert app._aula("errou", "", "errou") == ""  # não houve pedido
    app.ultimo_pedido = "lança 50 galões pro Bar do Porto"
    app._aula("errou", "", "errou")
    f.ultimo_alvo = ("clicar", "quitar")
    app._aula("errou", "", "errou")
    assert f.aulas == [("como", "lança 50 galões pro Bar do Porto"), ("onde", "quitar")]
    app.resposta_anterior = "É o cliente São João Centro?"
    assert app._aula("errou", "", "não é esse") == "" and len(f.aulas) == 2  # era resposta à pergunta dele
    assert "Diga o nome" in app._aula("como", "", "vou te ensinar")


def test_tarefa_ensinada_em_que_nada_muda_dispensa_a_ia(app):
    from piko.executor import NaoDeu
    from piko.licoes import Licao, Passo

    feitas = []
    app.ferramentas = f = FerramentasFalsas()
    f.repetir = lambda licao, valores: feitas.append(licao.nome)
    licao = Licao("como", ("fechar o caixa",), "erp", "Caixa", (Passo("clicar", "Fechar", "Caixa"),))
    assert "como você me ensinou" in app._repetir("fecha o caixa", licao) and feitas == ["fechar o caixa"]

    def falhar(licao, valores):
        raise NaoDeu(
            "parei no passo 1 de 1 (clicar em Fechar): a janela “Caixa” não está aberta. Resolva esse passo e x"
        )

    f.repetir = falhar
    dito = app._repetir("fecha o caixa", licao)
    assert "não está aberta" in dito and "Resolva" not in dito


def test_pronto_por_voz_ou_toque_termina_a_aula(app):
    import threading

    for terminar in (lambda: app._final("Pronto."), app.tocar, app._atalho, lambda: app.balao.respondido.emit("sim")):
        app.ensinando = True
        app._decidiu = threading.Event()
        app._abrir_aula("Faz pra eu ver", True)
        app._final("nossa, que calor")  # conversa da sala
        assert not app._decidiu.is_set()
        terminar()
        assert app._decidiu.is_set() and app._sim is True
        app.ensinando = False
    app.ensinando = True
    app._decidiu = threading.Event()
    app._abrir_aula("Faz pra eu ver", True)
    app._final("deixa pra lá")
    assert app._decidiu.is_set() and app._sim is False
    app.ensinando = False


def test_escolher_o_gemini_mais_capaz_vale_e_fica_marcado(app, monkeypatch):
    from piko.assistente import app as modulo
    from piko.assistente.config import Config

    monkeypatch.setattr(modulo, "ler_chave", lambda conta="": "k")
    monkeypatch.setattr(app, "_testar_chave", lambda: None)
    for modelo, no_menu in ((modulo.AUTOMATICO, "Gemini, econômico"), (modulo.CAPAZ, "Gemini, mais capaz e mais caro")):
        app.usar_gemini(modelo)
        opcoes = next(m for m in app._menu().findChildren(modulo.QMenu) if m.title() == "Modelo").actions()
        assert [a.text() for a in opcoes if a.isChecked()] == [no_menu] and Config.ler().modelo == modelo


def test_passou_do_limite_do_dia_ele_pergunta(app, monkeypatch):
    from piko.assistente import app as modulo

    cartoes, resposta = [], [False]
    app.autorizar = lambda titulo, detalhes, sempre="": cartoes.append((titulo, dict(detalhes))) or resposta[0]
    assert app.config.limite_diario == 1.0 and app._cabe_no_limite() and not cartoes
    app.gastos.somar("gemini-3.6-flash", {"entrada": 2_000_000})  # 1,50
    assert not app._cabe_no_limite() and "Passei do limite" in cartoes[0][0]
    assert cartoes[0][1]["Se continuar"] == "pergunto de novo depois de mais US$ 1,00"
    resposta[0] = True
    assert app._cabe_no_limite() and app._cabe_no_limite() and len(cartoes) == 2  # o sim vale até gastar mais um dólar
    monkeypatch.setattr(modulo, "pedir_texto", lambda *a, **k: "2,50")
    app.mudar_limite()
    assert app.config.limite_diario == 2.5 and modulo.Config.ler().limite_diario == 2.5
    monkeypatch.setattr(modulo, "pedir_texto", lambda *a, **k: "muito")
    app.mudar_limite()
    assert app.config.limite_diario == 2.5


def test_okay_solto_nao_vai_para_a_ia(app):
    class IA:
        modelo, vistos = "m", []

        def conversar(self, pedido):
            self.vistos.append(pedido)
            return "Pronto."

    app.ferramentas = FerramentasFalsas()
    app.agente = IA()
    assert app._atender("Okay.", True) == ("", "conversa") and app._atender("Valeu, Piko!", True)[0] == "De nada!"
    app.resposta_anterior = "Achei a Ana Prado. É essa?"
    assert app._atender("isso", True) == ("Pronto.", "m") and IA.vistos == ["isso"]  # aqui, é a resposta


def test_abre_pelo_atalho_sem_a_ia(app, monkeypatch):
    from piko import atalhos

    app.ferramentas = FerramentasFalsas()
    app.agente = type("IA", (), {"modelo": "m", "conversar": lambda self, pedido: "pela IA"})()
    monkeypatch.setattr(app, "_na_hora", lambda acao, valor: f"{acao} {valor}")
    achados = {"Sistema de Pedidos": "p.lnk"}
    monkeypatch.setattr(atalhos, "achar", lambda nome, exato=False, loja=True: achados if exato and not loja else {})
    assert app._atender("Abre o sistema de pedidos", True) == ("abrir sistema de pedidos", "sem IA")
    achados["Sistema de pedidos"] = "outro.lnk"  # dois iguais: quem pergunta qual é a IA
    assert app._atender("Abre o sistema de pedidos", True)[1] == "m"
    assert app._atender("Abre o sistema de pedidos e lança 50 galões", True)[1] == "m"


def test_tour_por_voz_espera_quem_parou_para_pensar(app):
    app.comecar_tour()
    app._parcial("Coordenador")
    assert "função" in app.balao.texto.text() and app.balao.ouvido.text() == "Coordenador"  # a pergunta não some
    app._final("Coordenador comercial,", True)
    assert app.tour.etapa == "funcao" and app.juntar.isActive()
    app._parcial("e também")
    app._final("e também cuido das compras.", False)
    app.ouvido.em_fala = True
    app._fechar_resposta_do_tour()  # ainda está falando
    assert app.tour.etapa == "funcao" and app.juntar.isActive()
    app.ouvido.em_fala = False
    app._fechar_resposta_do_tour()
    assert app.tour.etapa == "programas" and not app.juntar.isActive()
    assert app.config.rotina["funcao"] == "Coordenador comercial, e também cuido das compras"
    app._final("volta", False)
    app._fechar_resposta_do_tour()
    assert app.tour.etapa == "funcao" and app.config.rotina["funcao"] == "" and "Apaguei" in app.balao.texto.text()
    app._final("Comprador", False)
    app._enviou("Vendas")  # escreveu: vale o que está escrito
    assert app.config.rotina["funcao"] == "Vendas" and not app.juntar.isActive() and not app.do_tour


def test_copiar_diagnostico_com_e_sem_o_historico(app, monkeypatch):
    from piko.assistente import app as modulo

    copiado = []
    prancheta = type("P", (), {"setText": lambda self, texto: copiado.append(texto)})()
    monkeypatch.setattr(modulo.QGuiApplication, "clipboard", lambda: prancheta)
    app.relato.comecar("exporta o relatório da Ana")
    app.relato.terminar("Pronto, exportei.", "gemini", 3, 0.01)
    app.copiar_diagnostico()
    app.copiar_diagnostico(com_historico=True)
    assert "exporta" not in copiado[0] and "exporta o relatório da Ana" in copiado[1]
    app._trocar_historico()
    assert not app.config.historico and app.relato.texto() == ""
    ajustes = next(a.menu() for a in app._menu().actions() if a.text() == "Ajustes")
    assert "Copiar diagnóstico com o histórico" not in [a.text() for a in ajustes.actions()]


def test_o_mascote_so_volta_a_segurar_o_mouse_depois_que_o_programa_viu_o_clique(app, monkeypatch):
    """Um programa lento perdia o clique em Salvar quando o mascote estava em cima do botão."""
    import time

    from PySide6.QtWidgets import QApplication

    feitos = []
    monkeypatch.setattr("piko.assistente.app.atravessar", lambda janela, sim: feitos.append(sim))
    app._vidro(True)
    app._vidro(False)
    assert feitos == [True] * 3 and app.volta.isActive()
    app._vidro(True)  # outro clique em seguida: continua deixando passar
    assert not app.volta.isActive()
    app._vidro(False)
    feitos.clear()
    app._perguntar("Clicar em “Salvar”?", [], "")  # o clique dela no cartão tem de ficar no cartão
    assert feitos == [False] * 3 and not app.volta.isActive()
    app.volta.setInterval(1)
    app._vidro(False)
    fim = time.monotonic() + 3
    while len(feitos) < 6 and time.monotonic() < fim:
        QApplication.processEvents()
    assert feitos[3:] == [False] * 3


# --- o que a pessoa disse nunca some, e ela sabe o que ele está esperando ---


def _ate(pronto, segundos=5):
    """Os sinais da linha que trabalha só chegam quando a janela anda."""
    import time

    from PySide6.QtWidgets import QApplication

    fim = time.monotonic() + segundos
    while not pronto() and time.monotonic() < fim:
        QApplication.processEvents()
        time.sleep(0.01)
    return bool(pronto())


@pytest.fixture
def copiar(app, monkeypatch):
    from piko.assistente import app as modulo

    copiado = []
    prancheta = type("P", (), {"setText": lambda self, texto: copiado.append(texto)})()
    monkeypatch.setattr(modulo.QGuiApplication, "clipboard", lambda: prancheta)
    return lambda: app.copiar_diagnostico(com_historico=True) or copiado[-1]


def _pedir_de_verdade(app, pedido, com_ele=True):
    import queue

    queue.Queue.put(app.fila, (pedido, com_ele))


def test_diagnostico_mostra_o_pedido_que_ainda_esta_com_a_ia(app, copiar):
    """Num teste de verdade, a IA emperrou, a pessoa copiou o diagnóstico, e o pedido dela não estava nele."""
    import threading

    solta = threading.Event()

    class IA:
        modelo = "nvidia/nemotron"

        def conversar(self, pedido):
            with app.relato.esperar():
                solta.wait(5)
            raise RuntimeError("o modelo demorou demais para responder")

    app.ferramentas, app.agente = FerramentasFalsas(), IA()
    _pedir_de_verdade(app, "monta um resumo das vendas")
    assert _ate(lambda: app.relato.desde)
    texto = copiar()
    assert "“monta um resumo das vendas” (nvidia/nemotron, ainda não terminou:" in texto
    assert "a IA está sem responder há" in texto
    solta.set()
    assert _ate(lambda: app.relato.atual is None)
    texto = copiar()
    assert re.search(r"“monta um resumo das vendas” \(nvidia/nemotron, \d+,\d s\)", texto)  # quem falhou também aparece
    assert "respondeu: O modelo demorou demais para responder." in texto


def test_o_que_foi_dito_com_o_nome_fica_mesmo_sem_resposta(app, copiar):
    feitos, largar, terminar = [], app.relato.largar, app.relato.terminar
    app.relato.largar = lambda: (largar(), feitos.append("largou"))
    app.relato.terminar = lambda *a: (terminar(*a), feitos.append("terminou"))

    class IA:
        modelo = "m"

        def conversar(self, pedido):
            return "[nada]"

    quantos, app.ferramentas, app.agente = 0, FerramentasFalsas(), IA()
    for pedido, com_ele in (("tá me ouvindo aí", True), ("você viu o jogo ontem", False), ("obrigado", True)):
        _pedir_de_verdade(app, pedido, com_ele)
        quantos += 1
        assert _ate(lambda: len(feitos) == quantos)  # noqa: B023 (usada aqui mesmo)
    assert feitos == ["terminou", "largou", "terminou"]
    texto = copiar()
    assert "“tá me ouvindo aí”" in texto and "respondeu: (nada)" in texto and "“obrigado”" in texto
    assert "jogo" not in texto  # sem o nome, e a IA achou que era com outra pessoa


def test_fala_sem_o_nome_deixa_so_a_conta(app, copiar):
    app.config.escuta = "local"
    app._ajustar_atencao()
    app._final("Que horas são?", False)
    assert not app.pedidos and "Ouvi 1 fala sem “Piko” no começo e não atendi" in copiar()
    assert "Que horas" not in copiar()


def test_que_horas_sao_no_meio_de_outro_pedido(app, copiar):
    """Ele estava preso na IA, e a pergunta mais simples de todas ficou sem resposta."""
    app.ocupado, juntou = True, []
    app.agente = type("IA", (), {"modelo": "m", "acrescentar": lambda self, texto: juntou.append(texto)})()
    app._final("Piko, que horas são?", False)
    assert app.balao.texto.text().startswith("São ") and not juntou and app.ocupado
    assert "“que horas são?” (sem IA, 0,0 s)" in copiar()
    app._final("Piko, entrega amanhã", False)
    assert juntou == ["entrega amanhã"]


def test_fala_com_um_cartao_aberto_nao_cai_no_vazio(app):
    app.ocupado, falou = True, []
    app._falar = falou.append
    app.agente = type("IA", (), {"modelo": "m"})()
    app._perguntar("Abrir o Chrome?", [], "abrir")
    balao = app.balao

    def ate_o_pe(parte):
        return balao.height() - parte.mapTo(balao, parte.rect().topLeft()).y()

    botoes, altura = [ate_o_pe(b) for b in (balao.nao, balao.sim, balao.sempre)], balao.height()
    app._final("Piko, que horas são?", False)
    assert falou[-1].startswith("São ") and balao.recado.text() == falou[-1] and balao.perguntando
    app._final("Piko, abre o Excel", False)
    assert "sim ou não" in falou[-1] and balao.recado.text() == falou[-1] and balao.perguntando
    # O balão cresce para cima. Se os botões subissem, quem ia tocar em “Não” acertaria “Sempre abrir”.
    assert [ate_o_pe(b) for b in (balao.nao, balao.sim, balao.sempre)] == botoes
    assert balao.height() >= altura + balao.recado.height() and ate_o_pe(balao.recado) > ate_o_pe(balao.texto)
    app._final("nossa, que calor", False)  # conversa da sala
    assert len(falou) == 2
    balao.fechar_pergunta()
    balao.mostrar("abre o Chrome", "Abrindo Chrome.")
    assert not balao.recado.isVisibleTo(balao)


def test_a_demora_da_ia_aparece_na_tela(app, monkeypatch):
    """Um minuto calado parece defeito. A tela diz quem está demorando, há quanto tempo e como desistir."""
    import time

    from piko.assistente.compativel import NVIDIA

    app.config.modelo, app.config.url = NVIDIA
    app.ocupado, app.resposta = True, ""
    app.balao.mostrar("exporta o relatório", "Lendo a tela…")
    app.relato.desde = time.monotonic() - 3
    app._vigiar()
    assert app.balao.texto.text() == "Lendo a tela…"
    app.relato.desde = time.monotonic() - 12
    app._vigiar()
    assert app.balao.texto.text() == "A NVIDIA está demorando: 12 s. Para desistir, toque em mim."
    app.relato.desde = 0.0  # respondeu
    app._vigiar()
    assert "demorando" not in app.balao.texto.text()


def test_tocar_para_desistir_solta_na_hora(app, copiar, monkeypatch):
    """Ele dizia “Parando…”, e o pedido seguinte esperava até a IA responder ao anterior."""
    import threading

    from piko.assistente import app as modulo
    from piko.assistente import compativel

    chegou, soltar = threading.Event(), threading.Event()

    def mandar(pedido, prazo):
        chegou.set()
        soltar.wait(5)
        return b"{}"

    monkeypatch.setattr(compativel, "_mandar", mandar)
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="": "k")
    app.config.modelo, app.config.url = compativel.NVIDIA
    mao = type("Mao", (), {"janelas": lambda self: [], "versao": lambda self: "1"})
    app.mao, app.agente, app.ocupado = mao(), None, True
    _pedir_de_verdade(app, "monta um resumo disso")
    assert chegou.wait(5)
    app.tocar()
    assert _ate(lambda: not app.ocupado, 1) and app.balao.texto.text() == "Parei."
    app.ocupado = True
    _pedir_de_verdade(app, "que horas são")
    assert _ate(lambda: not app.ocupado, 1) and "respondeu: São " in copiar()
    assert "a pessoa mandou parar" in copiar()
    soltar.set()


def test_trocar_de_modelo_no_meio_de_um_pedido_vale_quando_ele_acaba(app, monkeypatch):
    """Dizia “Tudo certo com a chave” e continuava no modelo de antes."""
    from piko.assistente import app as modulo

    testou = []
    monkeypatch.setattr(modulo, "ler_chave", lambda conta="": "k")
    monkeypatch.setattr(app, "_testar_chave", lambda: testou.append(app.config.url))
    antes, app.ocupado = app.config.url, True
    app.usar_nvidia()
    assert app.config.url == antes and not testou and "assim que terminar" in app.balao.texto.text()
    app.agente, app.resposta = object(), ""
    app._pedaco("Pronto, exportei.")
    app._respondeu("Pronto, exportei.")
    assert (app.config.modelo, app.config.url) == modulo.NVIDIA and app.agente is None
    assert app.balao.texto.text() == "Pronto, exportei."  # a troca não esconde a resposta
    app.usar_nvidia()
    assert testou == [modulo.NVIDIA[1]]  # sem pedido em andamento, a chave é conferida na hora


# --- aberto pelo aplicativo do Claude ---


@pytest.fixture
def no_claude(app):
    from piko.assistente.app import Assistente

    a = Assistente(cliente=object(), conector=True)
    a.mao = type("Mao", (), {"janelas": lambda self: [], "versao": lambda self: "1"})()
    yield a
    a.vigia.stop()
    a.balao.hide()


def test_cartao_sem_resposta_fecha_e_nao_vira_sim(no_claude, monkeypatch):
    """A rotina roda sem ninguém na frente. Um clique na hora do almoço não pode valer para as 8h."""
    from piko.assistente import app as modulo
    from piko.executor import NaoDeu

    monkeypatch.setattr(modulo, "CARTAO_NO_CLAUDE", 0.25)
    titulos, a = [], no_claude
    a.fecha_pergunta.connect(lambda: titulos.append(a.cartao_aberto))
    with pytest.raises(NaoDeu, match="ninguém respondeu"):
        a.autorizar("Salvar a planilha por cima?", [("Arquivo", "x.xlsx")], "salvar x.xlsx")
    assert titulos == ["Salvar a planilha por cima?"] and a.cartao_aberto == ""
    assert not a.balao.perguntando and a._sim is False
    a.decidir("sim")  # atrasado
    a._decidiu.clear()
    monkeypatch.setattr(a, "_esperar_a_pessoa", lambda prazo=0: a.decidir("sempre") or True)
    assert a.autorizar("Salvar a planilha por cima?", [], "salvar x.xlsx") == "sempre"


def test_so_o_que_o_claude_abre_mostra_todas_as_tarefas(app, no_claude):
    app.mao = no_claude.mao
    assert no_claude._ferramentas().sem_pedido and not app._ferramentas().sem_pedido


def test_sempre_tirado_em_ajustes_volta_a_perguntar_em_todos(app, no_claude):
    no_claude._ferramentas().liberar("salvar R:\\Vendas.xlsx")
    assert "salvar R:\\Vendas.xlsx" in no_claude._ferramentas().liberados
    assert "salvar R:\\Vendas.xlsx" not in app.config.liberados  # este abriu antes
    app.config.reler("liberados")
    livres = next(a.menu() for a in _itens(app._menu()) if a.text() == "Liberados com “sempre”")
    (salvar,) = livres.actions()
    assert salvar.text() == "salvar Vendas.xlsx, com cópia de antes" and salvar.isChecked()
    salvar.trigger()
    assert no_claude._ferramentas().liberados == set()


def test_menu_diz_quem_responde(app, no_claude, monkeypatch):
    """Com o Claude já ligado, o “Modelo” marcado na NVIDIA parecia dizer que ele não estava em uso."""
    from piko.assistente import app as modulo

    com_o_claude = "Usar no aplicativo do Claude, com o meu plano"
    for ligado in (False, True):
        monkeypatch.setattr(modulo, "ligado_ao_claude", lambda sim=ligado: sim)
        (item,) = (a for a in app._menu().actions() if a.text() == com_o_claude)
        assert item.isChecked() is ligado
    monkeypatch.setattr(modulo, "sim_ou_nao", lambda *_: pytest.fail("já está ligado: não há o que confirmar"))
    assert app.ligar_ao_claude() and "quem responde é o Claude" in app.balao.texto.text()
    visiveis = [a.text() for a in no_claude._menu().actions() if a.isVisible()]
    assert "Quem responde aqui é o Claude, com o seu plano" in visiveis
    assert "Modelo" not in visiveis and com_o_claude not in visiveis
    assert "Modelo" in [a.text() for a in app._menu().actions() if a.isVisible()]
