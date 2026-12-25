"""Teclado de verdade e respeito a quem está no computador.

O agent-desktop só digita em campo que ele reconhece. Para tabela de ERP,
jogo ou janela desenhada pelo próprio programa, a tecla precisa ir para quem
está com o foco. Aqui a janela é conferida antes de cada pedaço de texto.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import NamedTuple

NO_WINDOWS = sys.platform == "win32"


class PessoaNoComando(Exception):
    """A pessoa clicou ou digitou no meio, ou trocou de janela: o que se sabia da tela pode não valer mais."""

    def __init__(
        self,
        porque: str = "a pessoa clicou ou digitou há pouco, e a tela pode ter mudado. Leia a tela e tente de novo. Não "
        "peça para ela parar de mexer",
        no_meio: bool = False,
    ):
        super().__init__(porque)
        self.no_meio = no_meio  # a ação já tinha começado. Senão, dá para fazer de novo sem repetir nada


@dataclass(frozen=True)
class Gesto:
    """O que a pessoa fez: clique, direito, teclas, foco (entrou num campo), digitou (nunca o quê), campo (saiu dele com
    outro texto), fora (clicou na barra de tarefas, na área de trabalho ou no menu Iniciar) ou fim (não olha mais). E um
    que é do programa: preenchido, quando ele mexe no campo em que ela está."""

    tipo: str
    janela: str  # id da janela, como no agent-desktop
    x: int = 0
    y: int = 0
    nome: str = ""  # do controle sob o clique, quando o Windows sabe
    papel: str = ""  # em foco, digitou e teclas: DIRETO, se o próprio campo conta o texto dele
    teclas: str = ""
    hora: float = 0.0
    pid: int = 0  # de que programa é: menu aberto é uma janela solta, sem título
    texto: str = ""  # em foco e campo: o que estava escrito nele
    marcado: bool | None = None  # em clique numa caixa de marcar: como ela estava antes
    # A hora da primeira e da última letra desde o gesto anterior, nunca quais. None: não dá para saber se houve.
    letras: tuple[float, ...] | None = None


DIRETO = "direto"
# TDBGrid, TStringGrid, TcxGridSite, MSFlexGridWndClass, fpSpread70. A caixinha da célula, TInplaceEdit, não conta.
GRADE = re.compile(r"^(?!.*edit).*(grid|flex|spread)", re.IGNORECASE)


class NoCampo:
    """O campo em que a pessoa está durante a aula, e o que ela escreveu nele.

    O próprio campo conta o texto. Falta saber quem mexeu: muito sistema troca o código pelo nome, ou põe o número do
    pedido, assim que ela aperta Enter ou clica em “Novo”. É dela o que muda depois de uma letra, de colar ou de uma
    sugestão escolhida. É do programa o que muda depois que ela chega, aperta Enter, F10 ou Tab, ou clica fora dali.
    """

    def __init__(self, ao_ver: Callable[[Gesto], None], ler: Callable[[int, int], str | None]):
        # ler(controle, prazo em milissegundos): None se não for campo ou se o programa não responder.
        self.ao_ver, self.ler = ao_ver, ler
        self.controle, self.janela, self.x, self.y = 0, "", 0, 0
        self.lista = False  # nela vale a opção em que ficou, mesmo que só apareça depois do Enter
        self.dela = self.agiu = False  # ela mexeu no texto; ela apertou ou clicou algo desde que chegou
        self.texto = self.antes = ""  # como está, e como estava antes de ela mexer
        self.lidos: deque[tuple[float, str]] = deque(maxlen=60)  # enquanto quem mexe é o programa
        self.mexeu = self.leu = self.desde = self.proxima = self.seta = 0.0

    @property
    def papel(self) -> str:
        return DIRETO if self.controle else ""

    def entrar(self, hora: float, janela: str, controle: int, x: int, y: int, lista: bool = False) -> None:
        texto = self.ler(controle, 300)
        self.controle, self.janela, self.x, self.y = (controle if texto is not None else 0), janela, x, y
        self.lista, self.dela, self.agiu, self.seta, self.texto = lista, False, False, 0.0, texto or ""
        self._recomecar(hora)

    def abriu(self, hora: float) -> None:
        """A célula da grade só vira campo quando ela digita: a primeira letra já veio dentro dele."""
        self.antes, self.dela, self.mexeu = "", True, hora

    def escreveu(self, hora: float) -> None:
        if not self.controle:
            return
        if not self.dela:  # o aviso da tecla pode vir um pouco depois da letra: vale o que havia antes disso
            velhos = [texto for lido, texto in self.lidos if lido <= hora - 0.2]
            self.antes = velhos[-1] if velhos else self.lidos[0][1]
        self.dela, self.mexeu, self.proxima = True, hora, 0.0

    def olhar(self, hora: float) -> None:
        """Lê o campo: sem parar enquanto ela escreve, e de vez em quando depois disso."""
        if self.seta and hora - self.seta > 0.06:  # as setas não a tiraram dali: está escolhendo numa lista
            self.lista, self.seta = True, 0.0
            self.escreveu(hora)
        if not self.controle or hora < self.proxima:
            return
        texto = self.ler(self.controle, 60)
        if texto is None:  # o programa está ocupado
            self.proxima = hora + 0.2
            return
        if texto != self.texto and not self.dela:
            if hora - self.desde > 3:  # nada fez o programa mexer nele: foi ela, e a tecla passou despercebida
                self.escreveu(hora)
            elif self.agiu:
                self._avisar("preenchido", hora, texto)
        self.texto, self.leu = texto, hora
        self.proxima = hora if hora - self.mexeu < 0.3 else hora + 0.1
        if not self.dela:
            self.lidos.append((hora, texto))

    def contar(self, hora: float, agiu: bool = True) -> None:
        """Ela apertou uma tecla de comando ou clicou, ou só saiu do campo."""
        if not self.controle:
            return
        self.agiu = self.agiu or agiu
        # Leitor de código de barras aperta Enter colado na última letra: não deu tempo de ler tudo.
        if self.dela and (self.lista or self.leu - self.mexeu < 0.02):
            self.texto = self.ler(self.controle, 300) or self.texto
        if self.dela and self.texto != self.antes:
            self._avisar("campo", hora, self.texto)
        self.dela = self.dela and self.lista
        self._recomecar(hora)

    def conferir(self, hora: float) -> None:
        """Ela já está em outro campo. O programa mexeu neste na mesma hora em que recebeu a tecla?"""
        if not self.controle or self.dela or not self.agiu:
            return
        texto = self.ler(self.controle, 60)
        if texto is not None and texto != self.texto:
            self._avisar("preenchido", hora, texto)
            self.texto = texto

    def _avisar(self, tipo: str, hora: float, texto: str) -> None:
        if texto.strip():
            self.ao_ver(Gesto(tipo, self.janela, self.x, self.y, papel=DIRETO, hora=hora, texto=texto))

    def _recomecar(self, hora: float) -> None:
        self.antes, self.desde, self.proxima = self.texto, hora, 0.0
        self.lidos.clear()
        self.lidos.append((hora, self.texto))


if NO_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _u = ctypes.windll.user32
    _k = ctypes.windll.kernel32

    class _Teclado(ctypes.Structure):
        _fields_ = [
            ("tecla", wintypes.WORD),
            ("codigo", wintypes.WORD),
            ("marcas", wintypes.DWORD),
            ("hora", wintypes.DWORD),
            ("extra", ctypes.c_size_t),
        ]

    class _Mouse(ctypes.Structure):
        _fields_ = [
            ("x", wintypes.LONG),
            ("y", wintypes.LONG),
            ("dados", wintypes.DWORD),
            ("marcas", wintypes.DWORD),
            ("hora", wintypes.DWORD),
            ("extra", ctypes.c_size_t),
        ]

    class _Uniao(ctypes.Union):
        _fields_ = [("teclado", _Teclado), ("mouse", _Mouse)]

    class _Entrada(ctypes.Structure):
        _fields_ = [("tipo", wintypes.DWORD), ("u", _Uniao)]

    class _Ultima(ctypes.Structure):
        _fields_ = [("tamanho", wintypes.UINT), ("hora", wintypes.DWORD)]

    def _mandar(eventos: list[tuple[int, int, int]]) -> None:
        lista = (_Entrada * len(eventos))()
        for entrada, (tecla, codigo, marcas) in zip(lista, eventos, strict=True):
            entrada.tipo = 1
            entrada.u.teclado = _Teclado(tecla, codigo, marcas, 0, 0)
        if _u.SendInput(len(lista), lista, ctypes.sizeof(_Entrada)) != len(lista):
            raise OSError("o Windows recusou o teclado. O programa pode estar como administrador")

    def _dono(janela) -> int:
        pid = wintypes.DWORD()
        _u.GetWindowThreadProcessId(janela, ctypes.byref(pid))
        return pid.value

    def _dono_de_verdade(janela) -> int:
        """Aplicativo da loja da Microsoft fica dentro de uma moldura, que é de outro processo."""
        moldura, dentro = _dono(janela), None
        while dentro := _u.FindWindowExW(janela, dentro, "Windows.UI.Core.CoreWindow", None):
            if _dono(dentro) != moldura:
                return _dono(dentro)
        return moldura

    def janela_da_frente() -> int:
        """Processo do programa em uso."""
        return _dono_de_verdade(_u.GetForegroundWindow())

    def _parado_ha() -> tuple[int, int]:
        """(hora da última entrada, hora de agora), no relógio do Windows em milissegundos."""
        dados = _Ultima(ctypes.sizeof(_Ultima), 0)
        _u.GetLastInputInfo(ctypes.byref(dados))
        return dados.hora, _k.GetTickCount() & 0xFFFFFFFF

    _u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    _u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p

    @contextlib.contextmanager
    def _pixels_reais():
        """Com a tela em 125% ou 150%, o Windows só fala em pixels de verdade com quem pede."""
        antes = _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # por monitor, versão 2
        try:
            yield
        finally:
            if antes:
                _u.SetThreadDpiAwarenessContext(antes)

    def mouse_em() -> tuple[int, int]:
        ponto = wintypes.POINT()
        with _pixels_reais():
            _u.GetCursorPos(ctypes.byref(ponto))
        return ponto.x, ponto.y

    def clicar(x: int, y: int, botao: str = "left", vezes: int = 1) -> bool:
        """Clica com o mouse nesse ponto da tela. Falso se o cursor não foi até lá, e então nada foi clicado."""
        for _ in range(2):  # de um monitor para outro, com escalas diferentes, o Windows erra da primeira vez
            with _pixels_reais():
                _u.SetCursorPos(x, y)
            if mouse_em() == (x, y):
                break
        else:
            return False
        direito = (botao == "right") != bool(_u.GetSystemMetrics(23))  # botões trocados, para canhoto
        aperta, solta = (_Entrada(0, _Uniao(mouse=_Mouse(marcas=m))) for m in ((0x8, 0x10) if direito else (0x2, 0x4)))
        for vez in range(vezes):
            if not _u.SendInput(1, ctypes.byref(aperta), ctypes.sizeof(_Entrada)):
                return bool(vez)
            time.sleep(0.015)  # programa antigo não vê um toque instantâneo
            for _ in range(50):  # o botão não pode ficar apertado
                if _u.SendInput(1, ctypes.byref(solta), ctypes.sizeof(_Entrada)):
                    break
                time.sleep(0.01)
        return True

    _u.WindowFromPoint.argtypes = [wintypes.POINT]
    _u.WindowFromPoint.restype = _u.GetForegroundWindow.restype = _u.GetAncestor.restype = ctypes.c_void_p
    _u.GetAncestor.argtypes = [ctypes.c_void_p, wintypes.UINT]
    _u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _u.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    _u.FindWindowExW.restype = ctypes.c_void_p
    _u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]

    def ponto_livre(x: float, y: float, janela: str) -> bool:
        """O clique nesse ponto cairia nessa janela, ou num menu dela?"""
        alvo = int(janela.removeprefix("w-"))  # o agent-desktop usa o número da janela no Windows
        with _pixels_reais():
            embaixo = _u.WindowFromPoint(wintypes.POINT(round(x), round(y)))
        if not embaixo:
            return False
        solta = _u.GetAncestor(embaixo, 2)  # GA_ROOT
        if solta == _u.GetAncestor(alvo, 2):
            return True
        # Menu e lista aberta costumam ser janelas soltas do mesmo programa, sem barra de título. Com barra é outra
        # janela, como “Salvar como”: a foto da de trás não a mostra, e o clique cairia dentro dela.
        com_titulo = _u.GetWindowLongW(solta, -16) & 0x00C00000 == 0x00C00000  # GWL_STYLE e WS_CAPTION
        dela = _dono(solta) == _dono(alvo) or _u.GetAncestor(solta, 3) == _u.GetAncestor(alvo, 3)  # GA_ROOTOWNER
        return dela and not com_titulo

    _u.IsWindow.argtypes = _u.IsWindowEnabled.argtypes = [ctypes.c_void_p]
    _u.GetWindow.argtypes = [ctypes.c_void_p, wintypes.UINT]
    _u.GetWindow.restype = ctypes.c_void_p

    def bloqueada(janela: str) -> bool:
        """Há uma janela dela aberta por cima, que precisa ser fechada antes? O teclado vai para essa outra."""
        esta = int(janela.removeprefix("w-"))
        return bool(_u.IsWindow(esta)) and not _u.IsWindowEnabled(esta)

    def esperar_atender(janela: str, no_maximo: int = 1500) -> bool:
        """Até o programa voltar a responder ao Windows, em milissegundos. Falso se ele não voltou."""
        esta, lixo = int(janela.removeprefix("w-")), ctypes.c_size_t()
        foi = _u.SendMessageTimeoutW(esta, 0, 0, None, 2, no_maximo, ctypes.byref(lixo))
        return bool(foi) or not _u.IsWindow(esta)

    def dona(janela: str) -> str:
        """A janela que abriu esta por cima de si. O “Salvar como” do Chrome é de outro processo, e só isto os liga."""
        abriu = _u.GetWindow(int(janela.removeprefix("w-")), 4)  # GW_OWNER
        return f"w-{abriu}" if abriu else ""

    _u.SendMessageTimeoutW.argtypes = [
        ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
    ]  # fmt: skip
    _u.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    _u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _VISITA = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)
    _u.EnumChildWindows.argtypes = [ctypes.c_void_p, _VISITA, ctypes.c_void_p]

    def _perguntar(janela, mensagem: int, numero: int = 0, destino=None, prazo: int = 300) -> int:
        """Pergunta a um controle. -1 se ele não responder logo: programa travado não pode travar o Piko."""
        volta = ctypes.c_ssize_t()
        foi = _u.SendMessageTimeoutW(janela, mensagem, numero, destino, 2, prazo, ctypes.byref(volta))
        return volta.value if foi else -1

    def _opcoes_de(janela) -> tuple[str, ...]:
        achadas = []
        for i in range(min(_perguntar(janela, 0x0146), 200)):  # CB_GETCOUNT
            tamanho = _perguntar(janela, 0x0149, i)  # CB_GETLBTEXTLEN
            if not 0 <= tamanho < 1000:
                return ()
            texto = ctypes.create_unicode_buffer(tamanho + 1)
            _perguntar(janela, 0x0148, i, ctypes.cast(texto, ctypes.c_void_p))  # CB_GETLBTEXT
            if not texto.value.isprintable():
                return ()  # lista desenhada pelo programa: isto não é texto
            achadas.append(texto.value)
        return tuple(dict.fromkeys(a for a in achadas if a.strip()))

    def opcoes_das_listas(janela: str) -> list[tuple[int, int, int, int, tuple[str, ...]]]:
        """(esquerda, topo, direita, base, opções) das listas. Por acessibilidade, só com a lista aberta."""
        achadas = []

        def visitar(filho, _):
            classe, r = ctypes.create_unicode_buffer(256), wintypes.RECT()
            _u.GetClassNameW(filho, classe, 256)
            if "combobox" in classe.value.lower() and _u.IsWindowVisible(ctypes.c_void_p(filho)):
                _u.GetWindowRect(filho, ctypes.byref(r))
                if opcoes := _opcoes_de(filho):
                    achadas.append((r.left, r.top, r.right, r.bottom, opcoes))
            return True

        with _pixels_reais():
            _u.EnumChildWindows(int(janela.removeprefix("w-")), _VISITA(visitar), None)
        return achadas

    def classes(janela: str) -> list[tuple[int, int, int, int, str]]:
        """(esquerda, topo, direita, base, classe) dos controles. A classe diz com que o programa foi feito."""
        achadas = []

        def visitar(filho, _):
            classe, r = ctypes.create_unicode_buffer(256), wintypes.RECT()
            if _u.IsWindowVisible(ctypes.c_void_p(filho)):
                _u.GetClassNameW(filho, classe, 256)
                _u.GetWindowRect(filho, ctypes.byref(r))
                achadas.append((r.left, r.top, r.right, r.bottom, classe.value))
            return True

        with _pixels_reais():
            _u.EnumChildWindows(int(janela.removeprefix("w-")), _VISITA(visitar), None)
        return achadas

    def esc_apertado() -> bool:
        return bool(_u.GetAsyncKeyState(0x1B) & 0x8000)

    # --- acompanhar a pessoa enquanto ela ensina ---

    PAPEIS = {
        12: "menuitem", 29: "cell", 30: "link", 34: "listitem", 36: "treeitem", 37: "tab", 42: "textfield",
        43: "button", 44: "checkbox", 45: "radiobutton", 46: "combobox", 56: "button", 57: "button", 62: "button",
    }  # fmt: skip
    # Só atalhos e teclas de comando. Letra solta nunca é consultada: o que a pessoa digita não passa por aqui.
    COMANDOS = {0x70 + i: f"f{i + 1}" for i in range(12)} | {0x0D: "enter", 0x1B: "esc", 0x2D: "insert", 0x2E: "delete"}
    LETRAS = {codigo: chr(codigo).lower() for codigo in (*range(0x30, 0x3A), *range(0x41, 0x5B))}
    # Tab, Shift, Ctrl, Alt, Caps Lock, Page Up até as setas e as teclas Windows: mudam o cursor de lugar sem escrever.
    ANDAM = (0x09, 0x10, 0x11, 0x12, 0x14, *range(0x21, 0x29), 0x5B, 0x5C)
    TAB, ESCOLHEM = 0x09, {0x21, 0x22, 0x26, 0x28}  # Page Up, Page Down, para cima e para baixo: trocam a sugestão
    EDITAM = {"ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y", "shift+insert", "delete", "shift+delete", "esc"}
    VIGIADAS = (0x01, 0x02, 0x04, *COMANDOS, *ANDAM)

    # Barra de tarefas, área de trabalho e Alt+Tab: trocar de janela não é passo. Quem repete acha a janela pelo título.
    DO_WINDOWS = {
        "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "MultitaskingViewFrame",
        "XamlExplorerHostIslandWindow", "TaskListThumbnailWnd", "Windows.UI.Core.CoreWindow",
    }  # fmt: skip

    def _classe(janela) -> str:
        classe = ctypes.create_unicode_buffer(256)
        _u.GetClassNameW(janela, classe, 256)
        return classe.value

    def _do_windows(janela) -> bool:
        return _classe(janela) in DO_WINDOWS

    class _Foco(ctypes.Structure):
        _fields_ = [
            ("tamanho", wintypes.DWORD),
            ("marcas", wintypes.DWORD),
            *((n, ctypes.c_void_p) for n in ("ativa", "foco", "captura", "menu", "movendo", "cursor")),
            ("caixa", wintypes.RECT),
        ]

    class _Achado(NamedTuple):
        nome: str = ""
        papel: str = ""
        marcado: bool | None = None  # caixa de marcar

    def _nome_no_ponto(x: int, y: int) -> _Achado:
        """O que há nesse ponto, pela acessibilidade antiga do Windows, que enxerga até item de menu aberto."""
        import pythoncom

        pythoncom.CoInitialize()
        achado = _perguntar_nome(x, y, -4)
        if not achado.papel:
            # Programa antigo com a tela em 125% ou 150%: ele mede em pixels de mentira, e a pergunta tem de ir igual.
            escala = _u.GetDpiForSystem() / 96
            achado = _perguntar_nome(round(x / escala), round(y / escala), -1) if escala > 1 else achado
        return achado

    def _perguntar_nome(x: int, y: int, modo: int) -> _Achado:
        import pythoncom

        objeto, filho = ctypes.c_void_p(), (ctypes.c_byte * 24)()
        ler = ctypes.oledll.oleacc.AccessibleObjectFromPoint
        ler.argtypes = [wintypes.POINT, ctypes.c_void_p, ctypes.c_void_p]
        antes = _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(modo))
        try:
            ler(wintypes.POINT(x, y), ctypes.byref(objeto), ctypes.byref(filho))
            if not objeto.value:
                return _Achado()
            controle = pythoncom.ObjectFromAddress(objeto.value, pythoncom.IID_IDispatch)
            qual = ctypes.c_long.from_buffer(filho, 8).value if ctypes.c_ushort.from_buffer(filho).value == 3 else 0
            saber = lambda o_que: controle.Invoke(o_que, 0, pythoncom.DISPATCH_PROPERTYGET, True, qual)  # noqa: E731
            nome, papel, marcado = saber(-5003), saber(-5006), None  # accName e accRole
            papel = PAPEIS.get(papel, "") if isinstance(papel, int) else ""
            if papel == "cell":  # o nome da célula é “Produto Row 0”. Interessa o que está escrito nela
                nome = saber(-5004)  # accValue
            if papel == "checkbox" and isinstance(estado := saber(-5007), int):  # accState
                marcado = bool(estado & 0x10)
        finally:
            if antes:
                _u.SetThreadDpiAwarenessContext(antes)
        return _Achado(str(nome or ""), papel, marcado)

    class _Leitor:
        """Pergunta o nome com prazo: um programa travado não pode travar quem está olhando."""

        def __init__(self):
            self.fila = ThreadPoolExecutor(1)

        def perguntar(self, x: int, y: int) -> Future:
            return self.fila.submit(_nome_no_ponto, x, y)

        def nome(self, x: int, y: int) -> _Achado:
            try:
                return self.perguntar(x, y).result(0.4)
            except Exception:  # sem nome, o Piko guarda o lugar e a aparência
                self.fila.shutdown(wait=False)
                self.fila = ThreadPoolExecutor(1)
                return _Achado()

    _perguntador = _Leitor()

    def opcao_no_ponto(x: float, y: float) -> str:
        """O nome da opção de lista que está ali agora. Vazio se não for uma, ou se o Windows não souber."""
        achado = _perguntador.nome(round(x), round(y))
        return achado.nome if achado.papel == "listitem" else ""

    _EM_AULA = threading.Event()

    class _Pouso:
        """O que há embaixo do mouse assim que ele para. Um toque no touchpad é tão rápido que o menu some antes de dar
        para perguntar."""

        def __init__(self, leitor: _Leitor):
            self.leitor, self.ponto, self.desde = leitor, (-1, -1), 0.0
            self.raiz, self.resposta = 0, None

        def olhar(self, ponto: tuple[int, int], agora: float) -> None:
            if ponto != self.ponto:
                self.ponto, self.desde, self.resposta = ponto, agora, None
            elif not self.resposta and agora - self.desde > 0.04:
                self.raiz = _u.GetAncestor(_u.WindowFromPoint(wintypes.POINT(*ponto)), 2) or 0
                if self.raiz and _dono(self.raiz) != os.getpid():
                    self.resposta = self.leitor.perguntar(*ponto)

        def achado(self, ponto: tuple[int, int], agora: float) -> tuple[int, _Achado] | None:
            """(janela, o que há ali). Depois de dois segundos a tela pode ser outra, e vale perguntar de novo."""
            if ponto != self.ponto or not self.resposta or agora - self.desde > 2:
                return None
            try:
                achado = self.resposta.result(0.4)
            except Exception:  # o programa não respondeu a tempo
                return None
            return (self.raiz, achado) if achado.papel else None

    def _campo_com_foco() -> tuple[tuple[int, int, int] | None, tuple | None, bool]:
        """(controle em que o teclado escreve, com o ponto no meio dele; onde o traço de escrever está piscando; se há
        um menu aberto, que é quem recebe as setas)."""
        dados = _Foco(tamanho=ctypes.sizeof(_Foco))
        if not _u.GetGUIThreadInfo(0, ctypes.byref(dados)) or not dados.foco:
            return None, None, False
        r, t = wintypes.RECT(), dados.caixa
        _u.GetWindowRect(dados.foco, ctypes.byref(r))
        traco = (dados.cursor, t.left, t.top) if dados.cursor else None
        return (dados.foco, (r.left + r.right) // 2, (r.top + r.bottom) // 2), traco, bool(dados.marcas & 0x1C)

    def foco_em() -> tuple[int, int] | None:
        """O meio do controle em que o teclado escreve."""
        with _pixels_reais():
            agora = _campo_com_foco()[0]
        return agora[1:] if agora else None

    # Edit, TDBEdit, ThunderRT6TextBox, WindowsForms10.COMBOBOX…: controles do Windows, que contam o próprio texto.
    COM_TEXTO = re.compile(r"edit|memo|combo|textbox|lookup|datetime", re.IGNORECASE)
    COM_LISTA = re.compile(r"combo|lookup|dropdown|datetime", re.IGNORECASE)

    def _texto_de(controle: int, prazo: int) -> str | None:
        """O que está escrito no campo, perguntado a ele mesmo: não depende de ler a tela, que pode demorar. None para o
        que não é campo, para senha e para o programa que não respondeu no prazo, em milissegundos."""
        classe = _classe(controle)
        # ES_PASSWORD, que numa lista quer dizer outra coisa, ou EM_GETPASSWORDCHAR, a letra que esconde o texto.
        senha = _u.GetWindowLongW(controle, -16) & 0x20 and "combo" not in classe.lower()
        if not COM_TEXTO.search(classe) or senha or _perguntar(controle, 0x00D2, prazo=prazo):
            return None
        tamanho = _perguntar(controle, 0x000E, prazo=prazo)  # WM_GETTEXTLENGTH
        if not 0 <= tamanho < 4000:
            return None
        texto = ctypes.create_unicode_buffer(tamanho + 1)
        destino = ctypes.cast(texto, ctypes.c_void_p)
        return texto.value if _perguntar(controle, 0x000D, tamanho + 1, destino, prazo) >= 0 else None  # WM_GETTEXT

    def _e_do_campo(controle: int, raiz: int, ponto: wintypes.POINT, ali: _Achado) -> bool:
        """O clique ainda é de quem está no campo? Sugestão e Colar abrem numa janelinha à parte, e a setinha fica
        colada nele. Já um clique em “Novo” faz o programa mexer no campo, mesmo sem tirar o cursor dali."""
        if ali.papel == "menuitem":
            return bool(re.match(r"colar|paste|recortar|cut|desfazer|undo", ali.nome.replace("&", ""), re.IGNORECASE))
        if raiz != _u.GetAncestor(controle, 2) or re.search("updown|spin", _classe(_u.WindowFromPoint(ponto)), re.I):
            return True
        campo, junto = wintypes.RECT(), wintypes.RECT()
        _u.GetWindowRect(controle, ctypes.byref(campo))
        _u.GetWindowRect(_u.GetParent(controle), ctypes.byref(junto))
        alto, largo = (junto.bottom - junto.top) - (campo.bottom - campo.top), junto.right - junto.left
        caixa = junto if alto < 14 and largo < campo.right - campo.left + 60 else campo
        return caixa.left <= ponto.x < caixa.right and caixa.top <= ponto.y < caixa.bottom

    def espiar(parar: threading.Event, ao_ver: Callable[[Gesto], None], pousar: bool = False) -> None:
        """Avisa cada clique, atalho e campo em que a pessoa entra, até `parar`. Janelas do próprio Piko não contam.

        Também avisa que ela escreveu, sem saber o quê: houve tecla, e o traço que pisca no texto andou. `pousar` é para
        a aula: olha o que há embaixo do mouse antes do clique, e quem só observa espera ela acabar.
        """
        if pousar:
            _EM_AULA.set()
            try:
                _espiar(parar, ao_ver, True)
            finally:
                _EM_AULA.clear()
        else:
            _espiar(parar, ao_ver, False)

    def _espiar(parar: threading.Event, avisar: Callable[[Gesto], None], pousar: bool) -> None:
        abaixo: set[int] = set()
        letras: set[int] = set()
        escritas: tuple[float, ...] = ()

        def ao_ver(g: Gesto) -> None:
            nonlocal escritas
            avisar(replace(g, letras=escritas))
            escritas = ()

        def olhar_teclas() -> tuple[set[int], bool]:
            """(as vigiadas que ela acabou de apertar; se alguma foi apertada ou solta)."""
            nonlocal abaixo
            antes, estados = abaixo, {t: _u.GetAsyncKeyState(t) for t in VIGIADAS}
            abaixo = {t for t, estado in estados.items() if estado & 0x8000}
            # Um toque rápido cabe entre duas olhadas: o Windows guarda no último bit.
            novas = {t for t, estado in estados.items() if t not in antes and estado & 0x8001}
            return novas, bool(novas) or abaixo != antes

        leitor, foco, traco = _Leitor(), None, None
        campo = NoCampo(ao_ver, _texto_de if pousar else lambda controle, prazo: None)  # quem só observa não lê nada
        pouso, entrada = _Pouso(leitor), _parado_ha()[0]
        livre = tecla_em = escreveu = avisado = explicada = atalho = desceu = letra = 0.0
        esquerdo = 2 if _u.GetSystemMetrics(23) else 1  # botões trocados, para canhoto
        lugar, hora = mouse_em(), time.monotonic()
        olhar_teclas()
        frente = _u.GetForegroundWindow()
        with _pixels_reais():
            while not parar.wait(0.008):
                if not pousar and _EM_AULA.is_set():  # dois perguntando ao mesmo tempo roubariam os toques um do outro
                    parar.wait(0.2)
                    continue
                # A tecla foi para quem estava na frente antes dela: F10 pode abrir um “Confirma?” na mesma hora.
                era, frente = frente, _u.GetForegroundWindow()
                passada, hora, ponto = hora, time.monotonic(), wintypes.POINT()
                _u.GetCursorPos(ctypes.byref(ponto))
                onde, ultima = (ponto.x, ponto.y), _parado_ha()[0]
                novas, trocou = olhar_teclas()
                entrou, entrada = ultima != entrada, ultima
                # As duas leituras não são do mesmo instante: a tecla pode aparecer solta uma volta antes da hora dela.
                if trocou and not entrou:
                    explicada = hora
                elif entrou and not trocou and hora - explicada < 0.03:
                    entrou, explicada = False, 0.0
                mexeu, lugar = entrou and onde == lugar, onde  # sem o mouse andar: tecla, botão ou roda
                if esquerdo in novas:
                    if escreveu > avisado:  # o que ela escreveu veio antes deste clique
                        avisado = hora
                        ao_ver(Gesto("digitou", f"w-{era or frente}", papel=campo.papel, hora=escreveu))
                    campo.contar(hora)
                    antes = pouso.achado(onde, hora)
                    raiz = antes[0] if antes else _u.GetAncestor(_u.WindowFromPoint(ponto) or frente, 2)
                    pid = _dono(raiz) if raiz else os.getpid()
                    if pid != os.getpid() and _do_windows(raiz):
                        ao_ver(Gesto("fora", f"w-{raiz}", *onde, hora=hora))
                    elif pid != os.getpid():
                        ali = antes[1] if antes else leitor.nome(*onde)
                        clique = Gesto("clique", f"w-{raiz}", *onde, ali.nome, ali.papel, hora=hora, pid=pid)
                        ao_ver(replace(clique, marcado=ali.marcado))
                        if campo.controle and _e_do_campo(campo.controle, raiz, ponto, ali):
                            campo.escreveu(hora)
                    livre, tecla_em, entrada = time.monotonic() + 0.12, 0.0, _parado_ha()[0]
                    continue
                if 3 - esquerdo in novas:
                    ao_ver(Gesto("direito", f"w-{frente}", *onde, hora=hora))
                if pousar:
                    pouso.olhar(onde, hora)
                if not frente or _dono(frente) == os.getpid() or _do_windows(frente):
                    continue
                ctrl, alt, shift = 0x11 in abaixo, 0x12 in abaixo, 0x10 in abaixo
                antes_da_tecla = "ctrl+" * ctrl + "alt+" * alt + "shift+" * shift
                achadas = [antes_da_tecla + nome for tecla, nome in COMANDOS.items() if tecla in novas]
                if ctrl != alt:  # os dois juntos são o AltGr, que escreve / e °
                    antes, letras = letras, {t for t in LETRAS if _u.GetAsyncKeyState(t) & 0x8000}
                    achadas += [antes_da_tecla + nome for tecla, nome in LETRAS.items() if tecla in letras - antes]
                if ctrl != alt or abaixo & {0x5B, 0x5C}:
                    atalho = hora
                presas = abaixo - {0x10, 0x14}  # segurar Enter ou uma seta repete a tecla. Shift é de quem escreve
                desceu = hora if novas & presas else desceu
                # Letra solta não se consulta: sabe-se que foi uma porque houve tecla, e não foi nenhuma das vigiadas.
                if mexeu and not trocou and hora - atalho > 0.15 and not (presas and hora - desceu > 0.2):
                    campo.escreveu(hora)
                    letra, escritas = hora, (*(escritas[:1] or (passada,)), hora)
                if achadas or TAB in novas:
                    letra = 0.0
                agora, novo, menu_aberto = _campo_com_foco()
                saiu = bool(agora and agora != foco)
                if (achadas or saiu) and escreveu > avisado:  # foi no campo de antes que ela escreveu
                    avisado = hora
                    ao_ver(Gesto("digitou", f"w-{era or frente}", papel=campo.papel, hora=escreveu))
                if achadas or saiu or TAB in novas:
                    campo.contar(hora, agiu=bool(achadas) or TAB in novas)
                for teclas in achadas:
                    ao_ver(Gesto("teclas", f"w-{era or frente}", papel=campo.papel, teclas=teclas, hora=hora))
                if saiu:
                    campo.conferir(hora)
                    # A tela pode ter aberto agora mesmo, com o cursor já dentro dela, antes de contar como a da frente.
                    dele = f"w-{_u.GetAncestor(agora[0], 2) or frente}"
                    campo.entrar(hora, dele, *agora, lista=bool(COM_LISTA.search(_classe(agora[0]))))
                    na_grade = foco and (_u.GetParent(agora[0]) == foco[0] or GRADE.match(_classe(foco[0])))
                    if na_grade and hora - letra < 0.3:
                        campo.abriu(hora)
                    ao_ver(Gesto("foco", campo.janela, *agora[1:], papel=campo.papel, hora=hora, texto=campo.texto))
                elif agora and campo.controle:
                    if novas & ESCOLHEM and not menu_aberto:
                        campo.seta = hora
                    elif EDITAM.intersection(achadas):
                        campo.escreveu(hora)
                    campo.olhar(hora)
                foco = agora
                # Perguntar de novo pelos botões faria o Windows esquecer um toque rápido: vale o que já se sabe.
                if achadas or (abaixo | novas).intersection((1, 2, 4, *ANDAM)):
                    livre, tecla_em = hora + 0.12, 0.0  # soltar a tecla também conta como entrada
                elif mexeu and hora > livre:
                    tecla_em = hora
                if novo and novo != traco and hora - tecla_em < 0.3:
                    escreveu = hora
                traco = novo
                if escreveu > avisado and (hora - escreveu > 0.06 or hora - avisado > 0.5):
                    avisado = hora
                    ao_ver(Gesto("digitou", f"w-{frente}", papel=campo.papel, hora=hora))
            campo.contar(time.monotonic())  # ela disse “pronto” ainda dentro do último campo
            ao_ver(Gesto("fim", "", hora=time.monotonic()))
        leitor.fila.shutdown(wait=False)

    def _clicou() -> bool:
        """Algum botão do mouse foi apertado desde a última vez que perguntamos?"""
        return any([_u.GetAsyncKeyState(b) & 0x8001 for b in (1, 2, 4)])  # lista: precisa zerar os três

    def _teclou() -> bool:
        """Alguma tecla foi apertada desde a última vez? Qual foi não interessa, nem sai daqui. Só se pergunta depois de
        o Windows avisar que houve uma entrada: sem parar, é o que faz um programa que rouba senhas."""
        return any([_u.GetAsyncKeyState(t) & 0x8001 for t in range(0x08, 0xFF)])

    def som(acao: str) -> None:
        """As teclas de volume e de música do teclado. O Windows entrega a quem está tocando, mesmo em segundo plano."""
        teclas = {"mudo": 0xAD, "abaixar": 0xAE, "aumentar": 0xAF, "proxima": 0xB0, "anterior": 0xB1, "pausar": 0xB3}
        for _ in range(5 if acao in ("abaixar", "aumentar") else 1):
            _mandar([(teclas[acao], 0, 0), (teclas[acao], 0, 2)])

    TECLAS = {
        "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "end": 0x23, "home": 0x24,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "delete": 0x2E, "a": 0x41, "c": 0x43, "v": 0x56,
    }  # fmt: skip
    JUNTO = {"shift": 0x10, "ctrl": 0x11}
    # Sem esta marca, o Windows as toma pelas do teclado numérico, e com o Num Lock ligado solta o Shift antes delas.
    DE_ANDAR = {TECLAS[t] for t in ("end", "home", "left", "up", "right", "down", "delete")}

    def _escrever(texto: str) -> None:
        eventos = []
        bruto = texto.encode("utf-16-le")
        for i in range(0, len(bruto), 2):
            codigo = int.from_bytes(bruto[i : i + 2], "little")
            eventos += [(0, codigo, 4), (0, codigo, 6)]  # KEYEVENTF_UNICODE, e soltar
        _mandar(eventos)

    def _tecla(nome: str) -> None:
        *junto, nome = nome.split("+")
        codigos = [*(JUNTO[t] for t in junto), TECLAS[nome]]
        # Programa antigo lê o código físico, não o virtual.
        apertar = [(c, _u.MapVirtualKeyW(c, 0), int(c in DE_ANDAR)) for c in codigos]
        _mandar([*apertar, *((c, fisico, marca | 2) for c, fisico, marca in reversed(apertar))])

    def na_frente(janela: str) -> bool:
        return _u.GetForegroundWindow() == int(janela.removeprefix("w-"))

    def tecla_na(janela: str, combinacao: str) -> bool:
        """Aperta, se é uma das teclas comuns e se essa janela é a da frente. Senão, falso, e nada foi apertado."""
        *junto, nome = combinacao.split("+")
        if nome not in TECLAS or not JUNTO.keys() >= set(junto) or not na_frente(janela):
            return False
        _tecla(combinacao)
        time.sleep(0.03)
        return True

else:

    def _x(*args: str) -> str:
        with contextlib.suppress(FileNotFoundError):
            return subprocess.run(["xdotool", *args], capture_output=True, text=True, check=False).stdout.strip()
        return ""

    def janela_da_frente() -> int:
        return int(_x("getactivewindow", "getwindowpid") or 0)

    def _parado_ha() -> tuple[int, int]:
        return 0, 1_000_000

    def mouse_em() -> tuple[int, int]:
        achado = re.findall(r"-?\d+", _x("getmouselocation"))
        return (int(achado[0]), int(achado[1])) if len(achado) > 1 else (-1, -1)

    def clicar(x: int, y: int, botao: str = "left", vezes: int = 1) -> bool:
        return False

    def ponto_livre(x: float, y: float, janela: str) -> bool:
        return True

    def opcao_no_ponto(x: float, y: float) -> str:
        return ""

    def esperar_atender(janela: str, no_maximo: int = 1500) -> bool:
        return True

    def bloqueada(janela: str) -> bool:
        return False

    def dona(janela: str) -> str:
        return ""

    def opcoes_das_listas(janela: str) -> list[tuple[int, int, int, int, tuple[str, ...]]]:
        return []

    def classes(janela: str) -> list[tuple[int, int, int, int, str]]:
        return []

    def foco_em() -> tuple[int, int] | None:
        return None

    def esc_apertado() -> bool:
        return False

    def espiar(parar: threading.Event, ao_ver: Callable[[Gesto], None], pousar: bool = False) -> None:
        parar.wait()

    def _clicou() -> bool:
        return False

    def _teclou() -> bool:
        return False

    def som(acao: str) -> None:
        raise OSError("som só no Windows")

    def _escrever(texto: str) -> None:
        # O xdotool troca o mapa do teclado a cada letra acentuada, e o programa precisa de tempo para notar.
        for pedaco in re.findall(r"[ -~]+|[^ -~]", texto):
            _x("type", "--clearmodifiers", "--delay", "4" if pedaco.isascii() else "60", "--", pedaco)
            if not pedaco.isascii():
                time.sleep(0.06)

    def _tecla(nome: str) -> None:
        _x("key", {"tab": "Tab", "enter": "Return", "down": "Down", "shift+enter": "shift+Return"}[nome])

    def na_frente(janela: str) -> bool:
        return False

    def tecla_na(janela: str, combinacao: str) -> bool:
        return False


def parada_ha() -> float:
    """Segundos desde a última vez que a pessoa mexeu no mouse ou no teclado."""
    ultima, agora = _parado_ha()
    return max(0, agora - ultima) / 1000


class Vez:
    """De quem é a vez de mexer.

    Se a pessoa só passou o mouse, basta esperar ela parar. Se clicou ou digitou, a tela pode ter mudado, e quem pediu a
    ação precisa olhar de novo. Isso acontece uma vez por pedido: dali em diante, ele espera uma pausa e segue, porque
    foi ela quem mandou fazer. Para parar, há o Esc duas vezes e o toque no mascote.

    O Windows também conta como entrada o sinal de um mouse sem fio parado na mesa. Sem clique, sem tecla e sem o cursor
    andar, não foi ninguém.
    """

    TREMOR = 8  # pixels que um mouse parado pode andar sozinho

    def __init__(self, entrada=None, cursor=None, clicou=None, teclou=None):
        self.entrada = entrada or _parado_ha
        self.cursor = cursor or mouse_em
        self.clicou = clicou or _clicou
        self.teclou = teclou or _teclou
        self.nossa = 0  # hora em que a nossa última ação terminou
        self.onde = (-1, -1)
        self.avisou = self.ignorou = False  # neste pedido

    def novo_pedido(self) -> None:
        """O que ela fez antes de pedir não é interrupção."""
        self.avisou = self.ignorou = False
        self.terminei()

    def esperar(self, paciencia: float = 20) -> None:
        usou = andou = False
        comeco = time.monotonic()
        while True:
            ultima, agora = self.entrada()
            if ultima <= self.nossa + 120:
                break
            clicou, teclou = self.clicou(), self.teclou()  # os dois: perguntar é o que zera a marca
            usou = usou or clicou or teclou
            andou = andou or self._longe(self.cursor(), self.onde)
            if not (usou or andou):
                if not self.ignorou:
                    self.ignorou = True
                    logging.getLogger("piko").info("sinal do mouse ou do teclado sem ninguém mexer: segui")
                break
            if agora - ultima > (900 if usou else 350):
                break
            if time.monotonic() - comeco > (paciencia if usou and not self.avisou else min(paciencia, 3)):
                break
            time.sleep(0.08)
        if usou or andou:
            self.terminei()
        if usou and not self.avisou:
            self.avisou = True
            logging.getLogger("piko").info("a pessoa clicou ou digitou: olho a tela de novo")
            raise PessoaNoComando

    def esperar_calma(self, calma: float, no_maximo: float, parou=lambda: False) -> None:
        """Até ela passar `calma` segundos sem clicar, teclar nem andar com o mouse. Sinal solto não conta."""
        desde = time.monotonic()
        limite, onde, vista = desde + no_maximo, self.cursor(), self.entrada()[0]
        self.clicou(), self.teclou()
        while time.monotonic() < limite and time.monotonic() - desde < calma and not parou():
            time.sleep(0.1)
            if (entrou := self.entrada()[0]) == vista:
                continue
            vista, aqui, clicou, teclou = entrou, self.cursor(), self.clicou(), self.teclou()
            if clicou or teclou or self._longe(aqui, onde):
                desde, onde = time.monotonic(), aqui
        self.terminei()  # o que ela fez até aqui não é interrupção

    def _longe(self, a: tuple[int, int], b: tuple[int, int]) -> bool:
        return max(abs(a[0] - b[0]), abs(a[1] - b[1])) > self.TREMOR

    def terminei(self) -> None:
        self.nossa = self.entrada()[1]
        self.onde = self.cursor()
        self.clicou()  # zera a marca dos nossos próprios cliques
        self.teclou()  # e das nossas teclas


def digitar(texto: str, pid: int, nova_linha: str = "shift+enter") -> None:
    """Digita em quem está com o foco, conferindo a janela a cada pedaço.

    Quebra de linha vira Shift+Enter: em conversa, Enter sozinho enviaria.
    """
    for n, linha in enumerate(texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
        if n:
            tecla(nova_linha, pid)
        for i in range(0, len(linha), 40):
            _conferir(pid)
            _escrever(linha[i : i + 40])
            time.sleep(0.02)


def tecla(nome: str, pid: int) -> None:
    _conferir(pid)
    _tecla(nome)
    time.sleep(0.03)


def _conferir(pid: int) -> None:
    if janela_da_frente() != pid:
        porque = "outra janela passou para a frente, e parei de digitar. Leia a tela antes de continuar"
        raise PessoaNoComando(porque, no_meio=True)
