"""O que o Piko pergunta e pede direto ao Windows, para ler menos vezes, esperar menos e não tomar o mouse."""

import json
import time
from types import SimpleNamespace

import pytest
from arvores import arvore, campo, no, texto
from PIL import Image, ImageDraw

from piko import direto
from piko.assistente import ferramentas as modulo
from piko.assistente import mesa
from piko.assistente.ferramentas import Ferramentas
from piko.assistente.mesa import NADA_MUDOU
from piko.mao import ErroMao, Mao
from piko.teclado import PessoaNoComando

MOLDURA = {"x": 0, "y": 0, "width": 800, "height": 600}
ONDE = {"x": 0, "y": 0, "width": 800, "height": 600}


class Windows:
    """Um site no navegador (w-1) e, depois de exportar, o “Salvar como” (w-2) por cima dele. Ler custa tempo, como de
    verdade, e a foto mostra o que está escrito."""

    def __init__(self):
        self.feito, self.leituras = [], []
        self.botoes, self.campos, self.textos = ["Exportar", "Excluir"], {"Cliente": ""}, ["Relatórios"]
        self.salvar_aberto, self.nome, self.sujeira = False, "relatorio", 0
        self.marcados = []  # (segundos, o que fazer): o que a página faz sozinha depois
        self.instalado = False  # em vez de site, um programa
        self.foco = ""

    # --- o que o agent-desktop faz ---

    def janelas(self):
        self.andar()
        programa = "erp.exe" if self.instalado else "chrome.exe"
        base = {"pid": 7, "app_name": programa, "bounds": MOLDURA}
        salvar = {**base, "id": "w-2", "title": "Salvar como", "is_focused": True}
        uma = {**base, "id": "w-1", "title": "Sistema", "is_focused": not self.salvar_aberto}
        return [salvar, uma] if self.salvar_aberto else [uma]

    def arvore(self, janela, prazo_ms=0):
        self.leituras.append(janela)
        time.sleep(1.8 if janela == "w-2" else 0.5)
        self.andar()
        if janela == "w-2":
            dados = arvore(
                campo("Nome:", 100, 300, "@s:nome", self.nome),
                no("button", "Salvar", 500, 400, ref_id="@s:salvar"),
                no("button", "Cancelar", 620, 400, ref_id="@s:cancelar"),
                titulo="Salvar como",
            )
            dados["window"]["id"] = "w-2"
            return dados
        itens = [no("button", b, 100, 100 + 50 * i, ref_id=f"@s:{b}") for i, b in enumerate(self.botoes)]
        for i, (nome, valor) in enumerate(self.campos.items()):
            estados = ["focused"] if nome == self.foco else []
            itens.append(campo(nome, 400, 100 + 50 * i, f"@s:{nome}", valor, states=estados))
        itens += [texto(t, 100, 500 + 20 * i) for i, t in enumerate(self.textos)]
        if self.instalado:
            return arvore(*itens, titulo="Sistema")
        raiz = {"value": "RootWebArea"}
        return arvore(no("document", "Sistema", 0, 60, 800, 540, children=itens, native_id=raiz), titulo="Sistema")

    def clicar(self, ref):
        time.sleep(0.9)
        self.feito.append(("clicar", ref))
        self.ao_clicar(ref.removeprefix("@s:"))

    def clicar_no_ponto(self, x, y, *_):
        self.feito.append(("mouse", x, y))
        self.ao_clicar(self.nome_em(x, y))

    def __getattr__(self, nome):
        return lambda *a, **k: self.feito.append((nome, *a))

    # --- o que se pede direto ao Windows ---

    def foto(self, janela):
        self.andar()
        time.sleep(0.04)
        imagem = Image.new("RGB", (800, 600), "white")
        lapis = ImageDraw.Draw(imagem)
        if janela == "w-2":
            escritos = [(self.nome, 100, 300), ("Salvar", 500, 400)]
        else:
            escritos = [(b, 100, 100 + 50 * i) for i, b in enumerate(self.botoes)]
            escritos += [(v, 400, 100 + 50 * i) for i, v in enumerate(self.campos.values())]
            escritos += [(nome, 300, 100 + 50 * i) for i, nome in enumerate(self.campos)]
            escritos += [(t, 100, 500 + 20 * i) for i, t in enumerate(self.textos)]
        for dito, x, y in escritos:
            if dito:
                lapis.rectangle((x + 4, y + 3, x + 8 + 6 * len(dito), y + 18), fill="navy")
        if self.sujeira:
            lapis.rectangle((600, 10, 600 + self.sujeira, 40), fill="black")
        return imagem, dict(ONDE)

    def nome_em(self, x, y):
        if self.salvar_aberto:
            return "Salvar" if x < 610 else "Cancelar"
        return self.botoes[int(y - 100) // 50] if x < 300 else ""

    def acionar(self, janela, x, y, nome):
        if self.nome_em(x, y) != nome:
            return False
        self.feito.append(("acionar", nome))
        self.ao_clicar(nome)
        return True

    def apertar(self, janela, x, y, nome):
        if not self.instalado and janela == "w-1" or self.nome_em(x, y) != nome:
            return False
        self.feito.append(("apertar", nome))
        self.ao_clicar(nome)
        return True

    def escrever(self, janela, x, y, dito):
        if janela != "w-2":
            return False
        self.feito.append(("escrever direto", dito))
        self.nome = dito
        return True

    # --- o que os programas fazem ---

    def depois_de(self, segundos, fazer):
        self.marcados.append((time.monotonic() + segundos, fazer))

    def andar(self):
        agora = time.monotonic()  # uma vez só: o que vencesse entre duas olhadas no relógio se perderia
        prontos = [f for hora, f in self.marcados if hora <= agora]
        self.marcados = [(hora, f) for hora, f in self.marcados if hora > agora]
        for fazer in prontos:
            fazer()

    def ao_clicar(self, nome):
        if nome == "Exportar":
            self.depois_de(0.3, lambda: setattr(self, "salvar_aberto", True))
        if nome in ("Salvar", "Cancelar"):
            self.salvar_aberto = False


@pytest.fixture
def mesa_nova(tmp_path, monkeypatch, tempo_de_mentira):
    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))

    def montar(respostas=(True,) * 9, quem=Windows, **mais):
        w, cartoes, fila = quem(), [], list(respostas)
        w.__dict__.update(mais)

        def autorizar(titulo, detalhes, sempre=""):
            cartoes.append((titulo, dict(detalhes)))
            decisao = fila.pop(0) if fila else False
            return decisao() if callable(decisao) else decisao

        for nome in ("foto", "acionar", "apertar", "escrever"):
            monkeypatch.setattr(direto, nome, getattr(w, nome))
        monkeypatch.setattr(direto, "do_windows", lambda janela: janela == "w-2")
        monkeypatch.setattr(direto, "escrito", lambda janela, x, y: w.nome if janela == "w-2" else None)
        monkeypatch.setattr(modulo, "NO_WINDOWS", True)
        for onde in (mesa, modulo):
            monkeypatch.setattr(onde, "bloqueada", lambda j: j == "w-1" and w.salvar_aberto)
        monkeypatch.setattr(mesa, "dona", lambda j: "w-1" if j == "w-2" else "")
        monkeypatch.setattr(mesa, "ponto_livre", lambda *_: True)  # no Windows de verdade, estas janelas não existem
        f = Ferramentas(w, autorizar)
        f.pode_ver = lambda: True
        f.novo_pedido("exporta o relatório")
        f.usar("listar_janelas", {})
        f.liberados.add("erp" if w.instalado else "chrome")

        def usar(nome, **dados):
            saida, erro = f.usar(nome, dados)
            return json.loads(saida), erro

        return w, f, usar, cartoes

    return montar


def feitos(w, *nomes):
    return [x for x in w.feito if x[0] in nomes]


# --- a leitura de antes vale enquanto a janela não muda ---


def test_com_a_tela_igual_o_clique_nao_le_de_novo(mesa_nova):
    w, f, usar, _ = mesa_nova()
    usar("ler_tela", janela="j1")
    w.leituras.clear()
    w.ao_clicar = lambda nome: w.textos.append("Exportado")
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert not erro and w.leituras == ["w-1"]  # só a de depois do clique
    assert saida["conteudo_da_tela"]["textos_novos"] == ["Exportado"]


@pytest.mark.parametrize("como", ["a tela mudou", "o botão não estava lá"])
def test_com_a_tela_diferente_ou_sem_o_botao_le_de_novo(mesa_nova, como):
    w, f, usar, _ = mesa_nova()
    if como == "o botão não estava lá":  # a primeira leitura do Chrome às vezes vem sem os botões
        w.botoes = []
        usar("ler_tela", janela="j1")
        w.botoes = ["Exportar"]
        w.foto = lambda janela: (Image.new("RGB", (800, 600), "white"), dict(ONDE))
    else:
        usar("ler_tela", janela="j1")
        w.sujeira = 40
    w.leituras.clear()
    w.ao_clicar = lambda nome: w.textos.append("Exportado")
    assert not usar("clicar", janela="j1", botao="Exportar")[1] and len(w.leituras) == 2


def test_sem_foto_e_como_era_antes(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova()
    monkeypatch.setattr(direto, "foto", lambda janela: None)
    usar("ler_tela", janela="j1")
    w.leituras.clear()
    w.ao_clicar = lambda nome: w.textos.append("Exportado")
    assert not usar("clicar", janela="j1", botao="Exportar")[1] and len(w.leituras) == 2


def test_janela_que_se_le_num_instante_nao_guarda_foto(mesa_nova):
    w, f, usar, _ = mesa_nova()
    w.arvore = lambda janela, prazo_ms=0: arvore(no("button", "Sair", 0, 0, ref_id="@s:sair"), titulo="Sistema")
    usar("ler_tela", janela="j1")
    assert not f.guardadas


# --- clicar sem o mouse ---


def test_no_site_o_clique_vai_pela_pagina(mesa_nova):
    w, f, usar, _ = mesa_nova()
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert not erro and feitos(w, "acionar") == [("acionar", "Exportar")] and not feitos(w, "clicar", "mouse")
    assert not feitos(w, "trazer_para_frente")  # ela pode estar em outra janela
    assert saida["janela_nova"]["conteudo_da_tela"]["campos"][0]["valor"] == "relatorio"
    assert w.leituras.count("w-2") == 1  # dois segundos cada uma


def test_se_ali_nao_esta_o_botao_vai_como_antes(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova()
    monkeypatch.setattr(direto, "acionar", lambda *a: False)
    assert not usar("clicar", janela="j1", botao="Exportar")[1] and feitos(w, "clicar") == [("clicar", "@s:Exportar")]


def test_clique_sem_resposta_nao_e_repetido(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova()

    def calado(*_):
        raise direto.SemResposta

    monkeypatch.setattr(direto, "acionar", calado)
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert not erro and "demorou a responder" in saida["aviso"] and not feitos(w, "clicar", "mouse")


def test_o_botao_que_ignora_esse_clique_vai_pelo_mouse_da_outra_vez(mesa_nova):
    """Há menu de site que só abre com o mouse de verdade. Repetir do mesmo jeito daria no mesmo."""
    w, f, usar, _ = mesa_nova()
    w.ao_clicar = lambda nome: None
    assert usar("clicar", janela="j1", botao="Exportar")[0]["aviso"] == NADA_MUDOU and not feitos(w, "mouse")
    usar("clicar", janela="j1", botao="Exportar")
    assert len(feitos(w, "acionar")) == 1 and len(feitos(w, "mouse")) == 1


def test_programa_instalado_aperta_o_botao_sem_mouse_nem_frente(mesa_nova):
    w, f, usar, _ = mesa_nova(instalado=True)
    w.ao_clicar = lambda nome: w.textos.append("Exportado")
    assert not usar("clicar", janela="j1", botao="Exportar")[1]
    assert feitos(w, "apertar") == [("apertar", "Exportar")]
    assert not feitos(w, "mouse", "clicar", "trazer_para_frente")


def test_programa_que_desenha_o_botao_continua_no_mouse(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova(instalado=True)
    monkeypatch.setattr(direto, "apertar", lambda *a: False)
    assert not usar("clicar", janela="j1", botao="Exportar")[1] and len(feitos(w, "mouse")) == 1


@pytest.mark.parametrize("instalado", [False, True])
def test_excluir_continua_pedindo_o_cartao(mesa_nova, instalado):
    w, f, usar, cartoes = mesa_nova([False], instalado=instalado)
    saida, erro = usar("clicar", janela="j1", botao="Excluir")
    assert erro and "não autorizou" in saida["erro"] and cartoes[0][0].startswith("Clicar em “Excluir”")
    assert not feitos(w, "acionar", "apertar", "clicar", "mouse")


def test_no_ponto_vale_o_nome_que_a_pagina_diz_agora(mesa_nova, monkeypatch):
    """A leitura guardada diz Exportar. Se a página diz que ali agora é Excluir, abre o cartão."""
    w, f, usar, cartoes = mesa_nova([False])
    monkeypatch.setattr(direto, "nomes_no_ponto", lambda janela, x, y: ["", "Excluir"])
    usar("ler_tela", janela="j1")
    usar("olhar", janela="j1")
    saida, erro = usar("clicar_em", janela="j1", x=120, y=110, descricao="botão Exportar", tipo="simples")
    assert erro and cartoes[0][0].startswith("Clicar em “Excluir”") and not feitos(w, "mouse")


# --- “Salvar como” ---


def abrir_salvar(usar, w):
    assert "janela_nova" in usar("clicar", janela="j1", botao="Exportar")[0]
    w.leituras.clear()


def test_salvar_como_escreve_e_salva_sem_ler_de_novo(mesa_nova):
    """Cada leitura dela leva dois segundos, e eram cinco para dar o nome e salvar."""
    w, f, usar, cartoes = mesa_nova()
    abrir_salvar(usar, w)
    comeco = time.monotonic()
    saida, erro = usar("preencher", janela="j2", campos=[{"campo": "c1", "valor": "vendas"}])
    assert not erro and saida["campos"] == [{"nome": "Nome", "conferido": True, "ficou": "vendas", "motivo": ""}]
    saida, erro = usar("clicar", janela="j2", botao="Salvar")
    assert not erro and saida["janela_fechou"] and cartoes[-1][1] == {"Nome": "vendas"}
    assert not w.leituras and feitos(w, "apertar") == [("apertar", "Salvar")]
    assert time.monotonic() - comeco < 1.5


def test_se_mais_alguma_coisa_mudou_ao_escrever_le_de_novo(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova()
    abrir_salvar(usar, w)
    normal = w.escrever
    monkeypatch.setattr(direto, "escrever", lambda *a: normal(*a) and not setattr(w, "sujeira", 60))
    saida, erro = usar("preencher", janela="j2", campos=[{"campo": "c1", "valor": "vendas"}])
    assert not erro and saida["campos"][0]["conferido"] and w.leituras == ["w-2"]


def test_se_o_nome_mudou_com_o_cartao_aberto_nao_salva(mesa_nova):
    """A foto pode ser a mesma: um nome comprido só mostra o começo. Quem diz o que está escrito é o campo."""
    w, f, usar, cartoes = mesa_nova()
    abrir_salvar(usar, w)
    igual = w.foto("w-2")

    def troca():
        w.nome = "contrato de outra pessoa"
        return True

    direto.foto = lambda janela: igual  # o monkeypatch da fixture desfaz
    f.perguntar_a_pessoa = lambda titulo, detalhes, sempre="": troca()
    saida, erro = usar("clicar", janela="j2", botao="Salvar")
    assert erro and "mudaram depois da autorização" in saida["erro"] and not feitos(w, "apertar", "mouse", "clicar")


def test_num_site_a_releitura_depois_do_cartao_continua(mesa_nova):
    w, f, usar, cartoes = mesa_nova([lambda: w.campos.update(Cliente="outro") or True])
    igual = w.foto("w-1")
    usar("ler_tela", janela="j1")
    direto.foto = lambda janela: igual  # nem com a foto igual: num site, há campo fora da vista
    saida, erro = usar("clicar", janela="j1", botao="Excluir")
    assert erro and "mudaram depois da autorização" in saida["erro"] and not feitos(w, "acionar", "clicar", "mouse")


# --- esperar o tempo certo ---


def test_espera_a_pagina_chegar_inteira(mesa_nova):
    """Primeiro ela mostra que está carregando. A leitura desse instante levava a IA a perguntar de novo."""
    w, f, usar, _ = mesa_nova()

    def responde(_):
        w.depois_de(0.2, lambda: w.textos.append("Carregando"))
        w.depois_de(0.6, lambda: setattr(w, "textos", ["Vendas de dezembro", "Total 1.200"]))

    w.ao_clicar = responde
    comeco = time.monotonic()
    saida = usar("clicar", janela="j1", botao="Exportar")[0]
    assert saida["conteudo_da_tela"]["textos_novos"] == ["Vendas de dezembro", "Total 1.200"]
    assert time.monotonic() - comeco < 3  # com a leitura de antes, porque era a primeira, e a de depois


def test_pagina_que_nao_para_de_mexer_nao_prende(mesa_nova):
    w, f, usar, _ = mesa_nova()

    def video(janela):
        w.sujeira = 40 + int(time.monotonic() * 10) % 7 * 20
        return Windows.foto(w, janela)

    direto.foto = video
    w.ao_clicar = lambda nome: w.textos.append("Pronto")
    comeco = time.monotonic()
    assert usar("clicar", janela="j1", botao="Exportar")[0]["conteudo_da_tela"]["textos_novos"] == ["Pronto"]
    assert time.monotonic() - comeco < 5


def test_logo_depois_de_agir_espera_o_botao_chegar(mesa_nova):
    w, f, usar, _ = mesa_nova()
    w.ao_clicar = lambda nome: w.textos.append("Aguarde")
    usar("clicar", janela="j1", botao="Exportar")
    w.depois_de(2, lambda: w.botoes.append("Baixar"))
    assert not usar("clicar", janela="j1", botao="Baixar")[1] and feitos(w, "acionar")[-1] == ("acionar", "Baixar")


# --- o programa que trava calculando ---


@pytest.fixture
def ocupado(mesa_nova, monkeypatch):
    """(w, f, usar, travar). Travado, o programa não responde ao Windows, e nada dele pode ser lido."""
    w, f, usar, _ = mesa_nova(instalado=True)
    livre, ler = [0.0], w.arvore

    def travar(segundos):
        livre[0] = time.monotonic() + segundos

    def atender(janela, no_maximo=1500):
        time.sleep(max(0, min(no_maximo / 1000, livre[0] - time.monotonic())))
        return time.monotonic() >= livre[0]

    def arvore_dele(janela, prazo_ms=0):
        if time.monotonic() < livre[0]:
            raise ErroMao("APP_UNRESPONSIVE", "The window's thread is not dispatching messages")
        return ler(janela)

    w.arvore = arvore_dele
    monkeypatch.setattr(mesa, "esperar_atender", atender)
    return w, f, usar, travar


def test_espera_o_programa_ocupado_voltar(ocupado):
    """O sistema leva doze segundos somando. A resposta do clique já traz o que ele mostrou no fim."""
    w, f, usar, travar = ocupado

    def soma(_):
        travar(12)
        w.depois_de(12, lambda: w.textos.append("Total 1.200"))

    w.ao_clicar = soma
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert not erro and saida["conteudo_da_tela"]["textos_novos"] == ["Total 1.200"]
    travar(5)
    assert not usar("ler_tela", janela="j1")[1]


def test_programa_que_nao_volta_vira_aviso_e_nada_se_repete(ocupado):
    w, f, usar, travar = ocupado
    w.ao_clicar = lambda _: travar(300)
    comeco = time.monotonic()
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert not erro and "ocupado" in saida["aviso"] and len(feitos(w, "apertar", "mouse", "clicar")) == 1
    assert time.monotonic() - comeco < 40  # o aplicativo do Claude não espera mais que isso
    saida, erro = usar("ler_tela", janela="j1")
    assert erro and "Não repita o que já fez" in saida["erro"]
    f.parou = lambda: True  # a pessoa mandou parar
    comeco = time.monotonic()
    assert usar("ler_tela", janela="j1")[1] and time.monotonic() - comeco < 3


# --- o erro já leva o que a IA ia pedir ---


def test_botao_que_nao_existe_ja_volta_com_a_tela_se_ela_mudou(mesa_nova):
    w, f, usar, _ = mesa_nova()
    usar("ler_tela", janela="j1")
    saida, erro = usar("clicar", janela="j1", botao="Imprimir")
    assert erro and "tela" not in saida  # a IA já tem esta
    w.botoes = ["Exportar em Excel"]
    saida, erro = usar("clicar", janela="j1", botao="Exportar")
    assert erro and saida["tela"]["conteudo_da_tela"]["botoes"] == ["Exportar em Excel"]


def test_campo_de_uma_leitura_velha_volta_com_a_tela_nova(mesa_nova):
    w, f, usar, _ = mesa_nova()
    usar("ler_tela", janela="j1")
    w.campos = {"Fornecedor": "", "Cliente": ""}
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "c1", "valor": "Maria"}])
    assert erro and "mudou desde a última leitura" in saida["erro"] and not feitos(w, "focar", "escrever")
    assert [c["nome"] for c in saida["tela"]["conteudo_da_tela"]["campos"]] == ["Fornecedor", "Cliente"]


@pytest.fixture
def site_ocupado(mesa_nova, monkeypatch):
    """As teclas esperam numa fila, e o navegador trata uma a cada 0,1 s. O cursor, pedido por fora, passa na frente."""
    w, f, usar, cartoes = mesa_nova(campos={"Cliente": "", "Cidade": "Santos", "Pedido": ""})
    fila, tocados, w.cartoes = [], [], cartoes

    def na_fila(faz):
        fila.append(faz)
        w.depois_de(0.1 * len(fila), lambda: fila.pop(0)())

    def escrever(letra):
        nome = tocados[-1]
        w.campos[nome] = letra if nome in tudo else w.campos[nome] + letra
        tudo.discard(nome)

    def chegou(janela, x, y, dito, era):
        while w.campos[tocados[-1]] != dito and espera:
            time.sleep(0.01)
            w.andar()

    tudo, espera = set(), [True]
    w.teclas = lambda tecla, *_, **__: na_fila(lambda: tudo.add(tocados[-1]))
    for onde in (modulo, mesa):
        monkeypatch.setattr(onde, "digitar", lambda dito, *_: [na_fila(lambda x=x: escrever(x)) for x in dito])
    monkeypatch.setattr(direto, "focar", lambda janela, x, y, nome, caixa: not tocados.append(nome))
    monkeypatch.setattr(direto, "chegou", chegou)
    return w, usar, tocados, espera


def test_o_fim_do_nome_nao_cai_no_campo_seguinte(site_ocupado):
    w, usar, tocados, _ = site_ocupado
    campos = [{"campo": n, "valor": v} for n, v in (("Cliente", "Mercado São João"), ("Cidade", "Bauru"))]
    saida, erro = usar("preencher", janela="j1", campos=campos)
    assert not erro and all(c["conferido"] for c in saida["campos"])
    assert w.campos == {"Cliente": "Mercado São João", "Cidade": "Bauru", "Pedido": ""} and len(tocados) == 2


def test_o_cartao_mostra_a_mensagem_inteira(site_ocupado, monkeypatch):
    w, usar, tocados, _ = site_ocupado
    w.foco, teclas = "Pedido", []
    tocados.append("Pedido")
    monkeypatch.setattr(mesa, "tecla", lambda nome, pid: teclas.append(nome))
    assert not usar("digitar", janela="j1", texto="Oi, Ana! Amanhã às 9h", enter=True)[1] and teclas == ["enter"]
    assert w.cartoes[-1][1]["Pedido"] == "Oi, Ana! Amanhã às 9h" and "Texto digitado" not in w.cartoes[-1][1]


def test_letra_que_se_perdeu_e_digitada_de_novo(site_ocupado, monkeypatch):
    w, usar, tocados, _ = site_ocupado
    corta = [3]  # só da primeira vez
    digitar = modulo.digitar
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: digitar(dito[: corta.pop() if corta else None], pid))
    monkeypatch.setattr(direto, "chegou", lambda *_: time.sleep(3) or w.andar())
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Cliente", "valor": "Mercado"}])
    assert not erro and saida["campos"][0]["conferido"] and tocados == ["Cliente", "Cliente"]


def test_o_que_o_site_trocou_nao_e_digitado_de_novo(site_ocupado, monkeypatch):
    w, usar, tocados, _ = site_ocupado
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: w.campos.update(Cliente="Padaria Central"))
    monkeypatch.setattr(direto, "chegou", lambda *_: False)
    saida, _ = usar("preencher", janela="j1", campos=[{"campo": "Cliente", "valor": "Mercado"}])
    assert not saida["campos"][0]["conferido"] and tocados == ["Cliente"]


@pytest.mark.parametrize(("texto", "era", "tem", "espera"), [
    ("Mercado São João", "", "", 1),  # nenhuma letra chegou ainda
    ("Mercado São João", "", "Mer", 1),
    ("Mercado São João", "Mercado São João Ltda", "Mercado São João Ltda", 1),  # ainda é o de antes
    ("Mercado São João", "", "Mercado São João", 0),
    ("mercado", "", "MERCADO", 0),
    ("25122026", "", "25/12/2026", 0),
    ("tudo bem?", "Oi, ", "Oi, tudo bem?", 0),  # digitado no fim do que já havia
    ("Merc", "", "Mercado São João", 0),  # o site completou
    ("31/12/26", "", "31/12/2026", 0.3),  # e aqui trocou: não vem mais nada
    ("👍", "", "👍", 0),
])  # fmt: skip
def test_quanto_vale_esperar_pelas_letras(texto, era, tem, espera):
    assert direto.paciencia(texto, era, tem) == espera


class Comprida(Windows):
    """Um formulário maior que a tela. Para ver um campo a página rola, aos poucos, e tudo sai do lugar."""

    def __init__(self):
        super().__init__()
        self.campos = {f"Campo {n}": "" for n in range(1, 9)}
        self.rolou, self.passos, self.cursor, self.lidos = 0, [], "", {}
        self.demora = 0  # quantas olhadas até a página começar a rolar

    def alto(self, nome):
        return 100 + 260 * [*self.campos, "Salvar"].index(nome) - self.rolou

    def a_vista(self, nome):
        return 60 <= self.alto(nome) < 580

    def rolar_ate(self, nome):
        falta = self.alto(nome) - 300
        self.passos = [self.rolou + falta * parte for parte in (*[0] * self.demora, 0.5, 0.85, 0.95, 1)]

    def andar(self):
        super().andar()
        self.rolou = self.passos.pop(0) if self.passos else self.rolou

    def arvore(self, janela, prazo_ms=0):
        self.leituras.append(janela)
        time.sleep(0.06)
        self.andar()
        ref = f"@s{len(self.leituras)}:"
        self.lidos |= {f"{ref}{nome}": self.alto(nome) for nome in (*self.campos, "Salvar")}
        itens = [no("button", "Salvar", 400, self.alto("Salvar"), ref_id=f"{ref}Salvar")]
        for nome, valor in self.campos.items():
            estados = [] if self.a_vista(nome) else ["offscreen"]
            itens.append(campo(nome, 400, self.alto(nome), f"{ref}{nome}", valor, states=estados))
        raiz = {"value": "RootWebArea"}
        return arvore(no("document", "Sistema", 0, 60, 800, 540, children=itens, native_id=raiz), titulo="Sistema")

    def foto(self, janela):
        time.sleep(0.04)
        return Image.effect_noise((800, 600), 90).convert("RGB"), dict(ONDE)  # sempre diferente da de antes

    def mostrar(self, ref):
        self.andar()
        nome = ref.partition(":")[2]
        if self.lidos[ref] != self.alto(nome):
            return False  # saiu do lugar em que foi lido, e já pode ser outro
        if not self.a_vista(nome):  # senão, o navegador não rola
            self.rolar_ate(nome)
        return True

    def nome_em(self, x, y):
        self.andar()
        ali = [n for n in (*self.campos, "Salvar") if self.a_vista(n) and 0 <= y - self.alto(n) < 24]
        return ali[0] if ali and 400 <= x < 600 else ""

    def focar_no_ponto(self, janela, x, y, nome, caixa):
        self.cursor = self.nome_em(x, y)
        self.passos = self.passos or [self.rolou + 30]  # muito site ajeita a página quando o cursor entra num campo
        return self.cursor == nome

    def focar(self, ref):
        self.cursor = ref.partition(":")[2]
        self.rolar_ate(self.cursor)
        self.feito.append(("focar", self.cursor))


def test_no_formulario_comprido_cada_valor_cai_no_campo_dele(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova(quem=Comprida)
    monkeypatch.setattr(direto, "focar", w.focar_no_ponto)
    monkeypatch.setattr(direto, "esta_la", lambda janela, x, y, caixa: bool(w.nome_em(x, y)))
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: w.campos.update({w.cursor: dito}))
    certos = {f"Campo {n}": f"valor {n}" for n in (1, 7, 2, 8, 4, 5)}
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": n, "valor": v} for n, v in certos.items()])
    assert not erro and all(c["conferido"] for c in saida["campos"]), saida
    assert {n: v for n, v in w.campos.items() if v} == certos
    w.rolou = 0
    assert not usar("clicar", janela="j1", botao="Salvar")[1]
    assert ("acionar", "Salvar") in w.feito and not feitos(w, "focar", "clicar", "mouse")  # nada pelo caminho lento


class ComBarras(Comprida):
    """A mesma página, só com listas que o site desenha, e com uma barra parada no topo e outra no rodapé, por cima do
    que rola."""

    OPCOES = ("Compras", "Estoque", "Financeiro")

    def __init__(self):
        super().__init__()
        self.aberta, self.toques, self.presa, self.andando = "", 0, False, 0

    def coisas(self):
        """(nome, papel, caixa) de tudo, do que está por cima para o que está por baixo."""
        yield "Sair", "button", (0, 60, 800, 60)
        yield "Cancelar", "button", (0, 540, 800, 60)
        for i, nome in enumerate(self.OPCOES if self.aberta else ()):
            yield nome, "option", (400, self.alto(self.aberta) + 24 + 30 * i, 200, 30)
        for nome in self.campos:
            yield nome, "combobox", (400, self.alto(nome), 200, 24)

    def no_ponto(self, x, y):
        self.andar()
        dentro = ((n, p, c) for n, p, c in self.coisas() if c[0] <= x < c[0] + c[2] and c[1] <= y < c[1] + c[3])
        return next(dentro, ("", "", ())) if 60 <= y < 600 else ("", "", ())

    def arvore(self, janela, prazo_ms=0):
        self.leituras.append(janela)
        time.sleep(0.06)
        self.andar()
        ref, itens, opcoes = f"@s{len(self.leituras)}:", [], []
        for nome, papel, caixa in self.coisas():
            self.lidos[ref + nome] = caixa[1]
            mais = {"value": self.campos[nome]} if self.campos.get(nome) else {}
            estados = [] if 60 <= caixa[1] < 600 else ["offscreen"]
            estados += ["expanded"] if nome == self.aberta else []
            (opcoes if papel == "option" else itens).append(
                no(papel, nome, *caixa, ref_id=ref + nome, states=estados, **mais)
            )
        itens += [no("listbox", "", 400, 0, 200, 90, children=opcoes)] if opcoes else []
        raiz = {"value": "RootWebArea"}
        return arvore(no("document", "Sistema", 0, 60, 800, 540, children=itens, native_id=raiz), titulo="Sistema")

    def rolar_ate(self, nome):
        if not self.presa:
            super().rolar_ate(nome)

    def clicar_no_ponto(self, x, y, *_):
        nome, papel, _ = self.no_ponto(x, y)
        self.toques += papel == "button"
        self.andando += bool(self.passos)
        if papel == "option":
            self.campos[self.aberta] = nome
        self.aberta = nome if papel == "combobox" else ""

    def teclas(self, teclas, *_, **__):
        if teclas == "down" and self.cursor:
            self.aberta = self.cursor


@pytest.fixture
def com_barras(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova(quem=ComBarras)
    respondeu = []  # o ponto que a página já olhou

    def esta_la(janela, x, y, caixa):
        respondeu[:] = [(x, y)]
        return w.no_ponto(x, y)[2] == caixa

    def opcao_no_ponto(x, y):
        """Antes de a página olhar, o navegador dá um palpite: não sabe que a barra fixa está por cima da lista."""
        w.andar()
        nas = [n for n, p, c in w.coisas() if p == "option" and c[0] <= x < c[0] + c[2] and c[1] <= y < c[1] + c[3]]
        return "" if (x, y) in respondeu and w.no_ponto(x, y)[1] != "option" else "".join(nas)

    monkeypatch.setattr(direto, "esta_la", esta_la)
    monkeypatch.setattr(direto, "nomes_no_ponto", lambda janela, x, y: [n for n in w.no_ponto(x, y)[:1] if n])
    monkeypatch.setattr(direto, "focar", lambda janela, x, y, nome, caixa: False)
    monkeypatch.setattr(modulo, "opcao_no_ponto", opcao_no_ponto)
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: None)
    return w, f, usar


@pytest.mark.parametrize("altura", [70, 90, 300, 440, 500, 560, 590])
@pytest.mark.parametrize(("presa", "demora"), [(False, 0), (False, 8), (True, 0)])
def test_a_lista_perto_da_barra_fixa_abre_e_o_clique_nunca_cai_na_barra(com_barras, altura, presa, demora):
    w, _, usar = com_barras
    w.rolou, w.presa = w.alto("Campo 4") - altura, presa  # presa: a página não tem mais para onde rolar
    w.demora = demora  # ocupado, o navegador ainda mostra a página parada
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Campo 4", "valor": "Estoque"}])
    assert not erro and not w.toques and not w.andando
    if not presa:
        assert saida["campos"][0]["conferido"] and w.campos["Campo 4"] == "Estoque", saida


def test_o_clique_que_a_lista_nao_recebeu_vai_de_novo(com_barras):
    w, _, usar = com_barras
    w.surda, original = 9, w.clicar_no_ponto

    def clicar_no_ponto(x, y, *_):
        if w.no_ponto(x, y)[1] == "option" and w.surda:
            w.surda, w.aberta = w.surda - 1, ""  # a lista fecha, e o site fica com o que já estava escolhido
        else:
            original(x, y)

    w.clicar_no_ponto = clicar_no_ponto
    saida, _ = usar("preencher", janela="j1", campos=[{"campo": "Campo 2", "valor": "Compras"}])
    assert not saida["campos"][0]["conferido"] and w.surda == 8  # pode ser das que aceitam várias opções
    w.surda, w.campos["Campo 2"] = 1, "Compras"
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Campo 2", "valor": "Estoque"}])
    assert not erro and saida["campos"][0]["conferido"] and w.campos["Campo 2"] == "Estoque" and not w.surda, saida
    w.surda = 9  # se não vai mesmo, avisa
    saida, _ = usar("preencher", janela="j1", campos=[{"campo": "Campo 2", "valor": "Financeiro"}])
    assert not saida["campos"][0]["conferido"] and saida["campos"][0]["ficou"] == "Estoque" and w.surda == 7


@pytest.mark.parametrize("demora", [0, 0.9])
def test_espera_o_navegador_contar_o_que_mudou(mesa_nova, monkeypatch, demora):
    """Aconteceu no Firefox, com o computador ocupado: o site já tinha o valor, e o Piko dizia que não."""
    w, _, usar, _ = mesa_nova(campos={"Cliente": "Ana", "Cidade": "Santos"})
    ditos = []
    monkeypatch.setattr(direto, "focar", lambda *_: True)
    monkeypatch.setattr(direto, "chegou", lambda *_: True)
    por = lambda dito: lambda: w.campos.update(Cliente=dito)  # noqa: E731
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: ditos.append(dito) or w.depois_de(demora, por(dito)))
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Cliente", "valor": "Bruno"}])
    assert not erro and saida["campos"][0]["conferido"] and ditos == ["Bruno"], saida


class ComData(Windows):
    """O campo de data e hora que o próprio navegador desenha: um pedaço para cada número, e o cursor passa sozinho para
    o seguinte. As teclas esperam numa fila, e pôr o cursor noutro lugar passa na frente delas."""

    CABE = {"Month": 12, "Day": 31, "Year": 275760, "Hours": 12, "Minutes": 59, "AM/PM": 0}

    def __init__(self):
        super().__init__()
        self.tem = {"Month": "01", "Day": "31", "Year": "2026", "Hours": "11", "Minutes": "30", "AM/PM": "AM"}
        self.cursor, self.junto, self.fila, self.calendario = "", "", [], False
        self.escondida, self.vale = False, 1  # a data metade para fora: ao entrar nela, a página rola

    def arvore(self, janela, prazo_ms=0):
        self.leituras.append(janela)
        self.andar()
        papel = lambda nome: "textfield" if nome == "AM/PM" else "incrementor"  # noqa: E731
        ref = f"@s{len(self.leituras)}:"
        dentro = [
            campo(nome, 400 + 40 * i, 100, ref + nome, valor or "--", 30, papel=papel(nome))
            for i, (nome, valor) in enumerate(self.tem.items())
        ]
        dentro.append(no("menubutton", "Calendar", 660, 100, 20, ref_id="@s:c"))
        entrega = no("group", "Entrega", 400, 100, 300, ref_id="@s:Entrega", children=dentro)
        raiz = {"value": "RootWebArea"}
        return arvore(no("document", "Sistema", 0, 60, 800, 540, children=[entrega], native_id=raiz), titulo="Sistema")

    def focar_ja(self, ref):
        leitura, _, nome = ref.removeprefix("@s").partition(":")
        if int(leitura) < self.vale:
            return False
        self.cursor, self.junto = nome, ""
        if self.escondida:
            self.escondida, self.vale = False, len(self.leituras) + 1
        return True

    def focar(self, ref):
        if not self.focar_ja(ref):
            self.feito.append(("focar", ref))  # pelo caminho lento

    def na_fila(self, tecla):
        self.fila.append(tecla)
        self.depois_de(0.1 * len(self.fila), lambda: self.tecla(self.fila.pop(0)))

    def digitar(self, dito, pid):
        for letra in dito:
            self.na_fila(letra)

    def teclas(self, teclas, *_, **__):
        self.na_fila(teclas)

    def tecla(self, tecla):
        self.calendario |= tecla == " "
        nome, cabe = self.cursor, self.CABE[self.cursor]
        if tecla == "delete":
            self.tem[nome] = ""
        elif nome == "AM/PM":
            self.tem[nome] = {"a": "AM", "p": "PM"}.get(tecla, self.tem[nome])
        elif tecla.isdecimal() and not self.calendario:
            self.junto += tecla
            self.tem[nome] = self.junto.zfill(4 if nome == "Year" else 2)
            if int(self.junto) * 10 > cabe or len(self.junto) == len(str(cabe)):
                seguintes = [*self.tem, nome]
                self.cursor, self.junto = seguintes[seguintes.index(nome) + 1], ""

    def chegou(self, ref, dito):
        limite = time.monotonic() + 1
        while self.tem[ref.partition(":")[2]].lower() != dito and time.monotonic() < limite:
            time.sleep(0.01)
            self.andar()


@pytest.mark.parametrize(
    ("valor", "fica"),
    [
        ("24/12/2026 14:30", ["12", "24", "2026", "02", "30", "PM"]),
        ("05/01/2027 às 0h", ["01", "05", "2027", "12", "00", "AM"]),
        ("31/01/2026 11:30", ["01", "31", "2026", "11", "30", "AM"]),  # já estava assim
        ("", [""] * 6),
    ],
)
@pytest.mark.parametrize("escondida", [False, True])
def test_na_data_do_navegador_cada_numero_cai_no_pedaco_dele(mesa_nova, monkeypatch, valor, fica, escondida):
    w, f, usar, _ = mesa_nova(quem=ComData, escondida=escondida)
    monkeypatch.setattr(modulo, "digitar", w.digitar)
    saida, erro = usar("ler_tela", janela="j1")
    [entrega] = saida["conteudo_da_tela"]["campos"]
    assert entrega == {
        "id": "c1", "nome": "Entrega", "tipo": "texto", "valor": "31/01/2026 11:30", "formato": "dd/mm/aaaa hh:mm",
    }  # fmt: skip
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Entrega", "valor": valor}])
    assert not erro and saida["campos"][0]["conferido"], saida
    assert list(w.tem.values()) == fica and not w.fila and not feitos(w, "focar")


def test_numero_da_data_que_se_perdeu_e_digitado_de_novo(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova(quem=ComData)
    ditos = []
    monkeypatch.setattr(
        modulo, "digitar", lambda dito, pid: ditos.append(dito) or len(ditos) != 2 and w.digitar(dito, pid)
    )
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Entrega", "valor": "24/12/2026 11:45"}])
    assert not erro and saida["campos"][0]["conferido"], saida
    assert ditos == ["45", "24", "12", "24"] and list(w.tem.values()) == ["12", "24", "2026", "11", "45", "AM"]


def test_data_errada_no_campo_do_navegador_nao_escreve_nada(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova(quem=ComData)
    monkeypatch.setattr(modulo, "digitar", w.digitar)
    antes = dict(w.tem)
    for valor in ("31/02/2026 10:00", "24/12/2026", "logo"):
        saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Entrega", "valor": valor}])
        assert erro and "não escrevi nada" in saida["erro"]
    assert w.tem == antes and not w.cursor


@pytest.mark.parametrize(("era", "digitados"), [("1.5", ["1012,5", "1012.5"]), ("10125", ["1012,5"])])
def test_navegador_em_ingles_joga_a_virgula_fora(mesa_nova, monkeypatch, era, digitados):
    """E 12,5 virava 125. O ponto de milhar também não entra: o campo o mostra, e o site não recebe nada."""

    class EmIngles(Windows):
        def arvore(self, janela, prazo_ms=0):
            dados = super().arvore(janela)
            dados["tree"]["children"][0]["children"][-2]["role"] = "incrementor"
            return dados

    w, f, usar, _ = mesa_nova(quem=EmIngles, campos={"Desconto": era})
    ditos = []
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: ditos.append(dito))
    w.arvore, ler = (
        lambda *a, **k: (w.campos.update(Desconto=[era, *ditos][-1].replace(",", "")), ler(*a, **k))[1],
        w.arvore,
    )
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Desconto", "valor": "1.012,5"}])
    assert ditos == digitados and saida["campos"][0]["conferido"] == (
        len(digitados) == 2
    )  # na dúvida, conta que não deu


def test_preenche_pelo_nome_sem_ter_lido(mesa_nova, monkeypatch):
    w, f, usar, _ = mesa_nova()
    monkeypatch.setattr(direto, "focar", lambda *a: False)
    monkeypatch.setattr(modulo, "digitar", lambda dito, pid: w.campos.update(Cliente=dito))
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Cliente", "valor": "Maria"}])
    assert not erro and saida["campos"][0]["conferido"]
    saida, erro = usar("preencher", janela="j1", campos=[{"campo": "Fornecedor", "valor": "x"}])
    assert erro and "Fornecedor: não existe" in saida["erro"]


# --- a pessoa mexeu ---


@pytest.mark.parametrize(("nome", "dados", "sozinho"), [
    ("clicar", {"botao": "Exportar"}, True),
    ("digitar", {"texto": "oi", "enter": False}, False),  # vai para onde o cursor está, e ela pode tê-lo levado
])  # fmt: skip
def test_se_a_pessoa_mexeu_so_repete_sozinho_quem_confere_a_tela(mesa_nova, monkeypatch, nome, dados, sozinho):
    w, f, usar, _ = mesa_nova(instalado=True, foco="Cliente")
    monkeypatch.setattr(mesa, "digitar", lambda *a: w.feito.append(("digitar", a[0])))
    vezes = []

    def esperar():
        vezes.append(1)
        if len(vezes) == 1:
            raise PessoaNoComando

    f.vez = SimpleNamespace(esperar=esperar, terminei=lambda: None)
    saida, erro = usar(nome, janela="j1", **dados)
    assert erro is not sozinho and bool(feitos(w, "apertar", "digitar")) is sozinho


def test_o_que_parou_no_meio_nao_se_repete(mesa_nova):
    w, f, usar, _ = mesa_nova()
    vezes = []

    def parou(*_, **__):
        vezes.append(1)
        raise PessoaNoComando("outra janela passou para a frente", no_meio=True)

    f._clicar = parou
    assert usar("clicar", janela="j1", botao="Exportar")[1] and len(vezes) == 1


# --- o agent-desktop só é chamado quando precisa ---


def test_a_lista_de_janelas_vem_direto_do_windows(monkeypatch):
    mao, pedidas = Mao("nada"), []
    mao.chamar = lambda *a, **k: pedidas.append(a) or None
    monkeypatch.setattr("piko.direto.janelas", lambda: [{"id": "w-1"}])
    assert mao.janelas() == [{"id": "w-1"}] and not pedidas
    monkeypatch.setattr("piko.direto.janelas", lambda: [])
    assert mao.janelas() == [] and not pedidas
    monkeypatch.setattr("piko.direto.janelas", lambda: None)  # fora do Windows
    assert mao.janelas() == [] and pedidas == [("list-windows",)]


def test_tecla_direta_ou_pelo_agent_desktop(monkeypatch):
    mao, pedidas, diretas = Mao("nada"), [], []
    mao.chamar = lambda *a, **k: pedidas.append(a) or {}
    monkeypatch.setattr("piko.mao.na_frente", lambda janela: janela == "w-1")
    monkeypatch.setattr("piko.mao.tecla_na", lambda janela, t: t == "home" and not diretas.append(t))
    mao.teclas("home", "w-1")
    assert diretas == ["home"] and not pedidas
    mao.teclas("alt+f1", "w-2")
    assert [p[1] for p in pedidas] == ["focus-window", "press"]


def test_clique_do_mouse_direto_ou_pelo_agent_desktop(monkeypatch):
    mao, pedidos, diretos = Mao("nada"), [], []
    mao.chamar = lambda *a, **k: pedidos.append(a) or {}
    monkeypatch.setattr("piko.mao.clicar", lambda *a: a[0] < 500 and not diretos.append(a))
    mao.clicar_no_ponto(100.4, 50.6, "right", 2)
    assert diretos == [(100, 51, "right", 2)] and not pedidos
    mao.clicar_no_ponto(900, 50)  # o cursor não foi até lá
    assert pedidos == [("--headed", "mouse-click", "--xy=900,50", "--button", "left", "--count", "1")]


# --- quem pergunta à parte, com prazo ---


def test_programa_travado_nao_trava_o_piko():
    a_parte, solta = direto.AParte(), __import__("threading").Event()
    with pytest.raises(direto.Demorou):
        a_parte(lambda: solta.wait(5), 0.05)
    assert a_parte(lambda: "de novo", 1) == "de novo"  # o próximo pedido não espera o que travou
    solta.set()
    with pytest.raises(ZeroDivisionError):
        a_parte(lambda: 1 / 0, 1)


def test_quem_desistiu_de_esperar_nao_clica_depois():
    """O programa volta a responder segundos depois. O clique que já tinha sido dado por perdido não pode sair aí."""
    gatilho = direto.Gatilho()
    assert gatilho.desistir() and not gatilho.puxar()
    gatilho = direto.Gatilho()
    assert gatilho.puxar() and not gatilho.desistir()


@pytest.mark.parametrize(("um", "outro", "igual"), [
    ("Sa&lvar", "Salvar", True),
    ("Exportar\u200b", "exportar", True),
    ("Salvar", "Salvar como", False),
    ("", "", False),
])  # fmt: skip
def test_mesmo_nome(um, outro, igual):
    assert direto._mesmo_nome(um, outro) is igual


# --- vários passos num pedido só ---

EXPORTAR = [
    {"ferramenta": "clicar", "dados": {"janela": "j1", "botao": "Exportar"}},
    {"ferramenta": "preencher", "dados": {"janela": "nova", "campos": [{"campo": "Nome", "valor": "vendas"}]}},
    {"ferramenta": "clicar", "dados": {"janela": "nova", "botao": "Salvar"}},
]


def passo(ferramenta, **dados):
    return {"ferramenta": ferramenta, "dados": dados}


def test_exporta_da_o_nome_e_salva_numa_volta_so(mesa_nova):
    w, f, usar, cartoes = mesa_nova()
    vistos = []
    f.fazendo = vistos.append
    comeco = time.monotonic()
    saida, erro = usar("fazer_varios", passos=EXPORTAR)
    assert not erro and saida["feitos"] == 3 and saida["ultimo"]["janela_fechou"] and w.nome == "vendas"
    assert [t for t, _ in cartoes] == ["Clicar em “Salvar” em Salvar como?"] and cartoes[0][1] == {"Nome": "vendas"}
    assert w.leituras.count("w-2") == 1 and time.monotonic() - comeco < 5
    assert [p["ferramenta"] for p in saida["passos"]] == vistos[:2] == ["clicar", "preencher"]
    assert "janela_nova" not in saida["passos"][0]  # a IA não precisa mais dela


@pytest.mark.parametrize("com_esperar", [False, True])
def test_espera_sozinho_a_janela_que_demora(mesa_nova, com_esperar):
    """O relatório leva doze segundos para ficar pronto. “Nada mudou” no clique não quer dizer que deu errado."""
    w, f, usar, _ = mesa_nova()
    normal = w.ao_clicar

    def demorado(nome):
        if nome == "Exportar":
            w.depois_de(12, lambda: setattr(w, "salvar_aberto", True))
        else:
            normal(nome)

    w.ao_clicar = demorado
    passos = [EXPORTAR[0], *([passo("esperar", segundos=5)] if com_esperar else []), *EXPORTAR[1:]]
    saida, erro = usar("fazer_varios", passos=passos)
    assert not erro and w.nome == "vendas" and saida["ultimo"]["janela_fechou"]
    assert saida["passos"][0]["aviso"] == NADA_MUDOU


def test_se_ja_abriu_nao_espera(mesa_nova):
    w, f, usar, _ = mesa_nova()
    comeco = time.monotonic()
    saida, erro = usar("fazer_varios", passos=[EXPORTAR[0], passo("esperar", segundos=10), *EXPORTAR[1:]])
    assert not erro and time.monotonic() - comeco < 5


def test_janela_que_nao_abre_para_a_sequencia(mesa_nova):
    w, f, usar, cartoes = mesa_nova()
    w.ao_clicar = lambda nome: None
    saida, erro = usar("fazer_varios", passos=EXPORTAR)
    assert erro and "antes do passo 2 de 3" in saida["erro"] and len(saida["passos"]) == 1
    assert not cartoes and w.nome == "relatorio"


def test_para_no_primeiro_que_nao_der_certo(mesa_nova):
    w, f, usar, cartoes = mesa_nova()
    errado = passo("preencher", janela="nova", campos=[{"campo": "Pasta", "valor": "vendas"}])
    saida, erro = usar("fazer_varios", passos=[EXPORTAR[0], errado, EXPORTAR[2]])
    assert erro and "parei no passo 2 de 3, preencher" in saida["erro"] and "Pasta: não existe" in saida["erro"]
    assert [p["ferramenta"] for p in saida["passos"]] == ["clicar"] and not cartoes and w.salvar_aberto


def test_cada_passo_pede_o_mesmo_cartao(mesa_nova):
    """E o argumento de uso interno, que dispensa o cartão, continua não passando."""
    w, f, usar, cartoes = mesa_nova([False])
    dispensa = passo("clicar", janela="j1", botao="Excluir", so_abre=True)
    saida, erro = usar("fazer_varios", passos=[passo("ler_tela", janela="j1", procurar=""), dispensa, EXPORTAR[0]])
    assert erro and "não autorizou" in saida["erro"] and [t for t, _ in cartoes] == ["Clicar em “Excluir” em Sistema?"]
    assert not feitos(w, "acionar", "clicar", "mouse")


@pytest.mark.parametrize("ruim", [
    passo("clicar_em", janela="j1", x=1, y=1, descricao="x", tipo="simples"),
    passo("fazer_varios", passos=[]),
    passo("clicar", janela="j1"),
    passo("nada_disso"),
    {"ferramenta": ["clicar"]},
    "clicar",
])  # fmt: skip
def test_sequencia_errada_nao_faz_nem_o_primeiro(mesa_nova, ruim):
    w, f, usar, _ = mesa_nova()
    saida, erro = usar("fazer_varios", passos=[EXPORTAR[0], ruim])
    assert erro and "não fiz nada" in saida["erro"] and not w.feito


@pytest.mark.parametrize("passos", [[], None, "clicar", [EXPORTAR[0]] * 13])
def test_sequencia_vazia_ou_comprida_demais(mesa_nova, passos):
    w, f, usar, _ = mesa_nova()
    assert "de 1 a 12" in usar("fazer_varios", passos=passos)[0]["erro"] and not w.feito


def test_a_pessoa_manda_parar_no_meio(mesa_nova):
    w, f, usar, cartoes = mesa_nova()
    f.parou = lambda: w.salvar_aberto
    saida, erro = usar("fazer_varios", passos=EXPORTAR)
    assert erro and "a pedido da pessoa" in saida["erro"] and not cartoes and w.nome == "relatorio"


def test_nao_segue_se_um_campo_nao_ficou_certo(mesa_nova, monkeypatch):
    w, f, usar, cartoes = mesa_nova()
    monkeypatch.setattr(direto, "escrever", lambda *a: w.feito.append(("escrever direto", a[-1])) or True)
    saida, erro = usar("fazer_varios", passos=EXPORTAR)
    assert erro and "não confirmei Nome" in saida["erro"] and not cartoes and w.salvar_aberto


def test_nada_mudou_tambem_para(mesa_nova):
    w, f, usar, cartoes = mesa_nova()
    w.ao_clicar = lambda nome: None
    saida, erro = usar("fazer_varios", passos=[EXPORTAR[0], passo("clicar", janela="j1", botao="Excluir")])
    assert erro and NADA_MUDOU in saida["erro"] and not cartoes
    saida, erro = usar("fazer_varios", passos=[EXPORTAR[0]])
    assert not erro and saida["ultimo"]["aviso"] == NADA_MUDOU  # sendo o último, só conta


def test_imagem_que_a_ia_nao_viu_nao_serve_para_clicar_num_ponto(mesa_nova):
    w, f, usar, _ = mesa_nova()
    ver = passo("olhar", janela="j1")
    usar("olhar", janela="j1")
    assert f.imagem and "j1" in f.fotos
    assert not usar("fazer_varios", passos=[ver, passo("ler_tela", janela="j1", procurar="")])[1]
    assert not f.imagem and not f.fotos
    assert not usar("fazer_varios", passos=[ver])[1] and f.imagem and "j1" in f.fotos
