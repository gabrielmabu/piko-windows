import pytest
from arvores import arvore, campo, no, texto

from piko.executor import ler_janela
from piko.mao import ErroMao
from piko.tela import TelaMudou, em_pedacos, ler, limpar_rotulo, no_pedaco


def nomes(dados, **opcoes):
    return [c.rotulo for c in ler(dados, **opcoes).campos]


def test_usa_o_nome_que_o_programa_da():
    tela = ler(arvore(campo("&Cliente: *", 100, 10, "@s:e1", "Mercado X")))
    assert (tela.campos[0].rotulo, tela.campos[0].valor, tela.campos[0].origem) == (
        "Cliente",
        "Mercado X",
        "programa",
    )


def test_campo_mudo_pega_o_texto_da_esquerda_ou_de_cima():
    dados = arvore(
        texto("Cliente", 10, 10),
        campo("", 100, 10, "@s:e1"),
        texto("Observação", 10, 60),
        campo("", 10, 86, "@s:e2"),
    )
    assert nomes(dados) == ["Cliente", "Observação"]


def test_dois_campos_na_mesma_linha_nao_trocam_de_nome():
    dados = arvore(
        texto("Código", 10, 10, 50),
        campo("", 70, 10, "@s:e1", largura=60),
        texto("Nome", 150, 10, 40),
        campo("", 200, 10, "@s:e2", largura=200),
    )
    assert nomes(dados) == ["Código", "Nome"]


def test_texto_do_vizinho_nao_vaza_para_campo_sem_rotulo():
    """O segundo campo da linha não tem rótulo. Melhor ficar sem nome do que com o nome errado."""
    dados = arvore(
        texto("Cidade", 10, 10, 50),
        campo("", 70, 10, "@s:e1", largura=100),
        campo("", 180, 10, "@s:e2", largura=40),
    )
    assert nomes(dados) == ["Cidade", ""]


def test_ordem_de_leitura_mesmo_com_arvore_embaralhada():
    dados = arvore(
        campo("C", 10, 90, "@s:e3"),
        campo("B", 300, 12, "@s:e2"),
        campo("A", 10, 10, "@s:e1"),
    )
    assert nomes(dados) == ["A", "B", "C"]


def test_senha_nunca_aparece():
    dados = arvore(
        campo("Usuário", 100, 10, "@s:e1"),
        campo("Chave", 100, 40, "@s:e2", "abc", states=["secure"]),
        campo("Senha", 100, 70, "@s:e3", "abc"),
        texto("Token", 10, 100),
        campo("", 100, 100, "@s:e4", "abc"),
    )
    tela = ler(dados)
    assert [c.rotulo for c in tela.campos] == ["Usuário"]
    assert tela.secretos == 3


def test_lista_traz_as_opcoes_e_nao_confunde_valor_com_nome():
    itens = [no("menuitem", n) for n in ("Água 20L", "Água 500ml")]
    lista = campo("Água 20L", 100, 10, "@s:e1", "Água 20L", papel="combobox", children=itens)
    tela = ler(arvore(texto("Produto", 10, 10), lista))
    assert tela.campos[0].rotulo == "Produto"
    assert tela.campos[0].opcoes == ("Água 20L", "Água 500ml")


def test_marcar_e_opcao_viram_sim_ou_nao():
    dados = arvore(
        campo("Urgente", 10, 10, "@s:e1", papel="checkbox", states=["checked"]),
        campo("CIF", 10, 40, "@s:e2", papel="radiobutton"),
    )
    assert [(c.tipo, c.valor) for c in ler(dados).campos] == [("marcar", "sim"), ("opcao", "não")]


def test_nomes_repetidos_ganham_o_grupo_ou_um_numero():
    dados = arvore(
        no("group", "Cliente", 0, 0, 400, 50, children=[campo("Nome", 10, 10, "@s:e1")]),
        no("group", "Entrega", 0, 60, 400, 50, children=[campo("Nome", 10, 70, "@s:e2")]),
        campo("Fone", 10, 130, "@s:e3"),
        campo("Fone", 10, 160, "@s:e4"),
    )
    assert nomes(dados) == ["Cliente › Nome", "Entrega › Nome", "Fone (1)", "Fone (2)"]


def test_mapa_da_nome_e_recusa_tela_diferente():
    dados = arvore(campo("", 10, 10, "@s:e1"), campo("", 10, 200, "@s:e2"))
    assert nomes(dados, rotulos=["Cliente", "Total"]) == ["Cliente", "Total"]
    with pytest.raises(TelaMudou):
        ler(dados, ["Cliente"])


def test_botao_so_vale_se_for_unico():
    botoes = [
        no("button", "&Salvar", ref_id="@s:e1"),
        no("button", "OK", ref_id="@s:e2"),
        no("button", "ok", ref_id="@s:e3"),
    ]
    tela = ler(arvore(*botoes))
    assert tela.botao("salvar").ref == "@s:e1"
    assert tela.botao("ok") is None


def test_menu_de_site_feito_de_blocos_ganha_nome():
    """Em muito sistema, o menu é um <div> que aceita clique. O navegador conta o bloco sem dizer o nome dele."""

    def bloco(ref, x, *dentro, **extra):
        return no("group", "", x, 80, 120, 40, ref_id=ref, children=list(dentro), **extra)

    itens = (
        bloco("@1", 0, texto("Relatórios", 10, 90)),
        bloco("@2", 130, no("generic", children=[texto("Base de", 140, 90), texto("vendas", 190, 90)])),
        bloco("@3", 260, campo("Buscar", 270, 90, "@4")),  # tem um campo dentro: é só a moldura dele
        bloco(
            "@5", 390, texto("Um aviso comprido, que não é o nome de nenhum menu, mas um parágrafo inteiro", 400, 90)
        ),
        texto("Bem-vindo", 10, 300),
    )
    endereco = "https://app.saibweb.com.br/inicio?x=1"
    pagina = no("document", "Saibweb", 0, 70, 800, 500, children=list(itens), value=endereco)
    pagina["native_id"] = {"value": "RootWebArea"}
    tela = ler(arvore(no("button", "Voltar", 0, 40, ref_id="@9"), pagina, titulo="Saibweb - Google Chrome"))
    blocos = [(b.rotulo, b.ref) for b in tela.botoes if b.papel == "clicavel"]
    assert blocos == [("Relatórios", "@1"), ("Base de vendas", "@2")]
    assert tela.site == endereco and (tela.area.y, tela.area.altura) == (70, 500)
    assert tela.no_navegador(10, 45) and not tela.no_navegador(10, 90)  # o Voltar é do navegador
    assert tela.escrito_em(20, 310) == "Bem-vindo" and tela.onde_esta_escrito("bem-vindo").x == 10
    assert not tela.onde_esta_escrito("Sair")
    fora = ler(arvore(bloco("@1", 0, texto("Relatórios", 10, 90))))
    assert not fora.botoes  # num programa instalado, grupo é moldura


def do_firefox(*abas, minimizada=False, titulo="Pedidos — Mozilla Firefox"):
    """A janela dele: cada aba tem a sua página, e só a de agora está à vista."""
    barra = campo("Pesquise ou digite", 60, 40, "@b", "sistema.exemplo.com/pedidos", papel="combobox")
    barra["native_id"] = {"value": "urlbar-input"}
    paineis = no("group", children=[no("group", children=[pagina]) for pagina in abas])
    paineis["native_id"] = {"value": "tabbrowser-tabpanels"}
    janela = no("window", titulo, children=[no("button", "Recarregar", 20, 40, ref_id="@r"), barra, paineis])
    janela["states"] = ["offscreen"] if minimizada else []
    return {**arvore(titulo=titulo), "tree": janela}


@pytest.mark.parametrize("minimizada", [False, True])
def test_no_firefox_vale_a_pagina_da_aba_de_agora(minimizada):
    """Ele conta junto as páginas das outras abas, e nenhuma diz que é a principal, como no Chrome."""
    fora = {"states": ["offscreen"]}
    outra = no("document", "Nova aba", 0, 70, 900, 600, children=[campo("Busca", 9, 90, "@9", **fora)], **fora)
    outra["value"] = "https://outra.exemplo.com/"
    estados = fora if minimizada else {}
    pedidos = no("document", "Pedidos", 0, 70, 800, 500, children=[campo("Cliente", 9, 90, "@1")], **estados)
    pedidos["value"] = "https://sistema.exemplo.com/pedidos"
    tela = ler(do_firefox(outra, pedidos, minimizada=minimizada))
    assert tela.pagina and [c.rotulo for c in tela.campos] == ["Cliente"] and not tela.botoes
    assert (tela.site, tela.endereco) == (pedidos["value"], "sistema.exemplo.com/pedidos")


def test_no_firefox_a_lista_do_site_abre_fora_da_pagina():
    """E a caixa vazia de uma lista conta como valor o convite que está escrito nela."""
    caixa = campo("Período", 20, 150, "@2")
    lista = no("combobox", "", 9, 140, value="Período", ref_id="@3", children=[caixa])
    filial = campo("Filial", 9, 90, "@1", papel="combobox", states=["expanded"])
    dados = do_firefox(no("document", "Pedidos", 0, 70, 800, 500, children=[filial, lista]))
    opcoes = [no("option", nome, 9, 114 + 25 * i, ref_id=f"@o{i}") for i, nome in enumerate(("", "Matriz", "Recife"))]
    solta = no("combobox", states=["expanded"], ref_id="@4", children=[no("listbox", children=opcoes)])
    solta["native_id"] = {"value": "ContentSelectDropdown"}
    dados["tree"]["children"].insert(0, solta)
    tela = ler(dados)
    assert [(c.rotulo, c.valor) for c in tela.campos] == [("Filial", ""), ("Período", "")]
    assert [(o.rotulo, o.ref) for o in tela.abertas] == [("Matriz", "@o1"), ("Recife", "@o2")]
    solta["states"] = ["collapsed"]
    assert not ler(dados).abertas


def pagina(*itens, **mais):
    raiz = no("document", "Vendas", 0, 70, 800, 500, children=list(itens), native_id={"value": "RootWebArea"})
    return arvore(raiz, titulo="Vendas - Google Chrome", **mais)


def pedacos(ditos, fim=""):
    """{“Dia”: “24”} vira as partes que o navegador conta, na ordem."""
    for i, (nome, valor) in enumerate(ditos.items()):
        papel = "textfield" if nome == "AM/PM" else "incrementor"
        yield campo(nome + fim, 20 + 30 * i, 90, f"@{nome}", valor, 25, papel=papel)


def do_chrome(nome, valor="", papel="textfield", botao=True, **ditos):
    """Os pedaços vêm em dois blocos sem nome, e cada um diz também o nome do campo."""
    dentro = [no("group", children=[no("group", children=list(pedacos(ditos, f" {nome}")))])]
    dentro += [no("menubutton", f"Mostrar seletor {nome}", 300, 90, 20, ref_id="@b")] if botao else []
    return campo(nome, 9, 90, "@c", valor, papel=papel, children=dentro)


def do_navegador_firefox(nome, ditos):
    dentro = [*pedacos(ditos), no("menubutton", "Calendar", 300, 90, 20, ref_id="@b")]
    um = no("group", nome, 9, 90, 200, ref_id="@c", children=dentro)
    return no("group", nome, 0, 90, 300, ref_id="@fora", children=[texto(nome, 0, 90), um])


NOITE = {"Hours": "02", "Minutes": "30", "AM/PM": "PM"}


@pytest.mark.parametrize(
    ("um", "guarda", "valor"),
    [
        (do_chrome("De", "2026-12-24", Dia="24", Mês="12", Ano="2026"), "dia", "24/12/2026"),
        (do_chrome("De", Dia="0", Mês="0", Ano="0"), "dia", ""),  # vazio
        (do_chrome("De", Dia="24", Mês="12", Ano="0"), "dia", ""),  # falta o ano
        (do_chrome("De", "2026-01-31", Dia="24", Mês="12", Ano="2026"), "dia", "24/12/2026"),  # o inteiro atrasa
        (do_chrome("De", "2026-01", Mês="dezembro", Ano="2026"), "mes", "12/2026"),
        (do_chrome("De", "2026-12", Mês="joulukuu", Ano="2026"), "mes", "12/2026"),
        (do_chrome("De", papel="group", Horas="00", Minutos="05"), "hora", "00:05"),
        (do_chrome("De", papel="group", Horas="0", Minutos="0"), "hora", ""),
        (do_chrome("De", papel="group", botao=False, Horas="14", Minutos="30", Segundos="09"), "hora", "14:30"),
        (
            do_chrome("De", "2026-12-24T14:30", Dia="24", Mês="12", Ano="2026", Horas="14", Minutos="30"),
            "dia e hora",
            "24/12/2026 14:30",
        ),
        (do_navegador_firefox("De", {"Month": "12", "Day": "24", "Year": "2026"}), "dia", "24/12/2026"),
        (do_navegador_firefox("De", {"Month": "", "Day": "", "Year": ""}), "dia", ""),
        (do_navegador_firefox("De", NOITE), "hora", "14:30"),
        (do_navegador_firefox("De", {**NOITE, "Hours": "12"}), "hora", "12:30"),
        (do_navegador_firefox("De", {"Hours": "12", "Minutes": "05", "AM/PM": "AM"}), "hora", "00:05"),
        (do_navegador_firefox("De", {**NOITE, "AM/PM": "--"}), "hora", ""),
        (
            do_navegador_firefox("De", {"Month": "12", "Day": "24", "Year": "2026", **NOITE}),
            "dia e hora",
            "24/12/2026 14:30",
        ),
    ],
)
def test_data_do_navegador_e_um_campo_so_do_jeito_que_a_pessoa_ve(um, guarda, valor):
    """Ele conta o dia, o mês e o ano como três campos de número, e o valor como 2026-12-24."""
    tela = ler(pagina(um, campo("Cliente", 9, 200, "@z")))
    assert [(c.rotulo, c.tipo, c.guarda, c.valor) for c in tela.campos] == [
        ("De", "texto", guarda, valor),
        ("Cliente", "texto", "", ""),
    ]
    assert tela.campos[0].ref == "@c" and not tela.botoes


def test_o_cursor_num_pedaco_da_data_esta_no_campo_dela():
    um = do_chrome("De", Dia="24", Mês="12", Ano="2026")
    um["children"][0]["children"][0]["children"][1]["states"] = ["focused"]
    tela = ler(pagina(um))
    assert tela.foco == ("textfield", "De") and not tela.foco_secreto


def test_data_com_nome_de_segredo_tambem_fica_escondida():
    um = do_chrome("Senha do dia", "1987-11-13", Dia="13", Mês="11", Ano="1987")
    um["children"][0]["children"][0]["children"][1]["states"] = ["focused"]
    tela = ler(pagina(um, campo("Cliente", 9, 200, "@z")))
    assert [c.rotulo for c in tela.campos] == ["Cliente"] and tela.secretos == 1 and tela.foco_secreto
    assert "1987" not in str(tela)


@pytest.mark.parametrize(
    "mais", [[], [no("menubutton", "Opções", 300, 90, 20, ref_id="@b"), campo("Obs.", 9, 120, "@o")]]
)
def test_dia_mes_e_ano_em_campos_soltos_continuam_tres(mais):
    ditos = {"Dia": "24", "Mês": "12", "Ano": "2026"}
    soltos = no("group", "Nascimento", 0, 90, 300, ref_id="@g", children=[*pedacos(ditos), *mais])
    tela = ler(pagina(soltos))
    assert [(c.rotulo, c.valor, c.de_numero) for c in tela.campos][:3] == [(n, v, True) for n, v in ditos.items()]
    assert not any(c.guarda for c in tela.campos) and len(tela.campos) == 3 + bool(mais)


@pytest.mark.parametrize(
    ("valor", "digitados"),
    [
        ("24/12/2026 14:30", ["30", "02", "2026", "24", "12", "pm"]),
        ("01/02/2027 00:05", ["05", "12", "2027", "01", "02", "am"]),
        ("01/02/2027 12:00", ["00", "12", "2027", "01", "02", "pm"]),
        ("", [""] * 6),
    ],
)
def test_cada_pedaco_recebe_o_dele_do_fim_para_o_comeco(valor, digitados):
    """Em inglês, o mês vem antes do dia, e há AM e PM."""
    um = do_navegador_firefox("De", {"Month": "", "Day": "", "Year": "", "Hours": "", "Minutes": "", "AM/PM": "--"})
    assert [dito for _, dito in em_pedacos(valor, ler(pagina(um)).campos[0].pedacos)] == digitados


@pytest.mark.parametrize(
    ("escrito", "tem"),
    [
        ("24", "24"), ("5", "05"), ("00", "00"), ("2026", "2026"), ("PM", "pm"), ("a.m.", "am"), ("Dezembro", "12"),
        ("August", "08"), ("12 – dezembro", "12"), ("0", ""), ("--", ""), ("", ""), ("joulukuu", "joulukuu"),
    ],
)  # fmt: skip
def test_o_que_ha_num_pedaco_da_data(escrito, tem):
    assert no_pedaco(escrito) == tem


def test_documento_de_outro_programa_nao_e_pagina():
    """O texto do Bloco de Notas também é um “documento”, e pode ter um endereço escrito."""
    texto_solto = no("document", "Editor", 0, 70, 800, 500, value="https://sistema.exemplo.com", ref_id="@1")
    tela = ler(arvore(no("button", "Gravar", 0, 40, ref_id="@9"), texto_solto))
    assert not tela.pagina and not tela.site and [b.rotulo for b in tela.botoes] == ["Gravar"]


def test_janela_minimizada():
    assert ler(arvore(campo("A", 10, 10, "@s:e1", states=["offscreen"]))).escondida


@pytest.mark.parametrize(
    ("bruto", "limpo"),
    [("&Cliente:", "Cliente"), ("P&&D", "P&D"), ("  Data  de  entrega * ", "Data de entrega")],
)
def test_limpar_rotulo(bruto, limpo):
    assert limpar_rotulo(bruto) == limpo


def test_nome_do_arquivo_no_salvar_como_aceita_o_que_a_pessoa_disser():
    """No Windows ele é uma lista com os nomes usados antes. O Piko procurava o nome novo nela e não achava."""

    def lista(nome, codigo, valor, x):
        texto = campo(nome, x, 10, f"@s:dentro-{codigo}", valor, native_id={"value": "1001"})
        return campo(
            nome, x, 10, f"@s:{codigo}", valor, papel="combobox", children=[texto], native_id={"value": codigo}
        )

    tela = ler(
        arvore(lista("File name:", "FileNameControlHost", "relatorio.csv", 10), lista("Vendedor", "77", "Ana", 300))
    )
    nome, vendedor = tela.campos
    assert (nome.tipo, nome.rotulo, nome.valor) == ("texto", "File name", "relatorio.csv")
    assert nome.ref == "@s:dentro-FileNameControlHost" and vendedor.tipo == "lista"  # a do sistema continua fechada


def test_arquivos_da_pasta_nao_viram_campos():
    """No Windows, cada coluna de cada arquivo é uma caixa de texto. Com a pasta cheia, o nome do arquivo sumia."""
    colunas = {"ItemNameDisplay": "Name", "DateModified": "Date modified", "Size": "Size"}

    def arquivo(i):
        valores = {"ItemNameDisplay": f"vendas {i:03}.xlsx"}
        partes = [
            campo(n, 10 + 100 * k, 20 * i, f"@s:{i}-{c}", valores.get(c, "9"), native_id={"value": f"System.{c}"})
            for k, (c, n) in enumerate(colunas.items())
        ]
        return no("listitem", f"vendas {i:03}.xlsx", 10, 20 * i, ref_id=f"@s:{i}", children=partes)

    nome = campo("File name:", 10, 9000, "@s:n", "vendas", papel="combobox", native_id={"value": "FileNameControlHost"})
    tela = ler(arvore(*map(arquivo, range(120)), nome))
    assert [c.rotulo for c in tela.campos] == ["File name"]
    assert len(tela.celulas) == 120 and tela.celulas[0] == "vendas 000.xlsx"  # dá para saber o que há na pasta


class Montando:
    """O programa que acabou de abrir. Cada leitura devolve ou lança o próximo da fila, e a última vale para sempre."""

    def __init__(self, *leituras):
        self.leituras, self.pedidas = list(leituras), 0

    def arvore(self, janela, prazo_ms=0):
        self.pedidas += 1
        veio = self.leituras.pop(0) if len(self.leituras) > 1 else self.leituras[0]
        if isinstance(veio, Exception):
            raise veio
        return veio


PRONTA = arvore(campo("Cliente", 100, 10, "@s:e1"))
METADE = arvore(completa=False)
MUDOU = ErroMao("ACTION_FAILED", "Element tree walk encountered an enumeration failure")
DEMOROU = ErroMao("TIMEOUT", "o programa não respondeu")


@pytest.mark.parametrize("antes", [[MUDOU], [METADE, MUDOU], [DEMOROU], [METADE]])
def test_pagina_que_muda_no_meio_da_leitura_e_lida_de_novo(monkeypatch, antes):
    """O navegador ainda montava a página, e a leitura quebrou no meio. O erro ia para a IA, que gastava outra volta."""
    monkeypatch.setattr("piko.executor.time.sleep", lambda s: None)
    assert [c.rotulo for c in ler_janela(Montando(*antes, PRONTA), "w-1").campos] == ["Cliente"]


@pytest.mark.parametrize(("erro", "vezes"), [(ErroMao("WINDOW_NOT_FOUND", "a janela fechou"), 1), (MUDOU, 2)])
def test_leitura_que_nao_tem_jeito_conta_o_erro_sem_insistir(monkeypatch, erro, vezes):
    monkeypatch.setattr("piko.executor.time.sleep", lambda s: None)
    programa = Montando(erro)
    with pytest.raises(ErroMao):
        ler_janela(programa, "w-1")
    assert programa.pedidas == vezes
