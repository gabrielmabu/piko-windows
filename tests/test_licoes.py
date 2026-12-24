"""O que a pessoa ensina: guardar, achar de novo e não misturar uma tela com outra."""

import os
from pathlib import Path

import pytest

from piko.licoes import (
    PRONTAS,
    Licao,
    LicaoInvalida,
    Licoes,
    Lugar,
    Passo,
    escrever,
    etapas,
    generalizar,
    interpretar,
    mesma_janela,
    parecidas,
)


@pytest.fixture
def licoes(tmp_path):
    return Licoes(tmp_path / "licoes", prontas=None)


def onde(nome, alvo, janela="Contas a Receber"):
    return Licao("onde", (nome,), "erp", janela, (Passo("clicar", alvo, janela),))


BAIXA = Licao(
    "como",
    ("dar baixa no boleto",),
    "erp",
    "Contas a Receber",
    (
        Passo("clicar", "Localizar", "Contas a Receber"),
        Passo("escrever", "Número", "Localizar título", "4512", muda=True),
        Passo("escrever", "Vendedor", "Localizar título", 'Ana "Matriz"'),
        Passo("teclas", "f10", "Contas a Receber"),
        Passo("clicar", "", "Contas a Receber", lugar=Lugar("cima-direita", 40, 30, "iVBOR")),
    ),
)


def test_o_arquivo_vai_e_volta_igual():
    assert interpretar(escrever(BAIXA), "x") == BAIXA
    para_fora = escrever(BAIXA, com_exemplos=False)
    assert "4512" not in para_fora and "iVBOR" not in para_fora and "Matriz" in para_fora
    assert interpretar(para_fora, "x").passos[1].muda


def test_arquivo_com_erro_explica_e_nao_atrapalha_os_outros(licoes):
    licoes.guardar(BAIXA)
    (licoes.pasta / "torta.toml").write_text('tipo = "como"\nquando = ["x"]\n', encoding="utf-8")
    assert [x.nome for x in licoes.lista] == ["dar baixa no boleto"]
    for texto, motivo in (
        ("tipo = 1", "tipo"),
        ('tipo = "como"\nquando = ["x"]\n[[passos]]\nvoar = "x"', "use um destes"),
        ('tipo = "valor"\ncampo = "Produto"', "faltam"),
        ('tipo = "onde"\nquando = ["x"]\n[[passos]]\nclicar = ""\nlugar = { canto = "meio", x = 1, y = 2 }', "canto"),
    ):
        with pytest.raises(LicaoInvalida, match=motivo):
            interpretar(texto, "x")


def test_passo_que_a_ia_completa_vai_sem_o_exemplo_para_o_projeto():
    passos = (Passo("completar", "escolher na tabela", "Contas", "PADARIA SOL"), Passo("clicar", "Baixar", "Contas"))
    licao = Licao("como", ("dar baixa",), "erp", "Contas", passos)
    assert interpretar(escrever(licao), "x") == licao and licao.muda
    assert "PADARIA SOL" not in escrever(licao, com_exemplos=False)


def test_acha_o_lugar_do_jeito_que_a_pessoa_fala(licoes):
    licoes.guardar(onde("dar baixa", "Baixar título"))
    achada = licoes.onde("dar baixa", "erp", "Contas a Receber - Empresa 01")
    assert achada and achada.alvo.alvo == "Baixar título"
    assert licoes.onde("a baixa", "erp", "Contas a Receber") and licoes.onde("dar a baixa", "erp", "Contas a Receber")
    assert licoes.onde("a baixa", "erp", "Contas a Receber", exato=True) is None
    assert licoes.onde("baixa parcial", "erp", "Contas a Receber") is None  # é outra coisa
    assert licoes.onde("dar baixa", "erp", "Contas a Pagar") is None
    assert licoes.onde("dar baixa", "chrome", "Contas a Receber") is None


def test_ensinar_de_novo_vale_a_ultima(licoes):
    licoes.guardar(onde("dar baixa", "Estornar"))
    licoes.guardar(onde("dar baixa", "Baixar título"))
    assert [x.alvo.alvo for x in licoes.lista] == ["Baixar título"]
    licoes.guardar(onde("quitar o boleto", "Baixar título"))  # outro nome para o mesmo botão
    (unica,) = licoes.lista
    assert unica.quando == ("dar baixa", "quitar o boleto")
    licoes.apagar(unica)
    assert licoes.lista == []


def test_valor_corrigido_nos_dois_sentidos_nao_briga(licoes):
    um = Licao("valor", (), "erp", "Pedido", campo="Produto", de="Água 20L", para="Água 20L Retornável")
    licoes.guardar(um)
    licoes.guardar(Licao("valor", (), "erp", "Pedido", campo="Produto", de="Água 20L Retornável", para="Água 20L"))
    assert [(x.de, x.para) for x in licoes.lista] == [("Água 20L Retornável", "Água 20L")]


def test_dois_arquivos_na_mesma_hora_nao_enganam(licoes, monkeypatch):
    """No Windows, o relógio do disco anda aos saltos: a lição trocada tinha a mesma hora e o mesmo tamanho."""
    hora = 1_700_000_000_000_000_000
    escreve = Path.write_text

    def na_mesma_hora(self, *partes, **resto):
        escreve(self, *partes, **resto)
        os.utime(self, ns=(hora, hora))

    monkeypatch.setattr(Path, "write_text", na_mesma_hora)
    for de, para in (("A", "B"), ("B", "A")):
        licoes.guardar(Licao("valor", (), "erp", "Pedido", campo="Produto", de=de, para=para))
        assert [(x.de, x.para) for x in licoes.lista] == [(de, para)]


def test_tarefa_pelo_pedido(licoes):
    licoes.guardar(BAIXA)
    licoes.guardar(Licao("como", ("fechar o caixa",), "erp", "Caixa", (Passo("clicar", "Fechar"),)))
    assert [x.nome for x in licoes.tarefas("Dá baixa no boleto 9981 da Padaria Sol")] == ["dar baixa no boleto"]
    assert licoes.tarefas("Que horas são?") == []
    assert licoes.igual("Fecha o caixa").nome == "fechar o caixa"
    assert licoes.igual("Fecha o caixa de ontem") is None
    assert licoes.igual("Fecha o caixa 2") is None  # o número é novo: quem entende o pedido é a IA


def test_o_mesmo_verbo_de_varios_jeitos(licoes):
    for ensinado, pedido in {
        "dar baixa": "Dá baixa no 9981",
        "abrir o dia": "Abre o dia",
        "tirar as notas": "Tira a nota da Padaria Sol",
        "fechar os caixas": "Fecha o caixa",
    }.items():
        assert parecidas(ensinado, pedido) == 1, ensinado
    assert parecidas("abrir o dia", "Fecha o dia") < 0.6


def test_titulos_de_janela():
    assert mesma_janela("Pedido", "Pedido 4512 - Padaria Sol")
    assert mesma_janela("Sistema X - Contas a Receber", "Sistema X - Contas a Receber (3)")
    assert not mesma_janela("Contas a Receber", "Contas a Pagar")
    assert not mesma_janela("Sistema X - Contas a Receber", "Sistema X - Contas a Pagar")


def test_o_que_muda_sai_do_nome():
    assert generalizar("dar baixa no boleto 4512 da Padaria Sol", ["4512", "Padaria Sol"]) == "dar baixa no boleto"
    assert generalizar("lança 50 galões pro Mercado São João", ["50", "Mercado São João"]) == "lança galões"
    assert generalizar("4512") == "4512"


def test_lugar_acompanha_o_canto_mais_perto():
    janela = {"x": 100, "y": 50, "width": 800, "height": 600}
    lugar = Lugar.de(860, 90, janela)
    assert lugar.canto == "cima-direita" and lugar.na_tela(janela) == (860, 90)
    assert lugar.na_tela({"x": 0, "y": 0, "width": 1200, "height": 700}) == (1160, 40)
    assert Lugar.de(120, 640, janela).canto == "baixo-esquerda"


def test_o_que_vem_com_o_programa_e_valido():
    for arquivo in PRONTAS.glob("*.toml"):
        assert interpretar(arquivo.read_text(encoding="utf-8"), arquivo.stem).nome


EXPORTAR = Licao(
    "como",
    ("exportar a base de vendas",),
    "chrome",
    "Saibweb",
    (
        Passo("abrir", "Chrome", etapa="Abrir o Chrome"),
        Passo("abrir", "Saibweb", "Saibweb - Início", endereco="https://app.saibweb.com.br/", etapa="Abrir o meu ERP"),
        Passo("escrever", "Usuário", "Saibweb - Login", entrar=True, etapa="Entrar no Saibweb"),
        Passo("clicar", "Relatórios", "Saibweb - Início", etapa="No Saibweb"),
        Passo("escrever", "Até", "Saibweb - Vendas", "{hoje:%d/%m/%Y}"),
        Passo("abrir", "base_1.xlsx", "base_1 - Excel", programa="excel", arquivo="C:\\d\\base*.xlsx", espera=True),
    ),
)


def test_abrir_etapas_e_login_vao_e_voltam_do_arquivo():
    assert interpretar(escrever(EXPORTAR), "x") == EXPORTAR and not EXPORTAR.muda
    para_fora = escrever(EXPORTAR, com_exemplos=False)
    assert "saibweb.com.br" not in para_fora and "C:" not in para_fora  # o endereço da empresa não sai do computador
    assert etapas(EXPORTAR.passos) == [
        ("Abrir o Chrome", [0]),
        ("Abrir o meu ERP", [1]),
        ("Entrar no Saibweb", [2]),
        ("No Saibweb", [3, 4, 5]),
    ]
    assert etapas(BAIXA.passos) == [("Começo", [0, 1, 2, 3, 4])]  # lição de antes, sem nomes
    dito = EXPORTAR.descrever()
    assert "Até: a data de hoje" in dito and "Usuário: quem digita é você" in dito


def test_a_mesma_tarefa_com_outras_palavras(licoes):
    guardada = licoes.guardar(EXPORTAR)
    licoes.guardar(BAIXA)
    for dito in ("Exportar relatório do SabWeb", "exporta o relatório do Saibweb", "Exportar as vendas do meu ERP"):
        assert not licoes.igual(dito) and licoes.talvez(dito).nome == guardada.nome, dito
    for outro in (
        "exportar o contrato em PDF",
        "quanto o Saibweb custa?",
        "abre o Saibweb",
        "manda a base pro João por email",
    ):
        assert licoes.talvez(outro) is None, outro
    nova = licoes.apelidar(guardada, "Exportar relatório do SabWeb.")
    assert nova.quando == ("exportar a base de vendas", "Exportar relatório do SabWeb")
    assert (
        licoes.igual("exporta o relatório do sabweb").nome == "exportar a base de vendas"
    )  # da próxima vez, nem pergunta
    assert licoes.apelidar(nova, "exporte os relatórios do SabWeb") == nova  # já sabia


def test_o_que_ela_disse_que_nao_e_ele_nao_pergunta_de_novo(licoes):
    guardada = licoes.guardar(EXPORTAR)
    licoes.nao_e(guardada, "exportar relatório do Saibweb")
    assert licoes.talvez("exporta o relatório do Saibweb") is None
    assert licoes.talvez("exportar as vendas do Saibweb")
    (relida,) = licoes.lista
    assert relida.nao == ("exportar relatório do Saibweb",) and relida.quando == guardada.quando


def test_apelido_de_coisa_vale_em_todo_pedido(licoes):
    licoes.guardar(EXPORTAR)
    assert licoes.igual("exportar o faturamento do mês") is None
    licoes.apelidos = {"faturamento do mês": "base de vendas"}
    assert licoes.igual("Exporta o faturamento do mês").nome == "exportar a base de vendas"


def test_abre_pelo_nome_que_ela_usou_na_aula(licoes):
    licoes.guardar(EXPORTAR)
    for nome in ("saibweb", "SabWeb", "meu ERP"):
        assert licoes.aberto_como(nome).endereco == "https://app.saibweb.com.br/", nome
    assert licoes.aberto_como("contas a pagar") is None
    assert licoes.aberto_como("base") is None  # o arquivo é outro a cada vez


def test_nome_corrigido_vira_palavra_para_a_escuta(licoes):
    """Só o que parece engano de ouvido. Trocar “Matriz” por “Filial” é escolha, e documento não é nome."""
    casos = [
        ("Cliente", "Mercado Pradu", "Mercado Prado", "2026-12-20"),
        ("Cliente", "Agua Boa Vida", "Água Boa Vista", "2026-12-22"),
        ("Unidade", "Matriz", "Filial Sul", "2026-12-23"),
        ("Cliente", "Ana 12345678900", "Ana 12345678901", "2026-12-23"),
    ]
    for campo, de, para, criada in casos:
        licoes.guardar(Licao("valor", (), "erp", "Pedido", campo=campo, de=de, para=para, criada=criada))
    licoes.guardar(onde("dar baixa", "Baixar título"))
    assert licoes.nomes_corrigidos() == ["Água Boa Vista", "Mercado Prado"]
    licoes.apagar(next(x for x in licoes.lista if x.para == "Mercado Prado"))
    assert licoes.nomes_corrigidos() == ["Água Boa Vista"]
