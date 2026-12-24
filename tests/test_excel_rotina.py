"""As ferramentas do Excel para rotina: o que pede cartão, o que demora e o que não passa pela conversa."""

import datetime as dt
import functools
import json
import threading
import types

import pytest

from piko.assistente import combinados
from piko.assistente import ferramentas as modulo
from piko.assistente.ferramentas import ESQUEMAS, SO_OLHAM, Ferramentas

HOJE = f"{dt.date.today():%d/%m/%Y}"
ONTEM = f"{dt.date.today() - dt.timedelta(1):%d/%m/%Y}"


class ExcelFalso:
    def __init__(self, dados):
        self.d, self.folha = dados, types.SimpleNamespace(Name="BASE")
        self.recusadas = []

    def na_aba(self, nome):
        self.d["feito"].append(("aba", nome))
        self.folha.Name = nome or "BASE"
        return self

    def caminho(self):
        return self.d["arquivo"]

    def mudou(self):
        return self.d.get("mudou", True)

    def titulos(self, *_):
        return self.d.get("titulos", {}).get(self.folha.Name, ["DATA", "NOTA"])

    def letras(self, celula, colunas):
        return f"{celula[0]}+{colunas}"

    def nada_abaixo(self, *_):
        return self.d.get("no_fim", True)

    def no_fim(self, celula, colunas):
        return "A500" if celula == "fim" else celula

    def ler(self, intervalo):
        return {"pasta_de_trabalho": "x.xlsx", "aba": "BASE", "abas": ["BASE", "ETL"], "valores": [["1"]]}

    def tamanho(self, _):
        return 700, 24

    def escrever(self, celula, linhas):
        self.d["feito"].append(("escrever", celula, linhas))
        return celula

    def acrescentar(self, celula, linhas):
        self.d["feito"].append(("acrescentar", celula, linhas))
        return "A500:C501"

    def ocupadas(self, *_):
        return self.d.get("ocupadas", 0)

    def copiar(self, *args):
        if self.d.get("espera"):
            self.d["pode"].wait(5)
        self.d["feito"].append(("copiar", *args))
        return "A500:X1199"

    def linhas_com(self, *_):
        return list(self.d["trechos"])

    def apagar_linhas(self, trechos):
        self.d["feito"].append(("apagar", trechos))
        self.d["trechos"] = self.d.get("sobra", [])

    def atualizar(self):
        self.d["pode"].wait(5)
        return self.d.get("tabelas", 1)

    def calculo(self, modo):
        self.d["feito"].append(("calculo", modo))

    def arquivo(self):
        return self.d["arquivo"]

    def salvar(self):
        self.d["feito"].append("salvar")
        if gravar := self.d.get("grava"):
            gravar()
        return self.d.get("salva", True)


@pytest.fixture
def rotina(tmp_path, monkeypatch):
    monkeypatch.setenv("PIKO_PASTA", str(tmp_path / "piko"))
    monkeypatch.setenv("PIKO_RELATORIOS", str(tmp_path / "relatorios"))
    monkeypatch.setattr(modulo, "PRAZO_DO_EXCEL", 0.3)
    dados = {"feito": [], "trechos": [(3, 5), (9, 9)], "pode": threading.Event(), "sim": True, "cartoes": []}
    dados |= {"arquivo": "R:\\x.xlsx", "ofertas": []}
    dados["pode"].set()

    def autorizar(titulo, detalhes, sempre=""):
        dados["cartoes"].append((titulo, dict(detalhes)))
        dados["ofertas"].append(sempre)
        if "no_cartao" in dados:
            dados["no_cartao"]()
        return dados["sim"]

    f = Ferramentas(object(), autorizar)
    f.excel = lambda: ExcelFalso(dados)
    dados["f"] = f

    def usar(nome, **args):
        saida, erro = f.usar(nome, args)
        return json.loads(saida), erro

    return usar, dados


def test_ler_outra_aba_nao_repete_a_lista_de_abas(rotina):
    usar, d = rotina
    assert "abas" not in usar("excel_ler", intervalo="ultimas", aba="BASE")[0]["conteudo_da_tela"]
    assert "abas" in usar("excel_ler", intervalo="A1", aba="")[0]["conteudo_da_tela"]
    assert not usar("excel_ler", intervalo="A1")[1]  # quem ainda não conhece o campo novo continua servindo


def test_copiar_so_pergunta_se_ja_ha_algo_la(rotina):
    usar, d = rotina
    pedido = {"aba": "ETL", "intervalo": "A2:X701", "para_aba": "BASE", "celula": "A500"}
    assert usar("excel_copiar", **pedido)[0]["linhas"] == 700 and not d["cartoes"]
    d["ocupadas"], d["sim"], d["feito"] = 90, False, []
    saida, erro = usar("excel_copiar", **pedido)
    assert erro and "não autorizou" in saida["erro"] and "90" in d["cartoes"][0][0]
    assert not [x for x in d["feito"] if x[0] == "copiar"]


def test_colar_no_fim_vira_um_endereco_antes_do_cartao(rotina, tmp_path):
    """O cartão mostra onde vai ser. E é lá mesmo, ainda que a planilha mude enquanto ele está aberto."""
    usar, d = rotina
    from piko.planilha import ler_planilha

    arquivo = tmp_path / "pedidos.csv"
    arquivo.write_text("LIQ;Nota\n101672;374517\n", encoding="utf-8")
    d["f"].planilhas["p1"] = ler_planilha(str(arquivo))
    d["ocupadas"] = 1
    usar("excel_copiar", aba="ETL", intervalo="A2:X701", para_aba="BASE", celula="fim")
    usar("excel_trazer", planilha="p1", aba="DE PARA", celula="fim")
    usar("excel_escrever", celula="fim", linhas=[["1", "2"]], aba="")
    assert [detalhes["Para"] for _, detalhes in d["cartoes"]] == [
        "BASE, a partir de A500", "DE PARA, a partir de A500", "BASE, a partir de A500",
    ]  # fmt: skip
    feito = [x for x in d["feito"] if x[0] != "aba"]
    assert feito == [
        ("copiar", "A2:X701", "BASE", "A500"), ("acrescentar", "A500", [["101672", "374517"]]),
        ("escrever", "A500", [["1", "2"]]),
    ]  # fmt: skip


def test_a_rotina_inteira_numa_volta_so(rotina, tmp_path, monkeypatch):
    usar, d = rotina
    monkeypatch.setattr("piko.assistente.varios.time.sleep", lambda _: None)
    f, baixado = d["f"], tmp_path / "vendas.csv"
    monkeypatch.setattr(type(f), "pastas_da_pessoa", staticmethod(lambda: {"Downloads": tmp_path}))
    passo = lambda ferramenta, **dados: {"ferramenta": ferramenta, "dados": dados}  # noqa: E731
    procurar = passo("procurar_arquivos", onde="Downloads", palavras="vendas", tipo="planilha", desde="")
    passos = [
        procurar,
        passo("ver_planilha", arquivo="novo"),
        passo("excel_apagar_linhas", aba="BASE", coluna="DATA", valor=HOJE),
        passo("excel_trazer", planilha="nova", aba="BASE", celula="fim"),
        passo("excel_atualizar", aba="BASE"),
        passo("excel_salvar"),
    ]
    vezes, procurar_de_verdade = [], f._procurar_arquivos

    @functools.wraps(procurar_de_verdade)
    def chegando(**dados):  # o download só termina na terceira olhada
        vezes.append(1)
        if len(vezes) == 3:
            baixado.write_text("LIQ;Nota\n101672;374517\n", encoding="utf-8")
        return procurar_de_verdade(**dados)

    f._procurar_arquivos = chegando
    d["grava"], d["sobra"] = lambda: None, []
    saida, erro = usar("fazer_varios", passos=passos)
    assert not erro and saida["feitos"] == 6 and saida["ultimo"]["salvo"] == "R:\\x.xlsx" and len(vezes) == 3
    assert ("acrescentar", "A500", [["101672", "374517"]]) in d["feito"]
    # Cada um continua com o seu cartão.
    assert [t for t, _ in d["cartoes"]] == [
        "Posso ler este arquivo?", "Excluir 4 linha(s) da planilha?", "Salvar a planilha por cima?",
    ]  # fmt: skip

    (tmp_path / "vendas de ontem.csv").write_text("LIQ;Nota\n1;2\n", encoding="utf-8")
    d["cartoes"].clear()
    saida, erro = usar("fazer_varios", passos=passos)
    assert erro and "achei 2 arquivos" in saida["erro"] and not d["cartoes"]
    assert len(saida["este"]["conteudo_da_tela"]["arquivos"]) == 2  # para a IA escolher sem procurar de novo


def test_na_sequencia_o_excel_demorado_termina_antes_do_proximo_passo(rotina):
    usar, d = rotina
    d["espera"] = True
    d["pode"].clear()
    threading.Timer(0.8, d["pode"].set).start()  # mais do que uma olhada
    copiar = {"aba": "ETL", "intervalo": "A2:X701", "para_aba": "BASE", "celula": "A500"}
    passos = [{"ferramenta": "excel_copiar", "dados": copiar}, {"ferramenta": "excel_salvar"}]
    saida, erro = usar("fazer_varios", passos=passos)
    assert not erro and saida["passos"][0]["linhas"] == 700 and saida["ultimo"]["salvo"]
    d["sim"], d["feito"] = False, []
    saida, erro = usar("fazer_varios", passos=[passos[1], passos[0]])
    assert erro and "não autorizou salvar" in saida["erro"] and not [x for x in d["feito"] if x[0] == "copiar"]


def test_achar_diz_onde_sem_trazer_os_dados(rotina):
    usar, d = rotina
    pedido = {"aba": "BASE", "coluna": "DATA_EMISSAO", "valor": "21/12/2026"}
    saida, erro = usar("excel_achar", **pedido)
    assert not erro and (saida["linhas"], saida["primeira"], saida["ultima"]) == (4, 3, 9)
    assert saida["trechos"] == "3 a 5, 9" and "aviso" in saida and not d["cartoes"]
    d["trechos"] = [(7, 9)]
    assert "aviso" not in usar("excel_achar", **pedido)[0]
    d["trechos"] = [(n, n) for n in range(1, 60, 2)]
    assert usar("excel_achar", **pedido)[0]["trechos"].endswith("39 e mais 10 trechos")
    d["trechos"] = []
    assert usar("excel_achar", **pedido)[0]["linhas"] == 0


def test_trazer_cola_o_arquivo_inteiro_sem_passar_pela_conversa(rotina, tmp_path):
    usar, d = rotina
    from piko.planilha import ler_planilha

    arquivo = tmp_path / "pedidos.csv"
    arquivo.write_text("LIQ;Nota;Cliente\n101672;374517-002;Água & Cia\n101673;374518-002;\n", encoding="utf-8")
    d["f"].planilhas["p1"] = ler_planilha(str(arquivo))
    saida, erro = usar("excel_trazer", planilha="p1", aba="DE PARA", celula="A500")
    assert not erro and saida["linhas"] == 2 and saida["colado_em"] == "A500:C501"
    linhas = [["101672", "374517-002", "Água & Cia"], ["101673", "374518-002", ""]]
    assert ("acrescentar", "A500", linhas) in d["feito"]
    assert usar("excel_trazer", planilha="p9", aba="", celula="A1")[1]
    d["ocupadas"], d["sim"], d["feito"] = 3, False, []
    assert usar("excel_trazer", planilha="p1", aba="DE PARA", celula="A2")[1] and d["cartoes"]
    assert not [x for x in d["feito"] if x[0] == "acrescentar"]


def test_se_a_pessoa_troca_de_aba_com_o_cartao_aberto_vale_a_do_cartao(rotina):
    usar, d = rotina
    d["ocupadas"] = 5
    usar("excel_copiar", aba="", intervalo="A1:B2", para_aba="", celula="C1")
    assert "BASE" in d["cartoes"][0][1]["Para"] and d["feito"][-1] == ("copiar", "A1:B2", "BASE", "C1")
    assert d["feito"][-2] == ("aba", "BASE")


def test_apagar_linhas_sempre_pergunta_e_confere_de_novo(rotina):
    usar, d = rotina
    pedido = {"aba": "BASE", "coluna": "DATA REAL", "valor": "23/12/2026"}
    saida, erro = usar("excel_apagar_linhas", **pedido)
    titulo, detalhes = d["cartoes"][0]
    assert not erro and saida["apagadas"] == 4 and "Excluir 4" in titulo and detalhes["Linhas"] == "3 a 5, 9"
    d["trechos"], d["sobra"] = [(3, 5), (9, 9)], [(3, 3)]
    assert "1 de 4 linhas continuam" in usar("excel_apagar_linhas", **pedido)[0]["erro"]
    d["trechos"], d["sobra"] = [(3, 5), (9, 9)], []
    d["feito"].clear()
    d["sim"] = False
    assert usar("excel_apagar_linhas", **pedido)[1]
    d["sim"], d["no_cartao"] = True, lambda: d.update(trechos=[(1, 2)])
    assert "mudou" in usar("excel_apagar_linhas", **pedido)[0]["erro"]
    assert not [x for x in d["feito"] if x[0] == "apagar"]
    d["trechos"] = []
    assert usar("excel_apagar_linhas", **pedido)[0]["apagadas"] == 0


def test_colagem_pesada_nao_segura_a_conversa(rotina):
    usar, d = rotina
    d["pode"].clear()
    d["espera"] = True
    pedido = {"aba": "ETL", "intervalo": "A2:X701", "para_aba": "BASE", "celula": "A500"}
    saida, erro = usar("excel_copiar", **pedido)
    assert not erro and saida["situacao"] == "continua" and saida["agora"] == "andamento"
    d["pode"].set()
    assert usar("andamento")[0]["linhas"] == 700


def test_atualizacao_longa_continua_e_avisa_quando_termina(rotina):
    usar, d = rotina
    d["pode"].clear()
    saida, erro = usar("excel_atualizar", aba="PERFORMANCE GERAL")
    assert not erro and saida["situacao"] == "continua"
    for nome, args in (("excel_salvar", {}), ("excel_calculo", {"modo": "manual"}), ("excel_atualizar", {"aba": ""})):
        saida, erro = usar(nome, **args)
        assert erro and "andamento" in saida["erro"], nome
    assert not d["cartoes"] and "salvar" not in d["feito"]
    d["pode"].set()
    saida, erro = usar("andamento")
    assert not erro and saida["situacao"] == "terminou" and saida["tabelas_atualizadas"] == 1
    assert usar("andamento")[0]["situacao"] == "nada em andamento"
    d["tabelas"] = 0
    assert "não tem tabela" in usar("excel_atualizar", aba="X")[0]["erro"]


def test_salvar_sempre_pergunta_e_so_diz_que_salvou_se_salvou(rotina):
    usar, d = rotina
    assert usar("excel_salvar")[0]["salvo"] == "R:\\x.xlsx" and d["cartoes"][0][1]["Arquivo"] == "R:\\x.xlsx"
    d["salva"] = False
    saida, erro = usar("excel_salvar")
    assert erro and "não confirmou" in saida["erro"]
    d["feito"].clear()
    d["no_cartao"] = lambda: d.update(arquivo="R:\\outra.xlsx")
    assert "mudou" in usar("excel_salvar")[0]["erro"]
    d["sim"] = False
    assert usar("excel_salvar")[1] and "salvar" not in d["feito"]


# --- o “sempre” de uma rotina: vale para aquele gesto, naquele arquivo ---


def pediu(d):
    """Quantos cartões abriram desde a última vez, e se o último oferecia o “sempre”."""
    cartoes, ofertas = d["cartoes"][:], d["ofertas"][:]
    d["cartoes"].clear()
    d["ofertas"].clear()
    return len(cartoes), bool(ofertas and ofertas[-1]), cartoes[-1][1] if cartoes else {}


def test_sempre_excluir_vale_so_para_as_linhas_do_dia(rotina):
    usar, d = rotina
    apagadas = []

    def apagar(valor, aba="BASE", coluna="DATA REAL", trechos=((3, 5),)):
        d["trechos"], d["sobra"], d["feito"] = list(trechos), [], []
        erro = usar("excel_apagar_linhas", aba=aba, coluna=coluna, valor=valor)[1]
        apagadas.append(not erro and any(x[0] == "apagar" for x in d["feito"]))
        return pediu(d)

    d["sim"] = True
    assert apagar(HOJE)[:2] == (1, True) and apagar(HOJE)[:2] == (1, True)  # o sim comum vale uma vez
    d["sim"] = "sempre"
    quantos, ofereceu, cartao = apagar(HOJE)
    assert (quantos, ofereceu) == (1, True) and "DATA REAL é a data do dia" in cartao["Com “sempre”"]
    d["sim"] = False  # daqui em diante a pessoa não está
    assert apagar(HOJE, coluna="Data Real")[0] == 0 and apagadas == [True] * 4
    quantos, ofereceu, cartao = apagar(ONTEM)
    assert (quantos, ofereceu) == (1, False) and HOJE in cartao["Por que pergunto"]
    assert apagar(HOJE, trechos=[(2, 9000)])[:2] == (1, False)  # linhas demais para ser o dia
    assert apagar(HOJE, aba="ETL")[:2] == (1, True) and apagar(HOJE, coluna="DATA_EMISSAO")[:2] == (1, True)
    d["arquivo"] = "R:\\copia.xlsx"
    assert apagar(HOJE)[:2] == (1, True)
    d["arquivo"] = ""  # nunca foi salva: amanhã, outra teria o mesmo nome
    assert apagar(HOJE)[:2] == (1, False)
    assert apagadas == [True] * 4 + [False] * 6


def test_sempre_colar_vale_so_no_fim_e_com_os_mesmos_titulos(rotina):
    usar, d = rotina
    d["ocupadas"], d["sim"] = 90, "sempre"

    def colar(**troca):
        d["feito"] = []
        pedido = {"aba": "ETL", "intervalo": "A2:X701", "para_aba": "BASE", "celula": "A500"} | troca
        erro = usar("excel_copiar", **pedido)[1]
        return *pediu(d), not erro and d["feito"][-1][0] == "copiar"

    quantos, ofereceu, cartao, colou = colar()
    assert (quantos, ofereceu, colou) == (1, True, True) and cartao["De"] == "ETL, A2:X701"
    d["sim"] = False
    assert colar()[::3] == (0, True) and colar(celula="A650")[::3] == (0, True)  # amanhã começa em outra linha
    for troca in ({"aba": "METAS"}, {"para_aba": "METAS"}, {"celula": "B500"}):
        quantos, ofereceu, _, colou = colar(**troca)
        assert (quantos, ofereceu, colou) == (1, True, False), troca
    for nome, valor, porque in (
        ("no_fim", False, "abaixo"),
        ("titulos", {"ETL": ["DATA", "CLIENTE"]}, "títulos"),
        ("titulos", {"ETL": ["", ""], "BASE": ["", ""]}, "títulos"),
    ):
        d[nome] = valor
        quantos, ofereceu, cartao, colou = colar()
        assert (quantos, ofereceu, colou) == (1, False, False) and porque in cartao["Por que pergunto"], valor
        del d[nome]
    assert colar()[::3] == (0, True)


def test_sempre_escrever_vale_para_poucas_celulas_no_fim(rotina):
    usar, d = rotina
    d["ocupadas"], d["sim"] = 1, "sempre"

    def escrever(celula="C345", linhas=(("101790",),), aba="LIQUIDAÇÕES"):
        d["feito"] = []
        usar("excel_escrever", celula=celula, linhas=[list(x) for x in linhas], aba=aba)
        return *pediu(d), any(x[0] == "escrever" for x in d["feito"])

    quantos, ofereceu, cartao, escreveu = escrever()
    assert (quantos, ofereceu, escreveu) == (1, True, True) and cartao["Escrever"] == "101790"
    d["sim"] = False
    assert escrever("C346")[::3] == (0, True)
    assert escrever("B346")[:2] == (1, True) and escrever(aba="BASE")[:2] == (1, True)
    quantos, ofereceu, cartao, escreveu = escrever(linhas=[["1"]] * 11)
    assert (quantos, ofereceu, escreveu) == (1, False, False) and "Escrever" not in cartao
    d["no_fim"] = False
    assert escrever()[:2] == (1, False)


def test_sempre_salvar_guarda_antes_uma_copia(rotina, tmp_path):
    import os

    usar, d = rotina
    arquivo = tmp_path / "Vendas [V.13].xlsx"
    vez = [0]

    def grava():
        vez[0] += 1
        arquivo.write_text(f"versão {vez[0]}")
        os.utime(arquivo, (1_798_000_000 + vez[0] * 3600,) * 2)

    grava()
    d |= {"arquivo": str(arquivo), "grava": grava, "sim": "sempre"}
    saida, _ = usar("excel_salvar")
    copias = tmp_path / "relatorios" / "Antes de salvar"
    assert saida["copia_de_antes"].startswith(str(copias)) and arquivo.read_text() == "versão 2"
    assert pediu(d)[:2] == (1, True)
    d["sim"] = False
    (copias / "Vendas [V.13] de outra pessoa.xlsx").write_text("não é minha")
    for _ in range(4):
        assert not usar("excel_salvar")[1]
    assert pediu(d)[0] == 0
    ficaram = sorted(p.read_text() for p in copias.iterdir())
    assert ficaram == ["não é minha", "versão 3", "versão 4", "versão 5"]
    d["feito"].clear()
    os.rename(copias, tmp_path / "x")
    copias.write_text("no lugar da pasta")  # não há onde guardar a cópia: não salva por cima
    saida, erro = usar("excel_salvar")
    assert erro and "não consegui guardar a cópia" in saida["erro"] and "salvar" not in d["feito"]


def test_o_sim_comum_salva_sem_copia_e_na_nuvem_nao_ha_sempre(rotina, tmp_path):
    usar, d = rotina
    d["arquivo"] = "https://empresa.sharepoint.com/x.xlsx"
    assert "copia_de_antes" not in usar("excel_salvar")[0] and pediu(d)[:2] == (1, False)
    d["mudou"] = False
    saida, erro = usar("excel_salvar")
    assert not erro and "já estava salvo" in saida["aviso"] and pediu(d)[0] == 0


def test_so_diz_que_salvou_se_o_arquivo_mudou_no_disco(rotina, tmp_path, monkeypatch):
    usar, d = rotina
    monkeypatch.setattr(modulo, "PRAZO_DO_DISCO", 0.1)
    arquivo = tmp_path / "x.xlsx"
    arquivo.write_text("de antes")
    d["arquivo"] = str(arquivo)
    saida, erro = usar("excel_salvar")
    while saida.get("situacao") == "continua":
        saida, erro = usar("andamento")
    assert erro and "ainda é o de antes" in saida["erro"]


def test_outra_planilha_na_frente_e_ele_nao_mexe(rotina):
    """A pessoa abre a cópia do arquivo enquanto o cartão espera."""
    usar, d = rotina
    d["ocupadas"], d["no_cartao"] = 5, lambda: d.update(arquivo="R:\\copia.xlsx")
    pedidos = {
        "excel_copiar": {"aba": "ETL", "intervalo": "A2:X701", "para_aba": "BASE", "celula": "A500"},
        "excel_apagar_linhas": {"aba": "BASE", "coluna": "DATA REAL", "valor": HOJE},
        "excel_salvar": {},
    }
    for nome, pedido in pedidos.items():
        d["arquivo"], d["feito"] = "R:\\x.xlsx", []
        saida, erro = usar(nome, **pedido)
        assert erro and "mudou" in saida["erro"], nome
        assert not {"copiar", "apagar", "salvar"} & {x if isinstance(x, str) else x[0] for x in d["feito"]}, nome


def test_a_ia_nao_se_libera(rotina):
    """Não há ferramenta nem argumento para isso: só o botão do cartão."""
    usar, d = rotina
    d["sim"], d["grava"] = False, None
    for extra in ({"sempre": True}, {"s": "salvar R:\\x.xlsx"}, {"liberados": ["salvar R:\\x.xlsx"]}):
        assert usar("excel_salvar", **extra)[1]
    assert pediu(d)[0] == 3 and "salvar" not in d["feito"] and not d["f"].liberados
    campos = {campo for e in ESQUEMAS for campo in e["input_schema"]["properties"]}
    assert not {"sempre", "autorizar", "liberar", "liberados"} & campos


def test_nome_do_sempre_em_ajustes():
    base = "\\\\192.168.1.200\\Documentos\\Vendas V.13.xlsx"
    for gesto, partes, dito in (
        ("salvar", (), "salvar Vendas V.13.xlsx, com cópia de antes"),
        ("excluir", ("BASE", "DATA REAL"), "excluir as linhas do dia de BASE, em Vendas V.13.xlsx"),
        ("colar", ("ETL", "BASE", "A:X"), "colar ETL no fim de BASE, em Vendas V.13.xlsx"),
        ("escrever", ("LIQUIDAÇÕES", "C"), "escrever no fim de LIQUIDAÇÕES, em Vendas V.13.xlsx"),
    ):
        assert combinados.nome(f"{gesto} {'*'.join((base, *partes))}") == dito
    assert combinados.nome("renomear C:\\Users\\x\\Downloads*Script.xlsx") == "trocar o Script.xlsx da pasta Downloads"
    assert combinados.nome("excel") == combinados.nome("ler C:\\x") == ""


def test_as_novas_nao_sao_estritas_e_so_a_espera_e_livre():
    novas = {e["name"]: e for e in ESQUEMAS if e["name"].startswith("excel_")}
    assert {"andamento", "excel_achar"} <= SO_OLHAM
    assert not {"excel_salvar", "excel_apagar_linhas", "excel_copiar"} & SO_OLHAM
    assert not any(novas[n].get("strict") for n in ("excel_salvar", "excel_copiar", "excel_atualizar"))
