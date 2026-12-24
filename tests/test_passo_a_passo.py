"""Uma tarefa que atravessa vários programas: abrir o Chrome, entrar no sistema, exportar, abrir o arquivo e salvar."""

import datetime as dt
import json
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
from computador import ENDERECO, LISTA, Computador, Pessoa  # noqa: E402

from piko.assistente import aprendiz, ensino, lugares  # noqa: E402
from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.licoes import NA_TABELA, Licoes, Passo, escrever, etapas, interpretar  # noqa: E402
from piko.texto import normalizar  # noqa: E402

HOJE = dt.date.today()
DE, ATE = HOJE.replace(day=1).strftime("%d/%m/%Y"), HOJE.strftime("%d/%m/%Y")


@pytest.fixture
def mesa(tmp_path, monkeypatch):
    """(computador, ferramentas, cartões, ensinar), onde `ensinar(nome, gestos)` faz uma aula inteira."""
    monkeypatch.setenv("PIKO_PASTA", str(tmp_path / "piko"))
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    for nome in ("ASSENTA", "PAUSA", "AVISO"):
        monkeypatch.setattr(aprendiz, nome, 0.02)
    monkeypatch.setattr(ensino, "ABRE", 0.6)
    monkeypatch.setattr(ensino, "ABRE_PROGRAMA", 1.5)
    monkeypatch.setattr(ensino, "BAIXA", 1.5)
    monkeypatch.setattr(lugares, "_pastas_provaveis", lambda: [downloads])
    pc, cartoes = Computador(downloads), []

    def autorizar(titulo, detalhes, sempre=""):
        cartoes.append(titulo)
        return autorizar.resposta(titulo) if callable(autorizar.resposta) else autorizar.resposta

    autorizar.resposta = True
    f = Ferramentas(pc, autorizar)
    f.vez.esperar = lambda *_: None
    f.licoes = Licoes(tmp_path / "licoes", prontas=None)
    f.abrir_endereco, f.abrir_caminho = pc.abrir_endereco, pc.abrir_arquivo
    monkeypatch.setattr("piko.assistente.ferramentas.NO_WINDOWS", False)
    monkeypatch.setattr(ensino, "NO_WINDOWS", False)
    monkeypatch.setattr("piko.assistente.ferramentas.digitar", pc.digitar)
    monkeypatch.setattr("piko.assistente.mesa.ponto_livre", lambda *_: True)
    monkeypatch.setattr(
        "piko.assistente.ferramentas.time", SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic)
    )

    def ensinar(nome, gestos):
        pessoa, pronta = Pessoa(pc), threading.Event()

        def espiar(parar, ao_ver, pousar):
            pessoa.ver = ao_ver
            pronta.set()
            parar.wait()

        def acompanhar(titulo, olheiro):
            pessoa.olheiro = olheiro
            olheiro.espiar, olheiro.foto = espiar, None
            olheiro.comecar()
            pronta.wait()
            gestos(pessoa)
            olheiro.terminar()
            return True

        f.acompanhar = acompanhar
        return f.ensinar_como(nome)

    f.pc, f.cartoes, f.autorizacao = pc, cartoes, autorizar
    return f, ensinar


def exportar(p):
    p.abre_o_chrome()
    p.vai_para(ENDERECO + "/")
    p.escreve("Usuário", "gabriel")
    p.escreve("Senha", "segredo")
    p.clica("Entrar")
    p.clica("Relatórios")
    p.clica("Base de vendas")
    p.escreve("De", DE)
    p.escreve("Até", ATE)
    p.clica("Exportar para Excel")
    p.abre_o_arquivo(sorted(p.pc.downloads.iterdir())[-1])
    p.muda_a_nota("Produto;Valor\nÁgua 20L;13,00\n")
    p.aperta("ctrl+s")


def resumo(licao):
    return [(p.acao, p.alvo) for p in licao.passos]


def test_cada_programa_site_e_arquivo_vira_um_passo(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    nomes = [nome for nome, _ in etapas(licao.passos)]
    assert nomes[:4] == ["Abrir o Chrome", "Abrir o Saibweb", "Entrar no Saibweb", "No Saibweb"], nomes
    assert nomes[4:] == ["Abrir o arquivo baixado", "No arquivo baixado"], nomes
    assert resumo(licao) == [
        ("abrir", "Chrome"),
        ("abrir", "Saibweb"),
        ("escrever", "Usuário"),
        ("completar", "escrever num lugar que eu não consigo ler"),  # a senha: ele nem olha o que é
        ("clicar", "Entrar"),
        ("clicar", "Relatórios"),
        ("clicar", "Base de vendas"),
        ("escrever", "De"),
        ("escrever", "Até"),
        ("clicar", "Exportar para Excel"),
        ("abrir", "base_vendas_20261223.txt"),
        ("escrever", "Editor de texto"),
        ("teclas", "ctrl+s"),
    ], licao.descrever()
    site, arquivo = licao.passos[1], licao.passos[10]
    assert site.endereco == ENDERECO + "/" and arquivo.arquivo.endswith("base_vendas*.txt")
    assert "segredo" not in escrever(licao) and "gabriel" not in escrever(licao)
    assert interpretar(escrever(licao), "x").passos == licao.passos


def outro_dia(f, logado=True):
    """Tudo fechado, como na manhã seguinte."""
    f.pc.fechar_tudo()
    f.pc.logado = logado
    f.pc.diario.clear()
    f.cartoes.clear()
    f.novo_pedido("exportar a base de vendas")


NOTA = {"editor de texto": "Produto;Valor\nÁgua 20L;14,00\n"}


def test_repete_tudo_com_as_janelas_fechadas(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    andou = []
    f.andou = lambda licao, i, estado: andou.append((i, estado))
    outro_dia(f)
    saida = f.repetir(licao, NOTA)
    assert saida["feito"] and f.pc.exportados == [(DE, ATE)] * 2
    novo = sorted(f.pc.downloads.iterdir())[-1]
    assert novo.name == "base_vendas_20261224.txt" and "14,00" in novo.read_text(encoding="utf-8")  # o de agora
    assert "13,00" in (f.pc.downloads / "base_vendas_20261223.txt").read_text(encoding="utf-8")
    assert ("site", ENDERECO + "/") in f.pc.diario and ("abrir", "chrome") in f.pc.diario
    assert f.cartoes == ["Apertar ctrl+s em base_vendas_20261224.txt - Bloco de Notas?"]  # só o que grava pergunta
    assert andou[0] == (0, "agora") and andou[-1] == (len(licao.passos), "pronto")


def test_com_tudo_aberto_so_traz_para_a_frente(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    f.pc.diario.clear()
    f.pc.ir_para(ENDERECO + "/")
    f.novo_pedido("exportar a base de vendas")
    licao = interpretar(escrever(licao).replace(f'"{ENDERECO}/"', f'"{ENDERECO}/inicio"'), "x")  # a página de agora
    f.repetir(licao, NOTA)
    assert not [x for x in f.pc.diario if x[0] in ("abrir", "site")]


def test_sessao_vencida_espera_a_pessoa_entrar(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    outro_dia(f, logado=False)
    falas = []

    def falar(texto):
        falas.append(texto)
        f.pc.senha = "segredo"
        threading.Timer(0.4, lambda: f.pc.acionar("Entrar")).start()

    f.falar, andou = falar, []
    f.andou = lambda licao, i, estado: andou.append((i, estado))
    parada = iter([100, 700, 1500, 2600])  # ela entrou, e ainda fechou o “Salvar a senha?” do navegador
    olhadas = []
    f.vez.entrada = lambda: (0, olhadas.append(next(parada, 9000)) or olhadas[-1])
    f.repetir(licao, NOTA)
    assert olhadas[:4] == [100, 700, 1500, 2600]  # só seguiu depois de dois segundos sem ela mexer
    assert "Entre com a sua senha" in falas[0] and len(f.pc.exportados) == 2
    assert andou[2:5] == [(2, "agora"), (2, "espera"), (5, "agora")]
    assert not any("Usuário" in x or "segredo" in x for x in f.pc.diario)  # no login, quem escreve é ela


def test_logo_depois_do_login_um_clique_dela_nao_para_a_tarefa(mesa):
    """O navegador ainda pergunta se guarda a senha, e ela responde com ele já trabalhando."""
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    outro_dia(f, logado=False)
    acionar, mexidas = f.pc.acionar, [ensino.PessoaNoComando()]
    f.falar = lambda texto: setattr(f.pc, "senha", "segredo") or acionar("Entrar")

    def tropecar(nome):
        if nome == "Relatórios" and mexidas:
            raise mexidas.pop()
        return acionar(nome)

    f.pc.acionar = tropecar
    f.repetir(licao, NOTA)
    assert not mexidas and f.pc.exportados == [(DE, ATE)] * 2


def test_arquivo_que_nao_chega_para_e_explica(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    outro_dia(f)
    acionar = f.pc.acionar
    f.pc.acionar = lambda nome: None if nome.startswith("Exportar") else acionar(nome)
    with pytest.raises(ensino.NaoDeu, match=r"passo 11 de 13.*não chegou.*base_vendas\*\.txt"):
        f.repetir(licao, NOTA)


def test_clique_dela_no_meio_nao_para_a_tarefa(mesa):
    """“O uso dele deveria sobrepor o meu”: ele espera ela terminar e faz o passo, até três vezes."""
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    outro_dia(f)
    acionar, cliques = f.pc.acionar, [ensino.PessoaNoComando()] * 2

    def tropecar(nome):
        if nome.startswith("Exportar") and cliques:
            raise cliques.pop()
        return acionar(nome)

    f.pc.acionar = tropecar
    f.repetir(licao, NOTA)
    assert not cliques and f.pc.exportados == [(DE, ATE)] * 2
    outro_dia(f)
    cliques += [ensino.PessoaNoComando()] * 9
    with pytest.raises(ensino.PessoaNoComando):
        f.repetir(licao, NOTA)
    assert len(cliques) == 9 - ensino.REFAZ - 1


def test_continua_de_onde_parou(mesa):
    f, ensinar = mesa
    licao = ensinar("exportar a base de vendas", exportar)
    outro_dia(f)
    acionar, andou, defeito = f.pc.acionar, [], [ensino.PessoaNoComando("outra janela", no_meio=True)]
    f.andou = lambda licao, i, estado: andou.append((i, estado))

    def tropecar(nome):
        if nome.startswith("Exportar") and defeito:
            raise defeito.pop()
        return acionar(nome)

    f.pc.acionar = tropecar
    with pytest.raises(ensino.PessoaNoComando):  # ela trocou de janela, e ele parou no meio do que digitava
        f.repetir(licao, NOTA)
    assert andou[-1] == (9, "parou") and f.parada[2] == 10 and len(f.pc.exportados) == 1
    f.novo_pedido("continua")
    f.pc.diario.clear()
    f.continuar()
    assert f.pc.exportados == [(DE, ATE)] * 2 and andou[-1] == (13, "pronto") and not f.parada
    assert not [x for x in f.pc.diario if x[0] in ("abrir", "site")]  # não começou de novo
    novo = sorted(f.pc.downloads.iterdir())[-1]
    assert "14,00" in novo.read_text(encoding="utf-8")  # o valor pedido no começo ainda vale

    outro_dia(f)
    defeito.append(ensino.NaoDeu("a página não respondeu"))
    with pytest.raises(ensino.NaoDeu, match="passo 10 de 13"):
        f.repetir(licao, NOTA)
    acionar("Exportar para Excel")  # ela mesma exporta
    f.continuar(pula=True)
    assert len(f.pc.exportados) == 3 and not f.parada
    f.parada = licao, {}, 13
    f.continuar(pula=True)  # o que faltava era o último, e ela já fez
    assert not f.parada and andou[-1] == (13, "pronto")


@pytest.mark.parametrize("protege", [False, True])
@pytest.mark.parametrize("pergunta", [False, True])
def test_o_arquivo_baixado_abre_no_excel(mesa, pergunta, protege):
    """O Excel abre vazio, pode perguntar da extensão e mostra o que veio da internet sem deixar mexer. Outro dia ele
    pode não perguntar nada, e a tarefa segue do mesmo jeito."""
    f, ensinar = mesa
    f.pc.logado, f.pc.extensao, f.pc.pergunta, f.pc.protege = True, "xls", pergunta, protege

    def gestos(p):
        p.abre_o_chrome()
        p.vai_para(ENDERECO + "/")
        p.clica("Base de vendas")
        p.clica("Exportar para Excel")
        p.abre_no_excel(sorted(p.pc.downloads.iterdir())[-1])
        p.aperta("ctrl+s")

    licao = ensinar("exportar a base para o Excel", gestos)
    depois = [("clicar", "Sim")] * pergunta + [("clicar", "Habilitar Edição")] * protege + [("teclas", "ctrl+s")]
    assert resumo(licao)[4:] == [("abrir", "base_vendas_20261223.xls"), *depois], licao.descrever()
    assert [n for n, _ in etapas(licao.passos)][3:] == ["Abrir o arquivo baixado", "No arquivo baixado"]
    assert licao.passos[4].arquivo.endswith("base_vendas*.xls") and interpretar(escrever(licao), "x") == licao

    for pergunta_agora, protege_agora in {(pergunta, protege), (False, False), (pergunta, False)}:
        f.pc.pergunta, f.pc.protege = pergunta_agora, protege_agora
        outro_dia(f)
        f.pc.nova("Metas do ano.xlsx - Excel", "excel")  # outra planilha dela, que não tem nada com isso
        assert f.repetir(licao, {})["feito"]
        novo = sorted(f.pc.downloads.iterdir())[-1].name
        assert f.pc.salvos[-1].startswith(novo) and "Metas" not in f.pc.salvos[-1]
        assert len(f.cartoes) == 1 and "ctrl+s" in f.cartoes[0]  # abrir não pergunta: ela já abriu assim na aula


def test_num_computador_lento_o_bloco_de_notas_abre_sem_titulo(mesa):
    f, ensinar = mesa
    (f.pc.downloads / "vendas.txt").write_text("Produto;Valor\n", encoding="utf-8")

    def gestos(p):
        p.abre_o_arquivo(f.pc.downloads / "vendas.txt", devagar=True)
        p.muda_a_nota("conferido")
        p.aperta("ctrl+s")

    licao = ensinar("conferir as vendas", gestos)
    assert resumo(licao) == [("abrir", "vendas.txt"), ("escrever", "Editor de texto"), ("teclas", "ctrl+s")]
    assert licao.passos[0].arquivo.endswith("vendas*.txt")  # acabou de nascer: outro dia, vale o mais novo


@pytest.mark.parametrize("salva", [True, False])
def test_o_que_ela_escreve_num_bloco_novo_nao_e_um_arquivo_que_ela_abriu(mesa, salva):
    """O título muda para a primeira linha enquanto ela escreve, e para o nome que ela dá quando salva."""
    f, ensinar = mesa

    def gestos(p):
        p.pela_barra_de_tarefas()
        j = p.pc.nova("Sem título - Bloco de Notas", "notepad")
        p.espera()
        p.ver(aprendiz.Gesto("clique", j["id"], 300, 300, "Editor de texto", "textfield", hora=time.monotonic()))
        p.espera(0.1)
        j.update(title="*comprar água - Bloco de Notas", texto="comprar água")
        p.ver(aprendiz.Gesto("digitou", j["id"], hora=time.monotonic()))
        p.espera()
        if salva:
            p.ver(aprendiz.Gesto("teclas", j["id"], teclas="ctrl+s", hora=time.monotonic()))
            j["title"] = "lista.txt - Bloco de Notas"
            (f.pc.downloads / "lista.txt").write_text("comprar água", encoding="utf-8")
            p.espera()

    licao = ensinar("anotar", gestos)
    passos = [("abrir", "Sem título"), ("escrever", "Editor de texto"), ("teclas", "ctrl+s")]
    assert resumo(licao) == passos[: 3 if salva else 2], licao.descrever()


def test_ligar_macro_sempre_pede_o_cartao(mesa):
    """“Habilitar Conteúdo” roda o que vier dentro do arquivo baixado."""
    from piko.licoes import Passo

    f, _ = mesa
    passos = [Passo("clicar", "Habilitar Conteúdo", "a - Excel"), Passo("completar", "x", "b - Excel")]
    assert f._grava("Habilitar conteúdo") and not f._grava("Habilitar Edição")
    assert not ensino._marcar_o_que_abre(passos)[0].abre


def test_o_nome_que_ela_deu_nao_se_perde_quando_o_excel_abre_vazio(mesa):
    f, ensinar = mesa
    f.pc.logado, f.pc.extensao = True, "xlsx"

    def gestos(p):
        p.abre_o_chrome()
        p.vai_para(ENDERECO + "/vendas")
        p.clica("Base de vendas")
        p.clica("Exportar para Excel")
        p.olheiro.pedir("novo", "Abrir no Excel")
        p.espera(0.1)
        p.abre_no_excel(sorted(p.pc.downloads.iterdir())[-1])

    licao = ensinar("exportar", gestos)
    assert etapas(licao.passos)[-1][0] == "Abrir no Excel" and licao.passos[-1].arquivo


def test_o_caminho_pela_busca_nao_vira_passo(mesa):
    """Ela procura o sistema no Google e clica no resultado. Outro dia, basta abrir o sistema."""
    f, ensinar = mesa
    f.pc.logado = True

    def gestos(p):
        p.abre_o_chrome()
        p.vai_para("https://www.google.com.br/search?q=saibweb")
        p.clica("Saibweb | Sistema de gestão")
        p.clica("Relatórios")

    licao = ensinar("abrir os relatórios", gestos)
    assert resumo(licao) == [("abrir", "Chrome"), ("abrir", "Saibweb"), ("clicar", "Relatórios")]


def test_janela_por_onde_ela_so_passou_nao_vira_passo(mesa):
    f, ensinar = mesa
    f.pc.logado = True
    f.pc.nova("Conversa com Ana", "whatsapp")
    f.pc.abrir_chrome()
    f.pc.ir_para(ENDERECO + "/")
    chrome = f.pc.frente

    def gestos(p):
        p.pc.frente = "w-1"  # olhou uma mensagem e voltou
        p.espera()
        p.pc.frente = chrome
        p.espera()
        p.clica("Base de vendas")

    licao = ensinar("ver as vendas", gestos)
    assert resumo(licao) == [("abrir", "Saibweb"), ("clicar", "Base de vendas")]  # o site ela pode fechar um dia


def test_ela_apaga_da_nome_e_separa_os_passos(mesa):
    f, ensinar = mesa
    f.pc.logado = True

    def gestos(p):
        p.abre_o_chrome()
        p.vai_para(ENDERECO + "/")
        p.clica("Cadastros")  # sem querer
        vista = p.olheiro.passos
        p.olheiro.pedir("apagar", len(vista) - 1, vista[-1])
        p.olheiro.pedir("novo", "Escolher o relatório")
        p.espera(0.1)
        p.clica("Base de vendas")
        p.olheiro.pedir("nome", 1, "Entrar no meu ERP")
        p.espera(0.1)

    licao = ensinar("ver as vendas", gestos)
    assert [p.alvo for p in licao.passos] == ["Chrome", "Saibweb", "Base de vendas"]
    assert [nome for nome, _ in etapas(licao.passos)] == ["Abrir o Chrome", "Entrar no meu ERP", "Escolher o relatório"]


MODULOS = ("Cadastro de clientes", "Vendas com impostos", "Vendas sem impostos", "Contas a receber")


@pytest.mark.parametrize("de_botao", [False, True], ids=["caixa", "botao"])
@pytest.mark.parametrize("como", [{}, {"rapida": True}, {"filtro": "vendas com"}], ids=["clique", "rapida", "enter"])
def test_a_lista_do_site_vira_um_passo_so(mesa, de_botao, como):
    """Aconteceu no ERP de verdade: o texto escrito na caixa parecia certo, e o site só aceita a opção escolhida."""
    f, ensinar = mesa
    f.pc.logado, f.pc.modulos, f.pc.de_botao = True, MODULOS, de_botao

    def aula(p):
        p.abre_o_chrome()
        p.vai_para(ENDERECO + "/")
        p.clica("Base de vendas")
        p.escolhe("Vendas com impostos", **como)
        p.escreve("De", DE)
        p.clica("Exportar para Excel")

    licao = ensinar("exportar a base", aula)
    assert resumo(licao)[2:] == [
        ("clicar", "Base de vendas"),
        ("escrever", LISTA),
        ("escrever", "De"),
        ("clicar", "Exportar para Excel"),
    ], licao.descrever()
    assert licao.passos[3].valor == "Vendas com impostos"
    f.pc.modulo = ""
    outro_dia(f)
    assert f.repetir(licao, {})["feito"] and f.pc.modulo == "Vendas com impostos"
    outro_dia(f)
    f.ouvir("agora as vendas sem impostos", da_pessoa=True)
    assert f.repetir(licao, {normalizar(LISTA): "vendas sem imposto"})["feito"]
    assert f.pc.modulo == "Vendas sem impostos"


@pytest.fixture
def na_lista(mesa):
    """(ferramentas, usar), já na página que tem a lista, com uma opção escolhida."""
    f, _ = mesa
    f.pc.logado, f.pc.modulos, f.pc.modulo = True, MODULOS, "Contas a receber"
    f.pc.abrir_chrome()
    f.pc.ir_para(ENDERECO + "/vendas")
    f.novo_pedido("escolhe o módulo")
    (j,) = json.loads(f.usar("listar_janelas", {})[0])["janelas"]

    def usar(nome, **dados):
        return json.loads(f.usar(nome, {"janela": j["id"], **dados})[0])

    f.lido = usar("ler_tela", procurar="")["conteudo_da_tela"]
    return f, usar


@pytest.mark.parametrize("de_botao", [False, True], ids=["caixa", "botao"])
def test_clica_na_lista_e_depois_na_opcao(na_lista, de_botao):
    f, usar = na_lista
    f.pc.de_botao = de_botao
    aberta = usar("clicar", botao=LISTA)
    assert aberta.get("tela", aberta)["conteudo_da_tela"]["lista_aberta"] == list(MODULOS), aberta
    usar("clicar", botao="Vendas sem impostos")
    assert f.pc.modulo == "Vendas sem impostos" and not f.pc.aberta


def test_opcao_que_nao_existe_diz_quais_ha(na_lista):
    f, usar = na_lista
    (campo,) = [c for c in f.lido["campos"] if c["nome"] == LISTA]
    assert (campo["tipo"], campo["valor"]) == ("lista", "Contas a receber")
    (feito,) = usar("preencher", campos=[{"campo": campo["id"], "valor": "folha de pagamento"}])["campos"]
    assert not feito["conferido"] and "Vendas com impostos" in feito["motivo"]
    assert f.pc.modulo == "Contas a receber" and not f.pc.aberta


def test_nao_escolhe_outra_opcao_se_a_pagina_andou(na_lista, monkeypatch):
    """A faixa do navegador some, a página sobe, e onde estava uma opção já está outra."""
    f, usar = na_lista
    ali = iter(["Vendas sem impostos", "Vendas com impostos"])
    monkeypatch.setattr("piko.assistente.ferramentas.opcao_no_ponto", lambda x, y: next(ali))
    (campo,) = [c for c in f.lido["campos"] if c["nome"] == LISTA]
    (feito,) = usar("preencher", campos=[{"campo": campo["id"], "valor": "vendas com imposto"}])["campos"]
    assert feito["conferido"] and f.pc.modulo == feito["ficou"] == "Vendas com impostos" and not list(ali)


@pytest.mark.parametrize(
    ("linha", "pedido", "sempre"),
    [
        ("59 - RELATÓRIO DE VENDAS COM IMPOSTOS", "vou te ensinar a exportar a base de vendas", True),
        ("PADARIA SOL", "vou te ensinar a abrir o pedido", False),
        ("Cliente Padaria Sol", "abrir o cliente", False),
        ("Padaria Sol", "abrir o pedido da padaria sol", False),
        ("59", "exportar o relatório 59", False),
    ],
)
def test_linha_da_tabela_que_e_sempre_a_mesma(linha, pedido, sempre):
    passo = ensino.Ensino._decidir_o_que_muda(Passo("completar", NA_TABELA, "Scripts", linha, duplo=True), pedido)
    assert (passo.acao, passo.alvo) == (("clicar", linha) if sempre else ("completar", NA_TABELA))
    assert ensino.pode_mudar(passo) and ensino.muda(passo) is not sempre and passo.duplo
    outro = ensino.trocar_o_que_muda(passo)  # quem ensinou discorda, e ainda pode voltar atrás
    assert ensino.muda(outro) is sempre and ensino.trocar_o_que_muda(outro) == passo
