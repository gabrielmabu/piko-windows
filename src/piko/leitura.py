"""Lê uma janela inteira numa pergunta só ao Windows.

O agent-desktop anda de parte em parte, e cada passo é uma pergunta ao programa: meio segundo numa página, dois e meio
em “Salvar como”. Aqui uma pergunta traz tudo, e leva de cinco a vinte vezes menos. A árvore sai no formato da dele, com
os mesmos papéis, nomes e estados, e quem usa não nota a diferença. As regras para isso são as que ele segue.
"""

from __future__ import annotations

import itertools
import logging
from collections.abc import Callable

from .teclado import NO_WINDOWS

NOSSA = "@p"  # começo do endereço de cada parte lida aqui. O agent-desktop não o conhece: ver `Mao._para_ele`
ACORDADO = 32  # partes. Com menos que isso, o navegador ainda não montou a página, e o agent-desktop sabe acordá-lo

# O que se pergunta de cada parte, pelo número que o Windows dá a cada coisa.
LUGAR, TIPO, TIPO_POR_EXTENSO, NOME = 30001, 30003, 30004, 30005
COM_FOCO, FOCAVEL, LIGADO, CODIGO, CLASSE, AJUDA = 30008, 30009, 30010, 30011, 30012, 30013
ETIQUETA, SENHA, FORA = 30018, 30019, 30022
# O que dá para fazer com ela.
ABRIR, CELULA, APERTAR, FAIXA, ROLAR, ITEM = 30028, 30029, 30031, 30033, 30034, 30036
ESCOLHER, CELULA_DE_TABELA, TEXTO, MARCAR, VALOR, JANELA = 30037, 30039, 30040, 30041, 30043, 30044
ESCRITO, SO_LER, NUMERO, NUMERO_SO_LER = 30045, 30046, 30047, 30048
ABERTA, ESCOLHIDA, MARCADA, CLIQUE = 30070, 30079, 30086, 30100
PAPEL_DO_SITE, TEM_ITENS, DESCRICAO, PERGUNTA = 30101, 30108, 30159, 30174
TUDO = [
    LUGAR, TIPO, TIPO_POR_EXTENSO, NOME, COM_FOCO, FOCAVEL, LIGADO, CODIGO, CLASSE, AJUDA, ETIQUETA, SENHA, FORA,
    ABRIR, CELULA, APERTAR, FAIXA, ROLAR, ITEM, ESCOLHER, CELULA_DE_TABELA, TEXTO, MARCAR, VALOR, JANELA,
    ESCRITO, SO_LER, NUMERO, NUMERO_SO_LER, ABERTA, ESCOLHIDA, MARCADA, CLIQUE, PAPEL_DO_SITE, TEM_ITENS, DESCRICAO,
    PERGUNTA,
]  # fmt: skip

BOTAO, LISTA, PROPRIO, ITEM_DE_DADOS, DOCUMENTO, PAINEL = 50000, 50008, 50025, 50029, 50030, 50033
PAPEIS = {
    BOTAO: "button", 50001: "group", 50002: "checkbox", 50003: "combobox", 50004: "textfield", 50005: "link",
    50006: "image", 50007: "option", LISTA: "list", 50009: "menu", 50010: "menu", 50011: "menuitem",
    50012: "progressbar", 50013: "radiobutton", 50014: "scrollbar", 50015: "slider", 50016: "incrementor",
    50017: "status", 50018: "tablist", 50019: "tab", 50020: "statictext", 50021: "toolbar", 50022: "tooltip",
    50023: "outline", 50024: "treeitem", PROPRIO: "unknown", 50026: "group", 50027: "handle", 50028: "grid",
    ITEM_DE_DADOS: "row", DOCUMENTO: "document", 50031: "menubutton", 50032: "window", PAINEL: "group",
    50034: "group", 50035: "column", 50036: "table", 50037: "group", 50038: "separator", 50039: "group",
    50040: "toolbar",
}  # fmt: skip
DE_MEXER = {
    "button", "cell", "checkbox", "combobox", "incrementor", "link", "listbox", "menubutton", "menuitem", "option",
    "radiobutton", "slider", "switch", "tab", "textfield", "treeitem",
}  # fmt: skip
DE_MARCAR = {"checkbox", "switch", "radiobutton"}


def _papel(saber: Callable) -> str:
    tipo = saber(TIPO)
    if tipo == BOTAO:
        return "switch" if saber(MARCAR) else "menubutton" if saber(ABRIR) else "button"
    if tipo == LISTA and saber(ESCOLHER):
        return "listbox"
    if tipo in (ITEM_DE_DADOS, PROPRIO) and (saber(CELULA) or saber(CELULA_DE_TABELA)):
        return "cell"
    if tipo == DOCUMENTO and _de_escrever(saber):
        return "textfield"
    if tipo == PAINEL and (saber(JANELA) or saber(PERGUNTA)):
        return "dialog"
    return PAPEIS.get(tipo, "unknown")


def _de_escrever(saber: Callable) -> bool:
    return bool(saber(VALOR)) and saber(SO_LER) is False


def _da_para_mexer(saber: Callable) -> bool:
    """Aceita alguma ação além de receber o cursor e de ser trazida para a vista?"""
    if saber(CLIQUE) or any(map(saber, (APERTAR, MARCAR, ABRIR, ITEM, ESCOLHER, TEM_ITENS, ROLAR))):
        return True
    if _de_escrever(saber) or saber(FAIXA) and saber(NUMERO_SO_LER) is False:
        return True
    so_ler = bool(saber(VALOR)) and bool(saber(SO_LER))
    return bool(saber(TEXTO)) and bool(saber(FOCAVEL)) and not so_ler and not saber(SENHA)


def _nome(saber: Callable, etiqueta: Callable[[], str]) -> str:
    """O nome de um campo de senha pode ser a própria senha, em programa mal feito. Só vale o da etiqueta dele."""
    secreto = saber(SENHA)
    if not secreto and (nome := saber(NOME) or "").strip():
        return nome
    if (dela := etiqueta()).strip():
        return dela
    return "" if secreto else next((t for t in (saber(DESCRICAO), saber(AJUDA)) if t and t.strip()), "")


def _valor(saber: Callable) -> str:
    if saber(SENHA):
        return ""
    escrito = saber(ESCRITO) or ""
    if not escrito and saber(FAIXA) and (numero := saber(NUMERO)) is not None:
        return str(int(numero)) if float(numero).is_integer() else str(numero)
    # O campo de texto rico põe um fim de parágrafo que a pessoa não escreveu.
    return escrito.removesuffix("\r") if (saber(CLASSE) or "").lower().startswith("richedit") else escrito


def _estados(saber: Callable, papel: str) -> list[str]:
    marcada = saber(MARCADA) if papel in DE_MARCAR and saber(MARCAR) else 0
    aberta = saber(ABERTA) if saber(ABRIR) else None
    escolhida = bool(saber(ITEM) and saber(ESCOLHIDA))
    ditos = {
        "disabled": saber(LIGADO) is False,
        "secure": saber(SENHA),
        "offscreen": saber(FORA),
        "focused": saber(COM_FOCO),
        "checked": marcada == 1 or papel == "radiobutton" and escolhida,
        "indeterminate": marcada == 2,
        "expanded": aberta == 1,
        "collapsed": aberta == 0,
        "selected": escolhida,
        "readonly": saber(VALOR) and saber(SO_LER),
    }
    return [estado for estado, vale in ditos.items() if vale]


def descrever(saber: Callable, etiqueta: Callable[[], str] = lambda: "") -> dict:
    """Uma parte da janela, como o agent-desktop a contaria. `saber`: a resposta do Windows a cada pergunta.
    `etiqueta`: o nome da que o programa diz ser a etiqueta dela."""
    papel = _papel(saber)
    no: dict = {"role": papel, "states": _estados(saber, papel)}
    for chave, dito in (("name", _nome(saber, etiqueta)), ("value", _valor(saber))):
        if dito:
            no[chave] = dito
    for chave, pergunta in (("subrole", PAPEL_DO_SITE), ("role_description", TIPO_POR_EXTENSO)):
        if (dito := saber(pergunta)) and dito.strip():
            no[chave] = dito
    if (codigo := saber(CODIGO)) and codigo.strip():
        no["native_id"] = {"kind": "automation_id", "value": codigo}
    if papel in DE_MEXER or _da_para_mexer(saber):
        no["ref_id"] = NOSSA  # quem lê a árvore toda completa o endereço
    return no


if NO_WINDOWS:
    import ctypes
    import struct
    import threading
    from ctypes import wintypes

    from .direto import AParte
    from .teclado import _classe, _perguntar

    _P, _HR = ctypes.c_void_p, ctypes.HRESULT
    _PP, _PI = ctypes.POINTER(_P), ctypes.POINTER(ctypes.c_int)
    _ole, _aut, _u = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32"), ctypes.WinDLL("user32")
    _ole.CoInitializeEx.argtypes = [_P, wintypes.DWORD]
    _aut.SysFreeString.argtypes = _aut.VariantClear.argtypes = [_P]
    _u.IsIconic.argtypes = [_P]
    _u.InternalGetWindowText.argtypes = [_P, ctypes.c_wchar_p, ctypes.c_int]
    _u.SetThreadDpiAwarenessContext.argtypes = [_P]

    class _Variante(ctypes.Structure):
        _fields_ = [("tipo", ctypes.c_ulonglong), ("dado", ctypes.c_ulonglong), ("resto", ctypes.c_ulonglong)]

    def _codigo_de(texto: str):
        dado = (ctypes.c_byte * 16)()
        _ole.CLSIDFromString(texto, ctypes.byref(dado))
        return dado

    def _metodo(numero: int, *tipos):
        return ctypes.WINFUNCTYPE(_HR, *tipos)(numero, f"metodo_{numero}")

    _soltar = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
    # Do próprio leitor do Windows.
    _da_janela, _tudo_serve, _novo_pedido = _metodo(10, _P, _P, _PP), _metodo(21, _PP), _metodo(20, _PP)
    _no_maximo_por = _metodo(63, wintypes.DWORD)
    # Do pedido: o que trazer, e de quem.
    _trazer, _alcance, _filtro = _metodo(3, ctypes.c_int), _metodo(7, ctypes.c_int), _metodo(9, _P)
    # De cada parte. O que é comum a todas tem pergunta própria, mais rápida.
    _saber, _filhos, _etiqueta = _metodo(12, ctypes.c_int, _P), _metodo(19, _PP), _metodo(76, _PP)
    _nome_agora, _senha_agora = _metodo(23, _PP), _metodo(35, _PI)
    _lugar = _metodo(75, ctypes.POINTER(wintypes.RECT))
    _DE_TEXTO = {TIPO_POR_EXTENSO: 54, NOME: 55, CODIGO: 61, CLASSE: 62, AJUDA: 63, PAPEL_DO_SITE: 77}
    _DE_TEXTO = {pergunta: _metodo(n, _PP) for pergunta, n in _DE_TEXTO.items()}
    _DE_SIM_OU_NAO = {COM_FOCO: 58, FOCAVEL: 59, LIGADO: 60, SENHA: 67, FORA: 70}
    _DE_SIM_OU_NAO = {pergunta: _metodo(n, _PI) for pergunta, n in _DE_SIM_OU_NAO.items()}
    _tipo_dela = _metodo(53, _PI)
    # Da lista de filhos.
    _quantos, _pegar = _metodo(3, _PI), _metodo(4, ctypes.c_int, _PP)

    _daqui = threading.local()  # os objetos do Windows são da thread que os criou

    def _preparar() -> None:
        _ole.CoInitializeEx(None, 0)
        _u.SetThreadDpiAwarenessContext(_P(-4))  # os lugares em pixels de verdade
        _daqui.leitor, _daqui.pedido, serve = _P(), _P(), _P()
        _ole.CoCreateInstance(
            _codigo_de("{e22ad333-b25f-460c-83d0-0581107395c9}"), None, 1,
            _codigo_de("{34723aff-0c9d-49d0-9896-7ab52df8cd8a}"), ctypes.byref(_daqui.leitor),
        )  # fmt: skip
        _no_maximo_por(_daqui.leitor, 8000)  # milissegundos à espera de um programa que não responde
        _novo_pedido(_daqui.leitor, ctypes.byref(_daqui.pedido))
        for pergunta in TUDO:
            _trazer(_daqui.pedido, pergunta)
        _tudo_serve(_daqui.leitor, ctypes.byref(serve))
        _filtro(_daqui.pedido, serve)
        _alcance(_daqui.pedido, 7)  # ela, as de dentro, e as de dentro delas

    _a_parte = AParte(_preparar)

    def _texto(ponteiro: _P) -> str:
        if not ponteiro:
            return ""
        texto = ctypes.wstring_at(ponteiro.value)
        _aut.SysFreeString(ponteiro)
        return texto

    def _de(parte: _P) -> Callable:
        """Quem responde por essa parte. Tudo já veio junto: nenhuma pergunta vai ao programa."""
        numero, ponteiro, dado = ctypes.c_int(), _P(), _Variante()

        def saber(pergunta: int):
            if metodo := _DE_TEXTO.get(pergunta):
                ponteiro.value = None
                metodo(parte, ctypes.byref(ponteiro))
                return _texto(ponteiro)
            if metodo := _DE_SIM_OU_NAO.get(pergunta):
                metodo(parte, ctypes.byref(numero))
                return bool(numero.value)
            if pergunta == TIPO:
                _tipo_dela(parte, ctypes.byref(numero))
                return numero.value
            _saber(parte, pergunta, ctypes.byref(dado))
            tipo, valor = dado.tipo & 0xFFFF, dado.dado
            if tipo == 11:
                return bool(valor & 0xFFFF)
            if tipo == 3:
                return ctypes.c_int(valor & 0xFFFFFFFF).value
            if tipo == 5:
                return struct.unpack("d", struct.pack("Q", valor))[0]
            texto = ctypes.wstring_at(valor) if tipo == 8 and valor else None
            _aut.VariantClear(ctypes.byref(dado))
            return texto

        return saber

    def _nome_da_etiqueta(parte: _P) -> str:
        """Só quem não tem nome próprio chega aqui. A etiqueta é outra parte, e responde na hora."""
        dela, secreta, nome = _P(), ctypes.c_int(1), _P()
        _etiqueta(parte, ctypes.byref(dela))
        if not dela:
            return ""
        try:
            _senha_agora(dela, ctypes.byref(secreta))
            if secreta.value:
                return ""
            _nome_agora(dela, ctypes.byref(nome))
            return _texto(nome)
        except OSError:
            return ""
        finally:
            _soltar(dela)

    def _de_dentro(parte: _P) -> list[_P]:
        lista, quantos, achados = _P(), ctypes.c_int(), []
        _filhos(parte, ctypes.byref(lista))
        if lista:
            try:
                _quantos(lista, ctypes.byref(quantos))
                for i in range(quantos.value):
                    filho = _P()
                    _pegar(lista, i, ctypes.byref(filho))
                    achados.append(filho)
            finally:
                _soltar(lista)
        return achados

    _vez = itertools.count(1)

    def _inteira(h: int) -> tuple[dict, int]:
        raiz, topo, comeco, n = _P(), [], f"{NOSSA}{next(_vez)}:", 0
        escondida, r = bool(_u.IsIconic(h)), wintypes.RECT()
        _da_janela(_daqui.leitor, h, _daqui.pedido, ctypes.byref(raiz))
        faltam = [(raiz, topo)]
        try:
            while faltam:  # de cima para baixo, na ordem da tela
                parte, irmaos = faltam.pop()
                try:
                    no = descrever(_de(parte), lambda parte=parte: _nome_da_etiqueta(parte))
                    _lugar(parte, ctypes.byref(r))
                    no["bounds"] = {
                        "x": float(r.left), "y": float(r.top),
                        "width": float(max(0, r.right - r.left)), "height": float(max(0, r.bottom - r.top)),
                    }  # fmt: skip
                    if escondida and "offscreen" not in no["states"]:
                        no["states"].append("offscreen")
                    if "ref_id" in no:
                        no["ref_id"] = f"{comeco}{n}"
                    no["children"], n = [], n + 1
                    irmaos.append(no)
                    faltam += [(filho, no["children"]) for filho in reversed(_de_dentro(parte))]
                finally:
                    _soltar(parte)
        finally:
            for parte, _ in faltam:
                _soltar(parte)
        return topo[0], n

    def ler(janela: str) -> dict | None:
        """None se não deu: aí quem lê é o agent-desktop."""
        h, titulo = int(janela.removeprefix("w-")), ctypes.create_unicode_buffer(1000)
        try:
            if _perguntar(h, 0, prazo=1000) < 0:  # ocupado, ou já fechou
                return None
            arvore, quantas = _a_parte(lambda: _inteira(h), 12)
        except Exception as erro:
            logging.getLogger("piko").info("não li direto: %s", type(erro).__name__)
            return None
        if quantas <= ACORDADO and _classe(h).startswith("Chrome_WidgetWin"):
            return None
        _u.InternalGetWindowText(h, titulo, 1000)
        return {"complete": True, "window": {"id": janela, "title": titulo.value}, "tree": arvore}

else:

    def ler(janela: str) -> dict | None:
        return None
