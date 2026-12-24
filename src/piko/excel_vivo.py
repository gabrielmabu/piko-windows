"""Mexe na planilha que está aberta no Excel, pela automação do próprio Excel (COM).

Não depende de clique, do idioma do Excel nem de a janela estar na frente.

Cuidado com o pywin32: propriedade com parâmetro não funciona como no VBA. `faixa.Resize(3, 2)` devolve uma célula só.
Para um bloco, use `_bloco`. Os testes no Windows passam pelo código de verdade do pywin32.
"""

from __future__ import annotations

import datetime as dt
import functools
import itertools
import logging
import re
import sys
import time
from decimal import Decimal

from .formatos import numero
from .relatorio import _celula
from .texto import normalizar

GRAFICOS = {"colunas": 51, "barras": 57, "linhas": 4, "pizza": 5}
MAX_CELULAS = 3000
MAX_RETRATO = 20_000  # células, para comparar a planilha de antes com a de depois
MAX_COLUNAS = 100
MAX_COPIA = 400_000  # células numa cópia entre abas
ULTIMAS = 10  # linhas do fim da planilha
CALCULO = {"manual": -4135, "automatico": -4105}
PARA_CIMA = -4162
LARGURA_MAXIMA = 60  # de coluna, para um texto longo não empurrar o resto para fora da tela

# O código do formato é em inglês em qualquer Excel. O segundo é a reserva, se algum ler na língua dele.
FORMATOS = {
    "data": ("dd/mm/yyyy", "dd/mm/aaaa"),
    "hora": ("hh:mm", "hh:mm"),
    "decimal": ("#,##0.00", "#.##0,00"),
    "dinheiro": ('"R$" #,##0.00', '"R$" #.##0,00'),
    "porcento": ("0.00%", "0,00%"),
}
ERROS = {
    -2146826281: "#DIV/0!",
    -2146826246: "#N/D",
    -2146826259: "#NOME?",
    -2146826288: "#NULO!",
    -2146826252: "#NÚM!",
    -2146826265: "#REF!",
    -2146826273: "#VALOR!",
}
# Por automação, o Excel só reconhece os nomes em inglês.
ERROS_AO_ESCREVER = dict(
    zip(ERROS, ("#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!"), strict=True),
)
OCUPADO = (-2147418111, -2147417846, -2146777998)  # chamada rejeitada, tente mais tarde, célula em edição

SEM_PLANILHA = (
    "não achei uma planilha aberta no Excel. Para uma nova, use criar_planilha. "
    "Se ela está em Modo Protegido, a pessoa precisa clicar em Habilitar Edição"
)
EXCEL_OCUPADO = "o Excel está ocupado. Saia da célula que está sendo editada e feche as janelas dele"


class ExcelIndisponivel(Exception):
    pass


# --- achar o Excel ---


def _pelo_registro():
    import pythoncom
    import pywintypes
    import win32com.client.dynamic

    aberto = pythoncom.GetActiveObject(pywintypes.IID("Excel.Application"))
    # Sempre pelo modo dinâmico: o outro depende de um cache que muda de computador para computador.
    return win32com.client.dynamic.Dispatch(aberto.QueryInterface(pythoncom.IID_IDispatch))


def _pela_janela():
    """O Excel só entra no registro depois de perder o foco uma vez. Pela janela, ele é achado sempre."""
    import pythoncom
    import win32com.client.dynamic
    import win32gui

    janelas = []
    win32gui.EnumWindows(lambda h, _: janelas.append(h), None)
    for topo in janelas:  # da frente para o fundo
        if win32gui.GetClassName(topo) != "XLMAIN":
            continue
        mesa = win32gui.FindWindowEx(topo, 0, "XLDESK", None)
        folha = win32gui.FindWindowEx(mesa, 0, "EXCEL7", None) if mesa else 0
        if folha:
            # WM_GETOBJECT com OBJID_NATIVEOM: a janela entrega o próprio objeto de automação.
            _, resposta = win32gui.SendMessageTimeout(folha, 0x003D, 0, -16, 2, 2000)
            objeto = pythoncom.ObjectFromLresult(resposta, pythoncom.IID_IDispatch, 0)
            return win32com.client.dynamic.Dispatch(objeto).Application
    return None


def conectar():
    if sys.platform != "win32":
        raise ExcelIndisponivel("a planilha aberta só é controlada no Windows")
    try:
        import pythoncom
        import win32com.client.dynamic  # noqa: F401
    except ImportError:
        raise ExcelIndisponivel("falta instalar: pip install pywin32") from None
    pythoncom.CoInitialize()
    ocupado = False
    for achar in (_pelo_registro, _pela_janela):
        try:
            app = achar()
            if app is not None and app.ActiveSheet is not None:
                return app
        except AttributeError:
            ocupado = True  # é assim que o pywin32 conta que o Excel não respondeu
        except Exception as erro:  # pywintypes.error e com_error não têm uma base própria
            ocupado = ocupado or (erro.args and erro.args[0] in OCUPADO)
    raise ExcelIndisponivel(EXCEL_OCUPADO if ocupado else SEM_PLANILHA)


def o_que_ele_disse(erro) -> str:
    """A frase do próprio Excel, como “não encontrei o arquivo Script.xlsx”. Vazio quando ele não disse nada."""
    detalhe = erro.args[2] if len(erro.args) > 2 else None
    return " ".join(str(detalhe[2] or "").split())[:300] if detalhe else ""


def com_paciencia(metodo):
    """O Excel recusa tudo enquanto alguém edita uma célula ou há uma janela aberta nele."""

    @functools.wraps(metodo)
    def tentar(self, *args):
        for tentativa in itertools.count(1):
            try:
                return metodo(self, *args)
            except AttributeError as erro:
                motivo, causa = "o Excel não respondeu, ou o que está selecionado não são células", erro
            except Exception as erro:
                if type(erro).__name__ != "com_error":
                    raise
                if erro.args[0] not in OCUPADO:
                    dito = o_que_ele_disse(erro) or "a planilha pode estar protegida ou o intervalo não existe"
                    raise ExcelIndisponivel(f"o Excel recusou: {dito}") from erro
                motivo, causa = EXCEL_OCUPADO, erro
            if tentativa >= self.tentativas:
                # Quem lê a mensagem não vê a causa, e ela pode ser um Excel que se comporta de outro jeito.
                logging.getLogger("piko").warning("Excel: %s", metodo.__name__, exc_info=causa)
                raise ExcelIndisponivel(motivo) from causa
            time.sleep(0.6)

    return tentar


# --- usar o Excel ---


class Excel:
    tentativas = 4  # quando ele está ocupado. O que roda à parte tem mais paciência

    def __init__(self, app=None):
        self.app = app or conectar()
        self.folha = self.app.ActiveSheet
        if self.folha is None:
            raise ExcelIndisponivel(SEM_PLANILHA)
        self.recusadas: list[str] = []  # fórmulas que viraram texto na última escrita

    @com_paciencia
    def abas(self) -> list[str]:
        folhas = self.app.ActiveWorkbook.Sheets
        return [folhas(i).Name for i in range(1, folhas.Count + 1)]

    @com_paciencia
    def na_aba(self, nome: str) -> Excel:
        """Passa a trabalhar nesta aba, sem trocar a que a pessoa está vendo. Vazio: a que está aberta."""
        if nome.strip():
            nomes = self.abas()
            certas = [n for n in nomes if n == nome] or [n for n in nomes if normalizar(n) == normalizar(nome)]
            if len(certas) != 1:
                pasta = self.app.ActiveWorkbook.Name
                raise ValueError(f"não há uma aba “{nome}” em {pasta}, que está na frente. Há: {', '.join(nomes)}")
            self.folha = self.app.ActiveWorkbook.Sheets(nomes.index(certas[0]) + 1)
        return self

    def _faixa(self, intervalo: str):
        limpo = intervalo.replace("$", "").strip().upper()
        if limpo in ("", "SELECAO", "SELEÇÃO"):
            return self.app.Selection
        if limpo == "TUDO":
            return self.folha.UsedRange
        if limpo in ("ULTIMAS", "ÚLTIMAS"):
            l1, c1, l2, c2 = self._cantos(self.folha.UsedRange)
            fim = self._fim(l1, c1, l2, c2)
            return self._bloco(max(l1, fim - ULTIMAS + 1), c1, fim, c2)
        if not re.fullmatch(r"[A-Z]{1,3}\d{1,7}(:[A-Z]{1,3}\d{1,7})?|[A-Z]{1,3}:[A-Z]{1,3}", limpo):
            raise ValueError(f"“{intervalo}” não é um intervalo como A1:C10")
        return self.folha.Range(limpo)

    def _fim(self, l1: int, c1: int, l2: int, c2: int) -> int:
        """A última linha com algo escrito. A área usada continua grande depois que uma tabela encolhe."""
        passo, maior = 100, max(100, MAX_COPIA // (c2 - c1 + 1))
        while l2 > l1:
            de = max(l1, l2 - passo + 1)
            linhas = _tabela(self._bloco(de, c1, l2, c2).Value)
            for i in range(len(linhas) - 1, -1, -1):
                if any(v not in (None, "") for v in linhas[i]):
                    return de + i
            l2, passo = de - 1, min(passo * 4, maior)
        return l1

    @staticmethod
    def _cantos(faixa) -> tuple[int, int, int, int]:
        linha, coluna = faixa.Row, faixa.Column
        return linha, coluna, linha + faixa.Rows.Count - 1, coluna + faixa.Columns.Count - 1

    def _bloco(self, l1: int, c1: int, l2: int, c2: int):
        celulas = self.folha.Cells
        return self.folha.Range(celulas(l1, c1), celulas(l2, c2))

    def _a_partir_de(self, celula: str, linhas: int, colunas: int):
        linha, coluna, *_ = self._cantos(self._faixa(celula))
        return self._bloco(linha, coluna, linha + linhas - 1, coluna + colunas - 1)

    @com_paciencia
    def no_fim(self, celula: str, colunas: int) -> str:
        """“fim” vira a primeira célula livre embaixo dos dados da aba, ou da tabela, se há uma. Só conta o que está
        nestas colunas: outra lista, ao lado, pode ir mais longe. Qualquer outra célula fica como está."""
        if normalizar(celula) != "fim":
            return celula
        tabelas = self.folha.ListObjects
        if tabelas.Count > 1:
            raise ValueError("há mais de uma tabela nesta aba, e não sei o fim de qual. Diga a célula")
        tabela = tabelas(1) if tabelas.Count else None
        if tabela and tabela.ShowTotals:
            raise ValueError("a tabela desta aba termina numa linha de totais. Diga a célula")
        l1, c1, l2, c2 = self._cantos(tabela.Range if tabela else self.folha.UsedRange)
        c2 = min(c2, c1 + colunas - 1)
        fim = self._fim(l1, c1, l2, c2)
        vazia = fim == l1 and all(v in (None, "") for v in _tabela(self._bloco(l1, c1, l1, c2).Value)[0])
        livre = fim if vazia else fim + 1
        return _endereco(self._bloco(livre, c1, livre, c1))

    @com_paciencia
    def ler(self, intervalo: str) -> dict:
        faixa, usada = self._faixa(intervalo), self.folha.UsedRange
        l1, c1, l2, c2 = self._cantos(faixa)
        *_, ultima_linha, ultima_coluna = self._cantos(usada)
        l2, c2 = min(l2, ultima_linha), min(c2, ultima_coluna)  # coluna inteira tem um milhão de linhas vazias
        tabela, cortado = [], False
        if l1 <= l2 and c1 <= c2:
            colunas = min(c2 - c1 + 1, MAX_COLUNAS)
            linhas = min(l2 - l1 + 1, MAX_CELULAS // colunas)
            cortado = (linhas, colunas) != (l2 - l1 + 1, c2 - c1 + 1)
            faixa = self._bloco(l1, c1, l1 + linhas - 1, c1 + colunas - 1)
            tabela = [[como_texto(v) for v in linha] for linha in _tabela(faixa.Value)]
        while tabela and not any(tabela[-1]):
            tabela.pop()
        abas = self.app.ActiveWorkbook.Sheets
        return {
            "pasta_de_trabalho": self.app.ActiveWorkbook.Name,
            "aba": self.folha.Name,
            "abas": [abas(i).Name for i in range(1, min(abas.Count, 40) + 1)],
            "intervalo": _endereco(faixa),
            "area_usada": _endereco(usada),
            "valores": tabela,
            "cortado": cortado,
        }

    def retrato(self) -> dict:
        """As células em uso, para comparar depois. Sem insistir: com o Excel ocupado, quem chama tenta mais tarde."""
        usada = self.folha.UsedRange
        l1, c1, l2, c2 = self._cantos(usada)
        colunas = min(c2 - c1 + 1, MAX_COLUNAS)
        linhas = min(l2 - l1 + 1, MAX_RETRATO // colunas)
        faixa = self._bloco(l1, c1, l1 + linhas - 1, c1 + colunas - 1)
        ler = lambda valor: tuple(tuple(como_texto(v) for v in linha) for linha in _tabela(valor))  # noqa: E731
        return {
            "arquivo": self.app.ActiveWorkbook.Name,
            "nome": self.folha.Name,
            "linha": l1,
            "coluna": c1,
            "textos": ler(faixa.Value),
            "formulas": ler(faixa.FormulaR1C1),
            "como_escritas": ler(faixa.Formula),
            "ao_todo": l2 - l1 + 1,
        }

    @com_paciencia
    def ocupadas(self, celula: str, linhas: int, colunas: int) -> int:
        """Quantas células com conteúdo seriam trocadas."""
        valores = _tabela(self._a_partir_de(celula, linhas, colunas).Value)
        return sum(v is not None for linha in valores for v in linha)

    @com_paciencia
    def escrever(self, celula: str, linhas: list[list[str]]) -> str:
        largura = max(len(x) for x in linhas)
        tabela = [[_para_excel(v) for v in [*linha, *[""] * (largura - len(linha))]] for linha in linhas]
        self.recusadas = [str(v) for linha in linhas for v in linha if str(v).startswith("=") and not _formula(str(v))]
        faixa = self._a_partir_de(celula, len(tabela), largura)
        celulas = faixa.Cells
        antes = [celulas(1, j).ColumnWidth for j in range(1, largura + 1)]
        valores = tuple(tuple(v for v, _ in linha) for linha in tabela)
        faixa.Value = valores if len(tabela) * largura > 1 else valores[0][0]
        trechos = self._trechos(faixa, tabela)
        for tipo, _, bloco, _ in trechos:
            bloco.NumberFormat = FORMATOS[tipo][0]
        self._alargar(faixa, antes)
        conferidos = {}
        for tipo, valor, bloco, primeira in trechos:
            if tipo not in conferidos:
                aparece = str(primeira.Text)
                conferidos[tipo] = "#" in aparece or re.sub(r"\D", "", aparece) == _digitos(valor, tipo)
            if not conferidos[tipo]:
                bloco.NumberFormat = FORMATOS[tipo][1]
        if not all(conferidos.values()):
            self._alargar(faixa, antes)
        return _endereco(faixa)

    def _trechos(self, faixa, tabela: list) -> list[tuple]:
        """(formato, primeiro valor, bloco, primeira célula) de cada pedaço de coluna com o mesmo formato."""
        linha, coluna, *_ = self._cantos(faixa)
        trechos = []
        for j in range(len(tabela[0])):
            for tipo, grupo in itertools.groupby(range(len(tabela)), key=lambda i, j=j: tabela[i][j][1]):
                i, *resto = grupo
                if tipo:
                    bloco = self._bloco(linha + i, coluna + j, linha + (resto or [i])[-1], coluna + j)
                    trechos.append((tipo, tabela[i][j][0], bloco, self.folha.Cells(linha + i, coluna + j)))
        return trechos

    @staticmethod
    def _alargar(faixa, antes: list[float]) -> None:
        """Ajusta a largura ao que foi escrito. Nunca encolhe: esconderia o que já estava na coluna."""
        faixa.Columns.AutoFit()
        celulas = faixa.Cells
        for j, largura in enumerate(antes, 1):
            agora = celulas(1, j).ColumnWidth
            certa = max(largura, min(agora, LARGURA_MAXIMA))
            if certa != agora:
                celulas(1, j).ColumnWidth = certa

    @com_paciencia
    def selecionar(self, intervalo: str) -> str:
        faixa = self._faixa(intervalo)
        self.folha.Activate()  # o Excel recusa selecionar numa aba que não está aberta
        faixa.Select()
        return _endereco(faixa)

    @com_paciencia
    def grafico(self, intervalo: str, tipo: str, titulo: str) -> str:
        if tipo not in GRAFICOS:
            raise ValueError(f"o tipo é um destes: {', '.join(GRAFICOS)}")
        faixa, molduras = self._faixa(intervalo), self.folha.ChartObjects()
        # Ao lado dos dados, e abaixo dos outros gráficos, para não cobrir nada.
        topo = faixa.Top + 300 * molduras.Count
        moldura = molduras.Add(faixa.Left + faixa.Width + 20, topo, 460, 280)
        grafico = moldura.Chart
        grafico.SetSourceData(faixa)
        grafico.ChartType = GRAFICOS[tipo]
        if titulo:
            grafico.HasTitle = True
            grafico.ChartTitle.Text = titulo
        return moldura.Name

    # --- rotinas em planilha grande ---

    def _tabela_em(self, linha: int, coluna: int):
        """A tabela do Excel que tem esta célula, ou que termina logo acima dela."""
        tabelas = self.folha.ListObjects
        for i in range(1, tabelas.Count + 1):
            tabela = tabelas(i)
            l1, c1, l2, c2 = self._cantos(tabela.Range)
            if l1 <= linha <= l2 + 1 and c1 <= coluna <= c2:
                return tabela
        return None

    def _crescer(self, faixa) -> None:
        """A tabela que tem o começo desta faixa, ou termina logo acima, passa a ir até o fim dela."""
        linha, coluna, fim, _ = self._cantos(faixa)
        if tabela := self._tabela_em(linha, coluna):
            l1, c1, l2, c2 = self._cantos(tabela.Range)
            if fim > l2:
                tabela.Resize(self._bloco(l1, c1, fim, c2))

    @com_paciencia
    def acrescentar(self, celula: str, linhas: list[list[str]]) -> str:
        """Como escrever, mas para dados que continuam uma tabela: ela cresce junto."""
        self._crescer(self._a_partir_de(celula, len(linhas), max(len(x) for x in linhas)))
        return self.escrever(celula, linhas)

    @com_paciencia
    def tamanho(self, intervalo: str) -> tuple[int, int]:
        l1, c1, l2, c2 = self._cantos(self._faixa(intervalo))
        return l2 - l1 + 1, c2 - c1 + 1

    @com_paciencia
    def copiar(self, intervalo: str, destino: str, celula: str) -> str:
        """Põe os mesmos valores em outra aba. A tabela de lá cresce, e as fórmulas dela acompanham.

        Sem a área de transferência: a pessoa pode estar usando, e com um filtro ligado faltariam as linhas escondidas.
        """
        origem = self._faixa(intervalo)
        l1, c1, l2, c2 = self._cantos(origem)
        linhas, colunas = l2 - l1 + 1, c2 - c1 + 1
        if linhas * colunas > MAX_COPIA:
            raise ValueError("é célula demais para copiar de uma vez. Diga o intervalo certo, como A2:X700")
        la = Excel(self.app).na_aba(destino)
        faixa = la._a_partir_de(celula, linhas, colunas)
        valores = tuple(tuple(_sem_reler(v) for v in linha) for linha in _tabela(origem.Value2))
        la._crescer(faixa)
        faixa.Value2 = valores if linhas * colunas > 1 else valores[0][0]
        return _endereco(faixa)

    @com_paciencia
    def linhas_com(self, coluna: str, valor: str) -> list[tuple[int, int]]:
        """Os trechos de linhas em que esta coluna, achada pelo título, tem este valor."""
        l1, c1, l2, c2 = self._cantos(self.folha.UsedRange)
        titulos = [como_texto(v) for v in _tabela(self._bloco(l1, c1, l1, c2).Value)[0]]
        certas = [i for i, t in enumerate(titulos) if normalizar(t) == normalizar(coluna)]
        if len(certas) != 1:
            raise ValueError(f"não há uma coluna “{coluna}”. Os títulos são: {', '.join(t for t in titulos if t)}")
        if l2 == l1 or not valor.strip():
            return []
        coluna_ = c1 + certas[0]
        trechos: list[tuple[int, int]] = []
        for i, (v,) in enumerate(_tabela(self._bloco(l1 + 1, coluna_, l2, coluna_).Value), l1 + 1):
            if como_texto(v) != valor.strip():
                continue
            if trechos and trechos[-1][1] == i - 1:
                trechos[-1] = (trechos[-1][0], i)
            else:
                trechos.append((i, i))
        return trechos

    @com_paciencia
    def apagar_linhas(self, trechos: list[tuple[int, int]]) -> None:
        """De baixo para cima: apagar uma linha muda o número das de baixo."""
        while trechos:
            de, ate = trechos[-1]
            tabela = self._tabela_em(de, self.folha.UsedRange.Column)
            _, c1, l2, c2 = self._cantos(tabela.Range) if tabela else (0, 0, 0, 0)
            if tabela and ate <= l2:
                self._bloco(de, c1, ate, c2).Delete(PARA_CIMA)
            else:
                self._bloco(de, 1, ate, 1).EntireRow.Delete()
            trechos.pop()  # se o Excel se ocupar no meio, a nova tentativa segue daqui

    @com_paciencia
    def titulos(self, celula: str, colunas: int) -> list[str]:
        """O que está na primeira linha da aba, em cima destas colunas."""
        _, coluna, *_ = self._cantos(self._faixa(celula))
        return [como_texto(v) for v in _tabela(self._bloco(1, coluna, 1, coluna + colunas - 1).Value)[0]]

    @com_paciencia
    def letras(self, celula: str, colunas: int) -> str:
        """As colunas de um bloco que começa nesta célula, como A:X."""
        _, coluna, *_ = self._cantos(self._faixa(celula))
        return re.sub(r"\d", "", _endereco(self._bloco(1, coluna, 1, coluna + colunas - 1)))

    @com_paciencia
    def nada_abaixo(self, celula: str, linhas: int, colunas: int) -> bool:
        """Nas colunas deste bloco, ele é o fim? Só conta o que está nelas: outra lista ao lado pode ir mais longe."""
        linha, coluna, *_ = self._cantos(self._faixa(celula))
        _, _, fim, _ = self._cantos(self.folha.UsedRange)
        if linha + linhas > fim:
            return True
        abaixo = self._bloco(linha + linhas, coluna, fim, coluna + colunas - 1)
        return not self.app.WorksheetFunction.CountA(abaixo)

    @com_paciencia
    def _a_atualizar(self) -> tuple[list, list, int]:
        """(as consultas, as memórias das dinâmicas, quantas tabelas mudam com isso)."""
        consultas, memorias, quantas, tabelas = [], {}, 0, self.folha.ListObjects
        for i in range(1, tabelas.Count + 1):
            tabela = tabelas(i)
            if tabela.SourceType == 1:  # a digitada, que não vem de lugar nenhum
                continue
            if consulta := tabela.QueryTable:
                consultas.append(functools.partial(consulta.Refresh, False))  # espera terminar
            elif modelo := tabela.TableObject:  # a que também alimenta o modelo de dados não tem QueryTable
                consultas.append(modelo.Refresh)
            else:
                continue
            quantas += 1
        dinamicas = self.folha.PivotTables()
        for i in range(1, dinamicas.Count + 1):
            memoria = dinamicas.Item(i).PivotCache()
            memorias.setdefault(memoria.Index, memoria.Refresh)  # as que dividem os dados são atualizadas juntas
            quantas += 1
        return consultas, list(memorias.values()), quantas

    @com_paciencia
    def _mandar(self, fazer) -> None:
        fazer()

    def atualizar(self) -> int:
        """Traz os dados novos das tabelas ligadas a arquivos e das tabelas dinâmicas desta aba. Pode levar minutos."""
        consultas, memorias, quantas = self._a_atualizar()
        for consulta in consultas:
            self._mandar(consulta)
        if memorias:
            # Em automático, cada dinâmica que muda refaz as contas da pasta inteira.
            self._acabar_as_contas()
            antes = self._trocar_calculo(CALCULO["manual"])
            try:
                for memoria in memorias:
                    self._mandar(memoria)
            finally:
                self._trocar_calculo(antes)
        return quantas

    @com_paciencia
    def _acabar_as_contas(self) -> None:
        """Um clique da pessoa interrompe o cálculo, e a dinâmica atualizada nessa hora guardaria números velhos."""
        if self.app.Calculation != CALCULO["manual"] and self.app.CalculationState:
            self.app.Calculate()

    @com_paciencia
    def _trocar_calculo(self, modo: int) -> int:
        """Devolve o de antes."""
        antes = self.app.Calculation
        if antes != modo:
            self.app.Calculation = modo
        return antes

    def calculo(self, modo: str) -> None:
        self._trocar_calculo(CALCULO[modo])

    @com_paciencia
    def caminho(self) -> str:
        """Onde fica o arquivo da planilha aberta. Vazio se ela nunca foi salva."""
        pasta = self.app.ActiveWorkbook
        return pasta.FullName if pasta.Path else ""

    @com_paciencia
    def mudou(self) -> bool:
        """Há algo para salvar?"""
        return not self.app.ActiveWorkbook.Saved

    @com_paciencia
    def arquivo(self) -> str:
        """O caminho do arquivo aberto. Recusa o que não daria para salvar por cima."""
        pasta = self.app.ActiveWorkbook
        if pasta.ReadOnly:
            raise ExcelIndisponivel("a planilha está aberta só para leitura, e não dá para salvar por cima")
        if not pasta.Path:
            raise ExcelIndisponivel("esta planilha ainda não tem arquivo. A pessoa precisa salvar a primeira vez")
        return pasta.FullName

    def salvar(self) -> bool:
        """Falso se o Excel não confirmou."""
        self.app.ActiveWorkbook.Save()
        return bool(self.app.ActiveWorkbook.Saved)


# --- valores ---


def _tabela(valor) -> tuple:
    """Uma célula sozinha vem sem as linhas em volta."""
    return valor if isinstance(valor, tuple) else ((valor,),)


def _endereco(faixa) -> str:
    return faixa.Address.replace("$", "")


def como_texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "VERDADEIRO" if valor else "FALSO"
    if isinstance(valor, dt.datetime):
        return f"{valor:%d/%m/%Y}" if (valor.hour, valor.minute) == (0, 0) else f"{valor:%d/%m/%Y %H:%M}"
    if isinstance(valor, int):
        return ERROS.get(valor, str(valor))
    if isinstance(valor, float | Decimal):
        valor = float(valor)
        return str(int(valor)) if valor.is_integer() and abs(valor) < 1e15 else f"{valor:.15g}".replace(".", ",")
    return str(valor)


_NUMERO = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_MES = (
    r"(?:jan(?:eiro|uary)?|fev(?:ereiro)?|feb(?:ruary)?|mar(?:ço|ch)?|abr(?:il)?|apr(?:il)?|maio?|may|jun(?:ho|e)?|"
    r"jul(?:ho|y)?|ago(?:sto)?|aug(?:ust)?|set(?:embro)?|sep(?:tember)?|out(?:ubro)?|oct(?:ober)?|nov(?:embro|ember)?|"
    r"dez(?:embro)?|dec(?:ember)?)\.?"
)


def _para_excel(texto) -> tuple[object, str]:
    """(valor, formato).

    O Excel relê todo texto que chega, como se alguém tivesse digitado em inglês: 0012 viraria 12, e 1/2 viraria data.
    Por isso número, data e hora já vão prontos, e o que é código vai com o apóstrofo, que não aparece na célula.
    """
    limpo = str(texto).strip()
    if not limpo:
        return "", ""
    if formula := _formula(limpo):
        return formula, ""
    if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", limpo):
        try:
            return (dt.date(int(m[3]), int(m[2]), int(m[1])) - dt.date(1899, 12, 30)).days, "data"
        except ValueError:
            return f"'{limpo}", ""
    if m := re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", limpo):
        return (int(m[1]) * 60 + int(m[2])) / 1440, "hora"
    if m := re.fullmatch(rf"(-?)\s*R\$\s*(-?)({_NUMERO})", limpo):
        return float(numero(m[3])) * (-1 if m[1] or m[2] else 1), "dinheiro"
    if m := re.fullmatch(rf"(-?)({_NUMERO})\s*%", limpo):
        return float(numero(m[2])) / (-100 if m[1] else 100), "porcento"
    pronto = _celula(limpo, converter=True)
    if not isinstance(pronto, str):
        return pronto, "decimal" if re.search(r",\d\d$", limpo) else ""
    return f"'{limpo}" if _mudaria(limpo) else limpo, ""


def _sem_reler(valor):
    """O valor que saiu de uma célula, pronto para entrar igual em outra: o texto 0012 não vira número."""
    if isinstance(valor, str):
        return f"'{valor}" if valor and _mudaria(valor) else valor
    return ERROS_AO_ESCREVER.get(valor, valor) if type(valor) is int else valor


def _mudaria(texto: str) -> bool:
    """O Excel trocaria este texto por número, data ou fórmula?"""
    return bool(
        texto[0] in "=+-@'"
        or re.fullmatch(r"[\d\s.,/:%()$€£e+-]*\d[\d\s.,/:%()$€£e+-]*", texto, re.IGNORECASE)
        or re.fullmatch(rf"(\d{{1,2}}[\s/-]*)?{_MES}[\s/-]*\d{{1,4}}|\d{{1,2}}[\s/-]*{_MES}", texto, re.IGNORECASE)
        or texto.upper() in ("TRUE", "FALSE", "VERDADEIRO", "FALSO")
    )


def _digitos(valor: float, tipo: str) -> str:
    """Os algarismos que devem aparecer na célula, para conferir se o Excel entendeu o formato."""
    if tipo == "data":
        return f"{dt.date(1899, 12, 30) + dt.timedelta(days=valor):%d%m%Y}"
    if tipo == "hora":
        minutos = round(valor * 1440)
        return f"{minutos // 60:02}{minutos % 60:02}"
    return re.sub(r"\D", "", f"{valor * (100 if tipo == 'porcento' else 1):.2f}")


# Só função que faz conta com o que está na planilha. As que abrem endereço, arquivo ou programa ficam de fora.
FUNCOES = set(
    "ABS AND AVERAGE AVERAGEIF AVERAGEIFS CEILING CHOOSE COLUMN COLUMNS CONCAT CONCATENATE COUNT COUNTA COUNTBLANK "
    "COUNTIF COUNTIFS DATE DAY DAYS EDATE EOMONTH EXACT FIND FLOOR HLOOKUP HOUR IF IFERROR IFNA IFS INDEX INT ISBLANK "
    "ISERROR ISNUMBER ISTEXT LARGE LEFT LEN LOWER MATCH MAX MAXIFS MEDIAN MID MIN MINIFS MINUTE MOD MONTH MROUND "
    "NETWORKDAYS NOT NOW OR PMT POWER PRODUCT PROPER RANK REPLACE RIGHT ROUND ROUNDDOWN ROUNDUP ROW ROWS SEARCH SMALL "
    "STDEV SUBSTITUTE SUBTOTAL SUM SUMIF SUMIFS SUMPRODUCT TEXT TIME TODAY TRIM TRUNC UPPER VALUE VAR VLOOKUP WEEKDAY "
    "WEEKNUM WORKDAY XLOOKUP YEAR".split()
)
EM_PORTUGUES = {
    "AGORA": "NOW", "ANO": "YEAR", "ARRED": "ROUND", "CONT.NÚM": "COUNT", "CONT.SE": "COUNTIF", "CONT.SES": "COUNTIFS",
    "CONT.VALORES": "COUNTA", "CORRESP": "MATCH", "DIA": "DAY", "E": "AND", "HOJE": "TODAY", "ÍNDICE": "INDEX",
    "MÁXIMO": "MAX", "MÉDIA": "AVERAGE", "MÉDIASE": "AVERAGEIF", "MÊS": "MONTH", "MÍNIMO": "MIN", "OU": "OR",
    "PROCV": "VLOOKUP", "PROCX": "XLOOKUP", "SE": "IF", "SEERRO": "IFERROR", "SOMA": "SUM", "SOMASE": "SUMIF",
    "SOMASES": "SUMIFS", "SUBTOTAL": "SUBTOTAL",
}  # fmt: skip


def _formula(texto: str) -> str:
    """A fórmula em inglês, se só tiver conta e função conhecida. Vazio quando não dá para confiar nela."""
    if not re.match(r"=\s*\S", texto):
        return ""
    recusada = False

    def funcao(m: re.Match) -> str:
        nonlocal recusada
        nome = EM_PORTUGUES.get(m[1].upper(), m[1].upper())
        recusada = recusada or nome not in FUNCOES
        return f"{nome}("

    partes = re.split(r'("(?:[^"]|"")*")', texto)  # os pedaços ímpares são os textos entre aspas
    for i in range(0, len(partes), 2):
        if re.search(r"[^\w\s.$:;,()+\-*/%<>=&!'^]", partes[i]):
            return ""
        partes[i] = re.sub(r"([^\W\d][\w.]*)\s*\(", funcao, partes[i]).replace(";", ",")
    return "" if recusada else "".join(partes)
