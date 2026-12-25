"""Ensinar e repetir, com um programa de mentira e uma pessoa de mentira."""

import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from arvores import arvore, campo, no, texto

pytest.importorskip("numpy")
from piko.assistente import aprendiz, combinados, ensino  # noqa: E402
from piko.assistente.agente import Agente  # noqa: E402
from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.licoes import Licoes, Lugar  # noqa: E402
from piko.teclado import DIRETO, Gesto  # noqa: E402
from piko.tela import ler  # noqa: E402

BOTOES = {"Novo": 10, "Localizar": 90, "Baixar": 170, "Salvar": 250}


class Erp:
    """Uma tela de contas a receber. O total é o programa que calcula, e Salvar ou F10 gravam."""

    def __init__(self):
        self.titulo, self.salvos, self.cliques, self.menu = "Contas a Receber", [], [], ""
        self.sem_nome = None  # onde clicaram no desenho sem nome
        self.tabela, self.editando = {}, None  # {coluna: valor} da primeira linha, e a célula aberta para escrever
        self.senha = self.antigo = self.exige_teclado = self.gera_numero = self.troca_nome = False
        self.digitados = []
        self.limpar()

    def limpar(self):
        self.valores = {"Cliente": "", "Número": "", "Vendedor": "", "Total": ""}
        self.foco = ""

    # um sistema antigo: só busca o cliente quando se sai do campo Número

    def focar(self, ref):
        self.sair()
        self.foco = ref[3:]

    def teclou(self, valor, pid):
        self.escrever(f"@s:{self.foco}", valor)
        self.digitados.append(valor)

    def sair(self):
        if self.foco == "Número" and self.antigo and (not self.exige_teclado or self.digitados):
            self.valores["Cliente"] = {"10": "BAR DO PORTO", "20": "PADARIA SOL"}.get(self.valores["Número"], "")
        if self.foco == "Vendedor" and self.troca_nome:  # o código vira o nome, no próprio campo
            self.valores["Vendedor"] = {"3": "Ana Lima", "4": "Rui"}.get(
                self.valores["Vendedor"], self.valores["Vendedor"]
            )

    # o que o agent-desktop faria

    def janelas(self):
        medidas = {"x": 0, "y": 0, "width": 800, "height": 600}
        return [
            {
                "id": "w-1", "title": self.titulo, "pid": 1, "app_name": "erp.exe", "is_focused": True,
                "bounds": medidas,
            }
        ]  # fmt: skip

    def arvore(self, janela, prazo_ms=0):
        campos = []
        for i, (nome, valor) in enumerate(self.valores.items()):
            estados = {"states": ["focused"]} if nome == self.foco else {}
            papel = "combobox" if nome == "Vendedor" else "textfield"
            campos.append(campo(nome, 100, 100 + 40 * i, f"@s:{nome}", valor, papel=papel, **estados))
        botoes = [no("button", n, x, 20, 70, ref_id=f"@s:{n}") for n, x in BOTOES.items()]
        if self.tabela:
            campos.append(no("table", "DataGridView", 100, 280, 400, 80))
        for i, (coluna, valor) in enumerate(self.tabela.items()):
            if coluna == self.editando:  # a caixinha que o Windows abre em cima da célula
                campos.append(campo("Painel de edição", 102 + 120 * i, 301, "@s:edicao", valor, largura=110))
        if self.senha:
            campos.append(campo("Senha", 100, 350, "@s:Senha", "***", states=["focused", "secure"]))
        return arvore(*campos, *botoes, texto(f"{len(self.salvos)} gravados", 10, 400), titulo=self.titulo)

    def escrever(self, ref, valor):
        self.valores[ref[3:]] = valor
        self.valores["Total"] = "120,00" if self.valores["Número"] else ""

    def escolher(self, ref, valor, com_teclado=False):
        self.escrever(ref, valor)

    def clicar(self, ref):
        self.apertar(ref[3:])

    def clicar_no_ponto(self, x, y, botao="left", vezes=1):
        nome = next((n for n, bx in BOTOES.items() if bx <= x <= bx + 70 and 20 <= y <= 44), "")
        if nome:
            self.apertar(nome)
        else:
            self.sem_nome = (x, y, vezes)

    def teclas(self, teclas, janela, trazer=True):
        self.apertar(teclas)

    def trazer_para_frente(self, janela):
        pass

    def apertar(self, nome):
        self.cliques.append(nome)
        if nome == "enter" and self.foco == "Número" and self.gera_numero and not self.valores["Número"]:
            self.valores["Número"] = str(1001 + len(self.salvos))
        if nome in ("enter", "tab"):
            self.sair()
            nomes = list(self.valores)
            self.foco = nomes[(nomes.index(self.foco) + 1) % 4] if self.foco else ""
        if nome in ("Salvar", "f10"):
            self.salvos.append(dict(self.valores))
        if nome in ("Novo", "Salvar", "f10"):
            self.limpar()


class Pessoa:
    """Faz os gestos no programa e avisa quem está olhando, como o Windows avisaria."""

    def __init__(self, erp):
        self.erp, self.ver = erp, None

    def clica(self, nome, vezes=1):
        x, y = (BOTOES[nome] + 30, 32) if nome in BOTOES else (150, 112 + 40 * list(self.erp.valores).index(nome))
        for _ in range(vezes):
            self.ver(Gesto("clique", "w-1", x, y, nome, "button", hora=time.monotonic()))
        time.sleep(0.005)
        if nome in BOTOES:
            self.erp.apertar(nome)
        else:
            self.erp.foco = nome
        time.sleep(0.12)

    def digita(self, campo, valor):
        for i in range(1, len(valor) + 1):
            self.erp.escrever(f"@s:{campo}", valor[:i])
            time.sleep(0.004)
        time.sleep(0.08)

    def escreve_na_celula(self, coluna, valor, com_clique=True):
        if com_clique:
            x = 160 + 120 * list(self.erp.tabela).index(coluna)
            self.ver(Gesto("clique", "w-1", x, 312, self.erp.tabela[coluna], "cell", hora=time.monotonic()))
            time.sleep(0.08)
        if valor:
            self.erp.editando = coluna
            self.erp.tabela[coluna] = valor
            self.digitou()

    def digitou(self):
        self.ver(Gesto("digitou", "w-1", hora=time.monotonic()))
        time.sleep(0.08)

    def aperta(self, teclas):
        self.ver(Gesto("teclas", "w-1", teclas=teclas, hora=time.monotonic()))
        self.erp.apertar(teclas)
        time.sleep(0.1)


@pytest.fixture
def sala(tmp_path, monkeypatch):
    """(erp, ferramentas, cartões, ensinar), onde `ensinar(nome, gestos)` faz uma aula inteira."""
    monkeypatch.setenv("PIKO_PASTA", str(tmp_path))
    monkeypatch.setattr(aprendiz, "ASSENTA", 0.02)
    monkeypatch.setattr(aprendiz, "PAUSA", 0.02)
    monkeypatch.setattr(aprendiz, "AVISO", 0.02)
    monkeypatch.setattr(ensino, "ABRE", 0.3)
    erp, cartoes = Erp(), []

    def autorizar(titulo, detalhes, sempre=""):
        cartoes.append((titulo, detalhes, sempre))
        return autorizar.resposta(titulo) if callable(autorizar.resposta) else autorizar.resposta

    autorizar.resposta = True
    f = Ferramentas(erp, autorizar)
    f.vez.esperar = lambda *_: None
    f.licoes = Licoes(tmp_path / "licoes", prontas=None)
    monkeypatch.setattr("piko.assistente.ferramentas.NO_WINDOWS", False)
    monkeypatch.setattr("piko.assistente.ferramentas.digitar", erp.teclou)
    monkeypatch.setattr("piko.assistente.mesa.ponto_livre", lambda *_: True)  # as janelas daqui não existem no Windows
    rapido = SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic)
    monkeypatch.setattr("piko.assistente.ferramentas.time", rapido)

    def ensinar(nome, gestos, pedido=""):
        pessoa, pronta = Pessoa(erp), threading.Event()

        def espiar(parar, ao_ver, pousar):
            pessoa.ver = ao_ver
            pronta.set()
            parar.wait()

        def acompanhar(titulo, olheiro):
            olheiro.espiar, olheiro.foto = espiar, None
            # Quem trabalha num ritmo normal dá tempo de a tela assentar e ser lida, num computador rápido ou lento.
            pessoa.espera = lambda: olheiro._esperar_leitura(time.monotonic() + aprendiz.ASSENTA)
            olheiro.comecar()
            pronta.wait()
            gestos(pessoa)
            olheiro.terminar()
            return True

        f.acompanhar = acompanhar
        return f.ensinar_como(nome, pedido)

    return erp, f, cartoes, ensinar, autorizar


def baixa(p):
    """No ritmo de uma pessoa: sem as esperas, um engasgo do computador dos testes perdia um passo."""
    p.clica("Novo")
    p.espera()
    p.clica("Número")
    p.digita("Número", "4512")
    p.espera()
    p.clica("Vendedor")
    p.digita("Vendedor", "Ana")
    p.espera()
    p.aperta("f10")


def test_aprende_os_passos_e_so_o_que_a_pessoa_fez(sala):
    erp, f, cartoes, ensinar, _ = sala
    licao = ensinar("dar baixa no boleto 4512", baixa)
    assert [(p.acao, p.alvo) for p in licao.passos] == [
        ("clicar", "Novo"),
        ("escrever", "Número"),
        ("escrever", "Vendedor"),
        ("teclas", "f10"),
    ]  # o Total foi o programa que calculou
    assert licao.nome == "dar baixa no boleto" and licao.programa == "erp"
    numero, vendedor = licao.passos[1:3]
    assert numero.muda and not vendedor.muda and vendedor.valor == "Ana"
    titulo, linhas, _ = cartoes[-1]
    assert "Guardo assim?" in titulo and ("3.", "Vendedor: sempre “Ana”") in linhas
    assert len(erp.salvos) == 1


def test_programa_ocupado_durante_a_aula_nao_abre_aviso(sala, monkeypatch):
    """O balão do aviso ficou por cima do botão Pronto, e a pessoa não conseguia acabar a aula."""
    erp, f, _, ensinar, _ = sala
    avisos, vezes = [], iter(range(10**6))
    f.avisar = avisos.append
    monkeypatch.setattr("piko.assistente.mesa.esperar_atender", lambda *_: next(vezes) % 3 > 0)
    assert len(ensinar("dar baixa no boleto 4512", baixa).passos) == 4 and next(vezes) > 6 and not avisos


def test_repete_com_outro_valor_e_pede_o_cartao(sala):
    erp, f, cartoes, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    cartoes.clear()
    f.novo_pedido("Dá baixa no boleto 9981")
    (dica,) = f.tarefas_ensinadas("Dá baixa no boleto 9981")
    assert dica["muda"] == ["Número"] and dica["sempre"] == {"Vendedor": "Ana"}
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": [], "do_passo": 1})
    assert erro and "Número" in saida and len(erp.salvos) == 1  # sem o número, pergunta
    valores = [{"campo": "Número", "valor": "9981"}]
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": valores, "do_passo": 1})
    assert not erro, saida
    assert erp.salvos[-1]["Número"] == "9981" and erp.salvos[-1]["Vendedor"] == "Ana"
    assert any("f10" in titulo for titulo, *_ in cartoes)  # gravar continua com a pessoa


@pytest.fixture
def pelo_claude(sala):
    """(erp, ferramentas, cartões, seguir, autorizar), já com a baixa ensinada. Aqui o Piko não vê o pedido."""
    erp, f, cartoes, ensinar, autorizar = sala
    ensinar("dar baixa no boleto 4512", baixa)
    f.sem_pedido, f.permitidos = True, []
    f.liberar = f.permitidos.append
    cartoes.clear()

    def seguir(licao="como-dar-baixa-no-boleto", numero="9981", do_passo=1):
        valores = [{"campo": "Número", "valor": numero}] if numero else []
        return f.usar("seguir_licao", {"licao": licao, "valores": valores, "do_passo": do_passo})

    return erp, f, cartoes, seguir, autorizar


FAZER = "Fazer a tarefa “dar baixa no boleto”?"


def test_pelo_aplicativo_do_claude_a_tarefa_vem_na_lista_e_o_nome_basta(pelo_claude):
    """Ele recebia a ferramenta, mas nunca ficava sabendo das tarefas: nenhuma podia ser seguida."""
    erp, f, cartoes, seguir, _ = pelo_claude
    (tarefa,) = json.loads(f.usar("listar_janelas", {})[0])["tarefas_ensinadas"]
    assert (tarefa["licao"], tarefa["tarefa"]) == ("como-dar-baixa-no-boleto", "dar baixa no boleto")
    assert tarefa["muda"] == ["Número"] and tarefa["sempre"] == {"Vendedor": "Ana"}
    f.codigos.clear()  # outra conversa, noutro dia, sem listar antes
    for n, nome in enumerate((tarefa["licao"], "Dar baixa no boleto"), 9981):
        saida, erro = seguir(nome, str(n))
        assert not erro and json.loads(saida)["feito"], saida
        assert erp.salvos[-1]["Número"] == str(n) and erp.salvos[-1]["Vendedor"] == "Ana"
    assert [titulo for titulo, *_ in cartoes].count(FAZER) == 2
    assert dict(cartoes[0][1])["Número"] == "9981" and "f10" in cartoes[1][0]  # e gravar continua com a pessoa
    f.sem_pedido = False
    assert "tarefas_ensinadas" not in json.loads(f.usar("listar_janelas", {})[0])


def test_pelo_aplicativo_do_claude_sem_o_sim_nada_acontece(pelo_claude):
    erp, f, cartoes, seguir, autorizar = pelo_claude
    antes = list(erp.cliques), len(erp.salvos)
    autorizar.resposta = False
    saida, erro = seguir()
    assert erro and "não autorizou" in saida and [t for t, *_ in cartoes] == [FAZER]
    saida, erro = seguir(do_passo=3)  # nem começando do meio
    assert erro and "não autorizou" in saida and len(cartoes) == 2
    for nome, numero, dito in (("excluir tudo", "1", "não ensinou"), ("dar baixa no boleto", "", "falta o valor")):
        saida, erro = seguir(nome, numero)
        assert erro and dito in saida and len(cartoes) == 2  # não abre cartão à toa
    assert (erp.cliques, len(erp.salvos)) == antes and not f.permitidos


def test_o_sempre_vale_para_a_tarefa_como_ela_era(pelo_claude):
    erp, f, cartoes, seguir, autorizar = pelo_claude
    autorizar.resposta = lambda titulo: "sempre" if titulo == FAZER else True
    assert not seguir()[1]
    titulo, linhas, chave = cartoes[0]
    assert titulo == FAZER and "Gravar e enviar continuam com cartão" in dict(linhas)["Com “sempre”"]
    assert f.permitidos == [chave] and combinados.nome(chave) == "fazer a tarefa “dar baixa no boleto”"
    cartoes.clear()
    assert not seguir(numero="7")[1] and erp.salvos[-1]["Número"] == "7"
    assert not any(titulo == FAZER for titulo, *_ in cartoes) and "f10" in cartoes[0][0]
    (licao,) = f.licoes.lista
    f.licoes._mudar(licao, passos=licao.passos[1:])
    cartoes.clear()
    autorizar.resposta = False
    assert seguir()[1] and cartoes[0][0] == FAZER  # os passos agora são outros


def test_a_que_parou_no_meio_continua_sem_perguntar_de_novo(pelo_claude, monkeypatch):
    erp, f, cartoes, seguir, autorizar = pelo_claude
    autorizar.resposta = lambda titulo: "f10" not in titulo
    saida, erro = seguir()
    assert erro and "passo 4 de 4" in saida
    autorizar.resposta, erp.valores["Número"] = True, "9981"
    cartoes.clear()
    assert not seguir(do_passo=4)[1] and erp.salvos[-1]["Número"] == "9981"
    assert not any(titulo == FAZER for titulo, *_ in cartoes)
    f.licencas.clear()  # muito depois, pergunta
    seguir(do_passo=4)
    assert cartoes[-2][0] == FAZER


def test_valor_em_branco_por_descuido_nao_passa(sala):
    """Uma IA mandou o número vazio e baixou um título sem número. Vazio é valor que faltou."""
    erp, f, cartoes, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    antes = len(erp.salvos)
    f.novo_pedido("Dá baixa no boleto")
    f.tarefas_ensinadas("Dá baixa no boleto")
    vazio = {"licao": "l1", "valores": [{"campo": "Número", "valor": " "}, {"campo": "Vendedor", "valor": ""}]}
    saida, erro = f.usar("seguir_licao", {**vazio, "do_passo": 1})
    assert erro and "falta o valor de Número" in saida and len(erp.salvos) == antes
    for dito, ficou in (("", "Ana"), ("em branco", "")):  # vazio não apaga o que é fixo; para apagar, é preciso dizer
        cartoes.clear()
        valores = [{"campo": "Número", "valor": "9981"}, {"campo": "Vendedor", "valor": dito}]
        saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": valores, "do_passo": 1})
        assert not erro and erp.salvos[-1]["Vendedor"] == ficou, saida
        linhas = dict(next(linhas for titulo, linhas, _ in cartoes if "f10" in titulo))
        assert linhas.get("Em branco", "") == ("" if ficou else "Vendedor")  # o Cliente ela já deixava vazio


def test_o_que_a_licao_nao_escreve_nao_se_perde(sala):
    erp, f, _, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    antes = len(erp.salvos)
    f.novo_pedido("Dá baixa no boleto 9981 com 10 de desconto")
    f.tarefas_ensinadas("Dá baixa no boleto 9981 com 10 de desconto")
    valores = [{"campo": "Número", "valor": "9981"}, {"campo": "Desconto", "valor": "10"}]
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": valores, "do_passo": 1})
    assert erro and "não escreve em desconto, só em Número, Vendedor" in saida
    assert len(erp.salvos) == antes and "Novo" not in erp.cliques[-1:]


def test_para_onde_nao_da_e_diz_o_passo(sala):
    erp, f, _, ensinar, autorizar = sala
    ensinar("dar baixa no boleto 4512", baixa)
    f.novo_pedido("Dá baixa no boleto 9981")
    f.tarefas_ensinadas("Dá baixa no boleto 9981")
    dados = {"licao": "l1", "valores": [{"campo": "Número", "valor": "9981"}], "do_passo": 1}
    autorizar.resposta = lambda titulo: "f10" not in titulo
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "passo 4 de 4" in saida and len(erp.salvos) == 1
    erp.titulo = "Contas a Pagar"
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "não está aberta" in saida and "passo 1 de 4" in saida


def test_janela_que_fecha_enquanto_ele_rele_nao_e_erro(sala):
    """Aconteceu com a IA de verdade: o Confirmar valeu, a janela sumiu na releitura, e ele disse que deu errado."""
    from piko.mao import ErroMao

    erp, f, _, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    f.novo_pedido("Dá baixa no boleto 9981")
    f.tarefas_ensinadas("Dá baixa no boleto 9981")
    arvore_de_antes, abertas = erp.arvore, erp.janelas()

    def some(janela, prazo_ms=0):
        if len(erp.salvos) == 2:
            erp.janelas = list
            raise ErroMao("WINDOW_NOT_FOUND", "a janela fechou")
        return arvore_de_antes(janela, prazo_ms)

    erp.arvore = some
    erp.teclas = lambda teclas, janela, trazer=True: (erp.apertar(teclas), setattr(erp, "janelas", lambda: abertas))
    saida, erro = f.usar(
        "seguir_licao", {"licao": "l1", "valores": [{"campo": "Número", "valor": "9981"}], "do_passo": 1}
    )
    assert not erro and json.loads(saida)["feito"] and erp.salvos[-1]["Número"] == "9981", saida


def test_tarefa_que_passa_por_dois_programas(sala):
    """Do sistema para a planilha: cada passo sabe de que programa é."""
    from piko.licoes import escrever, interpretar

    erp, f, cartoes, ensinar, _ = sala
    erp.outro = False
    do_erp = erp.janelas

    def janelas():
        excel = {**do_erp()[0], "id": "w-2", "title": "Metas - Excel", "app_name": "EXCEL.EXE", "is_focused": erp.outro}
        return [{**do_erp()[0], "is_focused": not erp.outro}, excel]

    erp.janelas = janelas
    erp.trazer_para_frente = lambda janela: setattr(erp, "outro", janela == "w-2")

    def gestos(p):
        p.clica("Localizar")
        erp.outro = True
        p.ver(Gesto("teclas", "w-2", teclas="f9", hora=time.monotonic()))
        erp.apertar("f9")
        time.sleep(0.1)
        erp.outro = False
        p.clica("Baixar")

    licao = ensinar("atualizar as metas", gestos)
    assert licao.programa == "erp" and [(p.acao, p.programa) for p in licao.passos] == [
        ("clicar", ""), ("abrir", "excel"), ("teclas", "excel"), ("abrir", ""), ("clicar", ""),
    ]  # fmt: skip
    etapas = [p.etapa for p in licao.passos]
    assert etapas == ["No Erp", "Abrir Metas", "Em Metas", "Voltar para o Erp", "No Erp"]
    assert interpretar(escrever(licao), "x").passos == licao.passos
    erp.cliques.clear()
    f.novo_pedido("Atualiza as metas")
    f.tarefas_ensinadas("Atualiza as metas")
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": [], "do_passo": 1})
    assert not erro and erp.cliques == ["Localizar", "f9", "Baixar"], saida


def lanca_com_enter(p):
    """Como em muito ERP: código, Enter, o programa acha o cliente e passa para o campo seguinte."""
    p.clica("Número")
    p.digita("Número", "10")
    p.espera()
    p.aperta("enter")
    p.erp.foco = "Vendedor"
    p.espera()  # sem isto, num computador carregado, parece que foi o programa que escreveu Ana
    p.digita("Vendedor", "Ana")
    p.espera()
    p.aperta("enter")
    p.espera()
    p.clica("Salvar")


@pytest.mark.parametrize("exige_teclado", [False, True])
def test_enter_entre_os_campos_e_o_que_o_programa_preenche(sala, exige_teclado):
    from piko.licoes import escrever, interpretar

    erp, f, cartoes, ensinar, _ = sala
    erp.antigo = True
    licao = ensinar("lançar pedido do cliente 10", lanca_com_enter)
    assert [(p.acao, p.alvo, p.depois) for p in licao.passos] == [
        ("escrever", "Número", "enter"),
        ("escrever", "Vendedor", "enter"),
        ("clicar", "Salvar", ""),
    ]
    assert "Cliente" in licao.passos[0].calcula and licao.passos[0].muda
    assert interpretar(escrever(licao), "x").passos == licao.passos
    cartoes.clear()
    erp.exige_teclado, erp.digitados = exige_teclado, []  # há programa que só percebe tecla por tecla
    f.novo_pedido("Lança pedido do cliente 20")
    f.tarefas_ensinadas("Lança pedido do cliente 20")
    dados = {"licao": "l1", "valores": [{"campo": "Número", "valor": "20"}], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", dados)
    assert not erro and erp.salvos[-1]["Cliente"] == "PADARIA SOL" and erp.salvos[-1]["Vendedor"] == "Ana", saida
    assert not any("enter" in titulo for titulo, *_ in cartoes)  # andar pelos campos não pede cartão
    assert erp.digitados == (["20"] if exige_teclado else [])
    antes = len(erp.salvos)
    saida, erro = f.usar("seguir_licao", {**dados, "valores": [{"campo": "Número", "valor": "99"}]})
    assert erro and "devia preencher Cliente" in saida and len(erp.salvos) == antes  # cliente que não existe


def test_enter_que_grava_continua_com_cartao():
    from piko.assistente.ensino import _juntar_enter
    from piko.licoes import Passo

    def passos(*nomes):
        return [Passo("teclas", n) if n == "enter" else Passo("escrever", n, valor="1") for n in nomes]

    def resumo(lista):
        return [(p.alvo, p.depois) for p in _juntar_enter(lista)]

    assert resumo(passos("Código", "enter", "Quantidade")) == [("Código", "enter"), ("Quantidade", "")]
    assert resumo(passos("enter", "enter", "Código")) == [("Código", "")]  # só pulou os primeiros
    assert resumo(passos("Código", "enter")) == [("Código", ""), ("enter", "")]  # foi ele que gravou
    assert resumo(passos("Código", "enter", "enter")) == [("Código", "enter"), ("enter", "")]
    dois = passos("Código", "enter", "Código", "enter", "Quantidade")  # gravou um e começou outro na mesma tela
    assert resumo(dois) == [("Código", ""), ("enter", ""), ("Código", "enter"), ("Quantidade", "")]


def test_tabela_vira_um_passo_que_a_ia_completa(sala):
    erp, f, cartoes, ensinar, _ = sala
    erp.tabela = {"Produto": "", "Quantidade": ""}

    def gestos(p):
        p.clica("Vendedor")
        p.digita("Vendedor", "Ana")
        p.escreve_na_celula("Produto", "Água 20L")
        p.aperta("enter")  # confirma a célula
        p.escreve_na_celula("Quantidade", "50", com_clique=False)  # chegou nela com o Tab
        p.clica("Salvar")

    licao = ensinar("lançar pedido", gestos)
    assert [p.descrever() for p in licao.passos] == [
        "Vendedor: sempre “Ana”",
        "escrever os itens na tabela: muda a cada vez",
        "clicar em Salvar",
    ]
    assert licao.muda  # sem a IA, os itens ficariam de fora
    f.novo_pedido("Lança um pedido de 30 águas")
    (dica,) = f.tarefas_ensinadas("Lança um pedido")
    assert dica["muda"] == ["escrever os itens na tabela"]
    antes = len(erp.salvos)
    itens = [{"campo": "itens", "valor": "30 de Água 20L"}]
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": itens, "do_passo": 1})
    agora = json.loads(saida)["agora_e_com_voce"]
    assert json.loads(saida)["ainda_nao_escrevi"] == {"itens": "30 de Água 20L"}
    assert not erro and "digitar_tabela" in agora and "do_passo 3" in agora and len(erp.salvos) == antes
    assert erp.sem_nome == (160, 312, 1) and "o cursor já está" in agora  # a célula em que a pessoa começou
    assert json.loads(saida)["janela"] == "j1" and "conteudo_da_tela" in saida  # diz em que janela continuar
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": [], "do_passo": 3})
    assert not erro and len(erp.salvos) == antes + 1, saida


def test_linha_escolhida_na_tabela(sala):
    """Achar o título na lista e apertar o botão: a linha é outra a cada vez, e Enter nela abre o registro."""
    erp, f, _, ensinar, _ = sala
    erp.tabela = {"Título": "4512"}

    def gestos(p):
        p.escreve_na_celula("Título", "")
        p.aperta("enter")
        p.clica("Baixar")

    licao = ensinar("dar baixa", gestos)
    assert [(p.acao, p.alvo) for p in licao.passos] == [
        ("completar", "escolher na tabela"),
        ("teclas", "enter"),
        ("clicar", "Baixar"),
    ]
    f.novo_pedido("Dá baixa no 9981")
    f.tarefas_ensinadas("Dá baixa no 9981")
    saida, erro = f.usar("seguir_licao", {"licao": "l1", "valores": [], "do_passo": 1})
    assert not erro and "“4512”" in saida and "do_passo 2" in saida


def test_o_que_ele_nao_consegue_ler_aparece_na_licao(sala):
    """Tela desenhada pelo programa: ele sabe que ela escreveu, e não onde. Melhor avisar do que pular."""
    erp, f, _, ensinar, _ = sala

    def gestos(p):
        p.clica("Novo")
        p.digitou()
        p.clica("Localizar")
        erp.senha = True
        time.sleep(0.05)
        p.digitou()
        p.clica("Salvar")

    licao = ensinar("entrar", gestos)
    assert [p.alvo for p in licao.passos] == [
        "Novo", "escrever num lugar que eu não consigo ler", "Localizar", "a senha", "Salvar",
    ]  # fmt: skip
    f.tarefas_ensinadas("entrar")
    f.usar("listar_janelas", {})
    saida, _ = f.usar("seguir_licao", {"licao": "l1", "valores": [], "do_passo": 4})
    assert "a senha é com a pessoa" in saida


def test_leitura_que_acabou_depois_do_clique_nao_vale(sala):
    """Aconteceu no Windows de verdade: ele estava lendo a tela na hora do clique, e já leu a tela de depois."""
    erp, *_, ensinar, _ = sala

    def gestos(p):
        p.clica("Número")
        p.digita("Número", "25")
        hora = time.monotonic()
        erp.limpar()  # o programa gravou e limpou tudo antes de ele acabar de ler
        erp.titulo = "Outra tela"
        time.sleep(0.05)
        p.ver(Gesto("clique", "w-1", BOTOES["Salvar"] + 30, 32, "", "", hora=hora))
        time.sleep(0.1)

    licao = ensinar("lançar", gestos)
    assert [(p.acao, p.alvo, p.janela) for p in licao.passos] == [
        ("escrever", "Número", "Contas a Receber"),
        ("clicar", "Salvar", "Contas a Receber"),
    ]


@pytest.mark.parametrize("demora, espera", [(0.05, 0.2), (0.2, 0)])
def test_quem_digita_rapido_nao_perde_o_campo(sala, monkeypatch, demora, espera):
    """Aconteceu no Windows de verdade: ela escreveu e apertou Enter enquanto ele ainda lia a tela de antes."""
    erp, f, _, ensinar, _ = sala
    monkeypatch.setattr(aprendiz, "PAUSA", 5)  # ele só relê quando avisam
    erp.antigo, original = True, f._ler

    def devagar(id_, **resto):
        tela = original(id_, **resto)
        time.sleep(demora)
        return tela

    f._ler = devagar

    def gestos(p):
        p.clica("Número")
        time.sleep(espera)
        erp.escrever("@s:Número", "10")
        p.ver(Gesto("digitou", "w-1", hora=time.monotonic()))
        time.sleep(0.005)
        p.aperta("enter")
        time.sleep(0.8)
        p.clica("Salvar")

    licao = ensinar("lançar pedido", gestos)
    assert [(p.acao, p.alvo, p.valor, p.depois) for p in licao.passos] == [
        ("escrever", "Número", "10", "enter"),
        ("clicar", "Salvar", "", ""),
    ]
    assert "Cliente" in licao.passos[0].calcula


def test_desistir_nao_guarda_nada(sala):
    _, f, _, ensinar, autorizar = sala
    autorizar.resposta = False
    assert ensinar("dar baixa no boleto 4512", baixa) is None and f.licoes.lista == []
    f.acompanhar = lambda titulo, olheiro: False
    assert f.ensinar_como("fechar o caixa") is None


def test_o_que_parecia_fixo_pode_passar_a_ser_perguntado(sala):
    erp, f, cartoes, ensinar, autorizar = sala
    autorizar.resposta = lambda titulo: "sempre" if "Guardo assim?" in titulo else True
    licao = ensinar("dar baixa no boleto 4512", baixa)
    assert cartoes[-1][2] == "perguntar" and [p.muda for p in licao.passos] == [False, True, True, False]
    f.novo_pedido("Dá baixa no boleto 9981")
    f.tarefas_ensinadas("Dá baixa no boleto 9981")
    dados = {"licao": "l1", "valores": [{"campo": "Número", "valor": "9981"}], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "falta o valor de Vendedor" in saida


def test_dois_cliques_e_volta_ao_campo(sala):
    *_, ensinar, _ = sala

    def gestos(p):
        p.clica("Número")
        p.digita("Número", "1")
        p.clica("Vendedor")
        p.digita("Vendedor", "Ana")
        p.clica("Número")  # corrige antes de seguir
        p.digita("Número", "25")
        p.clica("Localizar", vezes=2)

    licao = ensinar("abrir a conta", gestos)
    assert [(p.acao, p.alvo, p.valor) for p in licao.passos[:2]] == [
        ("escrever", "Número", "25"),
        ("escrever", "Vendedor", "Ana"),
    ]
    assert licao.passos[2].alvo == "Localizar" and licao.passos[2].duplo


def test_mostra_onde_fica_e_ele_usa_o_nome_da_pessoa(sala):
    erp, f, cartoes, _, _ = sala
    pedidos = []
    f.mostrar_lugar = lambda fala, alvos: pedidos.append((fala, len(alvos))) or (200, 32)
    f.novo_pedido("x")
    f.usar("listar_janelas", {})
    saida, erro = f.usar("pedir_para_mostrar", {"janela": "j1", "o_que": "quitar", "tipo": "onde"})
    assert not erro and "Baixar" in saida and "quitar" in pedidos[0][0] and pedidos[0][1] == 8
    assert erp.cliques == []  # mostrar não aperta
    saida, _ = f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    assert "“quitar” fica em Baixar" in json.loads(saida)["aprendido"][0]
    assert not f.usar("clicar", {"janela": "j1", "botao": "quitar"})[1] and erp.cliques == ["Baixar"]
    assert f.no_alvo("onde eu quito", "apontar", "quitar", None) == "É aqui: quitar."
    f.mostrar_lugar = lambda fala, alvos: None
    saida, erro = f.usar("pedir_para_mostrar", {"janela": "j1", "o_que": "estornar", "tipo": "onde"})
    assert erro and "não quis mostrar" in saida


def test_o_que_a_pessoa_mostrou_vence_o_botao_com_esse_nome(sala):
    """“Baixar” era o botão errado: depois de mostrar o certo, é o certo que ele aperta e aponta."""
    erp, f, *_ = sala
    f.mostrar_lugar = lambda fala, alvos: (120, 32)  # Localizar
    f.ensinar_onde("baixar")
    f.novo_pedido("x")
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    assert not f.usar("clicar", {"janela": "j1", "botao": "Baixar"})[1] and erp.cliques == ["Localizar"]
    apontados = []
    f.quadro.mostrar = lambda formas, segundos=20: apontados.append(formas[0]["pontos"][0])
    f.usar("apontar", {"janela": "j1", "alvo": "Baixar", "x": 0, "y": 0, "texto": ""})
    assert apontados == [125]  # o meio de Localizar


def test_lugar_sem_nome_so_se_ainda_parecer(sala, monkeypatch):
    np = pytest.importorskip("numpy")
    from piko import figura

    erp, f, cartoes, _, _ = sala
    desenho = np.full((600, 800), 240, np.float32)
    desenho[305:320, 505:560:4] = 30
    monkeypatch.setattr(figura, "da_janela", lambda mao, j: desenho)
    f.mostrar_lugar = lambda fala, alvos: (530, 312)
    licao = f.ensinar_onde("gerar remessa")
    assert licao.alvo.alvo == "" and licao.alvo.lugar.figura
    f.novo_pedido("x")
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    saida, erro = f.usar("clicar", {"janela": "j1", "botao": "gerar remessa"})
    assert not erro and erp.sem_nome == (530, 312, 1), saida
    erp.sem_nome = None
    desenho[:] = 240
    desenho[305:320:3, 505:560] = 30  # agora é outro botão
    saida, erro = f.usar("clicar", {"janela": "j1", "botao": "gerar remessa"})
    assert erro and "não está mais como a pessoa mostrou" in saida and erp.sem_nome is None


def test_corrige_no_cartao_e_acerta_da_proxima(sala):
    erp, f, cartoes, _, autorizar = sala
    respostas = ["sempre", True]
    autorizar.resposta = lambda titulo: respostas.pop(0) if "Salvar" in titulo else True

    def arruma(titulo, olheiro):
        assert olheiro is None
        erp.escrever("@s:Cliente", "PADARIA SOL LTDA")
        erp.escrever("@s:Número", "77")
        return True

    f.acompanhar = arruma
    f.novo_pedido("Lança 50 pra Padaria do Sol e salva")
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    campos = [{"campo": "c1", "valor": "Padaria do Sol"}, {"campo": "c2", "valor": "50"}]
    f.usar("preencher", {"janela": "j1", "campos": campos})
    saida, erro = f.usar("clicar", {"janela": "j1", "botao": "Salvar"})
    assert not erro, saida
    assert cartoes[-2][2] == "corrigir" and erp.salvos[-1]["Cliente"] == "PADARIA SOL LTDA"
    (licao,) = f.licoes.lista  # o número era só daquele caso
    assert (licao.campo, licao.de, licao.para) == ("Cliente", "Padaria do Sol", "PADARIA SOL LTDA")
    f.novo_pedido("Lança 10 pra Padaria do Sol")
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    saida, _ = f.usar("preencher", {"janela": "j1", "campos": campos[:1]})
    assert erp.valores["Cliente"] == "PADARIA SOL LTDA" and "como a pessoa ensinou" in saida
    f.usar("preencher", {"janela": "j1", "campos": campos[:1]})
    assert erp.valores["Cliente"] == "Padaria do Sol"  # insistiu no mesmo pedido: desta vez é o outro mesmo


def test_a_ia_recebe_as_licoes_do_pedido(sala):
    _, f, _, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    a = Agente(None, f, lambda _: None)
    assert "<licoes>" in a._abertura("Dá baixa no boleto 9981") and '"licao":"l1"' in a._abertura(
        "Baixa o boleto 1, dá"
    )
    assert "<licoes>" not in a._abertura("Que horas são?")


def test_lugar_de_canto():
    assert Lugar.de(790, 590, {"x": 0, "y": 0, "width": 800, "height": 600}).canto == "baixo-direita"


def test_menu_que_so_abre_uma_tela_nao_pede_cartao():
    from piko.assistente.ensino import _marcar_o_que_abre
    from piko.licoes import Licao as L
    from piko.licoes import Passo, escrever, interpretar

    passos = [
        Passo("clicar", "Baixar título", "Contas"),
        Passo("escrever", "Número", "Baixar título", "1"),
        Passo("clicar", "Confirmar", "Baixar título"),
        Passo("clicar", "Excluir", "Contas"),
        Passo("clicar", "Sim", "Tem certeza?"),
        Passo("escrever", "Nome", "Contas", "x"),
        Passo("clicar", "Salvar", "Contas"),
        Passo("escrever", "Motivo", "Outra", "y"),
    ]
    marcados = _marcar_o_que_abre(passos)
    assert [p.alvo for p in marcados if p.abre] == ["Baixar título"]  # Excluir e Salvar continuam com o cartão
    licao = L("como", ("x",), "erp", "Contas", tuple(marcados))
    assert interpretar(escrever(licao), "x") == licao


def test_o_que_fecha_a_tarefa_pede_cartao_mesmo_sem_nome():
    """“Fechar venda” e um desenho sem nome também gravam. A promessa é nunca gravar sem o sim da pessoa."""
    from piko.assistente.ensino import _pode_gravar
    from piko.licoes import Passo

    escreve, sem_nome = Passo("escrever", "Número", valor="1"), Passo("clicar", "", lugar=Lugar("cima-esquerda", 9, 9))
    venda, salvar, fechar = Passo("clicar", "Fechar venda"), Passo("clicar", "Salvar"), Passo("clicar", "Fechar")
    for passos, pedem in (
        ((escreve, venda), [1]),
        ((escreve, venda, escreve), []),  # no meio, e o nome não diz que grava
        ((sem_nome, escreve, sem_nome, sem_nome), [2, 3]),  # antes de escrever, não há o que gravar
        ((escreve, salvar, fechar), []),  # Salvar já pede o dele, e fechar a janela não precisa de outro
        ((escreve, Passo("teclas", "f10"), fechar), []),
        ((escreve, Passo("teclas", "tab"), fechar), [2]),
        ((Passo("clicar", "Relatórios"), fechar), []),
    ):
        assert [i for i in range(len(passos)) if _pode_gravar(passos, i)] == pedem, passos


def test_licao_que_termina_num_desenho_pede_o_cartao(sala, monkeypatch):
    np = pytest.importorskip("numpy")
    from piko import figura
    from piko.licoes import Licao, Passo

    erp, f, cartoes, _, autorizar = sala
    desenho = np.full((600, 800), 240, np.float32)
    desenho[305:320, 505:560:4] = 30
    monkeypatch.setattr(figura, "da_janela", lambda mao, j: desenho)
    f.mostrar_lugar = lambda fala, alvos: (530, 312)
    lugar = f.ensinar_onde("gerar remessa").alvo.lugar
    contas = "Contas a Receber"
    passos = (Passo("escrever", "Vendedor", contas, "Ana"), Passo("clicar", "", contas, lugar=lugar))
    f.licoes.guardar(Licao("como", ("fechar o caixa",), "erp", contas, passos))
    f.novo_pedido("Fecha o caixa")
    f.tarefas_ensinadas("Fecha o caixa")
    cartoes.clear()
    autorizar.resposta = lambda titulo: "ponto que você me mostrou" not in titulo
    pedido = {"licao": "l1", "valores": [], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", pedido)
    assert erro and "não autorizou" in saida and erp.sem_nome is None  # disse não: nada foi clicado
    titulo, linhas, ensina = cartoes[-1]
    assert "Clicar no ponto que você me mostrou para fechar o caixa, em Contas a Receber?" == titulo
    assert ("Vendedor", "Ana") in linhas and ensina == "corrigir"
    autorizar.resposta = True
    saida, erro = f.usar("seguir_licao", pedido)
    assert not erro and erp.sem_nome == (530, 312, 1), saida


def test_a_ia_nao_dispensa_o_cartao(sala):
    """so_abre é de uso interno: nem uma IA enganada por um texto da tela pode usar isso para gravar direto."""
    erp, f, cartoes, _, autorizar = sala
    autorizar.resposta = False
    f.novo_pedido("Salva")
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    saida, erro = f.usar("clicar", {"janela": "j1", "botao": "Salvar", "so_abre": True, "pede": False})
    assert erro and "não autorizou" in saida and len(cartoes) == 1 and not erp.salvos


def test_tecla_que_grava_confere_como_o_botao(sala):
    """Em muito sistema quem grava é o F10. Número que ninguém disse não passa por ali sem aviso."""
    erp, f, cartoes, _, _ = sala
    erp.valores["Quantidade"] = ""
    f.novo_pedido("Lança água pra Padaria Sol e grava")
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1", "procurar": ""})
    campos = [{"campo": "c1", "valor": "Padaria Sol"}, {"campo": "c5", "valor": "350"}]
    f.usar("preencher", {"janela": "j1", "campos": campos})
    saida, erro = f.usar("apertar_teclas", {"janela": "j1", "teclas": "F10"})
    assert erro and "não apertei f10: a pessoa não disse Quantidade 350" in saida and not erp.salvos
    cartoes.clear()
    saida, erro = f.usar("apertar_teclas", {"janela": "j1", "teclas": "F10"})
    assert not erro and len(erp.salvos) == 1, saida
    titulo, linhas, ensina = cartoes[-1]
    assert ("Você não disse", "Quantidade 350") in linhas and ensina == "corrigir"


def test_o_que_a_pessoa_falou_nao_fica_de_fora_calado(sala):
    """Aconteceu com a IA de verdade: “com juros”, e ela seguiu a lição e gravou sem juros, sem dizer nada."""
    erp, f, cartoes, ensinar, _ = sala
    ensinar("dar baixa no boleto 4512", baixa)
    erp.valores["Com juros"], antes = "", len(erp.salvos)
    limpar = erp.limpar
    erp.limpar = lambda: (limpar(), erp.valores.update({"Com juros": ""}))
    f.novo_pedido("Dá baixa no boleto 9981, com juros")
    f.tarefas_ensinadas("Dá baixa no boleto 9981, com juros")
    dados = {"licao": "l1", "valores": [{"campo": "Número", "valor": "9981"}], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "a pessoa falou de Com juros" in saida and len(erp.salvos) == antes
    f.usar("listar_janelas", {})
    f.usar("ler_tela", {"janela": "j1"})
    f.usar("preencher", {"janela": "j1", "campos": [{"campo": "c5", "valor": "sim"}]})
    saida, erro = f.usar("apertar_teclas", {"janela": "j1", "teclas": "f10"})
    assert not erro and erp.salvos[-1]["Com juros"] == "sim", saida
    f.novo_pedido("Dá baixa no boleto 9981, com juros")  # se ela insistir, quem decide é a pessoa, avisada
    f.tarefas_ensinadas("Dá baixa no boleto 9981, com juros")
    f.usar("seguir_licao", dados)
    cartoes.clear()
    assert not f.usar("apertar_teclas", {"janela": "j1", "teclas": "f10"})[1]
    assert ("Você falou, e ficou de fora", "Com juros") in cartoes[-1][1]


def janela(titulo):
    lugar = {"x": 0, "y": 0, "width": 800, "height": 600}
    return {"id": "w-2", "title": titulo, "bounds": lugar, "is_focused": True}


def acompanhar(leituras, gestos):
    """Os passos de uma aula em que se sabe a hora de cada leitura (começou, acabou, tela) e de cada gesto."""
    ultima = leituras[-1][2]
    o = aprendiz.Olheiro(SimpleNamespace(janelas=lambda: [janela(ultima.titulo)]), lambda _: ultima, lambda j: True)
    o.leituras.extend((comecou, acabou, janela(tela.titulo), tela, None) for comecou, acabou, tela in leituras)
    o.acabou.set()
    for gesto in gestos:
        o.hora = gesto.hora
        o._anotar(gesto)
    return o.passos


def test_tela_nova_num_computador_lento():
    """Aconteceu no Windows de verdade: cada leitura levava mais de um segundo, e a pessoa clicou no campo, digitou o
    código e apertou Enter antes de a primeira leitura da tela nova chegar até ele."""

    def tela(codigo="", cliente=""):
        campos = campo("Código", 100, 100, "@s:1", codigo), campo("Cliente", 100, 140, "@s:2", cliente)
        return ler(arvore(*campos, titulo="Pedido"))

    passos = acompanhar(
        [(9.9, 10.5, tela()), (11.4, 12.4, tela("10", "Bar do Porto"))],
        [
            Gesto("clique", "w-2", 150, 112, "Código", "textfield", hora=10.0),
            Gesto("digitou", "w-2", hora=10.8),
            Gesto("teclas", "w-2", teclas="enter", hora=11.0),
        ],
    )
    assert [(p.acao, p.alvo, p.valor) for p in passos] == [("escrever", "Código", "10"), ("teclas", "enter", "")]
    assert passos[0].calcula == ("Cliente",)


def test_pagina_nova_num_computador_lento():
    """Aconteceu no Windows de verdade: com o Chrome acabando de abrir, uma leitura levou dois segundos. A pessoa já
    tinha clicado no campo do sistema, e o passo saiu como um clique sem nome na guia vazia."""

    def login(usuario):
        partes = campo("Usuário", 100, 100, "@s:1", usuario), no("button", "Entrar", 100, 200, ref_id="@s:2")
        return ler(arvore(*partes, titulo="Login"))

    passos = acompanhar(
        [
            (5.0, 9.9, ler(arvore(titulo="Nova guia"))),
            (10.0, 12.2, login("")),
            (12.6, 13.0, login("gabriel")),
            (14.2, 14.4, login("gabriel")),
        ],
        [
            Gesto("clique", "w-2", 150, 112, "Usuário:", "textfield", hora=12.0),
            Gesto("digitou", "w-2", hora=12.5),
            Gesto("clique", "w-2", 150, 212, "Entrar", "button", hora=14.0),
        ],
    )
    assert [(p.acao, p.alvo, p.valor, p.janela) for p in passos] == [
        ("escrever", "Usuário", "gabriel", "Login"),
        ("clicar", "Entrar", "", "Login"),
    ]


def do_site(titulo, *itens):
    pagina = no("document", titulo, 0, 60, 800, 540, children=list(itens), native_id={"value": "RootWebArea"})
    return ler(arvore(pagina, titulo=titulo))


def relatorio(cliente="", data="24/12/2026", endereco=""):
    return do_site(
        "Relatório",
        campo("Cliente", 100, 100, "@s:1", cliente),
        campo("Data", 100, 140, "@s:2", data),
        campo("Endereço", 100, 180, "@s:3", endereco),
        no("checkbox", "Com juros", 100, 220, ref_id="@s:4"),
        no("button", "Buscar", 100, 300, ref_id="@s:5"),
        no("button", "Exportar", 300, 300, ref_id="@s:6"),
    )


MENU = do_site("Início", no("button", "Relatórios", 100, 100, ref_id="@s:9"))
ABRE = Gesto("clique", "w-2", 150, 112, "Relatórios", "button", hora=2.0, letras=())
EXPORTA = Gesto("clique", "w-2", 350, 312, "Exportar", "button", hora=7.0, letras=())


@pytest.mark.parametrize(
    "letras, dela",
    [
        ((), []),
        ((4.6, 5.5), [("escrever", "Cliente", "Ana")]),  # o cursor já estava no campo quando a página abriu
        # Escreveu antes de a primeira leitura da página acabar: na dúvida, fica na lista, e quem confere é ela.
        ((3.9, 5.5), [("escrever", "Cliente", "Ana"), ("escrever", "Data", "24/12/2026")]),
    ],
)
def test_o_que_a_pagina_ja_trouxe_preenchido_nao_e_passo(letras, dela):
    """A página demorou a abrir, e a data de hoje, que o site põe sozinho, virava um passo da pessoa."""
    depois = relatorio("Ana") if dela else relatorio()
    leituras = [(1.0, 1.1, MENU), (2.5, 2.6, MENU), (3.8, 4.1, relatorio()), (6.0, 6.1, depois), (7.5, 7.6, depois)]
    if len(dela) > 1:  # e ela já aparece escrita na primeira
        leituras[2] = (3.8, 4.1, depois)
    passos = acompanhar(leituras, [ABRE, replace(EXPORTA, letras=letras)])
    achados = [(p.acao, p.alvo, p.valor) for p in passos if p.alvo != "Com juros"]
    assert achados == [("clicar", "Relatórios", ""), *dela, ("clicar", "Exportar", "")]
    assert ("Com juros" in {p.alvo for p in passos}) == (len(dela) > 1)


@pytest.mark.parametrize("letras, e_dela", [((), False), ((0.3, 1.6), True)])
def test_o_que_o_site_busca_depois_do_clique_nao_e_passo(letras, e_dela):
    """Depois de escolher o cliente, o site busca o endereço. Mas o que ela acabou de escrever também pode demorar a
    aparecer, e isso é dela."""
    cheia = relatorio("Ana", endereco="Rua do Porto")
    vazia = relatorio("Ana")
    passos = acompanhar(
        [(1.0, 1.1, vazia), (2.5, 2.6, vazia), (3.2, 3.3, cheia), (7.5, 7.6, cheia)],
        [Gesto("clique", "w-2", 150, 312, "Buscar", "button", hora=2.0, letras=letras), EXPORTA],
    )
    do_endereco = [("escrever", "Endereço", "Rua do Porto")] * e_dela
    assert [(p.acao, p.alvo, p.valor) for p in passos] == [
        ("clicar", "Buscar", ""),
        *do_endereco,
        ("clicar", "Exportar", ""),
    ]


class PessoaLigeira(Pessoa):
    """Num programa do próprio Windows, em que cada campo conta o texto dele. Não espera a leitura da tela."""

    def ponto(self, nome):
        return 200, 112 + 40 * list(self.erp.valores).index(nome)

    def entra(self, nome):
        self.erp.foco, self.chegou = nome, self.erp.valores[nome]
        self.ver(Gesto("foco", "w-1", *self.ponto(nome), papel=DIRETO, texto=self.chegou, hora=time.monotonic()))
        time.sleep(0.01)

    def escreve(self, valor):
        self.erp.escrever(f"@s:{self.erp.foco}", valor)
        self.ver(Gesto("digitou", "w-1", papel=DIRETO, hora=time.monotonic()))
        time.sleep(0.02)

    def sai(self, teclas="", para=""):
        nome, agora = self.erp.foco, self.erp.valores[self.erp.foco]
        if agora != self.chegou:
            self.ver(Gesto("campo", "w-1", *self.ponto(nome), papel=DIRETO, texto=agora, hora=time.monotonic()))
        if teclas:
            self.ver(Gesto("teclas", "w-1", papel=DIRETO, teclas=teclas, hora=time.monotonic()))
            self.erp.apertar(teclas)
            if (veio := self.erp.valores[nome]) not in ("", agora):
                gesto = Gesto("preenchido", "w-1", *self.ponto(nome), papel=DIRETO, texto=veio, hora=time.monotonic())
                self.ver(gesto)
        if para or teclas == "enter":
            self.entra(para or self.erp.foco)


@pytest.mark.parametrize("demora", [0.0, 0.2])
def test_quem_trabalha_rapido_num_computador_lento(sala, demora):
    """A pessoa lança tudo em menos tempo do que ele leva para ler a tela uma vez, e o programa grava e limpa os
    campos. O que ela escreveu não pode se perder, e o nome do cliente é o programa que traz."""
    erp, f, _, ensinar, _ = sala
    erp.antigo = True
    de_verdade = erp.arvore

    def arvore(*partes, **resto):
        lida = de_verdade(*partes, **resto)
        time.sleep(demora)
        return lida

    erp.arvore = arvore

    def gestos(p):
        rapida = PessoaLigeira(erp)
        rapida.ver = p.ver
        rapida.entra("Número")
        rapida.escreve("10")
        erp.foco = "Número"
        rapida.sai(teclas="enter")  # o programa traz o cliente e passa para o Vendedor
        rapida.escreve("Ana")
        rapida.sai(teclas="f10")  # grava e limpa tudo

    licao = ensinar("lançar pedido", gestos)
    assert [(p.acao, p.alvo, p.valor) for p in licao.passos] == [
        ("escrever", "Número", "10"),
        ("escrever", "Vendedor", "Ana"),
        ("teclas", "f10", ""),
    ]
    assert licao.passos[0].depois == "enter" and len(erp.salvos) == 1


def test_itens_digitados_numa_grade_antiga_viram_um_passo():
    """Ela chegou à grade com o Enter do campo anterior. Cada célula é uma caixinha que abre e some, às vezes sem dar
    tempo de uma leitura, e o último item ainda está aberto quando ela aperta F10."""
    from piko.assistente.aprendiz import Olheiro
    from piko.licoes import ITENS
    from piko.tela import Caixa, ler

    def tela(codigo=""):
        lida = ler(arvore(campo("Código", 100, 100, "@s:1", codigo), titulo="Pedido"))
        return replace(lida, tabelas=(Caixa(100, 200, 400, 180),))

    j = {"id": "w-2", "title": "Pedido", "bounds": {"x": 0, "y": 0, "width": 800, "height": 600}, "is_focused": True}
    o = Olheiro(SimpleNamespace(janelas=lambda: [j]), lambda id_: tela(), lambda j: True)
    o.leituras.extend((hora, hora + 0.1, j, tela(codigo), None) for hora, codigo in ((9.0, ""), (15.0, "10")))
    o.acabou.set()
    direto = {"papel": DIRETO}
    for gesto in (
        Gesto("foco", "w-2", 150, 112, hora=10.0, **direto),
        Gesto("campo", "w-2", 150, 112, hora=11.0, texto="10", **direto),
        Gesto("teclas", "w-2", teclas="enter", hora=11.0, **direto),
        Gesto("foco", "w-2", 300, 290, hora=11.1),  # a grade
        Gesto("foco", "w-2", 200, 230, hora=12.0, **direto),  # a caixinha da célula
        Gesto("digitou", "w-2", hora=12.1, **direto),
        Gesto("campo", "w-2", 200, 230, hora=12.5, texto="Água 20L", **direto),
        Gesto("foco", "w-2", 300, 290, hora=12.5),
        Gesto("foco", "w-2", 400, 230, hora=13.0, **direto),
        Gesto("campo", "w-2", 400, 230, hora=13.5, texto="5", **direto),
        Gesto("teclas", "w-2", teclas="enter", hora=13.5, **direto),
        Gesto("teclas", "w-2", teclas="f10", hora=14.0),
    ):
        o.hora = gesto.hora
        o._anotar(gesto)
    assert [(p.acao, p.alvo) for p in o.passos] == [
        ("escrever", "Código"),
        ("teclas", "enter"),
        ("completar", ITENS),
        ("teclas", "f10"),
    ]


@pytest.mark.parametrize(("marcado", "cliques", "ficou"), [(False, 1, "sim"), (None, 1, "sim"), (None, 2, "não")])
def test_caixa_de_marcar_conta_no_clique(marcado, cliques, ficou):
    """O clique que fecha a janela veio logo depois: não houve leitura com a caixa marcada. E o programa, ocupado, pode
    não ter respondido como ela estava."""
    from piko.assistente.aprendiz import Olheiro

    def tela():
        caixa = campo("Com juros", 100, 100, "@s:1", papel="checkbox")
        return ler(arvore(caixa, no("button", "Confirmar", 100, 200, ref_id="@s:2"), titulo="Baixar"))

    j = {"id": "w-2", "title": "Baixar", "bounds": {"x": 0, "y": 0, "width": 800, "height": 600}, "is_focused": True}
    o = Olheiro(SimpleNamespace(janelas=lambda: [j]), lambda id_: tela(), lambda j: True)
    o.leituras.append((9.0, 9.5, j, tela(), None))
    o.acabou.set()
    caixa = Gesto("clique", "w-2", 150, 112, "Com juros" if marcado is not None else "", hora=10.0, marcado=marcado)
    for gesto in (*[caixa] * cliques, Gesto("clique", "w-2", 150, 212, "Confirmar", "button", hora=10.4)):
        o.hora = gesto.hora
        o._anotar(gesto)
    assert [(p.acao, p.alvo, p.valor) for p in o.passos] == [
        ("escrever", "Com juros", ficou),
        ("clicar", "Confirmar", ""),
    ]


def test_total_que_so_vem_com_um_campo_mais_adiante(sala):
    """Quem ensina rápido num computador lento faz parecer que o total veio do primeiro campo. Ao repetir, ele não pode
    parar ali. Mas também não grava sem o total."""
    erp, f, cartoes, ensinar, _ = sala
    erp.antigo = True
    licao = ensinar("lançar pedido do cliente 10", lanca_com_enter)
    primeiro, *resto = licao.passos
    f.licoes.guardar(replace(licao, passos=(replace(primeiro, calcula=("Cliente", "Total")), *resto)))
    de_verdade, erp.so_no_vendedor = erp.escrever, True

    def escrever(ref, valor):
        de_verdade(ref, valor)
        erp.valores["Total"] = "120,00" if erp.valores["Vendedor"] and erp.so_no_vendedor else ""

    erp.escrever = escrever
    f.novo_pedido("Lança pedido do cliente 20")
    f.tarefas_ensinadas("Lança pedido do cliente 20")
    dados = {"licao": "l1", "valores": [{"campo": "Número", "valor": "20"}], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", dados)
    assert not erro and erp.salvos[-1]["Total"] == "120,00", saida
    erp.so_no_vendedor, antes = False, len(erp.salvos)
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "devia preencher Total" in saida and "do_passo 3" in saida and len(erp.salvos) == antes


def test_codigo_que_vira_o_nome_no_proprio_campo(sala):
    """Ela digita 3 e o campo mostra Ana Lima. O que se repete é o 3, ou o 4, e um código que não existe não passa."""
    erp, f, cartoes, ensinar, _ = sala
    erp.troca_nome = True

    def gestos(p):
        rapida = PessoaLigeira(erp)
        rapida.ver = p.ver
        rapida.entra("Vendedor")
        rapida.escreve("3")
        erp.foco = "Vendedor"
        rapida.sai(teclas="enter")
        time.sleep(0.15)
        rapida.sai(teclas="f10")

    licao = ensinar("lançar comissão do vendedor 3", gestos)
    vendedor = licao.passos[0]
    assert (vendedor.alvo, vendedor.valor, vendedor.muda, vendedor.calcula) == ("Vendedor", "3", True, ("Vendedor",))
    f.novo_pedido("lança a comissão do vendedor 4")
    f.tarefas_ensinadas("lança a comissão")
    for valor, nome in (("4", "Rui"), ("Rui", "Rui")):
        dados = {"licao": "l1", "valores": [{"campo": "Vendedor", "valor": valor}], "do_passo": 1}
        saida, erro = f.usar("seguir_licao", dados)
        assert not erro and erp.salvos[-1]["Vendedor"] == nome, saida
        assert dict(cartoes[-1][1])["Vendedor"] == nome  # quem autoriza vê o nome
    antes = len(erp.salvos)
    saida, erro = f.usar("seguir_licao", {**dados, "valores": [{"campo": "Vendedor", "valor": "99"}]})
    assert erro and "não reconheceu “99” em Vendedor" in saida and len(erp.salvos) == antes


def test_enter_que_faz_o_programa_gerar_o_numero(sala):
    """Cliente, Enter, e outro Enter no Número vazio para o sistema numerar. Sem esse Enter, o pedido ficaria sem
    número. Com um número já escrito, ele abriria outro pedido."""
    erp, f, cartoes, ensinar, _ = sala
    erp.gera_numero = True

    def gestos(p):
        rapida = PessoaLigeira(erp)
        rapida.ver = p.ver
        rapida.entra("Cliente")
        rapida.escreve("BAR DO PORTO")
        erp.foco = "Cliente"
        rapida.sai(teclas="enter")
        p.espera()
        rapida.sai(teclas="enter")  # no Número, vazio
        p.espera()
        rapida.escreve("Ana")
        p.espera()  # o Total aparece aqui, e o F10 limpa a tela
        rapida.sai(teclas="f10")

    licao = ensinar("lançar pedido", gestos)
    assert [(p.acao, p.alvo, p.depois, p.calcula) for p in licao.passos] == [
        ("escrever", "Cliente", "enter", ()),
        ("teclas", "enter", "", ("Número",)),
        ("escrever", "Vendedor", "", ("Total",)),
        ("teclas", "f10", "", ()),
    ]
    assert licao.passos[1].descrever() == "apertar enter em Número, que o programa preenche"
    f.novo_pedido("lança um pedido pra Padaria Sol")
    f.tarefas_ensinadas("lança um pedido")
    cartoes.clear()
    dados = {"licao": "l1", "valores": [{"campo": "Cliente", "valor": "PADARIA SOL"}], "do_passo": 1}
    saida, erro = f.usar("seguir_licao", dados)
    assert not erro, saida
    assert (erp.salvos[-1]["Cliente"], erp.salvos[-1]["Número"]) == ("PADARIA SOL", "1002")
    assert not any("enter" in titulo for titulo, *_ in cartoes)  # esse Enter não grava
    assert dict(cartoes[-1][1])["Número"] == "1002"  # e quem autoriza vê o número novo
    erp.valores["Número"], antes = "77", len(erp.salvos)
    saida, erro = f.usar("seguir_licao", dados)
    assert erro and "Número já está com 77" in saida and len(erp.salvos) == antes


def test_numero_que_o_programa_gera_no_enter_nao_vira_passo_nem_conta_da_filial():
    """“Filial, Enter, Enter” e o sistema põe o número. Se a lição esperasse o número logo depois da filial, parava ali:
    ele só vem com o segundo Enter."""
    from piko.assistente.aprendiz import Olheiro

    def tela(**valores):
        campos = [campo(n, 100, 100 + 40 * i, f"@s:{n}", valores.get(n, "")) for i, n in enumerate(lugar)]
        return ler(arvore(*campos, titulo="Pedido"))

    lugar = {"Filial": 112, "Numero": 152, "Cliente": 192}
    j = {"id": "w-2", "title": "Pedido", "bounds": {"x": 0, "y": 0, "width": 800, "height": 600}, "is_focused": True}
    o = Olheiro(SimpleNamespace(janelas=lambda: [j]), lambda id_: tela(), lambda j: True)
    for hora, valores in (
        (9.0, {}),
        (12.5, {"Filial": "1"}),
        (14.5, {"Filial": "1", "Numero": "1001"}),
        (18.0, {"Filial": "1", "Numero": "1001", "Cliente": "10"}),
    ):
        o.leituras.append((hora, hora + 0.1, j, tela(**valores), None))
    o.acabou.set()

    def gesto(tipo, nome, hora, **resto):
        g = Gesto(tipo, "w-2", 200, lugar[nome], papel=DIRETO, hora=hora, **resto)
        o.hora = hora
        o._anotar(g)

    gesto("foco", "Filial", 10.0)
    gesto("campo", "Filial", 11.0, texto="1")
    gesto("teclas", "Filial", 11.0, teclas="enter")
    gesto("foco", "Numero", 11.1)
    gesto("teclas", "Numero", 13.0, teclas="enter")
    gesto("preenchido", "Numero", 13.1, texto="1001")
    gesto("foco", "Cliente", 13.1)
    gesto("campo", "Cliente", 16.0, texto="10")
    gesto("teclas", "Cliente", 16.0, teclas="enter")
    o._voltar(99.0)
    o._juntar_campos("w-2")
    assert [(p.acao, p.alvo, p.valor, p.calcula) for p in o.passos] == [
        ("escrever", "Filial", "1", ()),
        ("teclas", "enter", "", ()),
        ("teclas", "enter", "", ("Numero",)),
        ("escrever", "Cliente", "10", ()),
        ("teclas", "enter", "", ()),
    ]


def test_menu_que_some_com_o_clique_nao_se_perde(sala):
    """Aconteceu no Windows de verdade: a janelinha do menu fechou antes de dar para ler."""
    erp, f, cartoes, ensinar, _ = sala

    def gestos(p):
        p.ver(Gesto("clique", "w-99", 40, 90, "&Baixar título\tCtrl+B", "menuitem", hora=1.0))
        time.sleep(0.1)
        p.clica("Vendedor")
        p.ver(Gesto("clique", "w-98", 150, 260, "Ana", "listitem", hora=5.0))  # escolheu na lista aberta
        erp.escrever("@s:Vendedor", "Ana")
        time.sleep(0.1)
        p.ver(Gesto("clique", "w-97", 700, 500, "", "", hora=9.0))  # não deu para saber o que era
        time.sleep(0.05)

    licao = ensinar("baixar título", gestos)
    assert [(p.acao, p.alvo, p.valor) for p in licao.passos] == [
        ("clicar", "Baixar título", ""),
        ("escrever", "Vendedor", "Ana"),
    ]
    assert licao.passos[0].janela == "Contas a Receber"
    assert any("perdi um clique" in texto for _, texto in cartoes[-1][1])
