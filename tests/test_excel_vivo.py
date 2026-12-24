"""O Excel aberto. As contas de valor rodam em qualquer lugar; o resto passa pelo pywin32 de verdade, no Windows."""

import datetime as dt
from decimal import Decimal

import pytest

from piko import excel_vivo
from piko.excel_vivo import Excel, ExcelIndisponivel, _formula, _para_excel, _sem_reler, como_texto


def test_formula_perigosa_vira_texto():
    for ruim in (
        '=HYPERLINK("http://x")', "=cmd|' /C calc'!A0", '=WEBSERVICE("http://x")', "+1+cmd", "@SUM(A1)", "-abc",
        "='C:\\[x.xls]Plan1'!A1", '=IF(A1>0,WEBSERVICE("http://x"),1)', "=CALL(1)", "=INDIRECT(A1)",
    ):  # fmt: skip
        assert str(_para_excel(ruim)[0]).startswith("'"), ruim


def test_formula_comum_passa_e_a_escrita_em_portugues_e_traduzida():
    for formula in ("=SUM(A1:A9)*2", '=IF(B2>=10,"ok; sim","não")', "=SUM(Vendas!C2:C10)", "='Mês 1'!A1+1", "=A1-B1"):
        assert _formula(formula) == formula
    assert _formula("=SOMA(C2:C10)") == "=SUM(C2:C10)"
    assert _formula('=SE(A1>0;MÉDIA(B1:B9);"a;b")') == '=IF(A1>0,AVERAGE(B1:B9),"a;b")'
    assert _formula("=soma(a1:a3)") == "=SUM(a1:a3)"
    assert _formula("Total = 10") == _formula("=") == ""


def test_valor_vai_pronto_e_codigo_continua_texto():
    prontos = {
        "12,50": (12.5, "decimal"), "1.234,5": (1234.5, ""), "50": (50.0, ""), "-3": (-3.0, ""), "": ("", ""),
        "R$ 1.234,50": (1234.5, "dinheiro"), "-R$ 10": (-10.0, "dinheiro"), "12,5%": (0.125, "porcento"),
        "22/12/2026": (46378, "data"), "09:30": (9.5 / 24, "hora"), "Água 20L": ("Água 20L", ""),
    }  # fmt: skip
    for texto, esperado in prontos.items():
        assert _para_excel(texto) == esperado, texto
    for codigo in ("0012", "31/02/2026", "81999998888", "12345678000199", "1/2", "10/2026", "1E5", "Mar 2026", "TRUE"):
        assert _para_excel(codigo) == (f"'{codigo}", ""), codigo
    for comum in ("Produto 1", "Setor 10", "Março", "(vazio)", "Maria 2026"):
        assert _para_excel(comum) == (comum, ""), comum


def test_valor_lido_vira_texto_sem_perder_algarismo():
    casos = {
        None: "", 12.5: "12,5", 12345678000199.0: "12345678000199", 0.1 + 0.2: "0,3", Decimal("7.50"): "7,5",
        True: "VERDADEIRO", -2146826246: "#N/D", dt.datetime(2026, 12, 1): "01/12/2026",
        dt.datetime(2026, 12, 1, 9, 5): "01/12/2026 09:05",
    }  # fmt: skip
    for valor, texto in casos.items():
        assert como_texto(valor) == texto


def test_valor_copiado_entra_igual_ao_que_saiu():
    for valor in (12.5, None, True, "Água 20L", "", 46378.0):
        assert _sem_reler(valor) == valor and type(_sem_reler(valor)) is type(valor)
    for texto in ("0012", "374517-002", "3875", "=A1", "1/2", "TRUE", "-abc"):
        assert _sem_reler(texto) == f"'{texto}"
    assert _sem_reler(-2146826246) == "#N/A" and _sem_reler(-2146826281) == "#DIV/0!"


# --- daqui para baixo, só com o pywin32 ---


@pytest.fixture
def excel(monkeypatch):
    pytest.importorskip("win32com.client.dynamic", reason="só existe no Windows")
    import excel_com

    monkeypatch.setattr(excel_vivo.time, "sleep", lambda _: None)

    def abrir(*linhas, **opcoes):
        app = excel_com.Aplicativo(*linhas, **opcoes)
        return app, Excel(excel_com.ligar(monkeypatch, app))

    return abrir


VENDAS = (("Mês", "Galões", None), ("Out", 1200.0, None), ("Nov", 1350.5, None), ("Dez", None, "x"))


def test_o_pywin32_continua_com_a_pegadinha(excel):
    """Se um dia isto falhar, o aviso no começo do excel_vivo.py pode sair."""
    _, x = excel(*VENDAS)
    assert x.folha.Range("A1:B3").Resize(2, 2).Address == "$B$2"


def test_le_tabela_selecao_e_coluna_inteira(excel):
    app, x = excel(*VENDAS)
    lido = x.ler("tudo")
    assert lido["valores"] == [["Mês", "Galões", ""], ["Out", "1200", ""], ["Nov", "1350,5", ""], ["Dez", "", "x"]]
    assert lido["area_usada"] == lido["intervalo"] == "A1:C4" and lido["abas"] == ["Vendas", "Metas"]
    assert lido["aba"] == "Vendas" and lido["pasta_de_trabalho"] == "Vendas.xlsx" and not lido["cortado"]
    assert x.ler("B:B")["valores"] == [["Galões"], ["1200"], ["1350,5"]] and x.ler("B2")["valores"] == [["1200"]]
    x.selecionar("A2:B3")
    assert x.ler("selecao")["valores"] == [["Out", "1200"], ["Nov", "1350,5"]]
    vazio = x.ler("F20:G30")
    assert vazio["valores"] == [] and vazio["intervalo"] == "F20:G30" and not vazio["cortado"]
    for ruim in ("A1;B2", "=HYPERLINK()", "Plan1!A1", "../x"):
        with pytest.raises(ValueError):
            x.ler(ruim)


def test_planilha_grande_vem_cortada(excel):
    _, x = excel(*[tuple(float(c) for c in range(20))] * 400)
    lido = x.ler("tudo")
    assert lido["cortado"] and lido["intervalo"] == "A1:T150" and len(lido["valores"]) == 150


def test_escreve_a_tabela_inteira_no_lugar_certo(excel):
    app, x = excel(*VENDAS)
    linhas = [["Produto", "Preço", "Entrega"], ["Água 20L", "12,50", "22/12/2026"], ["0012", "R$ 1.234,50"]]
    assert x.ocupadas("E2", 3, 3) == 0 and x.ocupadas("A1", 2, 2) == 4
    assert x.escrever("E2", linhas) == "E2:G4"
    v = app.folha.valores
    assert [v.get((2, c)) for c in (5, 6, 7)] == ["Produto", "Preço", "Entrega"]
    assert [v.get((3, c)) for c in (5, 6, 7)] == ["Água 20L", 12.5, 46378.0]
    assert [v.get((4, c)) for c in (5, 6, 7)] == ["0012", 1234.5, None]
    assert app.folha.mostrar((3, 7)) == "22/12/2026" and app.folha.mostrar((4, 6)) == "R$ 1234,50"
    assert v[(1, 1)] == "Mês" and v[(2, 2)] == 1200.0  # o que já estava continua


def test_uma_celula_e_formula(excel):
    app, x = excel(*VENDAS)
    assert x.escrever("B5", [["=SOMA(B2:B4)"]]) == "B5" and app.folha.valores[(5, 2)] == "=SUM(B2:B4)"
    assert x.recusadas == []
    x.escrever("B6", [['=HYPERLINK("http://x")', "ok"]])
    assert app.folha.valores[(6, 2)] == '=HYPERLINK("http://x")' and x.recusadas == ['=HYPERLINK("http://x")']


def test_formato_vale_tambem_se_o_excel_ler_o_codigo_em_portugues(excel):
    app, x = excel(codigos="portugues")
    x.escrever("A1", [["22/12/2026", "12,50", "09:30", "5%"]])
    assert [app.folha.mostrar((1, c)) for c in range(1, 5)] == ["22/12/2026", "R$ 12,50", "09:30", "5,00%"]


def test_escrever_nao_encolhe_a_coluna_nem_estica_demais(excel):
    app, x = excel(("um nome de cliente bem comprido",))
    app.folha.larguras[1] = 40
    x.escrever("A2", [["oi", "x" * 300]])
    assert app.folha.larguras[1] == 40 and app.folha.larguras[2] == excel_vivo.LARGURA_MAXIMA


def test_retrato_diz_o_que_ela_mudou(excel):
    from piko.assistente.mudancas import Folha, o_que_mudou

    app, x = excel(("Produto", "Custo", "Valor"), ("Água", 3.0, 10.0), ("Gás", 5.0, 20.0), ("Copo", 1.0, 4.0))
    antes = Folha(**x.retrato())
    assert antes.arquivo == "Vendas.xlsx" and antes.textos[1] == ("Água", "3", "10") and antes.ao_todo == 4
    app.folha.valores |= {(1, 4): "Dobro", (2, 4): "=C2*2", (3, 4): "=C3*2", (4, 4): "=C4*2"}
    agora = Folha(**x.retrato())
    assert agora.formulas[1][3] == agora.formulas[3][3] == "=RC[-1]*2" and agora.como_escritas[1][3] == "=C2*2"
    mudou = o_que_mudou(antes, agora)
    assert "Dobro" in mudou and "=C2*2" in mudou
    vazia = Folha(**excel()[1].retrato())
    assert vazia.ao_todo == 1 and o_que_mudou(vazia, vazia) == ""


def test_grafico_usa_a_faixa_toda_e_nao_cobre_o_outro(excel):
    app, x = excel(*VENDAS)
    assert x.grafico("A1:B4", "colunas", "Galões por mês") == "Gráfico 1"
    x.grafico("A1:B4", "pizza", "")
    um, dois = app.folha.graficos
    assert um.grafico.fonte == "$A$1:$B$4" and um.grafico.tipo == 51 and um.grafico.titulo.texto == "Galões por mês"
    assert dois.grafico.tipo == 5 and dois.grafico.titulo is None and dois.lugar[1] >= um.lugar[1] + 280
    with pytest.raises(ValueError):
        x.grafico("A1:B4", "radar", "")


def test_desenho_selecionado_e_excel_sem_planilha(excel, monkeypatch):
    import excel_com

    app, x = excel(*VENDAS)
    app.selecao = excel_com.Forma()
    with pytest.raises(ExcelIndisponivel, match="não são células"):
        x.ler("selecao")
    app.sem_planilha = True
    with pytest.raises(ExcelIndisponivel, match="Modo Protegido"):
        Excel(excel_com.ligar(monkeypatch, app))


def test_excel_ocupado_espera_e_depois_explica(excel, monkeypatch):
    import excel_com
    import pythoncom

    app, x = excel(*VENDAS)
    original, vezes = excel_com.Faixa.chamar_Select, []

    def rejeitar(codigo, quantas):
        def selecionar(faixa):
            vezes.append(1)
            if len(vezes) <= quantas:
                raise pythoncom.com_error(codigo, "", None, None)
            return original(faixa)

        vezes.clear()
        monkeypatch.setattr(excel_com.Faixa, "chamar_Select", selecionar)

    rejeitar(-2147418111, 2)
    assert x.selecionar("A1") == "A1" and len(vezes) == 3
    for codigo, texto in ((-2147418111, "ocupado"), (-2146827284, "recusou")):
        rejeitar(codigo, 99)
        with pytest.raises(ExcelIndisponivel, match=texto):
            x.selecionar("A1")


def test_sem_excel_no_computador_explica():
    """No Windows do GitHub não há Excel: passa pelos dois jeitos de achar e nenhum pode dar erro estranho."""
    with pytest.raises(ExcelIndisponivel):
        excel_vivo.conectar()


# --- rotina em planilha grande ---

BASE = (("Nota", "Data real"), (1.0, "22/12"), (2.0, "23/12"), (3.0, "22/12"), (4.0, "23/12"), (5.0, "23/12"))


def test_le_e_escreve_em_outra_aba_sem_trocar_a_da_tela(excel):
    app, x = excel(*VENDAS)
    x.na_aba("metas").escrever("A1", [["Dez", "900"]])
    assert app.folhas[1].valores == {(1, 1): "Dez", (1, 2): 900.0} and app.aberta == 0
    assert Excel(x.app).na_aba(" METAS ").ler("tudo")["valores"] == [["Dez", "900"]]
    assert Excel(x.app).na_aba("").ler("A1")["aba"] == "Vendas"
    with pytest.raises(ValueError, match="Vendas, Metas"):
        x.na_aba("Outra")
    assert x.selecionar("A1") == "A1" and app.aberta == 1  # selecionar é para mostrar: aí a aba abre


def test_ultimas_linhas(excel):
    _, x = excel(*[(float(i), "x") for i in range(1, 41)])
    lido = x.ler("ultimas")
    assert lido["intervalo"] == "A31:B40" and lido["valores"][-1] == ["40", "x"]


def test_ultimas_pula_o_que_sobrou_vazio_de_uma_tabela_que_encolheu(excel):
    app, x = excel(*[(float(i), "x") for i in range(1, 21)])
    app.folha.valores[900, 1] = ""  # a área usada ainda vai até aqui
    lido = x.ler("ultimas")
    assert lido["intervalo"] == "A11:B20" and lido["valores"][-1] == ["20", "x"]
    app.folha.valores.clear()
    assert x.ler("ultimas")["valores"] == []


def test_fim_e_a_primeira_linha_livre(excel):
    """A IA precisava ler a planilha só para saber onde colar."""
    import excel_com

    app, x = excel(*BASE)
    assert x.no_fim("fim", 2) == x.no_fim(" Fim ", 1) == "A7" and x.no_fim("B2", 2) == "B2"
    app.folha.valores[40, 3] = "outra lista, ao lado"
    app.folha.valores[900, 1] = ""  # a área usada ainda vai até aqui
    assert x.no_fim("fim", 2) == "A7" and x.no_fim("fim", 3) == "A41"
    app.folha.valores = {(1, 1): "Nota", (1, 2): "Data"}
    assert x.no_fim("fim", 2) == "A2"
    app.folha.valores.clear()
    assert x.no_fim("fim", 2) == "A1"

    app.folha.valores = {(1, 1): "Rotina do dia", (4, 3): "Nota", (4, 4): "Data", (5, 3): 1.0, (5, 4): "22/12"}
    tabela = excel_com.Tabela(app.folha, (4, 3, 8, 4))  # sobraram linhas vazias nela
    app.folha.tabelas = [tabela]
    assert x.no_fim("fim", 2) == "C6"
    app.folha.valores[8, 4] = "24/12"
    assert x.no_fim("fim", 2) == "C9" and x.no_fim("fim", 1) == "C6"
    tabela.totais = True
    with pytest.raises(ValueError, match="totais"):
        x.no_fim("fim", 2)
    app.folha.tabelas = [tabela, tabela]
    with pytest.raises(ValueError, match="mais de uma tabela"):
        x.no_fim("fim", 2)


def test_acrescentar_faz_a_tabela_crescer_e_escrever_nao(excel):
    import excel_com

    app, x = excel(*VENDAS)
    app.folha.tabelas = [excel_com.Tabela(app.folha, (1, 1, 4, 3))]
    x.escrever("A5", [["Total", "10"]])
    assert app.folha.tabelas[0].cantos == (1, 1, 4, 3)
    assert x.acrescentar("A5", [["Jan", "0012"], ["Fev", "7,5"]]) == "A5:B6"
    assert app.folha.tabelas[0].cantos == (1, 1, 6, 3)
    assert app.folha.valores[5, 2] == "0012" and app.folha.valores[6, 2] == 7.5


def test_copia_so_os_valores_e_a_tabela_de_destino_cresce(excel):
    import excel_com

    app, x = excel(*VENDAS)
    metas = app.folhas[1]
    metas.valores = {(1, 1): "Mês", (1, 2): "Galões", (1, 3): "Conta", (2, 1): "Set"}
    metas.tabelas = [excel_com.Tabela(metas, (1, 1, 2, 3))]
    assert x.tamanho("A2:B3") == (2, 2)
    assert x.copiar("A2:B3", "Metas", "A3") == "A3:B4"
    assert [metas.valores.get((y, 1)) for y in range(1, 5)] == ["Mês", "Set", "Out", "Nov"]
    assert metas.tabelas[0].cantos == (1, 1, 4, 3) and app.aberta == 0
    x.copiar("A2:B2", "Metas", "A2")
    assert metas.tabelas[0].cantos == (1, 1, 4, 3)  # dentro dela, não encolhe
    app.folha.valores[2, 1], app.folha.valores[3, 1] = "0012", -2146826246
    x.copiar("A2:A3", "Metas", "E1")
    assert metas.valores[1, 5] == "0012" and metas.valores[2, 5] == "#N/A"
    with pytest.raises(ValueError, match="demais"):
        x.copiar("A:B", "Metas", "A1")


@pytest.mark.parametrize("com_tabela", [False, True])
def test_apaga_so_as_linhas_com_o_valor(excel, com_tabela):
    import excel_com

    app, x = excel(*BASE)
    if com_tabela:
        app.folha.tabelas = [excel_com.Tabela(app.folha, (1, 1, 6, 2))]
        app.folha.valores[5, 4] = "fora"
    trechos = x.linhas_com("data real", "23/12")
    assert trechos == [(3, 3), (5, 6)] and x.linhas_com("DATA REAL", "24/12") == x.linhas_com("Data real", " ") == []
    x.apagar_linhas(trechos)
    v = app.folha.valores
    assert [v.get((y, 1)) for y in range(1, 5)] == ["Nota", 1.0, 3.0, None]
    if com_tabela:  # o que está ao lado da tabela não sai do lugar
        assert v[5, 4] == "fora" and app.folha.tabelas[0].cantos == (1, 1, 3, 2)
    with pytest.raises(ValueError, match="Nota, Data real"):
        x.linhas_com("Outra", "1")


def test_atualiza_o_que_vem_de_fora_uma_vez_cada(excel):
    import excel_com

    app, x = excel(*VENDAS)
    assert x.atualizar() == 0
    digitada = excel_com.Tabela(app.folha, (1, 1, 4, 2))
    ligada = excel_com.Tabela(app.folha, (6, 1, 9, 2), 3)
    memoria = excel_com.Memoria(1)
    app.folha.tabelas, app.folha.dinamicas = (
        [digitada, ligada],
        [excel_com.Dinamica(memoria), excel_com.Dinamica(memoria)],
    )
    assert x.atualizar() == 3 and (digitada.vezes, ligada.vezes, memoria.vezes) == (0, 1, 1)


def test_atualiza_a_consulta_que_tambem_vai_para_o_modelo_de_dados(excel):
    """É assim a aba ETL de uma rotina de verdade: para ela, o Excel responde que não há QueryTable."""
    import excel_com

    app, x = excel(*VENDAS)
    do_modelo, de_xml = excel_com.Tabela(app.folha, (1, 1, 4, 2), 4), excel_com.Tabela(app.folha, (6, 1, 9, 2), 2)
    app.folha.tabelas = [do_modelo, de_xml]
    assert x.atualizar() == 1 and do_modelo.vezes == 1
    app.folha.tabelas = [de_xml]
    assert x.atualizar() == 0  # não finge que atualizou o que não sabe atualizar


def test_dinamica_atualiza_sem_refazer_as_contas_no_caminho(excel, monkeypatch):
    import excel_com

    app, x = excel(*VENDAS)
    memoria, viu = excel_com.Memoria(1), []
    app.folha.dinamicas = [excel_com.Dinamica(memoria)]
    memoria.chamar_Refresh = lambda: viu.append((app.calculo, app.faltam_contas))
    app.faltam_contas = 2  # a pessoa clicou no meio da conta: sem terminar, a dinâmica guardaria números velhos
    assert x.atualizar() == 1 and viu == [(-4135, 0)] and app.calculo == -4105

    def falha():
        raise excel_com.pythoncom.com_error(-2147352567, "", (0, "", "O arquivo  Script.xlsx sumiu.", "", 0, 0), None)

    memoria.chamar_Refresh = falha
    with pytest.raises(ExcelIndisponivel, match="o Excel recusou: O arquivo Script.xlsx sumiu."):
        x.atualizar()
    assert app.calculo == -4105  # volta mesmo se deu errado
    app.calculo, app.faltam_contas, memoria.chamar_Refresh = -4135, 2, lambda: None
    x.atualizar()
    assert app.calculo == -4135 and app.faltam_contas == 2  # em manual, quem manda calcular é a pessoa


def test_o_fim_de_uma_lista_nao_depende_da_que_esta_ao_lado(excel):
    app, x = excel(("DATA", "FIM", "", "NOTA"), ("22/12", 9.0, None, 1.0), ("23/12", 19.0, None, 2.0))
    app.folha.valores[5000, 4] = 3.0
    assert x.nada_abaixo("B3", 1, 1) and x.nada_abaixo("A2", 2, 2) and x.nada_abaixo("A4", 1, 2)
    assert not x.nada_abaixo("B2", 1, 1) and not x.nada_abaixo("D3", 1, 1)
    assert x.nada_abaixo("D5000", 1, 1) and x.nada_abaixo("A1", 9000, 4)
    assert x.titulos("A3", 2) == ["DATA", "FIM"] and x.titulos("D9", 1) == ["NOTA"]
    assert x.letras("A3", 2) == "A:B" and x.letras("D9", 1) == "D"


def test_calculo_e_salvar(excel):
    app, x = excel(*VENDAS)
    x.calculo("manual")
    assert app.calculo == -4135
    x.calculo("automatico")
    assert app.calculo == -4105
    assert x.mudou() and x.caminho() == "R:\\Comercial\\Vendas.xlsx"
    assert x.arquivo() == "R:\\Comercial\\Vendas.xlsx" and x.salvar() and app.salvo and not x.mudou()
    app.so_leitura = True
    with pytest.raises(ExcelIndisponivel, match="leitura"):
        x.arquivo()
    app.so_leitura, app.pasta = False, ""
    assert x.caminho() == ""
    with pytest.raises(ExcelIndisponivel, match="primeira vez"):
        x.arquivo()
