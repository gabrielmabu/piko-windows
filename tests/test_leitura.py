"""A nossa leitura da janela sai no formato da do agent-desktop. Se as duas são mesmo iguais, quem diz é o teste no
Windows, tests/e2e/leitura_windows.py."""

import json

import pytest

from piko import leitura
from piko.mao import ErroMao, Mao

BOTAO, CAIXA, ESCRITA, IMAGEM, LISTA, BOLINHA, TEXTO_SOLTO = 50000, 50002, 50004, 50006, 50008, 50013, 50020
GRUPO, LINHA, DOCUMENTO, PAINEL, BARRA, DE_NUMERO = 50026, 50029, 50030, 50033, 50015, 50016


def parte(tipo, etiqueta="", **respostas):
    """`respostas`: o que o Windows diria dela, pelo nome que cada pergunta tem em `leitura`."""
    ditas = {"LIGADO": True, **respostas, "TIPO": tipo}
    return leitura.descrever({getattr(leitura, n): v for n, v in ditas.items()}.get, lambda: etiqueta)


@pytest.mark.parametrize(
    ("tipo", "mais", "papel"),
    [
        (BOTAO, {}, "button"),
        (BOTAO, {"ABRIR": True}, "menubutton"),
        (BOTAO, {"ABRIR": True, "MARCAR": True}, "switch"),
        (LISTA, {}, "list"),
        (LISTA, {"ESCOLHER": True}, "listbox"),
        (LINHA, {}, "row"),
        (LINHA, {"CELULA": True}, "cell"),
        (DOCUMENTO, {}, "document"),
        (DOCUMENTO, {"VALOR": True, "SO_LER": True}, "document"),
        (DOCUMENTO, {"VALOR": True, "SO_LER": False}, "textfield"),
        (PAINEL, {}, "group"),
        (PAINEL, {"JANELA": True}, "dialog"),
        (12345, {}, "unknown"),
    ],
)
def test_papel(tipo, mais, papel):
    assert parte(tipo, **mais)["role"] == papel


def test_nome_valor_e_estados():
    no = parte(ESCRITA, NOME="Cliente", VALOR=True, SO_LER=False, ESCRITO="Sol", COM_FOCO=True, CODIGO="t1")
    assert no == {
        "role": "textfield", "states": ["focused"], "name": "Cliente", "value": "Sol",
        "native_id": {"kind": "automation_id", "value": "t1"}, "ref_id": "@p",
    }  # fmt: skip
    assert parte(BOTAO, NOME="Ok", LIGADO=False, FORA=True)["states"] == ["disabled", "offscreen"]
    assert parte(CAIXA, MARCAR=True, MARCADA=1)["states"] == ["checked"]
    assert parte(CAIXA, MARCAR=True, MARCADA=2)["states"] == ["indeterminate"]
    assert parte(BOTAO, ABRIR=True, ABERTA=1)["states"] == ["expanded"]
    assert parte(BOTAO, ABRIR=True, ABERTA=0)["states"] == ["collapsed"]
    assert parte(BOLINHA, ITEM=True, ESCOLHIDA=True)["states"] == ["checked", "selected"]
    assert parte(ESCRITA, VALOR=True, SO_LER=True)["states"] == ["readonly"]
    assert parte(TEXTO_SOLTO, TIPO_POR_EXTENSO="texto")["role_description"] == "texto"


def test_sem_nome_vale_a_etiqueta_e_depois_a_descricao():
    assert parte(ESCRITA, "Data", NOME=" ", AJUDA="dia")["name"] == "Data"
    assert parte(ESCRITA, DESCRICAO="", AJUDA="dia do pedido")["name"] == "dia do pedido"
    assert parte(ESCRITA, "Data", NOME="Entrega")["name"] == "Entrega"
    assert "name" not in parte(ESCRITA)


def test_de_um_campo_de_senha_so_sai_a_etiqueta():
    """Há programa que põe no nome do campo o que está escrito nele."""
    segredo = dict.fromkeys(("NOME", "ESCRITO", "AJUDA", "DESCRICAO"), "1234")
    segredo |= {"SENHA": True, "VALOR": True, "SO_LER": False}
    no = parte(ESCRITA, "Senha", **segredo)
    assert no["name"] == "Senha" and "1234" not in str(no) and no["states"] == ["secure"]
    assert "1234" not in str(parte(ESCRITA, **segredo))


def test_numero_e_texto_rico():
    assert parte(BARRA, FAIXA=True, NUMERO=50.0, NUMERO_SO_LER=False)["value"] == "50"
    assert parte(BARRA, FAIXA=True, NUMERO=0.5)["value"] == "0.5"
    assert "value" not in parte(BARRA, NUMERO=0.0)
    assert parte(DE_NUMERO, FAIXA=True, NUMERO=3.0)["value"] == "3"
    assert parte(DE_NUMERO, VALOR=True, ESCRITO="1,5", FAIXA=True, NUMERO=1.5)["value"] == "1,5"
    assert "value" not in parte(DE_NUMERO, VALOR=True, ESCRITO="", FAIXA=True, NUMERO=0.0)  # vazio, num site
    assert "value" not in parte(DE_NUMERO, FAIXA=True, NUMERO=float("nan"))
    assert parte(DOCUMENTO, CLASSE="RichEdit20W", ESCRITO="oi\r")["value"] == "oi"
    assert parte(DOCUMENTO, CLASSE="Edit", ESCRITO="oi\r")["value"] == "oi\r"


@pytest.mark.parametrize(
    ("mais", "da"),
    [
        ({}, False),
        ({"FOCAVEL": True}, False),
        ({"CLIQUE": "press"}, True),
        ({"APERTAR": True}, True),
        ({"TEXTO": True}, False),
        ({"TEXTO": True, "FOCAVEL": True}, True),
        ({"TEXTO": True, "FOCAVEL": True, "VALOR": True, "SO_LER": True}, False),
        ({"VALOR": True, "SO_LER": False}, True),
        ({"VALOR": True, "SO_LER": True}, False),
        ({"FAIXA": True, "NUMERO_SO_LER": False}, True),
        ({"FAIXA": True, "NUMERO_SO_LER": True}, False),
    ],
)
def test_so_ganha_endereco_o_que_aceita_alguma_acao(mais, da):
    """Num site, um bloco qualquer pode aceitar clique. Um texto parado, não."""
    assert ("ref_id" in parte(GRUPO, **mais)) is da
    assert "ref_id" in parte(BOTAO)


# --- o endereço da nossa leitura, na hora de o agent-desktop agir ---


def no(papel, nome, x, ref="", codigo="", filhos=()):
    saida = {"role": papel, "name": nome, "bounds": {"x": x, "y": 1.0, "width": 9.0, "height": 9.0}}
    saida |= {"ref_id": ref} if ref else {}
    saida |= {"native_id": {"kind": "automation_id", "value": codigo}} if codigo else {}
    return {**saida, "children": list(filhos)}


@pytest.fixture
def mao(monkeypatch):
    """A nossa leitura e a dele, da mesma janela."""
    m, vez = Mao("nada"), iter(range(1, 99))
    m.pedidos, m.nossa, m.dele = [], [], []

    def ler(janela):
        n = next(vez)
        filhos = [no(papel, nome, x, f"@p{n}:{i}", codigo) for i, (papel, nome, x, codigo) in enumerate(m.nossa)]
        return {"complete": True, "window": {"id": janela, "title": ""}, "tree": no("window", "", 0, filhos=filhos)}

    def chamar(*argumentos, **_):
        m.pedidos.append(argumentos)
        if argumentos[0] != "snapshot":
            return {}
        filhos = [no(papel, nome, x, f"@s9:e{i}", codigo) for i, (papel, nome, x, codigo) in enumerate(m.dele)]
        arvore = json.dumps(no("window", "", 0, filhos=filhos), sort_keys=True)  # os lados vêm em outra ordem
        return {"complete": True, "tree": json.loads(arvore)}

    monkeypatch.setattr(leitura, "ler", ler)
    m.chamar = chamar
    return m


def endereco(mao, qual):
    return mao.arvore("w-1")["tree"]["children"][qual]["ref_id"]


def test_ler_nao_chama_o_agent_desktop_e_agir_usa_o_endereco_dele(mao):
    mao.nossa = [("button", "Ok", 10, ""), ("textfield", "Nome", 30, "t1")]
    mao.dele = [("link", "Ajuda", 5, ""), *mao.nossa]  # ele viu uma a mais: a ordem não basta
    botao, campo = endereco(mao, 0), endereco(mao, 1)
    assert not mao.pedidos
    mao.clicar(botao)
    assert mao.pedidos[-1] == ("click", "@s9:e1")
    mao.escrever(campo, "Ana")
    assert mao.pedidos[-1] == ("set-value", "@s9:e2", "--stdin")
    mao.focar(campo)
    assert [p[0] for p in mao.pedidos] == ["snapshot", "click", "snapshot", "set-value", "--headed"]  # uma por leitura
    mao.clicar("@s1:e7")
    assert mao.pedidos[-1] == ("click", "@s1:e7")  # o que já é dele segue como está


@pytest.mark.parametrize(
    ("acao", "dados", "dele"),
    [
        ("focar", (), "--headed"),
        ("escrever", ("Ana",), "set-value"),
        ("marcar", (True,), "check"),
        ("escolher", ("Sim",), "select"),
    ],
)
def test_o_que_da_para_fazer_direto_nao_chama_o_agent_desktop(mao, monkeypatch, acao, dados, dele):
    mao.nossa = mao.dele = [("textfield", "Nome", 30, "t1")]
    ref, diretos, deu = endereco(mao, 0), [], [True]
    monkeypatch.setattr(leitura, acao, lambda *pedido: diretos.append(pedido) or deu[0])
    getattr(mao, acao)(ref, *dados)
    assert diretos == [(ref, ("textfield", "Nome", "t1", (30, 1.0, 9.0, 9.0)), *dados)] and not mao.pedidos
    deu[0] = False
    getattr(mao, acao)(ref, *dados)
    assert [p[0] for p in mao.pedidos] == ["snapshot", dele]
    diretos.clear()
    getattr(mao, acao)("@s1:e7", *dados)  # esta foi ele que leu
    assert not diretos and "@s1:e7" in mao.pedidos[-1]


def test_partes_identicas_valem_pela_ordem_e_na_duvida_nao_mexe(mao):
    mao.nossa = mao.dele = [("button", "Abrir", 10, "")] * 3
    ref = endereco(mao, 1)
    mao.clicar(ref)
    assert mao.pedidos[-1] == ("click", "@s9:e1")
    mao.dele = mao.dele[:2]
    ref = endereco(mao, 1)
    with pytest.raises(ErroMao) as erro:
        mao.clicar(ref)
    assert erro.value.codigo == "STALE_REF" and erro.value.pode_repetir and mao.pedidos[-1][0] == "snapshot"


def test_a_que_andou_um_pouco_so_vale_se_e_a_unica_com_o_nome(mao):
    mao.nossa, mao.dele = [("button", "Ok", 10, "")], [("button", "Ok", 14, "")]
    mao.clicar(endereco(mao, 0))
    assert mao.pedidos[-1] == ("click", "@s9:e0")
    for nossa, dele in (
        ([("button", "", 10, "")], [("button", "", 14, "")]),
        ([("button", "Ok", 10, "")], [("button", "Ok", 14, ""), ("button", "Ok", 40, "")]),
        ([("button", "Ok", 10, "")], [("button", "Excluir", 10, "")]),
    ):
        mao.nossa, mao.dele = nossa, dele
        ref = endereco(mao, 0)
        with pytest.raises(ErroMao):
            mao.clicar(ref)
        assert mao.pedidos[-1][0] == "snapshot"


def test_quando_a_nossa_nao_da_le_o_agent_desktop(mao, monkeypatch):
    mao.dele = [("button", "Ok", 10, "")]
    monkeypatch.setattr(leitura, "ler", lambda janela: None)
    assert endereco(mao, 0) == "@s9:e0" and len(mao.pedidos) == 1


def test_leitura_antiga_e_esquecida(mao):
    mao.nossa = mao.dele = [("button", "Ok", 10, "")]
    velho = endereco(mao, 0)
    for _ in range(40):
        novo = endereco(mao, 0)
    assert len(mao.lidas) == 30
    with pytest.raises(ErroMao):
        mao.clicar(velho)
    mao.clicar(novo)
