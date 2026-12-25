"""Lê uma janela inteira numa pergunta só ao Windows, e age no que leu.

O agent-desktop anda de parte em parte, e cada passo é uma pergunta ao programa: meio segundo numa página, dois e meio
em “Salvar como”. Aqui uma pergunta traz tudo, e leva de cinco a vinte vezes menos. A árvore sai no formato da dele, com
os mesmos papéis, nomes e estados, e quem usa não nota a diferença. As regras para isso são as que ele segue.

Para agir, ele teria de ler tudo de novo antes. Aqui cada parte lida continua à mão, e basta conferir que ela é a mesma.
"""

from __future__ import annotations

import itertools
import logging
import re
from collections.abc import Callable, Iterator

from .teclado import NO_WINDOWS

NOSSA = "@p"  # começo do endereço de cada parte lida aqui. O agent-desktop não o conhece: ver `Mao._para_ele`
JANELAS_A_MAO = 3  # de que se guardam as partes da última leitura. Quem age, age logo depois de ler
ACORDA = 5  # segundos, no máximo, para o Firefox contar a página inteira na primeira vez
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
    # Vazio, o campo de número de um site diz “0”, ou “nan”. O que vale é o que está escrito nele.
    vazio = PAPEIS.get(saber(TIPO)) == "incrementor" and saber(VALOR)
    if not escrito and not vazio and saber(FAIXA) and (numero := saber(NUMERO)) is not None and numero == numero:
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


def quem_e(no: dict) -> tuple:
    """O que diz que uma parte é a mesma: papel, nome, código e lugar."""
    lugar, codigo = no.get("bounds") or {}, (no.get("native_id") or {}).get("value")
    lugar = tuple(lugar.get(lado) for lado in ("x", "y", "width", "height"))  # cada leitura conta numa ordem
    return no.get("role"), no.get("name") or "", codigo or "", lugar


def de_mexer(no: dict) -> Iterator[tuple[str, tuple]]:
    """(endereço, quem é) de cada parte em que dá para mexer, na ordem da tela."""
    if ref := no.get("ref_id"):
        yield ref, quem_e(no)
    for filho in no.get("children") or []:
        yield from de_mexer(filho)


def _com_pagina(no: dict) -> bool:
    """Já veio alguma coisa de dentro da página que está à vista?"""
    dentro = no.get("children") or []
    if no.get("role") == "document":
        return bool(dentro) and "offscreen" not in no["states"]
    return any(map(_com_pagina, dentro))


if NO_WINDOWS:
    import ctypes
    import struct
    import threading
    import time
    from ctypes import wintypes

    from .direto import AParte, escolher_na_lista, trocar_texto
    from .teclado import _campo_com_foco, _classe, _perguntar
    from .tela import no_pedaco

    _P, _HR = ctypes.c_void_p, ctypes.HRESULT
    _PP, _PI = ctypes.POINTER(_P), ctypes.POINTER(ctypes.c_int)
    _ole, _aut, _u = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32"), ctypes.WinDLL("user32")
    _ole.CoInitializeEx.argtypes = [_P, wintypes.DWORD]
    _aut.SysFreeString.argtypes = _aut.VariantClear.argtypes = [_P]
    _aut.SysAllocString.argtypes, _aut.SysAllocString.restype = [ctypes.c_wchar_p], _P
    _u.IsIconic.argtypes, _u.IsChild.argtypes = [_P], [_P, _P]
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
    _no_maximo_por, _tomar_a_frente = _metodo(63, wintypes.DWORD), _metodo(59, ctypes.c_int)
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
    # De uma parte, para agir nela. O que ela sabe fazer é outro objeto: receber um valor, marcar e dizer se está.
    _receber_o_cursor, _tem_o_cursor = _metodo(3), _metodo(26, _PI)
    _de_novo, _controle_dela, _o_que_faz = _metodo(9, _P, _PP), _metodo(36, _PP), _metodo(14, ctypes.c_int, _P, _PP)
    _por_valor, _marcar, _marcada_agora, _rolar_ate = _metodo(3, _P), _metodo(3), _metodo(4, _PI), _metodo(3)
    DE_VALOR = 10002, _codigo_de("{a94cd8b1-0844-4cd6-9d2d-640537ab39e9}")
    DE_MARCA = 10015, _codigo_de("{94cf8058-9b8d-4ab9-8bfd-4cd0a33c8c70}")
    DE_ROLAR = 10017, _codigo_de("{b488300f-d015-4f19-9c29-bb595e3645ef}")

    _daqui = threading.local()  # os objetos do Windows são da thread que os criou

    def _preparar() -> None:
        _ole.CoInitializeEx(None, 0)
        _u.SetThreadDpiAwarenessContext(_P(-4))  # os lugares em pixels de verdade
        _daqui.leitor, _daqui.pedido, _daqui.so_ela, serve = _P(), _P(), _P(), _P()
        _ole.CoCreateInstance(
            _codigo_de("{e22ad333-b25f-460c-83d0-0581107395c9}"), None, 1,
            _codigo_de("{34723aff-0c9d-49d0-9896-7ab52df8cd8a}"), ctypes.byref(_daqui.leitor),
        )  # fmt: skip
        _no_maximo_por(_daqui.leitor, 8000)  # milissegundos à espera de um programa que não responde
        _tomar_a_frente(_daqui.leitor, 0)  # escrever e marcar não trazem a janela para a frente
        _tudo_serve(_daqui.leitor, ctypes.byref(serve))
        for pedido, alcance in ((_daqui.pedido, 7), (_daqui.so_ela, 1)):  # ela e tudo o que há dentro, ou só ela
            _novo_pedido(_daqui.leitor, ctypes.byref(pedido))
            for pergunta in TUDO:
                _trazer(pedido, pergunta)
            _filtro(pedido, serve)
            _alcance(pedido, alcance)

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

    def _contar(parte: _P) -> dict:
        no, r = descrever(_de(parte), lambda: _nome_da_etiqueta(parte)), wintypes.RECT()
        _lugar(parte, ctypes.byref(r))
        largura, altura = max(0, r.right - r.left), max(0, r.bottom - r.top)
        no["bounds"] = {"x": float(r.left), "y": float(r.top), "width": float(largura), "height": float(altura)}
        return no

    _vez = itertools.count(1)

    # Da última leitura de cada janela: endereço -> a parte, como o Windows a conhece. E as que já não interessam.
    _a_mao: dict[str, dict[str, _P]] = {}
    _sobras: list[_P] = []

    def _inteira(h: int) -> tuple[dict, int, dict[str, _P]]:
        """(a árvore, quantas partes ela tem, as em que dá para mexer)."""
        while _sobras:
            _soltar(_sobras.pop())
        raiz, topo, comeco, n = _P(), [], f"{NOSSA}{next(_vez)}:", 0
        escondida, de_mexer = bool(_u.IsIconic(h)), {}
        _da_janela(_daqui.leitor, h, _daqui.pedido, ctypes.byref(raiz))
        faltam = [(raiz, topo)]
        try:
            while faltam:  # de cima para baixo, na ordem da tela
                parte, irmaos = faltam[-1]
                no = _contar(parte)
                if escondida and "offscreen" not in no["states"]:
                    no["states"].append("offscreen")
                no["children"] = []
                dentro = [(filho, no["children"]) for filho in reversed(_de_dentro(parte))]
                faltam[-1:] = dentro
                if "ref_id" in no:
                    no["ref_id"] = f"{comeco}{n}"
                    de_mexer[no["ref_id"]] = parte
                else:
                    _soltar(parte)
                irmaos.append(no)
                n += 1
        except Exception:
            for parte in (*(p for p, _ in faltam), *de_mexer.values()):
                _soltar(parte)
            raise
        return topo[0], n, de_mexer

    def _nao_deu(o_que: str, erro: Exception) -> None:
        logging.getLogger("piko").info("não %s direto: %s", o_que, type(erro).__name__)
        if isinstance(erro, TimeoutError):  # a thread que travou ainda pode estar com elas
            _a_mao.clear()
            _sobras.clear()

    _acordados: set[int] = set()  # as janelas do Firefox que já contam tudo

    def _quando_acordar(h: int, janela: str, arvore: dict) -> dict:
        """O Firefox só começa a contar o que há na página quando alguém pergunta, e conta aos poucos: os campos vêm
        antes do nome deles. Lê até duas leituras seguidas saírem iguais."""
        limite = time.monotonic() + ACORDA
        while time.monotonic() < limite:
            antes = [quem for _, quem in de_mexer(arvore)]
            time.sleep(0.25)
            _sobras.extend(_a_mao.pop(janela, {}).values())
            arvore, _, _a_mao[janela] = _a_parte(lambda: _inteira(h), 12)
            if [quem for _, quem in de_mexer(arvore)] == antes:
                break
        _acordados.add(h)
        return arvore

    def ler(janela: str) -> dict | None:
        """None se não deu: aí quem lê é o agent-desktop."""
        h, titulo = int(janela.removeprefix("w-")), ctypes.create_unicode_buffer(1000)
        _sobras.extend(_a_mao.pop(janela, {}).values())
        if len(_a_mao) >= JANELAS_A_MAO:
            _sobras.extend(_a_mao.pop(next(iter(_a_mao))).values())
        try:
            if _perguntar(h, 0, prazo=1000) < 0:  # ocupado, ou já fechou
                return None
            arvore, quantas, _a_mao[janela] = _a_parte(lambda: _inteira(h), 12)
            if h not in _acordados and _classe(h) == "MozillaWindowClass" and _com_pagina(arvore):
                arvore = _quando_acordar(h, janela, arvore)
        except Exception as erro:
            _nao_deu("li", erro)
            return None
        if quantas <= ACORDADO and _classe(h).startswith("Chrome_WidgetWin"):
            return None
        _u.InternalGetWindowText(h, titulo, 1000)
        return {"complete": True, "window": {"id": janela, "title": titulo.value}, "tree": arvore}

    # --- agir ---

    def _na_mesma(ref: str, quem: tuple, fazer: Callable[[_P], bool]) -> bool:
        """Faz isso na parte desse endereço, se ela ainda é quem era: a linha de uma lista vira outra quando ela rola.
        Falso se não deu, ou se não dá para ter certeza de que valeu. Quem tenta então é o agent-desktop."""
        parte = next((partes[ref] for partes in _a_mao.values() if ref in partes), None)
        if not parte:
            return False

        def agir() -> bool:
            agora = _P()
            _de_novo(parte, _daqui.so_ela, ctypes.byref(agora))
            try:
                return quem_e(_contar(agora)) == quem and fazer(agora)
            finally:
                _soltar(agora)

        try:
            return _a_parte(agir, 5)
        except Exception as erro:
            _nao_deu("agi", erro)
            return False

    def _controle(parte: _P) -> int:
        """A janelinha que ela é para o Windows. Zero num programa que desenha os próprios campos."""
        h = _P()
        _controle_dela(parte, ctypes.byref(h))
        return h.value or 0

    def _com_o_que_faz(parte: _P, o_que: tuple, usar: Callable[[_P], bool]) -> bool:
        achado = _P()
        _o_que_faz(parte, *o_que, ctypes.byref(achado))
        if not achado:
            return False
        try:
            return usar(achado)
        finally:
            _soltar(achado)

    def _ate(certo: Callable[[], bool], segundos: float) -> bool:
        limite = time.monotonic() + segundos
        while not certo():
            if time.monotonic() > limite:
                return False
            time.sleep(0.01)
        return True

    def focar(ref: str, quem: tuple) -> bool:
        """Põe o cursor nela."""

        def por(parte: _P) -> bool:
            h, sim = _controle(parte), ctypes.c_int()

            def chegou() -> bool:
                _tem_o_cursor(parte, ctypes.byref(sim))
                onde = _campo_com_foco()[0] if h and not sim.value else None  # numa lista, é na caixa de dentro dela
                return bool(sim.value or onde and (onde[0] == h or _u.IsChild(h, onde[0])))

            _receber_o_cursor(parte)
            return _ate(chegou, 0.3 if h else 1)  # ocupado, o navegador demora

        return _na_mesma(ref, quem, por)

    def chegou(ref: str, quem: tuple, dito: str) -> bool:
        """Espera esse pedaço de uma data ficar com o que foi digitado, ou vazio. As teclas vão para uma fila, e pôr o
        cursor noutro pedaço passa na frente delas."""
        parte = next((partes[ref] for partes in _a_mao.values() if ref in partes), None)

        def olhar() -> bool:
            agora = _P()
            _de_novo(parte, _daqui.so_ela, ctypes.byref(agora))
            try:
                return no_pedaco(_valor(_de(agora))) == dito
            finally:
                _soltar(agora)

        try:
            return bool(parte) and _a_parte(lambda: _ate(olhar, 1), 3)
        except Exception as erro:
            _nao_deu("esperei", erro)
            return False

    def mostrar(ref: str, quem: tuple) -> bool:
        """Rola a página até ela, sem mexer no cursor nem no mouse."""
        return _na_mesma(ref, quem, lambda parte: _com_o_que_faz(parte, DE_ROLAR, lambda dela: not _rolar_ate(dela)))

    def escrever(ref: str, quem: tuple, texto: str) -> bool:
        """Troca o que está escrito nela. Quem leu a tela depois é que sabe se o programa aceitou."""

        def por(parte: _P) -> bool:
            saber = _de(parte)
            if saber(SENHA) or not saber(LIGADO) or not _de_escrever(saber):
                return False
            h = _controle(parte)
            if h and re.search(r"(^|\.)(edit|richedit[^.]*)(\.|$)", _classe(h), re.IGNORECASE):
                return trocar_texto(h, texto)  # como se a pessoa digitasse: o programa fica sabendo

            def usar(valor: _P) -> bool:
                dito = _aut.SysAllocString(texto)
                try:
                    _por_valor(valor, dito)
                    return True
                finally:
                    _aut.SysFreeString(dito)

            return _com_o_que_faz(parte, DE_VALOR, usar)

        return _na_mesma(ref, quem, por)

    def marcar(ref: str, quem: tuple, ligado: bool) -> bool:
        def usar(marca: _P) -> bool:
            estado = ctypes.c_int()

            def agora() -> int:
                _marcada_agora(marca, ctypes.byref(estado))
                return estado.value

            for _ in range(2):  # a de três estados passa por um a mais
                antes = agora()
                if antes == ligado:
                    return True
                _marcar(marca)
                if not _ate(lambda antes=antes: agora() != antes, 0.5):
                    return False
            return agora() == ligado

        return _na_mesma(ref, quem, lambda parte: bool(_de(parte)(LIGADO)) and _com_o_que_faz(parte, DE_MARCA, usar))

    def escolher(ref: str, quem: tuple, opcao: str) -> bool:
        """Só nas listas do próprio Windows. As outras precisam abrir."""
        return _na_mesma(ref, quem, lambda parte: escolher_na_lista(_controle(parte), opcao))

else:

    def ler(janela: str) -> dict | None:
        return None

    def focar(ref: str, quem: tuple) -> bool:
        return False

    def chegou(ref: str, quem: tuple, dito: str) -> bool:
        return False

    def mostrar(ref: str, quem: tuple) -> bool:
        return False

    def escrever(ref: str, quem: tuple, texto: str) -> bool:
        return False

    def marcar(ref: str, quem: tuple, ligado: bool) -> bool:
        return False

    def escolher(ref: str, quem: tuple, opcao: str) -> bool:
        return False
