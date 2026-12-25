"""O que a IA pode fazer no computador, e o que só acontece com um "sim" da pessoa.

A autorização é decidida aqui, por código. A IA pede a ação, mas não tem
ferramenta para se autorizar, e nada escrito numa tela muda essas regras.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from .. import atalhos, avisos, direto, letras
from ..arquivos import ArquivoRecusado
from ..cerebro import Item, SemIA, conferir_valor, ligar_colunas
from ..diario import Diario
from ..documento import DocumentoIlegivel
from ..excel_vivo import GRAFICOS, MAX_COPIA, Excel, ExcelIndisponivel, como_texto, o_que_ele_disse
from ..executor import NaoDeu, Resultado, abrir, conferir, ler_janela, preencher, pronta
from ..formatos import NO_CALENDARIO, ValorInvalido, do_calendario, iguais
from ..letras import Letras, em, ler_imagem
from ..mao import ErroMao, Mao
from ..perfil import Perfil, PerfilInvalido, carregar, confiado, confiar, pasta_de_dados
from ..planilha import Planilha, PlanilhaInvalida, gravar_relatorio, lancar, ler_planilha
from ..relatorio import OPERACOES, abrir_arquivo, coluna, criar, pasta_de_relatorios, resumir
from ..teclado import (
    GRADE,
    NO_WINDOWS,
    PessoaNoComando,
    bloqueada,
    classes,
    digitar,
    opcao_no_ponto,
    opcoes_das_listas,
)
from ..tela import SEM_NOME, Botao, Caixa, Campo, Tela, TelaMudou, em_pedacos, limpar_rotulo
from ..texto import contem, na_janela, normalizar, numeros
from ..visao import quanto_mudou
from . import combinados, ensino, mesa, pastas, receitas, relato, varios
from .combinados import CELULAS, LINHAS, Sempre
from .ensino import Ensino
from .mesa import (
    CALMA,
    CONTAM_TUDO,
    ENTRE_FOTOS,
    NADA_MUDOU,
    NAVEGADORES,
    OCUPADO,
    TECLAS_COM_LICENCA,
    TECLAS_F,
    Coberto,
    ComATela,
    Mesa,
    Ocupado,
    celula_do_cursor,
)
from .pastas import Pastas
from .varios import Varios

# Só navegação. O resto pede licença para a janela, e o que grava ou envia pede sempre.
LIVRES = {
    "novo", "nova", "pesquisar", "buscar", "localizar", "procurar", "consultar", "filtrar", "atualizar",
    "proximo", "proxima", "anterior", "voltar", "avancar", "cadastros", "movimento", "pedidos", "clientes",
    "produtos", "estoque", "relatorios", "vendas", "compras", "financeiro", "arquivo", "editar", "exibir", "ajuda",
}  # fmt: skip
TECLAS_LIVRES = {"tab", "shift+tab", "up", "down", "left", "right", "pageup", "pagedown", "home", "end"}
PROGRAMAS = {
    "excel": "excel", "chrome": "chrome", "google chrome": "chrome", "navegador": "chrome", "edge": "msedge",
    "word": "winword", "powerpoint": "powerpnt", "bloco de notas": "notepad", "notepad": "notepad",
    "calculadora": "calc", "explorador de arquivos": "explorer", "arquivos": "explorer", "paint": "mspaint",
}  # fmt: skip
COMANDOS = {"cmd", "powershell", "prompt", "terminal", "regedit", "registro", "registry"}
MAX_TEXTO = 9000
MAX_OPCOES = 24  # de uma lista. Com o cadastro inteiro de clientes, a lista custaria mais do que a tela
PACIENCIA = 2.5  # segundos à espera de a tela responder a um clique e parar de mudar
UM_INSTANTE = 0.4  # segundos. O que a pessoa digita ou clica costuma aparecer nesse tempo
SEM_PARAR = 1.5  # segundos mudando sem parar, como num vídeo: daí em diante, quem diz se acabou é a leitura
DEMORADA = 0.3  # segundos. A leitura que passa disso é guardada com uma foto, e vale enquanto a janela não mudar
CHEGANDO = 8  # segundos depois de uma ação em que o que falta numa página ainda pode estar chegando
DEMOROU = "o programa demorou a responder ao clique. Olhe a tela antes de repetir"
RELOGIO = re.compile(
    r"\b\d{1,2}(?::\d\d){1,2}\b|\b\d+ ?(?:s|seg|segundos?|min|minutos?)\b"
)  # a hora, o tempo da sessão


def _objeto(**propriedades) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(propriedades),
        "properties": propriedades,
    }


def _texto(descricao: str) -> dict:
    return {"type": "string", "description": descricao}


def _ferramenta(nome: str, descricao: str, /, **propriedades) -> dict:
    return {"name": nome, "description": descricao, "input_schema": _objeto(**propriedades)}


_TABELA = {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}
_GRAFICO = {"type": "string", "enum": ["nenhum", *GRAFICOS]}
_FAIXA = (
    "intervalo como A1:C10; “tudo” para a área usada; “ultimas” para as 10 últimas linhas; "
    "“selecao” para o que está selecionado"
)
_ABA = "nome da aba, ou vazio para a que está aberta"
_ONDE = "primeira célula, como A500, ou fim para a primeira linha livre embaixo dos dados"

ESQUEMAS = [
    _ferramenta("listar_janelas", "Lista as janelas abertas e os perfis salvos. A lista já vem em cada pedido."),
    _ferramenta(
        "abrir_programa",
        "Abre um programa pelo nome que a pessoa usa: excel, chrome, o atalho do sistema da empresa na área de "
        "trabalho ou um perfil salvo, que já chega na tela certa.",
        nome=_texto("nome do programa, do atalho ou do perfil"),
    ),
    _ferramenta(
        "ler_tela",
        "Lê os campos, botões e textos de uma janela, sem imagem. É rápido: leia antes de preencher ou clicar.",
        janela=_texto("id da janela, como j1"),
        procurar=_texto("mostra só textos e botões que contenham isto; vazio mostra tudo"),
    ),
    _ferramenta(
        "preencher",
        "Preenche campos da última leitura da janela e confere. Não salva. Mande todos os campos de uma vez. "
        "Datas em dd/mm/aaaa. Números sem separador de milhar e com vírgula decimal. Marcar: sim ou não. Numa lista, o "
        "texto da opção: ela é aberta, escolhida e conferida.",
        janela=_texto("id da janela"),
        campos={
            "type": "array",
            "items": _objeto(campo=_texto("id do campo, como c1, ou o nome dele"), valor=_texto("o que escrever")),
        },
    ),
    _ferramenta(
        "clicar",
        "Clica num botão, menu, link, aba ou opção da lista_aberta, pelo nome. Com o nome de um campo, clica na caixa "
        "dele, e a lista abre. Salvar, enviar e excluir pedem autorização sozinhos.",
        janela=_texto("id da janela"),
        botao=_texto("nome exato"),
    ),
    _ferramenta(
        "apertar_teclas",
        "Aperta um atalho na janela, como tab, ctrl+n ou f5.",
        janela=_texto("id da janela"),
        teclas=_texto("atalho, com + entre as teclas"),
    ),
    *ensino.esquemas(_objeto, _texto),
    *mesa.esquemas(_objeto, _texto),
    *pastas.esquemas(_objeto, _texto),
    _ferramenta(
        "me_avisar",
        "Combina um aviso para a pessoa: numa hora, quando um texto aparecer ou sumir numa janela, ou quando chegar um "
        "arquivo novo, como um download. O computador vigia sozinho, sem você. Preencha só um dos três: hora, janela "
        "com texto, ou pasta.",
        recado=_texto("o que dizer na hora, curto"),
        hora=_texto("AAAA-MM-DDTHH:MM, ou vazio"),
        janela=_texto("id da janela para vigiar, ou vazio"),
        texto=_texto("o que deve aparecer ou sumir nessa janela, ou vazio"),
        sumir={"type": "boolean", "description": "true avisa quando o texto sumir"},
        pasta=_texto("downloads, outra pasta ou o código de uma, ou vazio"),
    ),
    _ferramenta(
        "avisos_combinados",
        "Lista os avisos que ainda vão tocar, e cancela se pedir.",
        cancelar=_texto("código do aviso, todos, ou vazio para só listar"),
    ),
    _ferramenta(
        "excel_ler",
        "Lê células da planilha aberta no Excel, em qualquer aba, sem trocar a que está na tela.",
        intervalo=_texto(_FAIXA),
        aba=_texto(_ABA),
    ),
    _ferramenta(
        "excel_escrever",
        "Escreve valores ou fórmulas em inglês (=SUM(A1:A9)) na planilha aberta no Excel. Não salva o arquivo.",
        celula=_texto(_ONDE),
        linhas=_TABELA,
        aba=_texto(_ABA),
    ),
    _ferramenta(
        "excel_achar",
        "Diz em que linhas uma coluna tem um valor, como DATA igual a 21/12/2026, sem trazer os dados para a conversa.",
        aba=_texto(_ABA),
        coluna=_texto("título da coluna, na primeira linha"),
        valor=_texto("valor exato, como a leitura mostra"),
    ),
    _ferramenta(
        "excel_copiar",
        "Copia um bloco de uma aba para outra na planilha aberta, só os valores e de uma vez, com qualquer tamanho. "
        "Não passe os dados pela conversa: use esta. A tabela de destino cresce sozinha, com as fórmulas.",
        aba=_texto("aba de onde copiar"),
        intervalo=_texto("intervalo como A2:X701"),
        para_aba=_texto("aba onde colar"),
        celula=_texto(_ONDE),
    ),
    _ferramenta(
        "excel_trazer",
        "Cola na planilha aberta todas as linhas de um arquivo visto com ver_planilha, na ordem das colunas dele e sem "
        "os títulos. Para muitos dados, use esta, e não excel_escrever.",
        planilha=_texto("id devolvido por ver_planilha, como p1"),
        aba=_texto(_ABA),
        celula=_texto(_ONDE),
    ),
    _ferramenta(
        "excel_apagar_linhas",
        "Apaga as linhas em que uma coluna tem um valor, como DATA REAL igual a 23/12/2026. "
        "A pessoa confirma no cartão, ou já liberou as linhas do dia.",
        aba=_texto(_ABA),
        coluna=_texto("título da coluna, na primeira linha"),
        valor=_texto("valor exato, como a leitura mostra"),
    ),
    _ferramenta(
        "excel_atualizar",
        "Atualiza as tabelas ligadas a arquivos e as tabelas dinâmicas de uma aba, e espera terminar. "
        "Se responder que continua, chame andamento.",
        aba=_texto(_ABA),
    ),
    _ferramenta(
        "excel_calculo",
        "Põe o cálculo do Excel em manual, antes de várias mudanças numa planilha pesada, ou de volta em automático.",
        modo={"type": "string", "enum": ["manual", "automatico"]},
    ),
    _ferramenta(
        "excel_salvar",
        "Salva por cima a planilha aberta no Excel. A pessoa confirma no cartão, ou já liberou este arquivo. "
        "Só diga que salvou se vier salvo.",
    ),
    _ferramenta(
        "andamento",
        "Diz se já terminou o que ficou para depois: o Excel atualizando, calculando ou salvando, ou um cartão que "
        "espera a pessoa.",
    ),
    _ferramenta(
        "excel_grafico",
        "Cria um gráfico ao lado dos dados na planilha aberta no Excel.",
        intervalo=_texto(_FAIXA),
        tipo={"type": "string", "enum": list(GRAFICOS)},
        titulo=_texto("título do gráfico"),
    ),
    _ferramenta("excel_selecionar", "Seleciona células na planilha aberta no Excel.", intervalo=_texto(_FAIXA)),
    _ferramenta(
        "ver_planilha",
        "Prepara um arquivo .xlsx ou .csv para contas. Devolve id, colunas, número de linhas e exemplos.",
        arquivo=_texto("código de procurar_arquivos, ou vazio para a pessoa escolher numa janela"),
    ),
    _ferramenta(
        "resumir_planilha",
        "Cria um relatório novo no Excel a partir de uma planilha vista: agrupa e calcula todas as linhas. "
        "Use sempre que houver conta; não calcule de cabeça.",
        planilha=_texto("id devolvido por ver_planilha, como p1"),
        titulo=_texto("nome do relatório"),
        agrupar_por={"type": "array", "items": {"type": "string"}, "description": "colunas; vazio = tudo junto"},
        calculos={
            "type": "array",
            "items": _objeto(coluna=_texto("nome da coluna"), operacao={"type": "string", "enum": list(OPERACOES)}),
        },
        grafico=_GRAFICO,
    ),
    _ferramenta(
        "criar_planilha",
        "Cria um arquivo novo do Excel com os valores informados pela pessoa ou lidos numa tela. "
        "Nunca invente dados para completar. Números com vírgula decimal.",
        titulo=_texto("nome do arquivo"),
        colunas={"type": "array", "items": {"type": "string"}},
        linhas=_TABELA,
        grafico=_GRAFICO,
    ),
    _ferramenta(
        "lancar_planilha",
        "Lança uma planilha inteira num perfil salvo de ERP. A pessoa escolhe o arquivo.",
        perfil=_texto("nome do perfil"),
    ),
]
# O Claude 5.5 aceita no máximo 20 ferramentas estritas por pedido. As que levam vários dados vêm primeiro.
ESTRITAS = {
    "preencher", "clicar", "clicar_em", "arrastar", "rolar", "digitar", "digitar_tabela", "colar_tabela",
    "organizar_janela", "abrir_whatsapp", "escrever_email", "criar_compromisso", "apontar", "desenhar",
    "excel_escrever", "excel_grafico", "resumir_planilha", "criar_planilha", "procurar_arquivos", "organizar_arquivos",
}  # fmt: skip
for _e in ESQUEMAS:
    if _e["name"] in ESTRITAS:
        _e["strict"] = True
# Só para o aplicativo do Claude. A IA que conversa dentro do Piko já manda várias ferramentas de uma vez.
ESQUEMA_DE_VARIOS = varios.esquema(_objeto, _texto)
ACEITAM = {e["name"]: set(e["input_schema"]["properties"]) for e in ESQUEMAS}
NOMES = set(ACEITAM)
# Só o que mostra coisa de fora. A resposta de preencher repetiria o número que a própria IA inventou.
LEITURAS = {n for n in NOMES if n.startswith(("ler_", "ver_", "resumir_", "excel_ler", "planilha_de"))}
# Antes de agir, estas comparam a tela com a que a IA viu. As outras confiam em onde está o cursor.
CONFEREM = {"clicar", "preencher", "clicar_em", "rolar", "arrastar"}
PRAZO_DO_EXCEL = 40  # segundos esperando. Passou disso, a IA pergunta de novo: quem chama não espera minutos
PRAZO_DO_DISCO = 15  # segundos até a data do arquivo mudar depois de salvo. Numa pasta da rede, ela pode atrasar


# Estas não mudam nada no computador.
SO_OLHAM = LEITURAS | {
    "listar_janelas", "olhar", "procurar_arquivos", "avisos_combinados", "esperar", "rolar", "apontar", "desenhar",
    "pedir_para_mostrar", "andamento", "excel_achar",
}  # fmt: skip
# E estas deixam pronto, sem gravar nem enviar.
SO_PREPARAM = {
    "preencher", "escrever_email", "abrir_whatsapp", "criar_compromisso", "abrir_programa", "abrir_site",
    "abrir_arquivo", "anexar_arquivo", "organizar_janela", "excel_selecionar",
}  # fmt: skip

# Sem isto, o lançamento sai errado. “Produto 4” fica de fora: é a linha que sobra no fim de uma grade.
IMPORTANTE = re.compile(r"\b(quantidade|qtde?|quant|valor|preco|produto|item|cliente|fornecedor)\b(?!.*\d)")
AVISAR = re.compile(r"\b(data|vencimento|prazo)\b(?!.*\d)")  # pode ficar vazio, mas a pessoa vê no cartão
# A IA já trocou “refrigerante” por “Água 20L”, porque era o que havia na lista. O nome tem de ter vindo de alguém.
QUEM_OU_O_QUE = re.compile(r"\b(produto|item|mercadoria|material|servico|cliente|fornecedor)\b(?!.*\d)")
CODIGO = re.compile(r"\b(cod|codigo|id|ref|referencia)\b")
MEDIDA = re.compile(r"(\S+) ?(?:l|litros?|ml|kg|quilos?|g|gramas?)\b")
TAMANHO = re.compile(rf"\bde {MEDIDA.pattern}(?! de\b)")  # “água de 20 litros”. Já “20 litros de óleo” é quantidade
MUITAS_PALAVRAS = 5000  # vistas numa conversa. Daí em diante, não vale a pena guardar
LIGAM = {"com", "sem", "para", "por", "dos", "das", "uma", "que", "nao"}  # palavras que não dizem qual é o produto
NUMERICO = re.compile(r"\b(quantidade|qtde?|quant|valor|preco|desconto|total|parcelas?)\b")
CERTEZA = {"apontar": 0.8, "clicar": 0.9}  # abaixo disso, quem decide é a IA que lê a tela toda
MONTANDO = 4  # segundos esperando o navegador contar o que há na página
TECLA = re.compile(r"f\d{1,2}|enter|esc|tab|(?:ctrl|alt|shift|win) ?\+.+")
LANCAR = re.compile(r"\b(?:lanc|preench|cadastr|registr)(?:a|ar|e|er|o|ue)\b")  # pedidos que começam pela tela


# TEdit, TDBEdit, TMaskEdit, TcxTextEdit: em Delphi, o programa só percebe o valor quando alguém digita e sai do campo.
DELPHI = re.compile(r"^T\w*(Edit|Memo|Combo|Lookup)")

CORRIGIR = re.compile(r"\b(alter|mud|troc|corrig|atualiz|edit|ajust|reagend)\w*")


def _trechos(trechos: list[tuple[int, int]], ate_quantos: int) -> str:
    """[(3, 5), (9, 9)] vira “3 a 5, 9”."""
    ditos = ", ".join(f"{de} a {ate}" if de != ate else str(de) for de, ate in trechos[:ate_quantos])
    sobra = len(trechos) - ate_quantos
    return f"{ditos} e mais {sobra} trechos" if sobra > 0 else ditos


def _gravado_em(caminho: str) -> int:
    """Quando o arquivo mudou no disco. Zero se ele não está num disco, como o que fica na nuvem."""
    try:
        return Path(caminho).stat().st_mtime_ns
    except (OSError, ValueError):
        return 0


def _recusadas(planilha: Excel) -> dict:
    if not planilha.recusadas:
        return {}
    return {"aviso": f"virou texto, porque só aceito conta e função comum em inglês: {planilha.recusadas[:5]}"}


class Guardada(NamedTuple):
    """Uma leitura, e a foto tirada logo antes dela. Com a janela igualzinha à foto, ler de novo daria no mesmo."""

    tela: Tela
    imagem: object
    onde: dict


@dataclass
class Lancamento:
    """O que a IA fez numa tela de cadastro, para conferir antes de gravar."""

    antes: dict[str, str]  # como a tela estava
    escritos: set[str] = field(default_factory=set)
    palpites: dict[str, str] = field(default_factory=dict)  # campo e o número, produto ou cliente que ninguém disse
    apagados: set[str] = field(default_factory=set)  # a lição escreve neles, mas desta vez vão em branco
    avisada: bool = False  # a IA já foi mandada perguntar
    ensinado: bool = False  # foi por uma lição: o que a pessoa deixou vazio ao ensinar é assim mesmo
    cobrada: bool = False  # a IA já soube que esqueceu algo que a pessoa falou


class Ferramentas(Mesa, Pastas, Ensino, Varios):
    aceitam = ACEITAM

    def __init__(
        self,
        mao: Mao,
        autorizar: Callable[[str, list[tuple[str, str]]], bool],
        escolher_arquivo: Callable[[], str] = lambda: "",
        avisar: Callable[[str], None] = lambda _: None,
        parou: Callable[[], bool] = lambda: False,
    ):
        self.mao, self.perguntar_a_pessoa = mao, autorizar
        self.escolher_arquivo, self.avisar, self.parou = escolher_arquivo, avisar, parou
        self.apelidos: dict[str, str] = {}  # j1 -> id do sistema
        self.nomes_lidos: dict[tuple, dict[tuple, str]] = {}  # por tela, o nome desenhado do campo de cada lugar
        self.vazias: set[tuple] = set()  # páginas que não contam nada, mesmo esperando
        self.telas: dict[str, Tela] = {}
        self.guardadas: dict[str, Guardada] = {}
        self.custo: dict[str, float] = {}  # janela -> segundos da última leitura
        self.sem_efeito: set[tuple[str, str]] = set()  # (janela, botão) em que o clique sem o mouse não mudou nada
        self.agiu_em: dict[str, float] = {}  # janela -> quando foi a última ação nela
        self.planilhas: dict[str, Planilha] = {}
        self.excel = Excel
        self.no_excel: tuple[str, float, Future] | None = None  # o que o Excel está fazendo: nome, começo e resultado
        self.avisos = avisos.Avisos(avisar, self._escrito_em)
        self.pendentes: dict[str, tuple[set[str], bool]] = {}  # janela -> (campos que não ficaram certos, a IA releu?)
        self.conhecidos: set[float] = set()
        self.falado = ""  # o que a pessoa disse nesta conversa
        self.lancamentos: dict[str, Lancamento] = {}  # janela -> o que a IA escreveu nela neste pedido
        self.letras = Letras(mao)
        letras.aquecer()
        self.contar: Callable[[str, str, str, bool], None] = lambda nome, onde, saida, erro: None
        self.fez: Callable[[str, str], None] = lambda acao, problema: None  # para a lista na tela
        self.fazendo: Callable[[str], None] = lambda nome: None  # o passo de agora, quando a IA mandou vários
        self.escolhidas: dict[str, str] = {}  # campo -> a opção que foi clicada na lista de um site
        self.falta_perguntar = ""  # a gravação parou por falta disto, e a IA ainda não perguntou
        self.agiu: set[str] = set()  # o que deu certo neste pedido, para a IA não dizer que fez o que não fez
        self.donos: dict[str, int] = {}  # janela -> processo, para saber se a que abriu é do mesmo programa
        self.iniciar_mesa()
        self.iniciar_pastas()
        self.iniciar_ensino()

    def novo_pedido(self, texto: str) -> None:
        super().novo_pedido(texto)
        self.leituras.clear()
        self.pendentes.clear()
        self.lancamentos.clear()
        self.agiu.clear()
        self.falta_perguntar = ""
        self.trocados.clear()
        self.ultimo_alvo = None
        self.ouvir(texto, da_pessoa=True)

    def ouvir(self, texto: str, da_pessoa: bool = False) -> None:
        """Guarda os números e os nomes já vistos. O que a IA escrever e não estiver aqui é palpite dela."""
        self.conhecidos |= numeros(texto)
        self.palavras_lidas |= _nomes_em(texto)
        if da_pessoa:
            self.falado = f"{self.falado}\n{texto}"[-4000:]

    def esquecer_numeros(self) -> None:
        self.falado, self.conhecidos = self.pedido, numeros(self.pedido)

    def no_alvo(self, pedido: str, acao: str, nome: str, decidir: Callable | None) -> str:
        """Aponta ou clica num botão da janela da frente. `decidir` escolhe pelo sentido; sem ele, só o nome exato."""
        self.novo_pedido(pedido)
        try:
            frente = next((j for j in self._listar_janelas()["janelas"] if j["em_uso"]), None)
            tela = self._ler(self._real(frente["id"])) if frente else None
        except Exception:  # janela protegida ou que não responde: a IA explica melhor
            return ""
        if not tela or tela.escondida:
            return ""
        dita = na_janela(pedido)[0]
        if dita and not contem(dita, f"{tela.titulo} {frente['programa']}"):
            return ""  # é em outra janela, ou num menu dela: a IA vai até lá
        nomes = [b.rotulo for b in tela.botoes if b.caixa and not b.travado and b.rotulo.strip()]
        if acao == "apontar":
            nomes += [c.rotulo for c in tela.campos if c.caixa and c.rotulo.strip()]
        nomes += [t for t in tela.desenhados if len(t) <= 40 and sum(c.isalpha() for c in t) > 2]
        iguais = Counter(normalizar(n) for n in nomes)
        nomes = [n for n in nomes if iguais[normalizar(n)] == 1]  # com dois iguais, não dá para saber qual
        achado = next((n for n in nomes if normalizar(n) == nome), "")
        j = self._janela(self._real(frente["id"]))
        if not achado and (self._achar_ensinado(j, tela, nome) or self._onde_esta_escrito(j, tela, nome)):
            achado = nome  # apontar e clicar conhecem o nome que a pessoa ensinou e o que só está desenhado
        if not achado and decidir and 2 <= len(nomes) <= 200:
            try:
                pergunta = f"Na tela “{tela.titulo[:80]}”, qual destes faz o que a pessoa quer?"
                qual, certeza = decidir(pergunta, nomes)
            except RuntimeError:
                return ""
            if qual is not None and certeza >= CERTEZA[acao]:
                achado = nomes[qual]
        if not achado:
            return ""
        self.ultimo_alvo = (acao, nome)  # se estiver errado, é isto que a pessoa vai mostrar
        if acao == "apontar":
            dados = {"janela": frente["id"], "alvo": achado, "x": 0, "y": 0, "texto": ""}
            return "" if self.usar("apontar", dados)[1] else f"É aqui: {achado}."
        saida, erro = self.usar("clicar", {"janela": frente["id"], "botao": achado})
        if erro:
            return "Tudo bem, não cliquei." if "não autorizou" in saida else ""
        novos = (json.loads(saida).get("conteudo_da_tela") or {}).get("textos_novos") or []
        return f"Cliquei em {achado}." + (f" Apareceu: {novos[0]}." if len(novos) == 1 and len(novos[0]) < 80 else "")

    def adiantar(self, pedido: str) -> str:
        """A leitura da janela da frente, quando o pedido é de preencher: a IA pediria isso na primeira volta."""
        if not LANCAR.search(" ".join(normalizar(pedido).split()[:12])):
            return ""
        try:
            frente = next((j for j in self._listar_janelas()["janelas"] if j["em_uso"]), None)
        except Exception:  # é só um adianto
            return ""
        if not frente:
            return ""
        saida, erro = self.usar("ler_tela", {"janela": frente["id"]})
        tela = self.telas.get(frente["id"])
        return "" if erro or not tela or sum(not c.travado for c in tela.campos) < 3 else saida

    def usar(self, nome: str, dados: dict) -> tuple[str, bool]:
        """Devolve (resposta em JSON, deu erro?). Uma imagem, se houver, fica em `self.imagem`."""
        if nome == ESQUEMA_DE_VARIOS["name"]:
            return self.encadear(dados)
        tela = self.telas.get(str(dados.get("janela", "")))
        onde = relato.descrever(dados, tela)
        saida, erro = self._usar(nome, dados)
        self.contar(nome, onde, saida, erro)
        if acao := relato.acao(nome, dados, tela):
            self.fez(acao, relato.no_que_deu(nome, saida, erro) if erro else "")
        return saida, erro

    def _ver_nomes(self, dados) -> None:
        """O que estava escrito numa tela ou num arquivo não é palpite. As opções de uma lista não contam: a IA pode
        escolher qualquer uma. Nem conta o que ela mesma escreveu, e o programa repete."""
        dela = {v for feito in self.lancamentos.values() for v in feito.palpites.values()}
        pilha = [dados]
        while pilha and len(self.palavras_lidas) < MUITAS_PALAVRAS:
            parte = pilha.pop()
            if isinstance(parte, dict):
                pilha += [v for k, v in parte.items() if k != "opcoes"]
            elif isinstance(parte, list | tuple):
                pilha += parte
            elif isinstance(parte, str) and parte not in dela:
                self.palavras_lidas |= _nomes_em(parte)

    def _usar(self, nome: str, dados: dict) -> tuple[str, bool]:
        self.imagem = ""
        try:
            if nome not in NOMES:
                raise NaoDeu(f"não existe a ferramenta {nome}")
            # Só o que está no esquema: há argumentos de uso interno, e um deles dispensa o cartão.
            dados = {k: v for k, v in dados.items() if k in ACEITAM[nome]}
            fazer = getattr(self, f"_{nome}")
            try:
                feito = fazer(**dados)
            except PessoaNoComando as erro:
                if erro.no_meio or nome not in CONFEREM:
                    raise
                feito = fazer(**dados)  # nada tinha sido feito, ela já parou, e a tela é conferida de novo
            saida = json.dumps(feito, ensure_ascii=False)
            if nome in LEITURAS:
                self.conhecidos |= numeros(saida)
            self._ver_nomes(feito.get("o_programa_preencheu", {}) if nome == "preencher" else feito)
            if nome not in SO_OLHAM:
                self.agiu.add(nome)
            return saida, False
        except (
            NaoDeu,
            ErroMao,
            TelaMudou,
            PerfilInvalido,
            PlanilhaInvalida,
            ValorInvalido,
            PessoaNoComando,
            ExcelIndisponivel,
            ArquivoRecusado,
            DocumentoIlegivel,
        ) as erro:
            lida = getattr(erro, "lida", {})
            self._ver_nomes(lida)
            return json.dumps({"erro": str(erro), **lida}, ensure_ascii=False), True
        except (TypeError, KeyError, ValueError, OSError) as erro:
            return json.dumps({"erro": f"não deu certo: {erro}"}, ensure_ascii=False), True
        except Exception as erro:  # um tropeço numa ferramenta não derruba o pedido inteiro
            logging.getLogger("piko").exception("ferramenta %s", nome)
            return json.dumps({"erro": f"não deu certo: {type(erro).__name__}"}, ensure_ascii=False), True

    # --- apoio ---

    def _apelido(self, id_: str) -> str:
        for apelido, real in self.apelidos.items():
            if real == id_:
                return apelido
        apelido = f"j{len(self.apelidos) + 1}"
        self.apelidos[apelido] = id_
        return apelido

    def _real(self, janela: str) -> str:
        if janela not in self.apelidos:
            raise NaoDeu(f"não conheço a janela {janela}. Use listar_janelas")
        return self.apelidos[janela]

    def _perfis(self) -> list[str]:
        return sorted(p.stem for p in (pasta_de_dados() / "perfis").glob("*.toml"))

    def _perfil_da(self, titulo: str) -> Perfil:
        for nome in self._perfis():
            try:
                perfil = carregar(nome)
            except PerfilInvalido:
                continue
            if normalizar(perfil.janela) in normalizar(titulo):
                return perfil
        return Perfil(nome="", janela=titulo or "?")

    def _ler(self, id_: str, de_novo: bool = False, espera: float = OCUPADO) -> Tela:
        """`de_novo` relê também a imagem, no programa que desenha os textos. Sem isso, vale a última leitura dela.
        `espera`: por quantos segundos aguardar o programa ocupado."""
        j = self._janela(id_)
        self._quando_atender(id_, espera)
        self.donos[id_] = j.get("pid")
        foto = direto.foto(id_) if self.custo.get(id_, DEMORADA) >= DEMORADA else None
        comecou = time.monotonic()
        perfil = self._perfil_da(j["title"])
        lida = ler_janela(
            self.mao,
            id_,
            perfil if perfil.nome else None,
            lambda tela, de_perto: self._pela_imagem(j, tela, de_novo and not de_perto, de_perto),
        )
        tela = _numerar(self._com_grades(self._com_opcoes(self._com_nomes_de_antes(j, lida))))
        self.telas[self._apelido(id_)] = tela
        self.custo[id_] = time.monotonic() - comecou
        self._guardar(id_, tela, foto if self.custo[id_] >= DEMORADA else None)
        return tela

    def _guardar(self, id_: str, tela: Tela, foto: tuple | None) -> None:
        self.guardadas.pop(id_, None)
        if foto:
            self.guardadas[id_] = Guardada(tela, *foto)
            while len(self.guardadas) > 4:  # cada foto ocupa uns 6 MB
                del self.guardadas[next(iter(self.guardadas))]

    def _ler_se_mudou(self, id_: str, serve: Callable[[Tela], bool] = lambda tela: True, de_novo: bool = False) -> Tela:
        """Ler uma página leva meio segundo, e a “Salvar como”, dois. Se a janela está igualzinha à última leitura, e
        ela `serve`, vale essa: conferir pela foto leva 0,05."""
        antes, j = self.guardadas.get(id_), self._janela(id_)
        if antes and antes.tela.titulo == j["title"] and serve(antes.tela) and self._mudou_desde(antes, id_) == 0:
            self.telas[self._apelido(id_)] = antes.tela
            return antes.tela
        return self._ler(id_, de_novo)

    def _ainda_como_lida(self, id_: str) -> bool:
        """Se mudou bastante enquanto eu lia, a leitura pode ter saído pela metade."""
        antes = self.guardadas.get(id_)
        return not antes or self._mudou_desde(antes, id_) < 2

    @staticmethod
    def _mudou_desde(antes: Guardada, id_: str, menos: Sequence[Caixa] = ()) -> int:
        """Quanto a janela mudou desde essa leitura, como em quanto_mudou. Sem foto para comparar, mudou."""
        agora = direto.foto(id_)
        if not agora or agora[1] != antes.onde:
            return 2
        x, y = antes.onde["x"], antes.onde["y"]
        return quanto_mudou(antes.imagem, agora[0], [(c.x - x, c.y - y, c.direita - x, c.base - y) for c in menos])

    # --- o que é só desenho ---

    def _pela_imagem(self, j: dict, tela: Tela, de_novo: bool, de_perto: bool) -> list[tuple[str, Caixa]]:
        """Os textos desenhados, se a acessibilidade deixou campo sem nome ou não contou quase nada da janela."""
        if tela.pagina or tela.escondida or j.get("minimized") or self._programa(j) in CONTAM_TUDO:
            return []
        contados = len(tela.campos) + len(tela.textos) + sum(b.papel != "menuitem" for b in tela.botoes)
        mudos = any(not c.rotulo and c.tipo in ("texto", "lista") for c in tela.campos)
        return self.letras.da_janela(j, tela, de_novo, de_perto) if mudos or contados < 3 else []

    def _com_nomes_de_antes(self, j: dict, tela: Tela) -> Tela:
        """O leitor de imagem às vezes pula um nome que já leu. No mesmo lugar da mesma tela, vale o que ele leu."""
        if tela.pagina or not (b := j.get("bounds")):
            return tela
        lidos = self.nomes_lidos.setdefault((j["id"], tela.titulo, tela.dentro), {})
        usados, campos = {normalizar(c.rotulo) for c in tela.campos if c.rotulo}, []
        for c in tela.campos:
            lugar = c.caixa and tuple(map(round, (c.caixa.x - b["x"], c.caixa.y - b["y"], c.caixa.largura)))
            if lugar and c.origem == "imagem":
                lidos[lugar] = c.rotulo
            elif lugar and not c.rotulo and normalizar(nome := lidos.get(lugar, "")) not in {"", *usados}:
                usados.add(normalizar(nome))
                c = replace(c, rotulo=nome, origem="imagem")
            campos.append(c)
        return replace(tela, campos=tuple(campos))

    def _onde_esta_escrito(self, j: dict, tela: Tela, nome: str) -> Caixa | None:
        if tela.pagina:
            return tela.onde_esta_escrito(nome)
        if self._programa(j) in CONTAM_TUDO or not nome.strip():
            return None
        return self.letras.onde(j, tela, nome)

    def _desenhado_em(self, j: dict, x: float, y: float) -> str:
        """O que está escrito nesse ponto da janela, quando não há controle ali."""
        tela = self.telas.get(self._apelido(j["id"]))
        if not tela or tela.pagina or self._programa(j) in CONTAM_TUDO:
            return ""
        return em(self.letras.da_janela(j, tela, de_novo=True), x, y)

    def _escrito_na_foto(self, foto, x: float, y: float) -> str:
        """O nome do botão desenhado em que a pessoa clicou. Só vale se ela acertou o texto: perto dele, é palpite."""
        from PIL import Image

        nome = em(ler_imagem(Image.fromarray(foto.astype("uint8")), self.letras.ler), x, y, folga=1)
        return nome.strip(" .,;:|_-") if 3 <= sum(c.isalpha() for c in nome) and len(nome) <= 40 else ""

    @staticmethod
    def _com_opcoes(tela: Tela) -> Tela:
        """Lista fechada não conta o que tem dentro, e a IA ficaria chutando “Galão 20L”, “Água Mineral 20L”…"""
        if tela.pagina or not any(c.tipo == "lista" and not c.opcoes for c in tela.campos):
            return tela
        try:
            listas = opcoes_das_listas(tela.janela)
        except (OSError, ValueError):
            return tela

        def completo(c: Campo) -> Campo:
            if c.tipo != "lista" or c.opcoes or not c.caixa:
                return c
            x, y = c.caixa.x + c.caixa.largura / 2, c.caixa.meio
            dentro = [o for e, t, d, b, o in listas if e <= x <= d and t <= y <= b]
            return replace(c, opcoes=dentro[0]) if len(dentro) == 1 else c

        return replace(tela, campos=tuple(completo(c) for c in tela.campos))

    @staticmethod
    def _com_grades(tela: Tela) -> Tela:
        """A grade de itens de um programa antigo não se apresenta como tabela. Quem diz o que ela é é a classe dela."""
        if tela.pagina or tela.escondida or tela.tabelas:
            return tela
        try:
            achadas = [Caixa(e, t, d - e, b - t) for e, t, d, b, classe in classes(tela.janela) if GRADE.match(classe)]
        except (OSError, ValueError):
            return tela
        return replace(tela, tabelas=tuple(achadas)) if achadas else tela

    def _descrever(self, tela: Tela, procurar: str = "") -> dict:
        filtro = normalizar(procurar)
        campos = []
        for c in tela.campos[:150]:
            ficha = {"id": c.id, "nome": c.rotulo or SEM_NOME.strip(), "tipo": c.tipo, "valor": c.valor[:200]}
            if c.guarda:
                ficha["formato"] = NO_CALENDARIO[c.guarda]
            if c.opcoes:
                ficha["opcoes"] = list(c.opcoes if len(c.opcoes) <= MAX_OPCOES else c.opcoes[: MAX_OPCOES // 2])
                if len(c.opcoes) > MAX_OPCOES:  # quem confere o valor é o código, com a lista toda
                    ficha["mais_opcoes"] = f"há {len(c.opcoes)}. Escreva a que a pessoa disse"
            if c.travado:
                ficha["travado"] = True
            campos.append(ficha)
        serve = lambda t: not filtro or filtro in normalizar(t)  # noqa: E731
        botoes = [b.rotulo[:80] for b in tela.botoes if not b.travado and serve(b.rotulo)]
        # O nome do campo costuma estar escrito ao lado dele, e o do menu do site já foi nos botões.
        nomes = {c.rotulo for c in tela.campos} | {b.rotulo for b in tela.botoes if b.papel == "clicavel"}
        textos = [" ".join(t.split())[:300] for t in tela.textos if serve(t) and limpar_rotulo(t) not in nomes]
        saida = {
            "janela": self._apelido(tela.janela),
            "conteudo_da_tela": {
                "titulo": tela.titulo,
                "campos": campos,
                "botoes": _caber(botoes, MAX_TEXTO // 3),
                # Em conversa e e-mail, o que interessa costuma ser o fim da tela.
                "textos": _caber(textos, MAX_TEXTO),
            },
        }
        if tela.pagina:
            # Só o site e a página. O resto do endereço pode carregar um código de acesso.
            saida["conteudo_da_tela"]["endereco"] = tela.endereco.split("?")[0].split("#")[0][:120]
            saida["conteudo_da_tela"]["abas"] = [a.rotulo[:60] for a in tela.abas[:20]]
        if tela.foco and not tela.foco_secreto:
            saida["cursor_em"] = tela.foco[1] or tela.foco[0]
        if tela.abertas:
            saida["conteudo_da_tela"]["lista_aberta"] = _caber([o.rotulo[:80] for o in tela.abertas], 3000)
        no_excel = tela.titulo.endswith(" - Excel")  # excel_ler traz as células por inteiro, e com muito menos texto
        if no_excel:
            saida["conteudo_da_tela"]["celulas"] = "use excel_ler"
        if tela.celulas and not no_excel:
            celulas = [c[:60] for c in tela.celulas if serve(c)]
            saida["conteudo_da_tela"]["celulas_de_tabela"] = _caber(celulas, 3000)
        if tela.colunas and not filtro and not no_excel:
            saida["conteudo_da_tela"]["colunas_da_tabela"] = [c[:40] for c in tela.colunas[:20]]
        if tela.dentro:
            saida["conteudo_da_tela"]["tela_aberta"] = tela.dentro[:120]
        if tela.atras:
            saida["conteudo_da_tela"]["telas_atras_dela"] = [a[:120] for a in tela.atras[:10]]
        if desenhados := [t[:200] for t in tela.desenhados if serve(t)]:
            saida["conteudo_da_tela"]["lido_da_imagem"] = _caber(desenhados, 3000)
        if any(c.rotulo.endswith(SEM_NOME) for c in tela.campos):
            saida["aviso"] = "há campos sem nome, numerados na ordem da tela. Use olhar para saber o que é cada um"
        if not tela.completa:
            saida["aviso"] = "a tela é grande e pode faltar algo. Use procurar para filtrar"
        return saida

    # --- avisos ---

    def _me_avisar(
        self, recado: str, hora: str = "", janela: str = "", texto: str = "", sumir: bool = False, pasta: str = ""
    ) -> dict:
        if sum(map(bool, (hora.strip(), janela.strip(), pasta.strip()))) != 1:
            raise NaoDeu("diga só um: a hora, a janela com o texto, ou a pasta")
        novo = avisos.Aviso(recado.strip()[:300] or "Você pediu para eu avisar.")
        if hora.strip():
            try:
                novo.hora = dt.datetime.fromisoformat(hora.strip()).timestamp()
            except ValueError:
                raise NaoDeu("a hora vai como 2026-12-22T15:30") from None
            if not 0 < novo.hora - time.time() < 370 * 86400:
                raise NaoDeu(f"essa hora já passou ou está longe demais. Agora são {dt.datetime.now():%d/%m/%Y %H:%M}")
        elif janela.strip():
            if not normalizar(texto):
                raise NaoDeu("falta o texto que deve aparecer ou sumir")
            j = self._janela(self._real(janela))
            novo.janela, novo.titulo, novo.texto, novo.sumir = j["id"], j["title"][:60], texto.strip(), sumir
            ja_tem = avisos.tem(texto, self._escrito_em(j["id"]) or [])
            if ja_tem != sumir:
                raise NaoDeu("esse texto já está na tela" if ja_tem else "esse texto não está na tela agora")
        else:
            novo.pasta = str(self._pasta_pedida(pasta, self.pastas_da_pessoa()))
        return {"combinado": self.avisos.somar(novo).descrever(), "codigo": novo.codigo}

    def _avisos_combinados(self, cancelar: str = "") -> dict:
        cancelados = 0
        if cancelar.strip():
            cancelados = self.avisos.tirar("" if normalizar(cancelar) in ("todos", "tudo") else cancelar.strip())
        return {"cancelados": cancelados, "avisos": {a.codigo: a.descrever() for a in self.avisos.lista}}

    def _escrito_em(self, id_: str) -> list[str] | None:
        """Tudo o que está escrito numa janela, para o aviso conferir. Não muda nada na tela nem no pedido em curso."""
        j = next((j for j in self.mao.janelas() if j["id"] == id_), None)
        if not j:
            raise avisos.JanelaFechada
        if j.get("minimized"):
            return None
        self._impedir(j)
        tela = ler_janela(self.mao, id_, None)
        return [tela.titulo, *tela.textos, *(b.rotulo for b in tela.botoes), *(c.valor for c in tela.campos)]

    # --- janelas e formulários ---

    def _listar_janelas(self) -> dict:
        janelas = [
            {
                "id": self._apelido(j["id"]),
                "titulo": j["title"][:90],
                "programa": j.get("app_name", ""),
                "em_uso": bool(j.get("is_focused")),
                "minimizada": bool(j.get("minimized")),
            }
            for j in self.mao.janelas()
            if j.get("title") and not self._nossa(j)
        ]
        saida = {"janelas": janelas[:25], "perfis": self._perfis()}
        if self.sem_pedido and (tarefas := self.todas_as_tarefas()):
            saida["tarefas_ensinadas"] = tarefas
        return saida

    def _abrir_programa(self, nome: str) -> dict:
        limpo = normalizar(nome)
        perfis = {normalizar(p): p for p in self._perfis()}
        if limpo in perfis:
            perfil = carregar(perfis[limpo])
            if not confiado(perfil):
                passos = [("abrir", " ".join((perfil.programa, *perfil.argumentos)))]
                passos += [next(iter(p.items())) for p in (*perfil.passos, *perfil.antes_de_cada)]
                if not self.autorizar(f"Usar o perfil “{perfil.nome}” pela primeira vez?", passos):
                    raise NaoDeu("a pessoa não autorizou o perfil")
                confiar(perfil)
            return self._descrever(self._ler(abrir(self.mao, perfil, self._perguntar)))
        if limpo in receitas.SITES:
            aberta = next((j for j in self.mao.janelas() if limpo in normalizar(j.get("title", ""))), None)
            if aberta:
                self.mao.trazer_para_frente(aberta["id"])
                return {"aberto": True, "janela": self._apelido(aberta["id"]), "titulo": aberta["title"]}
            if limpo in ("whatsapp", "outlook") and (instalado := atalhos.achar(limpo, exato=True)):
                return self._pelo_atalho(*next(iter(instalado.items())))
            return self._no_navegador(receitas.SITES[limpo])
        programa = PROGRAMAS.get(limpo)
        if not programa:
            achados, dito = atalhos.achar(nome), ""
            if not achados and (achados := atalhos.parecidos(nome)):  # “Cloud”, para quem disse Claude
                dito = nome
            if len(achados) > 1:
                qual = "programa com nome parecido" if dito else "um programa com esse nome"
                raise NaoDeu(f"há mais de {qual}: {', '.join(list(achados)[:8])}. Pergunte qual")
            titulo, caminho = next(iter(achados.items()), (nome, ""))
            abertas = [] if caminho else [j for j in self.mao.janelas() if contem(nome, j.get("title", ""))]
            for aberta in abertas[:1]:  # o Menu Iniciar não conhece esse nome, e ele já está na tela
                self.mao.trazer_para_frente(aberta["id"])
                return {"ja_estava_aberto": True, "janela": self._apelido(aberta["id"]), "titulo": aberta["title"]}
            perguntou = self._deixar_abrir(titulo, caminho, dito)
            if caminho:
                return self._pelo_atalho(titulo, caminho, com_licenca=perguntou)
            programa = nome
        try:
            janela = self.mao.abrir(programa, [], 30).get("window")
        except ErroMao as erro:
            if programa == "chrome" and erro.codigo == "APP_NOT_FOUND":
                janela = self.mao.abrir("msedge", [], 30).get("window")  # sem Chrome, serve o Edge
            elif erro.codigo == "APP_NOT_FOUND":
                raise NaoDeu(
                    f"não achei o programa “{nome}” neste computador. Pergunte como ele se chama no Menu Iniciar"
                ) from None
            else:
                raise
        if not janela:
            return {"aberto": True, "aviso": "a janela ainda não apareceu. Use esperar"}
        return {"aberto": True, "janela": self._apelido(janela["id"]), "titulo": janela.get("title", "")}

    def _deixar_abrir(self, titulo: str, caminho: str, dito: str = "") -> bool:
        """Verdadeiro se a pessoa disse sim agora, num cartão que também fala do mouse e do teclado. `dito`: o que ela
        falou, quando o nome só é parecido. Aí pergunta sempre."""
        chave = f"abrir {normalizar(titulo)}"
        if chave in self.liberados and not dito:
            return False
        # Sem “sempre” para o que não foi achado e para o que executa comando.
        sempre = "" if not caminho or set(chave.split()) & COMANDOS else chave
        detalhes = [("Você disse", dito)] if dito else []
        detalhes += [("Atalho", caminho)] if caminho else []
        detalhes += [("Vale também", "para o mouse e o teclado nele, até o fim deste pedido")] if sempre else []
        decisao = self.autorizar(f"Abrir o programa “{titulo}”?", detalhes, sempre)
        if not decisao:
            raise NaoDeu("a pessoa não autorizou abrir esse programa")
        if decisao == "sempre" and sempre:
            self.liberados.add(sempre)
            self.liberar(sempre)
        return bool(sempre)

    def _pelo_atalho(self, titulo: str, caminho: str, com_licenca: bool = False) -> dict:
        """`com_licenca`: o cartão de abrir já valeu para o mouse e o teclado. Só na janela que abriu agora."""
        if endereco := atalhos.endereco_do_site(caminho):
            return self._no_navegador(endereco)
        antes = {j["id"] for j in self.mao.janelas()}
        self.avisar(f"Abrindo {titulo}")
        try:
            self.abrir_caminho(caminho)
        except OSError:
            raise NaoDeu(f"o Windows não conseguiu abrir {titulo}") from None
        limite = time.monotonic() + 20
        while time.monotonic() < limite and not self.parou():
            time.sleep(0.5)
            novas = [j for j in self.mao.janelas() if j["id"] not in antes and j.get("title") and not self._nossa(j)]
            if novas:
                self.vez.terminei()
                j = novas[0]
                # Duas de uma vez: uma pode ser de outro programa. E terminal e navegador perguntam por conta própria.
                if com_licenca and len(novas) == 1 and not self._de_comando(j) and self._programa(j) not in NAVEGADORES:
                    self.licencas[j["id"]] = time.monotonic()
                return {"aberto": True, "janela": self._apelido(j["id"]), "titulo": j["title"]}
        return {"aberto": True, "aviso": "não apareceu janela nova. Veja em listar_janelas se já estava aberto"}

    @staticmethod
    def abrir_caminho(caminho: str) -> None:
        os.startfile(caminho)

    def _ler_tela(self, janela: str, procurar: str = "") -> dict:
        j = self._janela(self._real(janela))
        if j.get("minimized"):
            raise NaoDeu("a janela está minimizada. Use organizar_janela com restaurar")
        return self._contar_tela(j, self._ler_quando_montar(j), procurar)

    def _contar_tela(self, j: dict, tela: Tela, procurar: str = "") -> dict:
        """O que a IA fica sabendo de uma tela que acabou de ser lida."""
        saida = self._descrever(tela, procurar)
        if j["id"] in self.pendentes:
            self.pendentes[j["id"]] = (self.pendentes[j["id"]][0], True)
        self.vez.terminei()  # a IA está vendo a tela de agora
        if coisas := self.aprendido(j, tela.titulo):
            saida["aprendido"] = coisas
        self._anotar_leitura(self._lugar(j, tela), (*tela.textos, *tela.celulas, *(c.valor for c in tela.campos)))
        if ajuda := receitas.dica(j["title"], self._programa(j)):
            saida["dica"] = ajuda
        return {**saida, **self._aviso_de_cima(j["id"])}

    def _ler_quando_montar(self, j: dict) -> Tela:
        """Página recém-aberta, ou a primeira leitura do navegador, pode vir sem nada. Pouco depois, já tem tudo."""
        tela, limite = self._ler(j["id"], de_novo=True), time.monotonic() + MONTANDO
        while vazia := tela.pagina and not (tela.campos or tela.botoes or tela.textos or tela.celulas):
            if (j["id"], tela.titulo, tela.site) in self.vazias or time.monotonic() >= limite or self.parou():
                break
            time.sleep(0.5)
            tela = self._ler(j["id"])
        if vazia and time.monotonic() >= limite:  # um PDF, por exemplo: não vale esperar toda vez
            self.vazias.add((j["id"], tela.titulo, tela.site))
        return tela

    def _utilizavel(self, tela: Tela) -> Tela:
        if tela.escondida:
            raise NaoDeu("a janela está minimizada ou fora da tela")
        if not tela.campos:
            raise NaoDeu("não achei campos nessa janela. Tente olhar, clicar_em e digitar")
        return tela

    def _preencher(self, janela: str, campos: list) -> dict:
        vista = self.telas.get(janela)
        self._nada_por_cima(self._real(janela))
        tela = self._utilizavel(self._tela_para(janela, [str(c["campo"]).strip() for c in campos]))
        perfil, j = self._perfil_da(tela.titulo), self._janela(tela.janela)
        por_id = {c.id: c for c in tela.campos if not c.travado}
        itens, recusados, trocas = [], [], []
        for pedido in campos:
            campo = por_id.get(str(pedido["campo"]).strip().lower())
            if not campo:
                nome = normalizar(str(pedido["campo"]))
                com_esse = [c for c in por_id.values() if nome and normalizar(c.rotulo) == nome]
                campo = com_esse[0] if len(com_esse) == 1 else None
            if not campo:
                recusados.append(f"{pedido['campo']}: não existe ou está travado")
                continue
            valor = self._como_ensinado(j, tela.titulo, campo, str(pedido["valor"]))
            if valor != str(pedido["valor"]):
                trocas.append(f"{campo.rotulo}: {valor}, e não {pedido['valor']}, como a pessoa ensinou")
            try:
                itens.append(Item(campo, *conferir_valor(campo, valor, perfil)))
            except ValorInvalido as erro:
                recusados.append(f"{campo.rotulo or campo.id}: {erro}")
        if recusados:
            raise self._veja("não escrevi nada. " + "; ".join(recusados), tela, vista)
        self.avisar("Preenchendo " + ", ".join(i.campo.rotulo or i.campo.id for i in itens))
        if itens and itens[0].campo.caixa:
            c = itens[0].campo.caixa
            self.quadro.pulso(c.x + c.largura / 2, c.meio)
        self._conferir_destino(self._janela(tela.janela), tela, "\n".join(i.valor for i in itens))
        if tela.pagina or not perfil.nome and self._so_digitando(tela, itens):
            # Site só percebe a mudança quando alguém digita. Escrever direto mostraria o texto sem valer.
            erros = self._na_mao(tela, [i for i in itens if not iguais(i.valor, i.campo.valor, i.tipo)])
            itens = [replace(i, valor=self.escolhidas.get(i.campo.id, i.valor)) for i in itens]
            depois, resultados = self._como_ficou(tela, itens, erros)
            faltam = [i for i, r in zip(itens, resultados, strict=True) if not r.ok and i.campo.id not in erros]
            if tela.pagina:
                ficou = {i.campo.id: r.lido for i, r in zip(itens, resultados, strict=True)}
                faltam = [novo for i in faltam if (novo := _outra_vez(i, ficou[i.campo.id]))]
            if faltam and not self.parou():
                # O programa pode ter desfeito o primeiro campo ao fechar outra coisa. Uma pessoa escreveria de novo.
                de_novo = [(i, self._mesmo_campo(depois, i.campo)) for i in faltam]
                self._na_mao(depois, [replace(i, campo=c) for i, c in de_novo if c])
                depois, resultados = self._como_ficou(tela, itens, erros)
        else:
            depois, resultados = preencher(self.mao, tela, itens, perfil, lambda: self._reler(tela, itens))
        self.telas[janela] = depois
        if self.pedido:  # pelo aplicativo do Claude, o Piko não sabe o que a pessoa escreveu
            antes = {c.rotulo: c.valor.strip() for c in tela.campos if c.rotulo and not c.travado}
            feito = self.lancamentos.setdefault(tela.janela, Lancamento(antes))
            for i in itens:
                feito.escritos.add(i.campo.rotulo)
                feito.palpites.pop(i.campo.rotulo, None)
                if self._palpite(i.campo.rotulo, i.valor):
                    feito.palpites[i.campo.rotulo] = i.valor
        faltou = set(self.pendentes.pop(tela.janela, (set(), False))[0])
        faltou -= {r.rotulo for r in resultados if r.ok}
        if faltou := faltou | {r.rotulo for r in resultados if not r.ok}:
            self.pendentes[tela.janela] = (faltou, False)
        eram, escritos = {c.rotulo: c.valor for c in tela.campos}, {i.campo.rotulo for i in itens}
        sozinhos = {c.rotulo: c.valor[:200] for c in depois.campos if c.rotulo and c.rotulo not in escritos and c.valor}
        sozinhos = {n: v for n, v in sozinhos.items() if n in eram and eram[n] != v}
        return {
            "campos": [{"nome": r.rotulo, "conferido": r.ok, "ficou": r.lido, "motivo": r.motivo} for r in resultados],
            "salvo": False,
            **({"o_programa_preencheu": sozinhos} if sozinhos else {}),
            **({"troquei": trocas} if trocas else {}),
        }

    def _como_ficou(self, tela: Tela, itens: list[Item], erros: dict[str, str]) -> tuple[Tela, list[Resultado]]:
        """Ocupado, o navegador demora a contar o que mudou: enquanto um campo diz o mesmo de antes, lê de novo."""
        limite = time.monotonic() + 1
        while True:
            depois = self._ler(tela.janela)
            resultados = conferir(tela, depois, itens, erros)
            atrasado = tela.pagina and any(
                not r.ok and i.campo.id not in erros and r.lido == i.campo.valor
                for i, r in zip(itens, resultados, strict=True)
            )
            if not atrasado or time.monotonic() > limite or self.parou():
                return depois, resultados
            time.sleep(0.15)

    def _reler(self, tela: Tela, itens: list[Item]) -> Tela:
        """Depois de escrever. Ler a “Salvar como” leva dois segundos: se nela só mudou o campo escrito, basta ele dizer
        com que texto ficou."""
        antes, campos = self.guardadas.get(tela.janela), [i.campo for i in itens]
        if antes and antes.tela is tela and direto.do_windows(tela.janela) and all(c.caixa for c in campos):
            time.sleep(0.1)  # para ele se desenhar
            ficou = {c.id: self._dito_pelo_campo(tela, c) for c in campos}
            if None not in ficou.values() and not self._mudou_desde(antes, tela.janela, [c.caixa for c in campos]):
                nova = replace(tela, campos=tuple(replace(c, valor=ficou.get(c.id, c.valor)) for c in tela.campos))
                self._guardar(tela.janela, nova, direto.foto(tela.janela))
                return nova
        return self._ler(tela.janela)

    @staticmethod
    def _dito_pelo_campo(tela: Tela, campo: Campo) -> str | None:
        c = campo.caixa
        return direto.escrito(tela.janela, c.x + c.largura / 2, c.meio) if c else None

    @staticmethod
    def _so_digitando(tela: Tela, itens: list[Item]) -> bool:
        """Programa antigo: só busca o cliente, calcula e guarda o valor quando alguém digita e sai do campo. Em Delphi,
        o que é escrito direto aparece no campo e some na hora de gravar."""
        if any(i.campo.origem in ("imagem", "") for i in itens if i.campo.tipo == "texto"):
            return True
        pontos = [(i.campo.caixa.x + i.campo.caixa.largura / 2, i.campo.caixa.meio) for i in itens if i.campo.caixa]
        do_delphi = [(e, t, d, b) for e, t, d, b, classe in classes(tela.janela) if DELPHI.match(classe)]
        return any(e <= x <= d and t <= y <= b for x, y in pontos for e, t, d, b in do_delphi)

    def _na_mao(self, tela: Tela, itens: list[Item]) -> dict[str, str]:
        """Um campo por vez, pelo foco e pelo teclado. Devolve o motivo dos que não deram certo."""
        erros: dict[str, str] = {}
        self.escolhidas.clear()
        if not itens:
            return erros
        j = self._preparar(self._janela(tela.janela))
        for item in itens:
            if self.parou():
                erros[item.campo.id] = "a pessoa mandou parar"
                continue
            campo = item.campo
            if tela.pagina:
                achar = lambda agora, c=campo: self._agora(agora, tela, c)  # noqa: E731
                campo = self._trazer(j, tela, campo, achar)
                if campo.tipo == "lista" and self._levar_ao_meio(j, campo):
                    campo = self._trazer(j, tela, campo, achar, saiu_de=campo.caixa)
            for ultima in (False, True):
                try:
                    self._na_mao_um(j, campo, item, tela.pagina)
                    break
                except ValorInvalido as erro:
                    erros[item.campo.id] = str(erro)
                    break
                except ErroMao as erro:
                    # A página pode ter se redesenhado. Entrar num campo não muda nada, então dá para repetir.
                    campo = None if ultima else self._mesmo_campo(self._ler(tela.janela), item.campo)
                    if not campo:
                        erros[item.campo.id] = str(erro)
                        break
            self.vez.terminei()
        return erros

    def _trazer(
        self,
        j: dict,
        lida: Tela,
        alvo: Campo | Botao,
        achar: Callable[[Tela], Campo | Botao | None],
        saiu_de: Caixa | None = None,
    ) -> Campo | Botao:
        """O campo ou o botão da página, à vista e no lugar em que está agora. Num formulário comprido a página rola, e
        tudo sai de onde foi lido. `achar` diz qual é ele numa leitura mais nova que `lida`. `saiu_de`: onde ele estava,
        se já se pediu para a página rolar."""
        tela, antes, rolou, parado = self.telas.get(self._apelido(j["id"]), lida), None, False, 0
        for vez in range(20):
            alvo = achar(tela) or alvo
            if not alvo.caixa:
                break
            parado = parado + 1 if alvo.caixa == antes else 0
            if self._a_vista(tela, alvo):
                if rolou or saiu_de:  # muito site rola aos poucos, e só dá para clicar depois de a página parar
                    time.sleep(0.05)
                centro = alvo.caixa.x + alvo.caixa.largura / 2, alvo.caixa.meio
                vai_andar = alvo.caixa == saiu_de and vez < 6  # ocupado, o navegador demora a começar
                if not vai_andar and (parado or direto.esta_la(j["id"], *centro, self._cantos(alvo.caixa))):
                    break
            elif not rolou:
                rolou = self.mao.mostrar(alvo.ref)
                if not rolou and parado:  # não é por ela ter andado depois da leitura
                    break
            elif parado > 5:
                break
            antes = alvo.caixa
            time.sleep(0.05)
            tela = self._ler(j["id"])
        return alvo

    def _levar_ao_meio(self, j: dict, lista: Campo) -> bool:
        """A lista abre para baixo, e muita página tem no topo ou no rodapé uma barra que fica por cima do que rola.
        Perto da borda, mostra outro campo, dos que estão fora da vista: a página o põe no meio, e a lista vai junto.
        Falso se não precisa, ou se não há para onde ir."""
        tela, c = self.telas[self._apelido(j["id"])], lista.caixa
        a = tela.area
        if not a or not c or _no_meio(a, c.meio):
            return False
        fora = [i for i in (*tela.campos, *tela.botoes) if i.caixa and not self._a_vista(tela, i)]
        iria = lambda i: c.meio - i.caixa.meio + a.meio  # noqa: E731
        juntos = [i for i in fora if _no_meio(a, iria(i))]
        longe = [i for i in fora if not a.y - c.altura < iria(i) < a.base + c.altura]  # a lista sai, e é só mostrar
        if not (outro := next(iter(juntos + longe), None)) or not self.mao.mostrar(outro.ref):
            return False
        time.sleep(0.05)
        self._ler(j["id"])
        return True

    def _tapado(self, j: dict, tela: Tela, x: float, y: float, caixa: Caixa | None, *nomes: str) -> str:
        """O nome do outro botão que está nesse ponto da página, por cima do que se quer. O clique do mouse cairia nele:
        no “Cancelar” do rodapé, por exemplo."""
        if not tela.pagina or caixa and direto.esta_la(j["id"], x, y, self._cantos(caixa)):
            return ""
        ali = direto.nomes_no_ponto(j["id"], x, y)
        return "" if {normalizar(n) for n in ali} & {normalizar(n) for n in nomes} else next(iter(ali), "")

    @staticmethod
    def _a_vista(tela: Tela, alvo: Campo | Botao) -> bool:
        a, c = tela.area, alvo.caixa
        return bool(c) and not alvo.fora and (not a or a.y < c.meio < a.base)

    @staticmethod
    def _cantos(c: Caixa) -> tuple[float, float, float, float]:
        return c.x, c.y, c.largura, c.altura

    def _agora(self, tela: Tela, lida: Tela, campo: Campo) -> Campo | None:
        """O mesmo campo, numa leitura mais nova. Se os campos são os mesmos, vale o lugar dele na lista."""
        if [(c.tipo, c.rotulo) for c in tela.campos] == [(c.tipo, c.rotulo) for c in lida.campos]:
            return next((c for c in tela.campos if c.id == campo.id), None)
        return self._mesmo_campo(tela, campo)

    def _na_mao_um(self, j: dict, campo: Campo, item: Item, pagina: bool) -> None:
        if campo.tipo in ("marcar", "opcao"):
            if campo.valor != item.valor and not (pagina and self._marcar_na_pagina(j, campo)):
                self.mao.clicar(campo.ref)
            return
        if campo.tipo == "lista" and not pagina:
            try:
                self.mao.escolher(campo.ref, item.valor)
            except ErroMao:
                # Com o foco na lista fechada, digitar o nome já escolhe. Sem Enter, que gravaria a tela.
                self._focar_campo(j, campo, pagina)
                digitar(item.valor, j["pid"])
                time.sleep(0.2)
            return
        if campo.tipo == "lista" and self._escolher_na_lista(j, campo, item):
            return
        self._teclar(j, campo, item.valor, "" if pagina else "tab")

    @staticmethod
    def _marcar_na_pagina(j: dict, campo: Campo) -> bool:
        """Falso se nada foi mandado. Se foi e a página não respondeu, quem diz como ficou é a leitura de depois."""
        c = campo.caixa
        try:
            return bool(c) and direto.acionar(j["id"], c.x + c.largura / 2, c.meio, campo.rotulo)
        except direto.SemResposta:
            return True

    def _focar_campo(self, j: dict, campo: Campo, pagina: bool) -> None:
        """Põe o cursor no campo. Num site, o agent-desktop leva mais de meio segundo nisso."""
        c = campo.caixa
        onde = (j["id"], c.x + c.largura / 2, c.meio) if pagina and c else None
        if not onde or not direto.focar(*onde, campo.rotulo, self._cantos(c)):
            self.mao.focar(campo.ref)

    def _escolher_na_lista(self, j: dict, campo: Campo, item: Item) -> bool:
        """Lista que o próprio site desenha: só vale a opção clicada. O texto escrito na caixa fica lá, parece certo, e
        o site joga fora. Aconteceu num ERP de verdade. Falso quando ela não abre: aí é um campo que só sugere."""
        abertas = self._abrir_lista(j, campo)
        if not abertas:
            return False
        opcao = _a_opcao(item.valor, abertas)
        if not opcao:  # lista comprida só mostra o resto, ou só busca no sistema, depois que alguém escreve nela
            self._escrever_na_lista(j, item.valor)
            limite = time.monotonic() + PACIENCIA
            while not opcao and time.monotonic() < limite:
                time.sleep(0.25)
                opcao = _a_opcao(item.valor, self._ler(j["id"]).abertas)
        if not opcao:
            for tecla in ("escape", "tab"):  # a caixa volta para o que já estava escolhido
                self.mao.teclas(tecla, j["id"], trazer=False)
            nomes, resto = [o.rotulo for o in abertas[:MAX_OPCOES]], len(abertas) - MAX_OPCOES
            mais = f" e mais {resto}" if resto > 0 else ""
            raise ValorInvalido(f"“{item.valor}” não está na lista: {', '.join(nomes)}{mais}")
        self._clicar_na_opcao(j, opcao)
        limite = time.monotonic() + 1.5
        while self._ler(j["id"]).abertas and time.monotonic() < limite:
            time.sleep(0.15)
        self.escolhidas[item.campo.id] = opcao.rotulo
        return True

    def _escrever_na_lista(self, j: dict, texto: str) -> None:
        """Num site, no lugar do que já estava escolhido nela."""
        if self.telas[self._apelido(j["id"])].pagina:
            self.mao.teclas("ctrl+a", j["id"], trazer=False)
        digitar(texto, j["pid"])

    def _clicar_na_opcao(self, j: dict, opcao: Botao) -> None:
        """Com o mouse, como a pessoa: pela acessibilidade, o cursor sai da caixa, e a lista fecha sem escolher."""
        if not opcao.caixa:  # está mais para baixo. Escrever o nome filtra a lista, ou a leva até lá
            self._escrever_na_lista(j, opcao.rotulo)
            limite = time.monotonic() + PACIENCIA
            while not opcao.caixa and time.monotonic() < limite:
                time.sleep(0.2)
                opcao = next((o for o in self._ler(j["id"]).abertas if o.rotulo == opcao.rotulo), opcao)
        for _ in range(3):
            if not opcao.caixa:
                break
            x, y = opcao.caixa.x + min(opcao.caixa.largura / 2, 60), opcao.caixa.meio
            tela = self.telas[self._apelido(j["id"])]
            livre = not tela.pagina or self._a_vista(tela, opcao)
            tapado = self._tapado(j, tela, x, y, opcao.caixa, opcao.rotulo)  # antes, para a página já ter respondido
            ali = opcao_no_ponto(x, y)
            if normalizar(ali) == normalizar(opcao.rotulo) or not ali and livre and not tapado:
                self._clique(j, x, y)
                return
            if not livre:
                self.mao.mostrar(opcao.ref)
            time.sleep(0.25)  # a página andou depois da leitura, e ali já está outra opção
            opcao = next((o for o in self._ler(j["id"]).abertas if o.rotulo == opcao.rotulo), opcao)
        self.mao.clicar(opcao.ref)

    def _abrir_lista(self, j: dict, campo: Campo) -> tuple[Botao, ...]:
        """Abre com um clique na caixa, como a pessoa. Se ela não estiver à vista, sem nada por cima, pelo teclado."""
        tela = self._ler_se_mudou(j["id"])
        antes = set() if campo.aberto else {o.ref for o in tela.abertas}

        def novas() -> tuple[Botao, ...]:
            return tuple(o for o in self._ler(j["id"]).abertas if o.ref not in antes)

        if campo.aberto and tela.abertas:
            return tela.abertas
        ponto = (campo.caixa.x + min(campo.caixa.largura / 2, 60), campo.caixa.meio) if campo.caixa else ()
        livre = self._a_vista(tela, campo) and not self._tapado(j, tela, *ponto, campo.caixa, campo.rotulo, campo.valor)
        for jeito in ("clique", "teclado") if livre else ("teclado",):
            if jeito == "clique":
                self._clique(j, *ponto)
            else:
                self._focar_campo(j, campo, tela.pagina)
                self.mao.teclas("down", j["id"], trazer=False)
            limite = time.monotonic() + 1.5
            while time.monotonic() < limite:
                time.sleep(0.15)
                if achadas := novas():
                    return achadas
        return ()

    def _teclar(self, j: dict, campo: Campo, valor: str, sair: str) -> None:
        """Como uma pessoa: entra no campo, troca o que há nele digitando e sai. É ao sair do campo que o programa
        instalado busca o cliente e calcula. Num site, sair fica com quem chamou."""
        if campo.pedacos:
            self._por_data(j, campo, do_calendario(valor, campo.guarda))
        else:
            self._focar_campo(j, campo, pagina=not sair)
            for seleciona in ("home", "shift+end") if sair else ("ctrl+a",):  # campo antigo não conhece Ctrl+A
                self.mao.teclas(seleciona, j["id"], trazer=False)
            if not valor:
                self.mao.teclas("delete", j["id"], trazer=False)
            else:
                digitar(valor, j["pid"])
                if not sair and (c := campo.caixa):
                    direto.chegou(j["id"], c.x + c.largura / 2, c.meio, valor, campo.valor)
        if sair:
            self.mao.teclas(sair, j["id"], trazer=False)

    def _por_data(self, j: dict, campo: Campo, valor: str) -> None:
        """Na data e na hora do próprio navegador, cada pedaço recebe o número dele. Escrito de uma vez, o texto
        abriria o calendário no espaço antes da hora e, num navegador em inglês, trocaria o dia pelo mês."""
        for i in range(len(campo.pedacos)):
            pedaco, dito = em_pedacos(valor, campo.pedacos)[i]
            if pedaco.valor == dito:
                continue
            if not self.mao.focar_ja(pedaco.ref):  # o cursor no pedaço de antes pode ter feito a página rolar
                campo = self._mesmo_campo(self._ler(j["id"]), campo) or campo
                pedaco, _ = em_pedacos(valor, campo.pedacos)[i]
                self.mao.focar(pedaco.ref)
            if dito:  # de “00” e de “pm”, basta a primeira
                digitar(dito[0] if dito == "00" or dito.isalpha() else dito, j["pid"])
            else:
                self.mao.teclas("delete", j["id"], trazer=False)
            self.mao.chegou(pedaco.ref, dito)

    @staticmethod
    def _mesmo_campo(tela: Tela, campo: Campo) -> Campo | None:
        achados = [c for c in tela.campos if c.tipo == campo.tipo and normalizar(c.rotulo) == normalizar(campo.rotulo)]
        return achados[0] if campo.rotulo and len(achados) == 1 else None

    def _tela_para(self, janela: str, campos: list[str]) -> Tela:
        """Quem é chamado pelo nome não se confunde com outro, mesmo que a IA não tenha lido a tela. Já c3 é só um
        lugar numa lista: tem de ser a que ela viu."""
        if not campos or any(re.fullmatch(r"[cC]\d+", c) for c in campos):
            return self._tela_atual(janela)

        def tem(tela: Tela) -> bool:
            nomes = [normalizar(c.rotulo) for c in tela.campos if not c.travado]
            return all(nomes.count(normalizar(c)) == 1 for c in campos)

        return self._ler_ate(self._janela(self._real(janela)), tem)

    def _tela_atual(self, janela: str) -> Tela:
        """Confere antes de agir: o campo c3 de agora tem de ser o mesmo c3 que a IA viu."""
        real = self._real(janela)
        vista = self.telas.get(janela)
        atual = self._ler_se_mudou(real)
        if not vista:
            raise self._veja("não mexi: você ainda não tinha lido esta tela", atual)
        if [(c.tipo, c.rotulo) for c in atual.campos] != [(c.tipo, c.rotulo) for c in vista.campos]:
            raise self._veja("não mexi: a tela mudou desde a última leitura", atual, vista)
        return atual

    def _veja(self, motivo: str, tela: Tela, vista: Tela | None = None) -> NaoDeu:
        """O erro já leva a tela de agora, porque a IA ia gastar uma volta só para pedir. A não ser que ela seja igual à
        última que a IA viu."""
        if vista and _conteudo(vista) == _conteudo(tela):
            return NaoDeu(motivo)
        lida = self._contar_sem_pedir(self._janela(tela.janela), tela)
        return ComATela(f"{motivo}. A tela vai aqui como está agora", {"tela": lida})

    def _pedir_para_gravar(self, j: dict, titulo: str, fiz: str, meio: bool = False) -> None:
        """O cartão de quem grava por tecla ou por um ponto da tela, com as mesmas conferências do botão com nome."""
        if j["id"] in self.lancamentos:
            self._autorizar_gravar(j, self._ler(j["id"]), titulo, fiz, meio)
        elif not self.autorizar(titulo, self._resumo(j["id"])):
            raise NaoDeu("a pessoa não autorizou. Não tente de novo sem ela pedir")

    def _autorizar_gravar(self, j: dict, tela: Tela, titulo: str, fiz: str, meio: bool = False) -> Tela:
        """Confere o lançamento e mostra o cartão. Devolve a tela como a pessoa aprovou."""
        faltou, releu = self.pendentes.get(j["id"], (set(), True))
        nomes = ", ".join(sorted(n or "campo sem nome" for n in faltou))
        if not releu:
            raise NaoDeu(f"não {fiz}: não confirmei {nomes}. Leia a tela e corrija antes")
        ressalvas = self._conferir_lancamento(j["id"], tela, fiz, faltou, meio)
        # O que aparece no cartão vem da tela agora, não do que a IA contou.
        resumo = ([("Não confirmei", nomes)] if faltou else []) + self._resumo(j["id"], tela) + ressalvas
        decisao = self.autorizar(titulo, resumo, "corrigir" if j["id"] in self.lancamentos else "")
        while decisao == "sempre":  # “Corrigir e ensinar”
            for licao in self.corrigir_na_tela(j, tela):
                self.avisar(f"Aprendi. {licao.descrever()}")
            tela = self._ler(j["id"])
            decisao = self.autorizar(titulo, self._resumo(j["id"], tela), "corrigir")
        if not decisao:
            raise NaoDeu("a pessoa não autorizou. Não tente de novo sem ela pedir")
        nova = self._depois_do_cartao(j["id"])
        if [(c.rotulo, c.valor) for c in nova.campos] != [(c.rotulo, c.valor) for c in tela.campos]:
            raise NaoDeu(f"os campos mudaram depois da autorização, então não {fiz}. Leia a tela")
        return nova

    def _depois_do_cartao(self, id_: str) -> Tela:
        """A tela relida, para o clique não gravar o que ela não aprovou. Só numa janela de pergunta do Windows, em que
        está tudo à vista, basta a foto ser a mesma e cada campo dizer que tem o mesmo texto."""
        if not direto.do_windows(id_):
            return self._ler(id_)
        mesmo = lambda c, tela: self._dito_pelo_campo(tela, c) in (None, c.valor)  # noqa: E731
        return self._ler_se_mudou(id_, lambda tela: all(mesmo(c, tela) for c in tela.campos if c.tipo == "texto"))

    def _conferir_lancamento(
        self, id_: str, tela: Tela, fiz: str, faltou: set[str], meio: bool = False
    ) -> list[tuple[str, str]]:
        """Antes de gravar: a IA esqueceu, chutou ou aproveitou alguma coisa? Na primeira vez, ela tem de perguntar.

        Se insistir, a pessoa decide, com a ressalva escrita no cartão. `meio`: a tecla pode só passar para o campo
        seguinte, e campo vazio ainda não quer dizer nada.
        """
        feito = self.lancamentos.get(id_)
        if not feito:
            return []
        agora = {c.rotulo: c.valor.strip() for c in tela.campos if c.rotulo and not c.travado}
        vazios = [] if meio else [n for n, v in agora.items() if not v]
        estranhos = [] if feito.ensinado else vazios
        faz_falta = [n for n in estranhos if IMPORTANTE.search(normalizar(n)) and n not in faltou]
        em_branco = [n for n in estranhos if n in faz_falta or AVISAR.search(normalizar(n))]
        em_branco += [n for n in vazios if n in feito.apagados and n not in em_branco]
        esquecidos = [] if meio else self._esquecidos(tela, feito)
        if esquecidos and not feito.cobrada:
            feito.cobrada = True
            raise NaoDeu(
                f"não {fiz}: a pessoa falou de {', '.join(esquecidos)}, e isso ficou sem preencher. Preencha antes, ou "
                "pergunte se ela quis dizer outra coisa. Não grave sem isso calado"
            )
        em_branco = [n for n in em_branco if n not in esquecidos]
        palpites = [f"{n} {v}" for n, v in feito.palpites.items() if agora.get(n)]
        sobras = []
        if not CORRIGIR.search(normalizar(self.pedido)):  # para corrigir um cadastro, o resto fica como estava
            sobras = [
                f"{n} {v}"
                for n, v in feito.antes.items()
                if v and agora.get(n) == v and n not in feito.escritos and not self._falou_de(v)
                if IMPORTANTE.search(normalizar(n))
            ]
        motivos = [f"a pessoa não disse {', '.join(palpites)}, nem estava numa tela"] if palpites else []
        motivos += [f"ficou vazio {', '.join(faz_falta)}"] if faz_falta else []
        motivos += [f"já estava na tela, de antes do pedido, {', '.join(sobras)}"] if sobras else []
        if motivos and not feito.avisada:
            feito.avisada = True
            self.falta_perguntar = _pergunta(feito.palpites, faz_falta, sobras)
            raise NaoDeu(
                f"não {fiz}: {'; '.join(motivos)}. Se ela não disse, ou se a opção que ela pediu não existe, pergunte "
                "a ela. Só repita se tiver certeza de que é para ficar assim"
            )
        self.falta_perguntar = ""
        ressalvas = (
            ("Você falou, e ficou de fora", esquecidos),
            ("Você não disse", palpites),
            ("Em branco", em_branco),
            ("Já estava na tela", sobras),
        )
        return [(titulo, ", ".join(itens)) for titulo, itens in ressalvas if itens]

    def _esquecidos(self, tela: Tela, feito: Lancamento) -> list[str]:
        """O que a pessoa pediu pelo nome e a tela tem, mas ninguém preencheu: “baixa o título 7755, com juros”.

        Nome que faz parte do título não conta: em “lança um pedido”, o campo Pedido é o número que o programa dá."""
        titulo = f"{tela.titulo} {tela.dentro}"
        return [
            c.rotulo
            for c in tela.campos
            if c.valor.strip() in ("", "não") and not c.travado and c.rotulo not in feito.escritos
            if len(normalizar(c.rotulo)) > 3 and contem(c.rotulo, self.pedido) and not contem(c.rotulo, titulo)
        ]

    @staticmethod
    def _colunas_da_tabela(tela: Tela, quantas: int) -> list[str]:
        """Os títulos das colunas em que os valores vão cair, a partir do cursor. Vazio quando a tela não diz."""
        nome = re.sub(r"\s*(?:\b(?:row|linha)\b)?\s*\d*\s*$", "", tela.foco[1] if tela.foco else "", flags=re.I)
        titulos = [normalizar(c) for c in tela.colunas]
        if normalizar(nome) in titulos:
            onde = titulos.index(normalizar(nome))
            return list(tela.colunas[onde : onde + quantas])
        return [nome] if nome and celula_do_cursor(tela) else []

    def _conferir_colunas(self, tela: Tela, linhas: list) -> None:
        """A IA já mandou “50, Água 20L” numa tabela que começa pelo produto, e o pedido foi gravado trocado."""
        colunas, trocadas = self._colunas_da_tabela(tela, len(linhas[0])), []
        numero = [all(re.fullmatch(r"[\d.,\s]+", str(linha[i])) for linha in linhas) for i in range(len(linhas[0]))]
        for titulo, e_numero, valor in zip(colunas, numero, linhas[0], strict=False):
            nome = normalizar(titulo)
            produto = QUEM_OU_O_QUE.search(nome) and not CODIGO.search(nome)
            if produto and e_numero and not all(numero) or NUMERICO.search(nome) and not numeros(str(valor)):
                trocadas.append(f"{titulo} receberia {valor}")
        if trocadas and self.insistiu != (igual := json.dumps(linhas)):
            self.insistiu = igual
            raise NaoDeu(
                f"não digitei nada: os valores não combinam com as colunas ({', '.join(trocadas)}). Na tela, a ordem é "
                f"{', '.join(colunas)}. Mande cada linha nessa ordem. Só repita igual se for isso mesmo"
            )

    def _palpite(self, campo: str, valor: str) -> bool:
        """Ninguém disse isso, nem estava escrito em algum lugar que a IA leu?"""
        nome, dito = normalizar(campo), normalizar(self.falado)
        if NUMERICO.search(nome):
            tamanhos = {n for m in TAMANHO.finditer(dito) for n in numeros(m[1])} - numeros(TAMANHO.sub(" ", dito))
            return bool(numeros(valor) - (self.conhecidos - tamanhos) - {0.0})
        if not QUEM_OU_O_QUE.search(nome):
            return False
        palavras = _nomes_em(valor) - LIGAM
        if not palavras:  # um código
            return bool(numeros(valor) - self.conhecidos)
        tamanho, pedido = (_medidas(t) for t in (normalizar(valor), dito))
        if tamanho and pedido:  # “de vinte litros” escolhe a Água 20L, e não a de 500ml
            return not tamanho & pedido
        return not any(_parecidas(p, q) for p in palavras for q in {*dito.split(), *self.palavras_lidas})

    def _falou_de(self, valor: str) -> bool:
        """A pessoa citou isso, com alguma palavra ou número igual?"""
        palavras = {p for p in normalizar(valor).split() if len(p) > 2 and not p.isdigit()}
        return bool(palavras & set(normalizar(self.falado).split()) or numeros(valor) & numeros(self.falado))

    def _clicar(self, janela: str, botao: str, so_abre: bool = False, pede: bool = False) -> dict:
        j, vista = self._janela(self._real(janela)), self.telas.get(janela)
        self._nada_por_cima(j["id"])
        tela = self._ler_com(j, botao)
        # O que a pessoa mostrou com esse nome vale mais do que um botão que por acaso se chama assim.
        ensinado = self._achar_ensinado(j, tela, botao, exato=True)
        alvo = None if ensinado else tela.botao(botao)
        if not alvo and (ensinado := ensinado or self._achar_ensinado(j, tela, botao)):
            passo, alvo = ensinado
            if passo.lugar:
                return self._clicar_no_lugar(j, passo, botao)
        if isinstance(alvo, Botao) and alvo.guardado:  # como a pessoa: abre o menu, e depois escolhe nele
            self._clicar(janela, alvo.menu, so_abre=True)
            tela = self._ler(j["id"])
            alvo = tela.botao(botao)
            if not alvo or alvo.guardado:
                raise NaoDeu(f"“{botao}” fica dentro de um menu que não abriu. Leia a tela de novo")
        iguais = sum(normalizar(b.rotulo) == normalizar(botao) for b in tela.botoes)
        # A caixa, e não o nome escrito ao lado dela, que às vezes também aceita clique e não faz nada.
        so_o_nome = isinstance(alvo, Botao) and alvo.papel == "clicavel" or not alvo and not iguais
        if so_o_nome and (campo := tela.campo_a_vista(botao)):
            return self._clicar_no_escrito(j, tela, campo, botao, pede)
        if not alvo and not iguais and (escrito := self._onde_esta_escrito(j, tela, botao)):
            return self._clicar_no_escrito(j, tela, escrito, botao, pede)
        if not alvo and TECLA.fullmatch(botao.strip().lower()):
            raise NaoDeu(f"“{botao}” é uma tecla, e não um botão. Use apertar_teclas")
        if not isinstance(alvo, Botao) or alvo.travado:
            motivo = f"não há um único botão ativo chamado “{botao}”"
            if iguais > 1:
                raise NaoDeu(f"{motivo}: há {iguais} iguais. Use olhar e clicar_em, ou pedir_para_mostrar")
            raise self._veja(f"{motivo}. Procure o nome certo na leitura, ou use pedir_para_mostrar", tela, vista)
        agora = tela
        if (pede or self._grava(alvo.rotulo)) and not so_abre:
            titulo = f"Clicar em “{alvo.rotulo}” em {tela.titulo}?"
            agora = self._autorizar_gravar(j, tela, titulo, f"cliquei em {alvo.rotulo}")
            alvo = agora.botao(alvo.rotulo)
            if not alvo:
                raise NaoDeu("o botão sumiu antes do clique")
        elif normalizar(alvo.rotulo) not in LIVRES:
            self._licenca(j)
        if agora.pagina and alvo in agora.botoes and not self._a_vista(agora, alvo):
            alvo = self._trazer(j, agora, alvo, lambda lida: lida.botao(alvo.rotulo))
        if alvo.caixa:
            self.quadro.pulso(alvo.caixa.x + alvo.caixa.largura / 2, alvo.caixa.meio)
        if self.devagar:
            time.sleep(0.6)
        ids = {k["id"] for k in self.mao.janelas()}
        aviso = {} if self._apertar(j, tela, alvo) else {"aviso": DEMOROU}
        self.vez.terminei()
        if self._grava(alvo.rotulo):
            self.pendentes.pop(j["id"], None)
        saida = self._depois(janela, set(tela.textos), ids, tela, clicou=True, botao=alvo.rotulo)
        if saida.get("aviso") == NADA_MUDOU:
            self.sem_efeito.add((j["id"], alvo.rotulo))
        return {**saida, **aviso}

    def _ler_com(self, j: dict, nome: str) -> Tela:
        """A tela que tem esse botão, campo ou texto."""

        def tem(tela: Tela) -> bool:
            if any(normalizar(b.rotulo) == normalizar(nome) for b in (*tela.botoes, *tela.abas, *tela.abertas)):
                return True
            return bool(tela.campo_a_vista(nome) or tela.onde_esta_escrito(nome) or self._achar_ensinado(j, tela, nome))

        return self._ler_ate(j, tem)

    def _ler_ate(self, j: dict, tem: Callable[[Tela], bool]) -> Tela:
        """Logo depois de uma ação, o que falta na página ainda pode estar chegando. Fora disso, não espera."""
        limite = self.agiu_em.get(j["id"], 0.0) + CHEGANDO
        while not tem(tela := self._ler_se_mudou(j["id"], tem)) and tela.pagina and time.monotonic() < limite:
            time.sleep(0.25)
        return tela

    def _apertar(self, j: dict, tela: Tela, alvo: Botao) -> bool:
        """Clica no botão, de preferência sem usar o mouse nem trazer a janela para a frente: a pessoa pode estar em
        outra. Se da outra vez isso não mudou nada, vai o mouse. Falso se o programa demorou a responder."""
        if alvo.papel == "option":
            self.vez.esperar()
            self._clicar_na_opcao(j, alvo)
            return True
        centro = self._centro(j, alvo)
        tapado = lambda: self._tapado(j, tela, *centro, alvo.caixa, alvo.rotulo)  # noqa: E731
        try:
            if centro and (j["id"], alvo.rotulo) in self.sem_efeito and not tapado():
                with contextlib.suppress(Coberto):  # se algo tapa o botão, vai por acessibilidade
                    self._clique_no_botao(j, *centro)
                    return True
            elif centro and tela.pagina and direto.acionar(j["id"], *centro, alvo.rotulo):
                return True
            elif centro and not tela.pagina and NO_WINDOWS:
                # Por acessibilidade, um botão que abre “Tem certeza?” trava o clique até a pergunta fechar, e a tela
                # inteira demora a responder.
                if j.get("is_focused"):
                    self.vez.esperar()
                if direto.apertar(j["id"], *centro, alvo.rotulo):
                    return True
                with contextlib.suppress(Coberto):
                    self._clique_no_botao(j, *centro)
                    return True
            self.mao.clicar(alvo.ref)
        except direto.SemResposta:
            return False
        except ErroMao as erro:
            if erro.codigo == "TIMEOUT":
                return False
            if not erro.pode_repetir or not centro or tapado():
                raise
            self._clique_no_botao(j, *centro)  # nada tinha sido enviado, então pode repetir
        return True

    def _clicar_no_escrito(self, j: dict, tela: Tela, onde: Caixa, nome: str, pede: bool) -> dict:
        """Botão que é só desenho: o texto foi lido da imagem, e o clique vai pelo mouse."""
        x, y = onde.x + onde.largura / 2, onde.meio
        self._preparar(j)
        self.quadro.pulso(x, y)
        if pede or self._grava(nome):
            self._pedir_para_gravar(j, f"Clicar em “{nome}” em {tela.titulo}?", f"cliquei em {nome}")
            self.mao.trazer_para_frente(j["id"])
        if outro := self._tapado(j, tela, x, y, onde, nome):
            raise NaoDeu(f"“{nome}” está embaixo de “{outro}”, que fica por cima da página. Use rolar e clique de novo")
        antes = {k["id"] for k in self.mao.janelas()}
        self._clique(j, x, y)
        self.vez.terminei()
        return self._depois(self._apelido(j["id"]), set(tela.textos), antes, tela, clicou=True)

    @staticmethod
    def _centro(j: dict, alvo: Botao) -> tuple[float, float] | None:
        """O meio do botão, se ele estiver mesmo dentro da janela."""
        c, b = alvo.caixa, j.get("bounds")
        if not c or not b:
            return None
        x, y = c.x + c.largura / 2, c.meio
        dentro = b["x"] < x < b["x"] + b["width"] and b["y"] < y < b["y"] + b["height"]
        return (x, y) if dentro else None

    def _clique_no_botao(self, j: dict, x: float, y: float) -> None:
        self.vez.esperar()
        self.mao.trazer_para_frente(j["id"])
        time.sleep(0.05)
        self._clique(j, x, y)

    def _apertar_teclas(self, janela: str, teclas: str) -> dict:
        j, tela = self._com_o_cursor(janela)
        teclas = teclas.lower().replace(" ", "")
        if teclas not in TECLAS_LIVRES:
            if self._basta_a_licenca(j, tela, teclas):
                self._licenca(j)
            else:
                titulo = f"Apertar {teclas} em {tela.titulo}?"
                self._pedir_para_gravar(j, titulo, f"apertei {teclas}", meio=teclas == "enter")
        self.vez.esperar()
        ids = {k["id"] for k in self.mao.janelas()}
        self.mao.teclas(teclas, j["id"])
        self.vez.terminei()
        return self._depois(janela, set(tela.textos), ids, tela, clicou=teclas == "enter")

    def _basta_a_licenca(self, j: dict, tela: Tela, teclas: str) -> bool:
        """Teclas de efeito conhecido. O que pode gravar, enviar ou executar pede cartão próprio."""
        programa = self._programa(j)
        if teclas not in TECLAS_COM_LICENCA or self._de_comando(j):
            return False
        if teclas in TECLAS_F:
            return tela.pagina or programa == "excel"
        if teclas == "space":  # num botão, espaço é um clique
            return bool(tela.foco) and not self._num_botao(tela)
        return True

    def _depois(
        self,
        janela: str,
        antes: set[str],
        ids: set[str],
        tela_antes: Tela | None = None,
        clicou: bool = False,
        botao: str = "",
    ) -> dict:
        """O que mudou na tela, para a IA não precisar pedir outra leitura.

        `clicou`: espera a tela responder e parar de mudar. Um site leva um instante, e quem lê cedo demais vê a tela
        de antes: a IA escolheria o próximo clique pelo que já não está lá. `botao`: o que foi clicado."""
        real, agora = self._real(janela), time.monotonic()
        self.agiu_em[real], limite = agora, agora + UM_INSTANTE + PACIENCIA
        desenha = bool(tela_antes and tela_antes.desenhados)
        parou = self._assentar(real, ids, limite if clicou and tela_antes else 0)
        abertas = self.mao.janelas()
        novas, ultima = self._novas(abertas, ids), tela_antes
        lida = self._ler_a_nova(janela, novas)
        if real not in {j["id"] for j in abertas}:
            return {"feito": True, "janela_fechou": True, "janelas_novas": novas, **lida}
        if lida and bloqueada(real):  # “Salvar como”, “Confirma?”: o que interessa agora está nela
            return {"feito": True, "janelas_novas": novas, **lida}
        try:
            tela = self._ler(real, desenha)
            for _ in range(5):
                if not clicou or not tela_antes or novas or time.monotonic() > limite or bloqueada(real):
                    break
                if parou and not _parada(tela_antes, tela, botao) and self._ainda_como_lida(real):
                    break
                if not parou and not _falta_mudar(tela_antes, ultima, tela, botao):
                    break
                parou = self._assentar(real, ids, limite)
                novas = self._novas(self.mao.janelas(), ids)
                lida, ultima = self._ler_a_nova(janela, novas), tela
                tela = self._ler_se_mudou(real, de_novo=desenha)
        except (NaoDeu, ErroMao) as erro:  # a ação já valeu. Dizer que deu erro faria a IA repetir
            if self._real(janela) not in {j["id"] for j in self.mao.janelas()}:
                return {"feito": True, "janela_fechou": True, "janelas_novas": novas, **lida}
            aviso = str(erro) if isinstance(erro, Ocupado) else "não consegui reler a janela. Leia antes de seguir"
            return {"feito": True, "janelas_novas": novas, **lida, "aviso": aviso}
        if not novas and bloqueada(self._real(janela)):  # o “Confirma?” abriu enquanto eu lia
            novas = self._novas(self.mao.janelas(), ids)
            lida = self._ler_a_nova(janela, novas)
        saida = {
            "feito": True,
            "conteudo_da_tela": {"textos_novos": _caber([t[:300] for t in tela.textos if t not in antes], 3000)},
            "janelas_novas": novas,
            **lida,
        }
        if tela_antes and _forma(tela) == _forma(tela_antes):
            valores = {c.id: c.valor for c in tela_antes.campos}
            saida["conteudo_da_tela"]["campos_alterados"] = [
                {"id": c.id, "nome": c.rotulo, "valor": c.valor[:200]}
                for c in tela.campos
                if c.valor != valores.get(c.id)
            ]
            if tela.abertas:
                saida["conteudo_da_tela"]["lista_aberta"] = _caber([o.rotulo[:80] for o in tela.abertas], 3000)
                saida["proximo"] = "clicar com o nome da opção"
        else:
            saida["tela"] = self._descrever(tela)
        if clicou and tela_antes and not novas and _parada(tela_antes, tela, botao):
            saida["aviso"] = NADA_MUDOU
        return saida

    def _assentar(self, id_: str, ids: set[str], limite: float) -> bool:
        """Espera a janela mudar e parar de mudar, por fotos: ler a página para saber disso levaria meio segundo a cada
        vez. Volta antes se ela fechar ou abrir outra. Verdadeiro se ela mudou e parou."""
        antes = self.guardadas.get(id_)
        if not antes or not limite:  # a leitura dela é rápida, ou não há o que esperar
            time.sleep(UM_INSTANTE)
            return False
        vista, desde, mudou_em = antes.imagem, 0.0, 0.0  # a última diferente, quando começou a mudar e a última vez
        while (agora := time.monotonic()) < limite and not self.parou():
            if mudou_em and agora - mudou_em >= CALMA:
                return True
            if desde and agora - desde >= SEM_PARAR:
                return False
            time.sleep(ENTRE_FOTOS)
            abertas = self.mao.janelas()
            if id_ not in {j["id"] for j in abertas} or self._novas(abertas, ids) or bloqueada(id_):
                return False
            if not (tirada := direto.foto(id_)):  # ocupada com o clique
                continue
            quanto = quanto_mudou(vista, tirada[0])
            if quanto and not desde:
                desde = mudou_em = time.monotonic()
            if quanto > 1:
                vista, mudou_em = tirada[0], time.monotonic()
        return False

    def _novas(self, abertas: list[dict], ids: set[str]) -> list[dict]:
        novas = [j for j in abertas if j["id"] not in ids and j.get("title") and not self._nossa(j)]
        return [{"id": self._apelido(j["id"]), "titulo": j["title"]} for j in novas]

    def _ler_a_nova(self, janela: str, novas: list[dict]) -> dict:
        """O programa abriu outra janela, como um “Confirma?” ou a tela pedida. A IA ia pedir para ler: já vai junto."""
        if len(novas) != 1:
            return {}
        try:
            j, dela, tras = self._janela(self._real(novas[0]["id"])), self.telas.get(janela), self._real(janela)
            if not self._abriu({"id": tras, "pid": self.donos.get(tras)}, j):
                return {}
            self._esperar_montar(j["id"])
            de_site = bool(dela and dela.pagina)
            tela = self._ler(j["id"], de_novo=True) if de_site else self._ler_quando_montar(j)
            if de_site and tela.pagina:  # só o que o navegador abre, como “Salvar como”. Outra página tem outro dono
                return {}
            return {"janela_nova": self._contar_sem_pedir(j, tela)}
        except (NaoDeu, ErroMao):
            return {}

    def _contar_sem_pedir(self, j: dict, tela: Tela) -> dict:
        """A tela que a IA ia gastar uma volta pedindo para ler."""
        lida = self._contar_tela(j, tela)
        # Um número que a IA inventou e o programa repete na pergunta continua sendo palpite dela.
        palpites = {n for feito in self.lancamentos.values() for v in feito.palpites.values() for n in numeros(v)}
        self.conhecidos |= numeros(json.dumps(lida, ensure_ascii=False)) - palpites
        return lida

    @staticmethod
    def _esperar_montar(id_: str) -> None:
        """A janela que acabou de abrir ainda está se desenhando. Lida cedo demais, faltariam os botões."""
        vista, desde = direto.foto(id_), time.monotonic()
        limite = desde + 2
        while vista is not None and time.monotonic() < limite and time.monotonic() - desde < 0.25:
            time.sleep(0.08)
            agora = direto.foto(id_)
            if not agora or not vista or quanto_mudou(vista[0], agora[0]) > 1:
                vista, desde = agora, time.monotonic()

    def _perguntar(self, texto: str) -> str:
        return "s" if self.autorizar(texto.replace("[s/N]", "").replace("[s/n, Enter pula]", "").strip(), []) else ""

    # --- Excel aberto ---

    def _demorado(self, nome: str, fazer: Callable[[Excel], dict], arquivo: str | None = None) -> dict:
        """O que pode levar minutos roda à parte, com o seu próprio Excel: a ligação com ele é de cada thread.

        `arquivo`: a planilha do cartão. Se a da frente já for outra, não mexe."""
        self._excel_livre()
        futuro: Future = Future()

        def rodar() -> None:
            try:
                planilha = self.excel()
                planilha.tentativas = 50  # meio minuto: ninguém está parado esperando
                if arquivo is not None and planilha.caminho() != arquivo:
                    raise NaoDeu("a planilha da frente mudou, e não mexi em nada. Volte para ela e tente de novo")
                futuro.set_result(fazer(planilha))
            except Exception as erro:
                futuro.set_exception(erro)

        self.no_excel = (nome, time.monotonic(), futuro)
        threading.Thread(target=rodar, daemon=True, name="excel").start()
        return self._andamento()

    def _excel_livre(self) -> None:
        if self.no_excel and not self.no_excel[2].done():
            raise NaoDeu(f"o Excel ainda está ocupado: {self.no_excel[0]}. Chame andamento")

    def _andamento(self) -> dict:
        if not self.no_excel:
            return {"situacao": "nada em andamento"}
        nome, comecou, futuro = self.no_excel
        prazo = time.monotonic() + PRAZO_DO_EXCEL
        while not futuro.done() and time.monotonic() < prazo and not self.parou():
            time.sleep(0.05)
        segundos = round(time.monotonic() - comecou)
        if not futuro.done():
            return {"situacao": "continua", "fazendo": nome, "ha_segundos": segundos, "agora": "andamento"}
        self.no_excel = None
        try:
            return {"situacao": "terminou", "fez": nome, **futuro.result(), "levou_segundos": segundos}
        except Exception as erro:
            if type(erro).__name__ != "com_error":
                raise
            dito = o_que_ele_disse(erro) or "pode haver uma janela aberta nele, ou o arquivo sumiu"
            raise NaoDeu(f"o Excel recusou {nome}: {dito}") from erro

    def _excel_atualizar(self, aba: str = "") -> dict:
        def fazer(planilha: Excel) -> dict:
            quantas = planilha.na_aba(aba).atualizar()
            if not quantas:
                raise NaoDeu("esta aba não tem tabela ligada a arquivo nem tabela dinâmica")
            return {"tabelas_atualizadas": quantas, "arquivo_salvo": False}

        return self._demorado(f"atualizar {aba or 'a aba aberta'}", fazer)

    def _excel_calculo(self, modo: str) -> dict:
        return self._demorado(f"cálculo {modo}", lambda planilha: planilha.calculo(modo) or {"calculo": modo})

    def _excel_salvar(self) -> dict:
        self._excel_livre()
        planilha = self.excel()
        caminho = planilha.arquivo()
        if not planilha.mudou():
            return {"salvo": caminho, "aviso": "já estava salvo: nada mudou desde a última vez"}
        copias = pasta_de_relatorios() / "Antes de salvar"
        sempre = Sempre(
            combinados.chave("salvar", caminho),
            f"salvo este arquivo sem perguntar, e guardo antes uma cópia dele em Documentos > Piko > {copias.name}",
            "" if _gravado_em(caminho) else "o arquivo não fica numa pasta, e não tenho como guardar uma cópia antes",
        )
        decisao = self.autorizar_na_rotina("Salvar a planilha por cima?", [("Arquivo", caminho)], sempre)
        if not decisao:
            raise NaoDeu("a pessoa não autorizou salvar")

        def fazer(planilha: Excel) -> dict:
            antes, saida = _gravado_em(caminho), {"salvo": caminho}
            if decisao == "sempre":
                try:
                    saida["copia_de_antes"] = str(combinados.guardar_copia(Path(caminho), copias))
                except OSError as erro:
                    raise NaoDeu(f"não consegui guardar a cópia de antes, e não salvei: {erro.strerror}") from erro
            if not planilha.salvar():
                raise NaoDeu("o Excel não confirmou o salvamento. Tente de novo quando ele estiver parado")
            prazo = time.monotonic() + PRAZO_DO_DISCO
            while antes and _gravado_em(caminho) == antes:
                if time.monotonic() > prazo:
                    raise NaoDeu("o Excel disse que salvou, mas o arquivo no disco ainda é o de antes. Confira")
                time.sleep(0.5)
            return saida

        return self._demorado("salvar a planilha", fazer, caminho)

    def _pode_trocar(
        self,
        planilha: Excel,
        celula: str,
        linhas: int,
        colunas: int,
        o_que: list[tuple[str, str]],
        sempre: Callable[[], Sempre] | None = None,
    ) -> None:
        """Se já há algo no lugar, quem decide é a pessoa."""
        ocupadas = planilha.ocupadas(celula, linhas, colunas)
        if not ocupadas:
            return
        titulo = f"Trocar {ocupadas} célula(s) que já têm conteúdo?"
        detalhes = [
            *o_que,
            ("Para", f"{planilha.folha.Name}, a partir de {celula}"),
            ("Tamanho", f"{linhas} linhas"),
            ("Atenção", "o Excel não desfaz isso"),
        ]
        pode = self.autorizar_na_rotina(titulo, detalhes, sempre()) if sempre else self.autorizar(titulo, detalhes)
        if not pode:
            raise NaoDeu("a pessoa não autorizou trocar o que já estava lá")

    @staticmethod
    def _fora_do_fim(planilha: Excel, celula: str, linhas: int, colunas: int) -> str:
        """Por que este lugar não é o fim da aba, que é onde uma rotina põe o que é novo. Vazio se for."""
        if not planilha.caminho():
            return "esta planilha ainda não foi salva"
        if not planilha.nada_abaixo(celula, linhas, colunas):
            return "há algo escrito abaixo desse lugar"
        return ""

    def _excel_copiar(self, aba: str, intervalo: str, para_aba: str, celula: str) -> dict:
        self._excel_livre()
        origem, destino = self.excel().na_aba(aba), self.excel().na_aba(para_aba)
        linhas, colunas = origem.tamanho(intervalo)
        celula = destino.no_fim(celula, colunas)
        # Pelo nome: se a pessoa trocar de aba enquanto o cartão está aberto, continua sendo esta.
        de, para, caminho = origem.folha.Name, destino.folha.Name, destino.caminho()

        def sempre() -> Sempre:
            fora = self._fora_do_fim(destino, celula, linhas, colunas)
            titulos = destino.titulos(celula, colunas)
            if linhas > LINHAS:
                fora = f"são mais de {LINHAS} linhas"
            elif not all(titulos) or origem.titulos(intervalo, colunas) != titulos:
                fora = fora or "os títulos das colunas não são os mesmos nas duas abas"
            vale = f"colo {de} no fim de {para} sem perguntar, neste arquivo e com os mesmos títulos"
            return Sempre(combinados.chave("colar", caminho, de, para, destino.letras(celula, colunas)), vale, fora)

        self._pode_trocar(destino, celula, linhas, colunas, [("De", f"{de}, {intervalo}")], sempre)

        def fazer(planilha: Excel) -> dict:
            onde = planilha.na_aba(de).copiar(intervalo, para, celula)
            return {"colado_em": onde, "linhas": linhas, "arquivo_salvo": False}

        return self._demorado(f"copiar para {para}", fazer, caminho)

    def _excel_trazer(self, planilha: str, aba: str, celula: str) -> dict:
        if planilha not in self.planilhas:
            raise NaoDeu("use ver_planilha antes")
        self._excel_livre()
        dados = self.planilhas[planilha]
        if len(dados.linhas) * len(dados.colunas) > MAX_COPIA:
            raise NaoDeu("o arquivo é grande demais para colar de uma vez")
        linhas = [[como_texto(linha.get(c)) for c in dados.colunas] for linha in dados.linhas]
        destino = self.excel().na_aba(aba)
        para, caminho, celula = destino.folha.Name, destino.caminho(), destino.no_fim(celula, len(dados.colunas))
        self._pode_trocar(destino, celula, len(linhas), len(dados.colunas), [("De", f"arquivo {planilha}")])

        def fazer(aberta: Excel) -> dict:
            onde = aberta.na_aba(para).acrescentar(celula, linhas)
            return {"colado_em": onde, "linhas": len(linhas), "arquivo_salvo": False} | _recusadas(aberta)

        return self._demorado(f"colar o arquivo em {para}", fazer, caminho)

    def _excel_apagar_linhas(self, aba: str, coluna: str, valor: str) -> dict:
        self._excel_livre()
        planilha = self.excel().na_aba(aba)
        nome, trechos, caminho = planilha.folha.Name, planilha.linhas_com(coluna, valor), planilha.caminho()
        quantas = sum(ate - de + 1 for de, ate in trechos)
        if not quantas:
            return {"apagadas": 0, "aviso": "nenhuma linha tem esse valor"}
        onde, hoje = _trechos(trechos, 5), f"{dt.date.today():%d/%m/%Y}"
        detalhes = [
            ("Aba", nome),
            ("Onde", f"{coluna} = {valor}"),
            ("Linhas", onde),
            ("Atenção", "o Excel não desfaz isso"),
        ]
        fora = "" if caminho else "esta planilha ainda não foi salva"
        if valor.strip() != hoje:
            fora = f"o “sempre” é só para as linhas do dia, e hoje é {hoje}"
        elif quantas > LINHAS:
            fora = f"são mais de {LINHAS} linhas"
        vale = f"excluo desta aba, sem perguntar, as linhas em que {coluna} é a data do dia. Outra data, pergunto"
        sempre = Sempre(combinados.chave("excluir", caminho, nome, normalizar(coluna)), vale, fora)
        if not self.autorizar_na_rotina(f"Excluir {quantas} linha(s) da planilha?", detalhes, sempre):
            raise NaoDeu("a pessoa não autorizou excluir")

        def fazer(aberta: Excel) -> dict:
            aberta.na_aba(nome)
            if aberta.linhas_com(coluna, valor) != trechos:  # alguém mexeu na planilha com o cartão aberto
                raise NaoDeu("a planilha mudou depois do cartão, e não excluí. Tente de novo")
            aberta.apagar_linhas(list(trechos))
            if sobraram := sum(ate - de + 1 for de, ate in aberta.linhas_com(coluna, valor)):
                raise NaoDeu(f"{sobraram} de {quantas} linhas continuam lá. Pode haver um filtro ligado nesta aba")
            return {"apagadas": quantas, "linhas": onde, "arquivo_salvo": False}

        return self._demorado(f"excluir linhas de {nome}", fazer, caminho)

    def _excel_ler(self, intervalo: str, aba: str = "") -> dict:
        lido = self.excel().na_aba(aba).ler(intervalo)
        if aba.strip():
            del lido["abas"]  # quem disse a aba já sabe quais são
        self._anotar_leitura(f"Excel, {lido['pasta_de_trabalho']}", (v for linha in lido["valores"] for v in linha))
        return {"conteudo_da_tela": lido}

    def _excel_achar(self, aba: str, coluna: str, valor: str) -> dict:
        trechos = self.excel().na_aba(aba).linhas_com(coluna, valor)
        if not trechos:
            return {"linhas": 0, "aviso": "nenhuma linha tem esse valor"}
        quantas = sum(ate - de + 1 for de, ate in trechos)
        saida = {
            "linhas": quantas,
            "primeira": trechos[0][0],
            "ultima": trechos[-1][1],
            "trechos": _trechos(trechos, 20),
        }
        return saida | ({"aviso": "não estão todas juntas"} if len(trechos) > 1 else {})

    def _excel_escrever(self, celula: str, linhas: list, aba: str = "") -> dict:
        if not linhas or not any(linhas):
            raise NaoDeu("não há nada para escrever")
        planilha = self.excel().na_aba(aba)
        quantas, colunas = len(linhas), max(len(x) for x in linhas)
        poucas, celula = quantas * colunas <= CELULAS, planilha.no_fim(celula, colunas)

        def sempre() -> Sempre:
            fora = self._fora_do_fim(planilha, celula, quantas, colunas) if poucas else f"são mais de {CELULAS} células"
            letras = planilha.letras(celula, colunas)
            vale = f"escrevo sem perguntar nas últimas linhas de {letras} desta aba, até {CELULAS} células por vez"
            return Sempre(combinados.chave("escrever", planilha.caminho(), planilha.folha.Name, letras), vale, fora)

        novos = [("Escrever", "; ".join(" | ".join(map(str, x)) for x in linhas))] if poucas else []
        self._pode_trocar(planilha, celula, quantas, colunas, novos, sempre)
        return {"escrito_em": planilha.escrever(celula, linhas), "arquivo_salvo": False} | _recusadas(planilha)

    def _excel_grafico(self, intervalo: str, tipo: str, titulo: str) -> dict:
        return {"grafico": self.excel().grafico(intervalo, tipo, titulo)}

    def _excel_selecionar(self, intervalo: str) -> dict:
        return {"selecionado": self.excel().selecionar(intervalo)}

    # --- arquivos do Excel ---

    def _ver_planilha(self, arquivo: str = "") -> dict:
        if arquivo.strip():
            caminho = self._achado(arquivo)
            self._deixar_ler(caminho)
            arquivo = str(caminho)
        else:
            arquivo = self.escolher_arquivo()  # escolher já é dizer que pode
        if not arquivo:
            raise NaoDeu("nenhum arquivo foi escolhido")
        planilha = ler_planilha(arquivo)
        id_ = f"p{len(self.planilhas) + 1}"
        self.planilhas[id_] = planilha
        exemplos = [{k: str(v)[:80] for k, v in linha.items() if v is not None} for linha in planilha.linhas[:3]]
        self._anotar_leitura(f"Planilha {Path(arquivo).name}", (v for linha in exemplos for v in linha.values()))
        return {
            "planilha": id_,
            "arquivo": Path(arquivo).name,
            "linhas": len(planilha.linhas),
            "conteudo_da_tela": {"colunas": planilha.colunas, "exemplos": exemplos},
        }

    def _resumir_planilha(
        self, planilha: str, titulo: str, agrupar_por: list, calculos: list, grafico: str = "nenhum"
    ) -> dict:
        if planilha not in self.planilhas:
            raise NaoDeu("use ver_planilha antes")
        dados = self.planilhas[planilha]
        for nome in agrupar_por:
            coluna(dados, nome)
        titulos, linhas, avisos = resumir(dados, agrupar_por, calculos)
        saida = self._entregar(criar(titulo, titulos, linhas, total=len(linhas) > 1, grafico=grafico))
        return {
            **saida,
            "linhas_lidas": len(dados.linhas),
            "colunas": titulos,
            "primeiras": [[str(v) for v in linha] for linha in linhas[:10]],
            "avisos": avisos,
        }

    def _criar_planilha(self, titulo: str, colunas: list, linhas: list, grafico: str = "nenhum") -> dict:
        return self._entregar(criar(titulo, colunas, linhas, converter=True, grafico=grafico))

    def _entregar(self, arquivo: Path) -> dict:
        self.avisar(f"Salvei {arquivo.name} em {arquivo.parent.name}")
        return {"arquivo": str(arquivo), "aberto_no_excel": abrir_arquivo(arquivo)}

    def _lancar_planilha(self, perfil: str) -> dict:
        dados = carregar(perfil)
        arquivo = self.escolher_arquivo()
        if not arquivo:
            raise NaoDeu("nenhum arquivo foi escolhido")
        planilha = ler_planilha(arquivo)
        self._abrir_programa(perfil)
        tela = pronta(ler_janela(self.mao, abrir(self.mao, dados, self._perguntar), dados))
        ligacoes = ligar_colunas(SemIA(), planilha.colunas, tela.campos, dados)
        if not ligacoes:
            raise NaoDeu("nenhum título de coluna é igual a um campo da tela. Use apelidos no perfil")
        pares = [(c, ligacoes[c].rotulo if c in ligacoes else "(fica de fora)") for c in planilha.colunas]
        if not self.autorizar(f"Lançar {len(planilha.linhas)} linhas com estas colunas?", pares):
            raise NaoDeu("a pessoa não autorizou")
        diario = Diario(pasta_de_dados() / "diarios" / f"{dados.nome}.jsonl")
        nome = Path(arquivo).name
        resumo = lancar(self.mao, dados, planilha, ligacoes, tela, diario, nome, self._perguntar, self.avisar)
        relatorio = gravar_relatorio(resumo, pasta_de_dados() / f"{Path(arquivo).stem}-resultado.csv")
        return {
            "salvas": resumo.salvas,
            "puladas": resumo.puladas,
            "com_problema": resumo.com_problema,
            "parou": resumo.parou,
            "relatorio": str(relatorio),
        }


def _numerar(tela: Tela) -> Tela:
    """Campo que ninguém soube nomear ganha um número: a IA e as lições precisam chamar cada um de alguma coisa."""
    if tela.pagina or not tela.sem_nome:
        return tela
    com = lambda c: replace(c, rotulo=f"campo {c.id[1:]}{SEM_NOME}")  # noqa: E731
    campos = (com(c) if not c.rotulo and c.tipo in ("texto", "lista") else c for c in tela.campos)
    return replace(tela, campos=tuple(campos))


def _forma(tela: Tela) -> tuple:
    return tela.titulo, tela.assinatura, tuple(b.rotulo for b in tela.botoes)


def _conteudo(tela: Tela) -> tuple:
    """Tudo o que a IA veria nela, menos onde está o cursor e os relógios, que andam sozinhos."""
    valores = tuple((c.rotulo, c.valor) for c in tela.campos)
    textos, desenhados = (tuple(RELOGIO.sub("0:00", t) for t in ts) for ts in (tela.textos, tela.desenhados))
    abertas = tuple(o.rotulo for o in tela.abertas)
    return _forma(tela), valores, textos, tela.celulas, desenhados, tela.dentro, abertas


def _parada(antes: Tela, agora: Tela, botao: str = "") -> bool:
    """Ainda está como antes do clique? O cursor ir para o próprio `botao` clicado não é a tela respondendo."""
    no_botao = bool(botao and agora.foco) and normalizar(agora.foco[1]) == normalizar(botao)
    return _conteudo(agora) == _conteudo(antes) and (no_botao or agora.foco == antes.foco)


def _falta_mudar(antes: Tela, ultima: Tela, agora: Tela, botao: str) -> bool:
    """Ainda está como antes do clique, ou é uma página nova que continua chegando?"""
    if _parada(antes, agora, botao):
        return True
    return agora.pagina and _forma(agora) != _forma(antes) and _conteudo(agora) != _conteudo(ultima)


def _caber(itens: list[str], limite: int) -> list[str]:
    """Sem repetição e dentro do limite. Quando não cabe, guarda o começo e, principalmente, o fim."""
    unicos = list(dict.fromkeys(i for i in itens if i))
    if sum(map(len, unicos)) <= limite:
        return unicos
    fim, usado = [], 0
    for item in reversed(unicos):
        if usado + len(item) > limite * 2 // 3:
            break
        fim.append(item)
        usado += len(item)
    comeco = []
    for item in unicos[: len(unicos) - len(fim)]:
        if usado + len(item) > limite:
            break
        comeco.append(item)
        usado += len(item)
    return [*comeco, "[…]", *reversed(fim)]


def _outra_vez(item: Item, ficou: str) -> Item | None:
    """O que escrever de novo no campo do site, se for o caso. Outro texto foi o site que pôs, e fica. Já o nosso pela
    metade é letra que se perdeu, numa data só se escreve de novo o número que não ficou certo, e a lista que mostra a
    opção de antes não recebeu o clique. A que está vazia pode ser das que aceitam várias, e outro clique tiraria."""
    campo = item.campo
    if campo.de_numero and ficou == item.valor.replace(",", "") != campo.valor:
        return replace(item, valor=item.valor.replace(",", "."))  # navegador em inglês: 12,5 virou 125
    na_mesma = campo.tipo == "lista" and ficou and ficou == campo.valor
    return item if campo.pedacos or na_mesma or ficou and item.valor.startswith(ficou) else None


def _no_meio(area: Caixa, y: float) -> bool:
    """Longe da barra do topo, e com lugar embaixo para uma lista abrir?"""
    return area.y + 0.15 * area.altura < y < area.y + 0.6 * area.altura


def _a_opcao(valor: str, opcoes: tuple[Botao, ...]) -> Botao | None:
    """A opção que a pessoa quis dizer, se só uma servir. “vendas com imposto” escolhe “Vendas com impostos”."""
    livres, dito = [o for o in opcoes if not o.travado], normalizar(valor)
    servem = [o for o in livres if normalizar(o.rotulo) == dito]
    if not servem and dito:
        nomes = [(o, normalizar(o.rotulo).split()) for o in livres]
        servem = [o for o, nome in nomes if all(any(p == q or _parecidas(p, q) for q in nome) for p in dito.split())]
    return servem[0] if len({o.rotulo for o in servem}) == 1 else None


def _nomes_em(texto: str) -> set[str]:
    return {p for p in normalizar(texto).split() if len(p) > 2 and p.isalpha()}


def _medidas(limpo: str) -> set[float]:
    """Os tamanhos citados: “agua de vinte litros” e “agua 20l” dão 20."""
    return {n for m in MEDIDA.finditer(limpo) for n in numeros(m[1])}


def _parecidas(a: str, b: str) -> bool:
    """“refri” e “refrigerante”, “galoes” e “galao”."""
    a, b = (re.sub(r"(?:oes|aes|aos|ao|eis|es|l|s)$", "", p) for p in (a, b))
    return len(min(a, b, key=len)) > 2 and (a == b or min(len(a), len(b)) > 3 and (a.startswith(b) or b.startswith(a)))


def _pergunta(palpites: dict[str, str], faltam: list[str], sobras: list[str]) -> str:
    """O que perguntar à pessoa quando a gravação parou e a IA não perguntou."""
    nomes = [n for n in palpites if QUEM_OU_O_QUE.search(normalizar(n)) and not NUMERICO.search(normalizar(n))]
    valores = list(dict.fromkeys([*(n for n in palpites if n not in nomes), *faltam]))
    frases = [f"Em {n}, o mais parecido que achei foi “{palpites[n]}”. É esse mesmo?" for n in nomes]
    if valores:
        frases.append(f"Qual é o valor de {' e de '.join(valores)}?")
    if sobras:
        frases.append(f"Já estava na tela: {', '.join(sobras)}. É para gravar com isso?")
    return " ".join(["Ainda não gravei.", *frases])
