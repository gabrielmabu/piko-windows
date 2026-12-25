import datetime as dt

import pytest

from piko.formatos import ValorInvalido, adivinhar, cnpj, cpf, data, do_calendario, iguais, preparar

HOJE = dt.date(2026, 12, 21)


@pytest.mark.parametrize(
    ("entrada", "saida"),
    [
        ("1.234,50", "1234,5"),
        ("1234,5", "1234,5"),
        ("12.5", "12,5"),
        ("1.234", "1234"),
        ("R$ 12,50", "12,5"),
        ("-3", "-3"),
        (12.5, "12,5"),
        (50.0, "50"),
        (100, "100"),
    ],
)
def test_numero(entrada, saida):
    assert preparar(entrada, "numero") == saida


@pytest.mark.parametrize("entrada", ["cinquenta", "50 cx", "1,2,3", "1.23.4", "12,", True])
def test_numero_confuso_e_recusado(entrada):
    with pytest.raises(ValorInvalido):
        preparar(entrada, "numero")


def test_casas_decimais():
    assert preparar("12,5", "numero", "2") == "12,50"
    with pytest.raises(ValorInvalido):
        preparar("12,555", "numero", "2")


@pytest.mark.parametrize(
    ("entrada", "dia"),
    [
        ("22/12/2026", dt.date(2026, 12, 22)),
        ("22/12/26", dt.date(2026, 12, 22)),
        ("22/12", dt.date(2026, 12, 22)),
        ("05/01", dt.date(2027, 1, 5)),
        ("2026-12-22", dt.date(2026, 12, 22)),
        ("amanhã", dt.date(2026, 12, 22)),
        (dt.datetime(2026, 12, 22, 10, 0), dt.date(2026, 12, 22)),
    ],
)
def test_data(entrada, dia):
    assert data(entrada, HOJE) == dia


@pytest.mark.parametrize("entrada", ["31/02/2026", "22-2026", "logo", "13/13/2026"])
def test_data_invalida(entrada):
    with pytest.raises(ValorInvalido):
        data(entrada, HOJE)


@pytest.mark.parametrize(
    ("guarda", "entrada", "saida"),
    [
        ("dia", "24/12/2026", "24/12/2026"),
        ("dia", "2026-12-24", "24/12/2026"),
        ("dia", "amanhã", "22/12/2026"),
        ("dia", dt.datetime(2026, 12, 24, 10, 0), "24/12/2026"),
        ("dia", " ", ""),
        ("mes", "12/2026", "12/2026"),
        ("mes", "2026-02", "02/2026"),
        ("mes", "3/2026", "03/2026"),
        ("mes", "24/12/2026", "12/2026"),
        ("hora", "14:30", "14:30"),
        ("hora", "14:30:59", "14:30"),
        ("hora", "8h05", "08:05"),
        ("hora", "9h", "09:00"),
        ("dia e hora", "24/12/2026 14:30", "24/12/2026 14:30"),
        ("dia e hora", "2026-12-24T14:30", "24/12/2026 14:30"),
        ("dia e hora", "amanhã às 9h15", "22/12/2026 09:15"),
        ("dia e hora", "24/12, 14h", "24/12/2026 14:00"),
    ],
)
def test_nos_campos_de_data_e_hora_do_navegador(guarda, entrada, saida):
    assert do_calendario(entrada, guarda, HOJE) == saida


@pytest.mark.parametrize(
    ("guarda", "entrada"),
    [
        ("dia", "31/02/2026"),
        ("mes", "13/2026"),
        ("mes", "dezembro"),
        ("hora", "25:00"),
        ("hora", "24/12"),
        ("hora", "14:3"),
        ("dia e hora", "24/12/2026"),
        ("dia e hora", "14:30"),
        ("dia e hora", "24/12/2026 14:60"),
    ],
)
def test_data_e_hora_que_o_navegador_nao_aceitaria(guarda, entrada):
    with pytest.raises(ValorInvalido):
        do_calendario(entrada, guarda, HOJE)


def test_formato_de_data():
    assert preparar("22/12/2026", "data", "ddmmaaaa") == "22122026"
    assert preparar("22/12/2026", "data", "dd/mm/aa") == "22/12/26"


def test_cpf():
    assert cpf("52998224725") == "529.982.247-25"
    for errado in ("52998224724", "11111111111", "123"):
        with pytest.raises(ValorInvalido):
            cpf(errado)


def test_cnpj_antigo_e_alfanumerico():
    assert cnpj("11222333000181") == "11.222.333/0001-81"
    # Exemplo do documento de perguntas e respostas da Receita Federal.
    assert cnpj("12.ABC.345/01DE-35") == "12.ABC.345/01DE-35"
    assert cnpj("12abc34501de35") == "12.ABC.345/01DE-35"
    for errado in ("11222333000180", "12ABC34501DE36", "12ABC34501DEAB"):
        with pytest.raises(ValorInvalido):
            cnpj(errado)


def test_cnpj_que_perdeu_o_zero_no_excel():
    assert cnpj(191) == "00.000.000/0001-91"


def test_so_numeros():
    assert preparar("11.222.333/0001-81", "cnpj", "so_numeros") == "11222333000181"


@pytest.mark.parametrize(
    ("rotulo", "tipo"),
    [
        ("CNPJ/CPF", "cpf_cnpj"),
        ("Data de entrega", "data"),
        ("Valor unitário (R$)", "numero"),
        ("Qtd.", "numero"),
        ("Observação", "texto"),
        ("Atualizado por", "texto"),
    ],
)
def test_adivinhar(rotulo, tipo):
    assert adivinhar(rotulo) == tipo


def test_iguais_aceita_formato_mas_nao_valor():
    assert iguais("12,5", "12,50", "numero")
    assert iguais("50", "50,00", "numero")
    assert iguais("22/12/2026", "22/12/26", "data")
    assert iguais("11222333000181", "11.222.333/0001-81", "cnpj")
    assert iguais("Mercado Bom Preço", "MERCADO BOM PREÇO", "texto")
    assert iguais("3", "3 - Ana Lima", "texto") and iguais("3", "0003 ANA LIMA", "texto")  # o sistema achou o código
    assert not iguais("3", "31 - Outro", "texto") and not iguais("3", "3.000,00", "numero")
    assert not iguais("12", "12/01/2026", "texto") and not iguais("Ana", "Ana Lima", "texto")
    assert not iguais("50", "5", "numero")
    assert not iguais("Mercado Bom Preço", "Mercado Bom Pre", "texto")
    assert not iguais("", "sobra", "texto")


def test_codigo_do_excel_nao_ganha_ponto_zero():
    assert preparar(1050.0, "texto") == "1050"
