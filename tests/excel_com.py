"""Um Excel de mentira atrás do pywin32 de verdade.

O pywin32 decide sozinho o que é propriedade e o que é método, e erra fácil: `faixa.Resize(3, 2)` devolve uma célula,
e não um bloco. Aqui cada objeto descreve os seus membros como a biblioteca de tipos do Excel descreve, para o teste
passar pelo mesmo código que roda no Windows.
"""

import re

import pythoncom

LER, GRAVAR, CHAMAR = pythoncom.INVOKE_PROPERTYGET, pythoncom.INVOKE_PROPERTYPUT, pythoncom.INVOKE_FUNC
OPCIONAL, EXIGIDO = pythoncom.PARAMFLAG_FIN | pythoncom.PARAMFLAG_FOPT, pythoncom.PARAMFLAG_FIN
VARIANTE, OBJETO, TEXTO, NUMERO, NADA = 12, 9, 8, 3, 24
LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class Descricao:
    """FUNCDESC: o pywin32 usa ora pelo nome, ora pela posição."""

    def __init__(self, memid, tipo, args, retorno):
        self.memid, self.invkind, self.args, self.rettype = memid, tipo, args, retorno
        self.desckind, self.funckind = pythoncom.DESCKIND_FUNCDESC, pythoncom.FUNC_DISPATCH
        self.wFuncFlags, self.scodeArray, self.callconv, self.oVft = 0, (), 4, 0
        self.cParamsOpt = sum(1 for a in args if a[1] & pythoncom.PARAMFLAG_FOPT)

    def __len__(self):
        return 10

    def __getitem__(self, i):
        campos = "memid scodeArray args funckind invkind callconv cParamsOpt oVft rettype wFuncFlags"
        return getattr(self, campos.split()[i])


def membro(tipo, *args, retorno=VARIANTE):
    return tipo, tuple((a if isinstance(a, tuple) else (VARIANTE, a)) for a in args), retorno


class Tipo:
    """ITypeInfo e ITypeComp de uma classe."""

    def __init__(self, classe):
        self.classe = classe
        nomes = list(dict.fromkeys(n for n, _ in classe.MEMBROS))
        self.ids = {n: 0 if n == "_Default" else i for i, n in enumerate(nomes, 100)}

    def GetTypeAttr(self):
        return (f"{{{self.classe.__name__}}}", 0, 0, 0, 0, pythoncom.TKIND_DISPATCH, 0, 0, 0, 0, 0, 0)

    def GetTypeComp(self):
        return self

    def Bind(self, nome, tipo=0):
        for n, (t, args, retorno) in self.classe.MEMBROS:
            if n == nome and t == tipo:
                prontos = tuple((v, f, None) for v, f in args)
                return pythoncom.DESCKIND_FUNCDESC, Descricao(self.ids[n], t, prontos, (retorno, 0, None))
        return 0, None

    def GetNames(self, memid):
        nome = next(n for n, i in self.ids.items() if i == memid)
        quantos = max(len(a) for n, (_, a, _) in self.classe.MEMBROS if n == nome)
        return (nome, *(f"Arg{i}" for i in range(1, quantos + 1)))

    def GetDocumentation(self, memid):
        return "", "", 0, ""


class Objeto:
    """IDispatch."""

    MEMBROS = ()

    def GetTypeInfo(self, *_):
        return Tipo(type(self))

    def GetIDsOfNames(self, *args):
        ids = Tipo(type(self)).ids
        if args[-1] not in ids:
            raise pythoncom.com_error(-2147352570, "nome desconhecido", None, None)
        return ids[args[-1]]

    def Invoke(self, memid, _lcid, tipo, _quer, *args):
        nome = next((n for n, i in Tipo(type(self)).ids.items() if i == memid), None)
        for n, (t, declarados, _) in self.MEMBROS:
            if n == nome and t & tipo:
                args = [getattr(a, "_oleobj_", a) for a in args]
                while args and args[-1] is pythoncom.Missing:
                    args.pop()
                assert len(args) <= len(declarados), f"{nome} recebeu argumentos demais"
                prefixo = {LER: "ler", GRAVAR: "gravar", CHAMAR: "chamar"}[t]
                return getattr(self, f"{prefixo}_{nome}")(*args)
        raise pythoncom.com_error(-2147352573, "membro não encontrado", None, None)

    def InvokeTypes(self, memid, lcid, tipo, _retorno, _tipos, *args):
        return self.Invoke(memid, lcid, tipo, 1, *args)


def recusa():
    return pythoncom.com_error(-2147352567, "Ocorreu uma exceção.", (0, "Excel", "", "", 0, -2146827284), None)


def como_digitado(valor):
    """O Excel interpreta texto que chega por automação como se alguém tivesse digitado, em inglês."""
    if isinstance(valor, bool) or valor is None:
        return valor
    if isinstance(valor, int) and abs(valor) > 2**31 - 1:
        raise recusa()  # ele não conhece inteiro de 64 bits
    if not isinstance(valor, str):
        return float(valor)
    if valor == "":
        return None
    if valor.startswith("'"):
        return valor[1:]
    if valor.startswith("="):
        fora = re.sub(r'"[^"]*"', "", valor)
        if ";" in fora or re.search(r"SOMA|MÉDIA|SE\(", fora):
            raise recusa()
        return valor
    limpo = valor.strip().replace(",", "")
    if re.fullmatch(r"[+-]?\d+(\.\d+)?", limpo):
        return float(limpo)
    if re.fullmatch(r"\d+(\.\d+)?%", limpo):
        return float(limpo[:-1]) / 100
    if re.fullmatch(r"\d{1,2}[/-]\d{1,4}([/-]\d{2,4})?|(jan|mar|jun|jul|nov)\w*[ /-]\d{2,4}", limpo, re.I):
        return 46000.0
    return {"TRUE": True, "FALSE": False}.get(valor.upper(), valor)


def coluna(n):
    return LETRAS[n - 1] if n <= 26 else LETRAS[(n - 1) // 26 - 1] + LETRAS[(n - 1) % 26]


OPC, OBJ = OPCIONAL, (OBJETO, EXIGIDO)


class Faixa(Objeto):
    MEMBROS = (
        ("_Default", membro(LER, OPC, OPC)),
        ("_Default", membro(GRAVAR, OPC, OPC, EXIGIDO)),
        ("Item", membro(LER, EXIGIDO, OPC)),
        *((n, membro(LER, retorno=OBJETO)) for n in ("Cells", "Columns", "Rows", "EntireColumn")),
        ("Resize", membro(LER, OPC, OPC, retorno=OBJETO)),
        ("Offset", membro(LER, OPC, OPC, retorno=OBJETO)),
        ("Address", membro(LER, OPC, OPC, OPC, OPC, OPC, retorno=TEXTO)),
        *((n, membro(LER, retorno=NUMERO)) for n in ("Row", "Column", "Count")),
        *((n, membro(LER)) for n in ("Left", "Top", "Width", "Height", "Text", "ColumnWidth", "NumberFormat")),
        ("ColumnWidth", membro(GRAVAR, EXIGIDO)),
        ("NumberFormat", membro(GRAVAR, EXIGIDO)),
        ("Value", membro(LER, OPC)),
        ("Value", membro(GRAVAR, OPC, EXIGIDO)),
        ("Value2", membro(LER)),
        ("Value2", membro(GRAVAR, EXIGIDO)),
        *((n, membro(LER)) for n in ("Formula", "FormulaR1C1")),
        ("AutoFit", membro(CHAMAR)),
        ("Select", membro(CHAMAR)),
        ("Delete", membro(CHAMAR, OPC)),
        ("EntireRow", membro(LER, retorno=OBJETO)),
    )

    def __init__(self, folha, l1, c1, l2, c2, conta="celulas"):
        self.folha, self.cantos, self.conta = folha, (l1, c1, l2, c2), conta

    def nova(self, *cantos, conta="celulas"):
        return Faixa(self.folha, *cantos, conta=conta)

    def ler__Default(self, linha=None, col=None):
        l1, c1, l2, c2 = self.cantos
        if linha is None:
            return self.ler_Value()
        if self.conta == "colunas" and col is None:
            return self.nova(l1, c1 + linha - 1, l2, c1 + linha - 1)
        if self.conta == "linhas" and col is None:
            return self.nova(l1 + linha - 1, c1, l1 + linha - 1, c2)
        largura = c2 - c1 + 1
        if col is None:
            linha, col = (linha - 1) // largura + 1, (linha - 1) % largura + 1
        return self.nova(l1 + linha - 1, c1 + col - 1, l1 + linha - 1, c1 + col - 1)

    ler_Item = ler__Default

    def ler_Cells(self):
        return self.nova(*self.cantos)

    def ler_Columns(self):
        return self.nova(*self.cantos, conta="colunas")

    def ler_Rows(self):
        return self.nova(*self.cantos, conta="linhas")

    def ler_EntireColumn(self):
        return self.nova(1, self.cantos[1], 1048576, self.cantos[3], conta="colunas")

    def ler_Resize(self, linhas=None, colunas=None):
        l1, c1, l2, c2 = self.cantos
        return self.nova(l1, c1, l1 + linhas - 1 if linhas else l2, c1 + colunas - 1 if colunas else c2)

    def ler_Offset(self, linhas=0, colunas=0):
        l1, c1, l2, c2 = self.cantos
        return self.nova(l1 + linhas, c1 + colunas, l2 + linhas, c2 + colunas)

    def ler_Address(self, *_):
        l1, c1, l2, c2 = self.cantos
        if l1 == 1 and l2 == 1048576:
            return f"${coluna(c1)}:${coluna(c2)}"
        um = f"${coluna(c1)}${l1}"
        return um if (l1, c1) == (l2, c2) else f"{um}:${coluna(c2)}${l2}"

    def ler_Row(self):
        return self.cantos[0]

    def ler_Column(self):
        return self.cantos[1]

    def ler_Count(self):
        l1, c1, l2, c2 = self.cantos
        linhas, colunas = l2 - l1 + 1, c2 - c1 + 1
        return {"celulas": linhas * colunas, "colunas": colunas, "linhas": linhas}[self.conta]

    def celulas(self):
        l1, c1, l2, c2 = self.cantos
        assert (l2 - l1 + 1) * (c2 - c1 + 1) < 200_000, "faixa grande demais para ler de uma vez"
        return [[(y, x) for x in range(c1, c2 + 1)] for y in range(l1, l2 + 1)]

    def ler_Value(self, *_):
        valores = tuple(tuple(self.folha.valores.get(p) for p in linha) for linha in self.celulas())
        return valores[0][0] if len(valores) == len(valores[0]) == 1 else valores

    def ler_Value2(self):
        return self.ler_Value()

    def gravar_Value2(self, novo):
        self.gravar_Value(novo)

    def ler_Formula(self):
        """Fórmula como foi escrita, e o valor onde não há nenhuma. Célula vazia vem como texto vazio."""
        textos = tuple(
            tuple("" if (v := self.folha.valores.get(p)) is None else str(v) for p in linha) for linha in self.celulas()
        )
        return textos[0][0] if len(textos) == len(textos[0]) == 1 else textos

    def ler_FormulaR1C1(self):
        """A mesma, contada a partir da célula: =B2*2 em C2 vira =RC[-1]*2."""

        def de_longe(texto, y, x):
            def trocar(m):
                col = sum((LETRAS.index(c) + 1) * 26**i for i, c in enumerate(reversed(m[1])))
                linha = f"[{int(m[2]) - y}]" if int(m[2]) != y else ""
                return f"R{linha}C" + (f"[{col - x}]" if col != x else "")

            return re.sub(r"\b([A-Z]+)(\d+)\b", trocar, texto) if texto.startswith("=") else texto

        lidas = self.ler_Formula()
        lidas = lidas if isinstance(lidas, tuple) else ((lidas,),)
        l1, c1, *_ = self.cantos
        textos = tuple(tuple(de_longe(t, l1 + i, c1 + k) for k, t in enumerate(li)) for i, li in enumerate(lidas))
        return textos[0][0] if len(textos) == len(textos[0]) == 1 else textos

    def gravar_Value(self, *args):
        novo = args[-1]
        for i, linha in enumerate(self.celulas()):
            for j, p in enumerate(linha):
                if isinstance(novo, tuple):
                    falta = i >= len(novo) or j >= len(novo[i])
                    self.folha.valores[p] = -2146826246 if falta else como_digitado(novo[i][j])
                else:
                    self.folha.valores[p] = como_digitado(novo)

    def ler_NumberFormat(self):
        return self.folha.formatos.get(self.cantos[:2], "General")

    def gravar_NumberFormat(self, codigo):
        for linha in self.celulas():
            self.folha.formatos.update(dict.fromkeys(linha, codigo))

    def ler_Text(self):
        return self.folha.mostrar(self.cantos[:2])

    def ler_ColumnWidth(self):
        return self.folha.larguras.get(self.cantos[1], 8.43)

    def gravar_ColumnWidth(self, largura):
        for c in range(self.cantos[1], self.cantos[3] + 1):
            self.folha.larguras[c] = largura

    def chamar_AutoFit(self):
        if self.conta != "colunas":
            raise recusa()
        for coluna_ in zip(*self.celulas(), strict=True):
            tamanhos = [len(str(self.folha.valores.get(p) or "")) for p in coluna_]
            if any(tamanhos):
                self.folha.larguras[coluna_[0][1]] = max(tamanhos) + 0.7

    def chamar_Select(self):
        if self.folha is not self.folha.app.folha:
            raise recusa()  # só na aba que está aberta
        self.folha.app.selecao = self

    def ler_EntireRow(self):
        return self.nova(self.cantos[0], 1, self.cantos[2], 16384, conta="linhas")

    def chamar_Delete(self, *_):
        l1, c1, l2, c2 = self.cantos
        sobem = {}
        for (y, x), v in self.folha.valores.items():
            if not c1 <= x <= c2 or y < l1:
                sobem[y, x] = v
            elif y > l2:
                sobem[y - (l2 - l1 + 1), x] = v
        self.folha.valores = sobem
        for t in self.folha.tabelas:
            t1, k1, t2, k2 = t.cantos
            t.cantos = (t1, k1, t2 - (l2 - l1 + 1), k2)

    def ler_Left(self):
        return (self.cantos[1] - 1) * 48.0

    def ler_Top(self):
        return (self.cantos[0] - 1) * 15.0

    def ler_Width(self):
        return (self.cantos[3] - self.cantos[1] + 1) * 48.0

    def ler_Height(self):
        return (self.cantos[2] - self.cantos[0] + 1) * 15.0


class Titulo(Objeto):
    MEMBROS = (("Text", membro(LER, retorno=TEXTO)), ("Text", membro(GRAVAR, (TEXTO, EXIGIDO))))

    def ler_Text(self):
        return self.texto

    def gravar_Text(self, texto):
        self.texto = texto


class Grafico(Objeto):
    MEMBROS = (
        ("SetSourceData", membro(CHAMAR, OBJ, OPC, retorno=NADA)),
        ("ChartType", membro(LER, retorno=NUMERO)),
        ("ChartType", membro(GRAVAR, (NUMERO, EXIGIDO))),
        ("HasTitle", membro(GRAVAR, (11, EXIGIDO))),
        ("ChartTitle", membro(LER, retorno=OBJETO)),
    )
    tipo, fonte, titulo = 0, None, None

    def chamar_SetSourceData(self, faixa, *_):
        self.fonte = faixa.ler_Address()

    def ler_ChartType(self):
        return self.tipo

    def gravar_ChartType(self, tipo):
        self.tipo = tipo

    def gravar_HasTitle(self, tem):
        self.titulo = Titulo() if tem else None

    def ler_ChartTitle(self):
        if not self.titulo:
            raise recusa()
        return self.titulo


class Moldura(Objeto):
    MEMBROS = (("Chart", membro(LER, retorno=OBJETO)), ("Name", membro(LER, retorno=TEXTO)))

    def __init__(self, lugar):
        self.lugar, self.grafico = lugar, Grafico()

    def ler_Chart(self):
        return self.grafico

    def ler_Name(self):
        return "Gráfico 1"


class Molduras(Objeto):
    REAL = (5, EXIGIDO)
    MEMBROS = (
        ("Add", membro(CHAMAR, REAL, REAL, REAL, REAL, retorno=OBJETO)),
        ("Count", membro(LER, retorno=NUMERO)),
    )

    def __init__(self, folha):
        self.folha = folha

    def ler_Count(self):
        return len(self.folha.graficos)

    def chamar_Add(self, *lugar):
        self.folha.graficos.append(Moldura(lugar))
        return self.folha.graficos[-1]


class Consulta(Objeto):
    MEMBROS = (("Refresh", membro(CHAMAR, OPC)),)

    def __init__(self, tabela):
        self.tabela = tabela

    def chamar_Refresh(self, atras=True):
        assert atras is False, "tem de esperar terminar"
        self.tabela.vezes += 1


class DoModelo(Objeto):
    """TableObject: o de uma consulta que também alimenta o modelo de dados. Espera sempre, e não aceita argumento."""

    MEMBROS = (("Refresh", membro(CHAMAR, retorno=11)),)

    def __init__(self, tabela):
        self.tabela = tabela

    def chamar_Refresh(self):
        self.tabela.vezes += 1


class Tabela(Objeto):
    """ListObject. Tipo 1 é digitada, 3 vem de uma consulta, 4 também está no modelo de dados."""

    MEMBROS = (
        ("Range", membro(LER, retorno=OBJETO)),
        ("SourceType", membro(LER, retorno=NUMERO)),
        ("QueryTable", membro(LER, retorno=OBJETO)),
        ("TableObject", membro(LER, retorno=OBJETO)),
        ("ShowTotals", membro(LER, retorno=11)),
        ("Resize", membro(CHAMAR, OBJ, retorno=NADA)),
    )
    totais = False

    def __init__(self, folha, cantos, tipo=1):
        self.folha, self.cantos, self.tipo, self.vezes = folha, cantos, tipo, 0

    def ler_Range(self):
        return Faixa(self.folha, *self.cantos)

    def ler_SourceType(self):
        return self.tipo

    def ler_ShowTotals(self):
        return self.totais

    def ler_QueryTable(self):
        if self.tipo == 1:
            raise recusa()
        return Consulta(self) if self.tipo == 3 else None

    def ler_TableObject(self):
        return DoModelo(self) if self.tipo == 4 else None

    def chamar_Resize(self, faixa):
        self.cantos = faixa.cantos


class Memoria(Objeto):
    MEMBROS = (("Index", membro(LER, retorno=NUMERO)), ("Refresh", membro(CHAMAR, retorno=NADA)))

    def __init__(self, indice):
        self.indice, self.vezes = indice, 0

    def ler_Index(self):
        return self.indice

    def chamar_Refresh(self):
        self.vezes += 1


class Dinamica(Objeto):
    MEMBROS = (("PivotCache", membro(CHAMAR, retorno=OBJETO)),)

    def __init__(self, memoria):
        self.memoria = memoria

    def chamar_PivotCache(self):
        return self.memoria


class Lista(Objeto):
    MEMBROS = (
        ("Count", membro(LER, retorno=NUMERO)),
        ("Item", membro(LER, EXIGIDO, retorno=OBJETO)),
        ("_Default", membro(LER, EXIGIDO, retorno=OBJETO)),
    )

    def __init__(self, itens):
        self.itens = itens

    def ler_Count(self):
        return len(self.itens)

    def ler_Item(self, i):
        return self.itens[i - 1]

    ler__Default = ler_Item


class Folha(Objeto):
    MEMBROS = (
        ("Activate", membro(CHAMAR, retorno=NADA)),
        ("ListObjects", membro(LER, retorno=OBJETO)),
        ("PivotTables", membro(CHAMAR, OPC, retorno=OBJETO)),
        ("Name", membro(LER, retorno=TEXTO)),
        ("Range", membro(LER, EXIGIDO, OPC, retorno=OBJETO)),
        ("Cells", membro(LER, retorno=OBJETO)),
        ("UsedRange", membro(LER, retorno=OBJETO)),
        ("ChartObjects", membro(CHAMAR, OPC, retorno=OBJETO)),
    )

    def __init__(self, app, nome, linhas=()):
        self.app, self.nome = app, nome
        self.valores = {(y, x): v for y, li in enumerate(linhas, 1) for x, v in enumerate(li, 1) if v is not None}
        self.formatos, self.larguras, self.graficos = {}, {}, []
        self.tabelas, self.dinamicas = [], []

    def chamar_Activate(self):
        self.app.aberta = self.app.folhas.index(self)

    def ler_ListObjects(self):
        return Lista(self.tabelas)

    def chamar_PivotTables(self, *_):
        return Lista(self.dinamicas)

    def ler_Name(self):
        return self.nome

    def ler_Range(self, a, b=None):
        def cantos(x):
            if isinstance(x, Faixa):
                return x.cantos
            partes = [re.fullmatch(r"([A-Z]+)(\d*)", p) for p in x.split(":")]
            if not all(partes):
                raise recusa()
            cols = [sum((LETRAS.index(c) + 1) * 26**i for i, c in enumerate(reversed(p[1]))) for p in partes]
            if not partes[0][2]:
                return 1, cols[0], 1048576, cols[-1]
            return int(partes[0][2]), cols[0], int(partes[-1][2]), cols[-1]

        um, outro = cantos(a), cantos(b if b is not None else a)
        return Faixa(self, min(um[0], outro[0]), min(um[1], outro[1]), max(um[2], outro[2]), max(um[3], outro[3]))

    def ler_Cells(self):
        return Faixa(self, 1, 1, 1048576, 16384)

    def ler_UsedRange(self):
        usadas = [p for p, v in self.valores.items() if v is not None] or [(1, 1)]
        ys, xs = zip(*usadas, strict=True)
        return Faixa(self, min(ys), min(xs), max(ys), max(xs))

    def chamar_ChartObjects(self, *_):
        return Molduras(self)

    def mostrar(self, p):
        """O texto na tela. `codigos` diz em que língua este Excel lê os formatos."""
        import datetime as dt

        valor, codigo = self.valores.get(p), self.formatos.get(p, "General")
        if len(str(valor)) > self.larguras.get(p[1], 8.43) + 4:
            return "########"
        ano, decimal = ("yyyy", ".") if self.app.codigos == "ingles" else ("aaaa", ",")
        if codigo.startswith("dd/mm/"):
            dia = dt.datetime(1899, 12, 30) + dt.timedelta(days=valor)
            return f"{dia:%d/%m/}{dia:%Y}" if codigo.endswith(ano) else f"{dia:%d/%m/}{codigo[6:]}"
        if codigo == "hh:mm":
            minutos = round(valor * 1440)
            return f"{minutos // 60:02}:{minutos % 60:02}"
        if "0" in codigo and codigo != "General":
            if f"0{decimal}00" not in codigo:
                return f"{valor:.0f}?"
            certo = f"{valor * 100:.2f}%" if codigo.endswith("%") else f"R$ {valor:.2f}"
            return certo.replace(".", ",")
        return "" if valor is None else str(valor)


class Folhas(Objeto):
    MEMBROS = (
        ("Count", membro(LER, retorno=NUMERO)),
        ("Item", membro(LER, EXIGIDO, retorno=OBJETO)),
        ("_Default", membro(LER, EXIGIDO, retorno=OBJETO)),
    )

    def __init__(self, app):
        self.app = app

    def ler_Count(self):
        return len(self.app.folhas)

    def ler_Item(self, i):
        return self.app.folhas[i - 1]

    ler__Default = ler_Item


class Pasta(Objeto):
    MEMBROS = (
        *((n, membro(LER, retorno=TEXTO)) for n in ("Name", "Path", "FullName")),
        ("Sheets", membro(LER, retorno=OBJETO)),
        *((n, membro(LER, retorno=11)) for n in ("ReadOnly", "Saved")),
        ("Save", membro(CHAMAR, retorno=NADA)),
    )

    def __init__(self, app):
        self.app = app

    def ler_Name(self):
        return "Vendas.xlsx"

    def ler_Path(self):
        return self.app.pasta

    def ler_FullName(self):
        return self.app.pasta + "\\Vendas.xlsx"

    def ler_ReadOnly(self):
        return self.app.so_leitura

    def ler_Saved(self):
        return self.app.salvo

    def chamar_Save(self):
        self.app.salvo = True

    def ler_Sheets(self):
        return Folhas(self.app)


class Forma(Objeto):
    """Um desenho selecionado, que não tem células."""

    MEMBROS = (("Name", membro(LER, retorno=TEXTO)),)

    def ler_Name(self):
        return "Retângulo 1"


class Funcoes(Objeto):
    MEMBROS = (("CountA", membro(CHAMAR, EXIGIDO, *[OPC] * 29, retorno=5)),)

    def chamar_CountA(self, faixa):
        l1, c1, l2, c2 = faixa.cantos
        usadas = (p for p, v in faixa.folha.valores.items() if v is not None)
        return float(sum(l1 <= y <= l2 and c1 <= x <= c2 for y, x in usadas))


class Aplicativo(Objeto):
    MEMBROS = tuple(
        (n, membro(LER, retorno=OBJETO))
        for n in ("ActiveSheet", "ActiveWorkbook", "Selection", "Application", "WorksheetFunction")
    ) + (
        ("Calculation", membro(LER, retorno=NUMERO)),
        ("Calculation", membro(GRAVAR, (NUMERO, EXIGIDO))),
        ("CalculationState", membro(LER, retorno=NUMERO)),
        ("Calculate", membro(CHAMAR, retorno=NADA)),
    )

    def __init__(self, *linhas, codigos="ingles"):
        self.codigos = codigos
        self.folhas = [Folha(self, "Vendas", linhas), Folha(self, "Metas")]
        self.selecao = Faixa(self.folhas[0], 1, 1, 1, 1)
        self.sem_planilha = False
        self.aberta, self.calculo = 0, -4105
        self.faltam_contas = 0  # 0: tudo calculado. 2: alguém interrompeu
        self.pasta, self.so_leitura, self.salvo = "R:\\Comercial", False, False

    def ler_Calculation(self):
        return self.calculo

    def gravar_Calculation(self, modo):
        self.calculo = modo

    def ler_CalculationState(self):
        return self.faltam_contas

    def chamar_Calculate(self):
        self.faltam_contas = 0

    def ler_WorksheetFunction(self):
        return Funcoes()

    @property
    def folha(self):
        return self.folhas[self.aberta]

    def ler_ActiveSheet(self):
        return None if self.sem_planilha else self.folha

    def ler_ActiveWorkbook(self):
        return Pasta(self)

    def ler_Selection(self):
        return self.selecao

    def ler_Application(self):
        return self


def ligar(monkeypatch, app):
    """O mesmo objeto que o Piko receberia do Excel."""
    import win32com.client.dynamic as dinamico

    monkeypatch.setattr(dinamico, "PyIDispatchType", Objeto)
    return dinamico.Dispatch(app)
