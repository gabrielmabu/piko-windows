"""O que dá para perguntar e pedir direto ao Windows, sem abrir outro programa a cada passo.

O agent-desktop lê e aciona qualquer programa, mas cada comando dele abre um processo e leva de 0,03 a 2 segundos. O
que está aqui leva milésimos. Cada função só age quando tem certeza de que é o lugar certo. Quando não tem, devolve None
ou False sem ter mexido em nada, e vale o caminho de sempre.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as Demorou

from .teclado import NO_WINDOWS
from .tela import INVISIVEIS, limpar_rotulo
from .texto import normalizar


class SemResposta(Exception):
    """A ação foi mandada, e o programa não respondeu a tempo. Pode ter valido: repetir seria arriscado."""


def _mesmo_nome(um: str, outro: str) -> bool:
    um, outro = (normalizar(limpar_rotulo(n.translate(INVISIVEIS))) for n in (um, outro))
    return bool(um) and um == outro


def paciencia(texto: str, era: str, tem: str) -> float:
    """Por quantos segundos parado vale esperar por `texto`, digitado num campo que antes tinha `era` e agora tem `tem`.
    Zero: já chegou."""
    quero, ja = (re.sub(r"\W", "", normalizar(t)) for t in (texto, tem))
    if tem != era and quero in ja:
        return 0
    # Igual ao que era, ou cortado: o navegador está ocupado. Com outra coisa, foi o site que trocou, e acabou.
    return 1 if tem == era or quero.startswith(ja) else 0.3


class Gatilho:
    """Quem manda a ação e quem desistiu de esperar por ela: só um dos dois vale."""

    def __init__(self):
        self.trava, self.mandou, self.desistiu = threading.Lock(), False, False

    def puxar(self) -> bool:
        with self.trava:
            self.mandou = not self.desistiu
            return self.mandou

    def desistir(self) -> bool:
        """Verdadeiro se nada foi mandado, nem vai ser."""
        with self.trava:
            self.desistiu = not self.mandou
            return self.desistiu


class AParte:
    """Faz uma coisa por vez em outra thread, com prazo: um programa travado não pode travar o Piko junto."""

    def __init__(self, preparar: Callable[[], object] = lambda: None):
        self.preparar, self.trava, self.fila = preparar, threading.Lock(), None

    def __call__(self, fazer: Callable, prazo: float):
        futuro: Future = Future()
        with self.trava:
            if not self.fila:
                self.fila = queue.SimpleQueue()
                threading.Thread(target=self._trabalhar, args=(self.fila,), daemon=True, name="direto").start()
            self.fila.put((fazer, futuro))
            try:
                return futuro.result(prazo)
            except Demorou:
                self.fila.put(None)  # quando ele destravar, acaba. O próximo pedido começa outro
                self.fila = None
                raise

    def _trabalhar(self, fila: queue.SimpleQueue) -> None:
        self.preparar()
        while pedido := fila.get():
            fazer, futuro = pedido
            try:
                futuro.set_result(fazer())
            except Exception as erro:
                futuro.set_exception(erro)


if NO_WINDOWS:
    import ctypes
    from ctypes import wintypes

    from .teclado import _classe, _dono_de_verdade, _perguntar, _pixels_reais, _texto_de

    _P, _I, _N, _D = ctypes.c_void_p, ctypes.c_int, wintypes.UINT, wintypes.DWORD
    # Cópias só deste módulo: o tipo dos argumentos de uma função vale para quem usa a mesma cópia.
    _u, _g, _k, _dwm = (ctypes.WinDLL(nome) for nome in ("user32", "gdi32", "kernel32", "dwmapi"))
    _VISITA = ctypes.WINFUNCTYPE(wintypes.BOOL, _P, _P)
    for _dll, _nome, _volta, *_tipos in (
        (_u, "EnumWindows", _I, _VISITA, _P),
        (_u, "EnumChildWindows", _I, _P, _VISITA, _P),
        (_u, "IsWindow", _I, _P),
        (_u, "IsWindowVisible", _I, _P),
        (_u, "IsWindowEnabled", _I, _P),
        (_u, "IsIconic", _I, _P),
        (_u, "InternalGetWindowText", _I, _P, ctypes.c_wchar_p, _I),
        (_u, "HungWindowFromGhostWindow", _P, _P),
        (_u, "GetForegroundWindow", _P),
        (_u, "GetWindowRect", _I, _P, _P),
        (_u, "GetWindow", _P, _P, _N),
        (_u, "GetAncestor", _P, _P, _N),
        (_u, "GetDlgCtrlID", _I, _P),
        (_u, "GetWindowLongW", _I, _P, _I),
        (_u, "GetDpiForWindow", _N, _P),
        (_u, "MonitorFromWindow", _P, _P, _D),
        (_u, "PostMessageW", _I, _P, _N, ctypes.c_size_t, ctypes.c_ssize_t),
        (_u, "GetDC", _P, _P),
        (_u, "ReleaseDC", _I, _P, _P),
        (_u, "PrintWindow", _I, _P, _P, _N),
        (_g, "CreateCompatibleDC", _P, _P),
        (_g, "CreateCompatibleBitmap", _P, _P, _I, _I),
        (_g, "SelectObject", _P, _P, _P),
        (_g, "GetDIBits", _I, _P, _P, _N, _N, _P, _P, _N),
        (_g, "DeleteObject", _I, _P),
        (_g, "DeleteDC", _I, _P),
        (_k, "OpenProcess", _P, _D, _I, _D),
        (_k, "QueryFullProcessImageNameW", _I, _P, _D, ctypes.c_wchar_p, _P),
        (_k, "CreateToolhelp32Snapshot", _P, _D, _D),
        (_k, "Process32FirstW", _I, _P, _P),
        (_k, "Process32NextW", _I, _P, _P),
        (_k, "CloseHandle", _I, _P),
        (_dwm, "DwmGetWindowAttribute", _I, _P, _D, _P, _D),
    ):
        getattr(_dll, _nome).restype = _volta
        getattr(_dll, _nome).argtypes = _tipos

    def _acordar() -> None:
        import pythoncom

        pythoncom.CoInitialize()

    _a_parte = AParte(_acordar)

    def _numero(janela: str) -> int:
        return int(janela.removeprefix("w-"))

    # --- as janelas abertas ---

    class _Processo(ctypes.Structure):
        _fields_ = [
            ("tamanho", _D), ("usos", _D), ("pid", _D), ("pilha", ctypes.c_size_t), ("modulo", _D), ("fios", _D),
            ("pai", _D), ("prioridade", wintypes.LONG), ("marcas", _D), ("arquivo", ctypes.c_wchar * 260),
        ]  # fmt: skip

    def _programa_de(pid: int) -> str:
        """O arquivo do programa, sem a pasta. É por ele que o Piko sabe em que não pode mexer."""
        caminho, tamanho = ctypes.create_unicode_buffer(4000), _D(4000)
        if aberto := _k.OpenProcess(0x1000, False, pid):  # PROCESS_QUERY_LIMITED_INFORMATION
            foi = _k.QueryFullProcessImageNameW(aberto, 0, caminho, ctypes.byref(tamanho))
            _k.CloseHandle(aberto)
            if foi:
                return caminho.value.rpartition("\\")[2]
        # O de outro usuário não se deixa abrir, mas aparece na lista de todos.
        todos, um = _k.CreateToolhelp32Snapshot(2, 0), _Processo(ctypes.sizeof(_Processo))
        tem = _k.Process32FirstW(todos, ctypes.byref(um))
        while tem and um.pid != pid:
            tem = _k.Process32NextW(todos, ctypes.byref(um))
        _k.CloseHandle(todos)
        return um.arquivo if tem else ""

    def janelas() -> list[dict] | None:
        """As janelas abertas, da frente para trás, com o que o agent-desktop conta de cada uma. O Piko pergunta por
        elas umas dez vezes a cada ação."""
        todas, titulo, some, r = [], ctypes.create_unicode_buffer(512), _D(), wintypes.RECT()
        _u.EnumWindows(_VISITA(lambda h, _: not todas.append(h)), None)
        na_frente, achadas, vistas = _u.GetForegroundWindow(), [], set()
        with _pixels_reais():
            for h in todas:
                if not _u.IsWindowVisible(h) or _u.GetWindowLongW(h, -20) & 0x80:  # WS_EX_TOOLWINDOW: barra solta
                    continue
                some.value = 0
                _dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(some), 4)  # DWMWA_CLOAKED: em outra área de trabalho
                tem_lugar = _u.GetWindowRect(h, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top
                frente = h == na_frente
                if _classe(h) == "Ghost":  # a cópia que o Windows põe na frente da que travou. A de verdade vem depois
                    h = _u.HungWindowFromGhostWindow(h) or h
                if some.value or not tem_lugar or h in vistas or not (pid := _dono_de_verdade(h)):
                    continue
                vistas.add(h)
                # Esta lê o título sem perguntar ao programa, que pode estar travado.
                tamanho = _u.InternalGetWindowText(h, titulo, 512)
                lugar = zip(
                    ("x", "y", "width", "height"), (r.left, r.top, r.right - r.left, r.bottom - r.top), strict=True
                )
                achadas.append(
                    {
                        "id": f"w-{h}",
                        "title": titulo.value if tamanho else "",
                        "app_name": _programa_de(pid),
                        "pid": pid,
                        "bounds": {lado: float(v) for lado, v in lugar},
                        "is_focused": frente,
                        "minimized": bool(_u.IsIconic(h)),
                    }
                )
        return achadas

    # --- a foto ---

    def foto(janela: str) -> tuple | None:
        """(a imagem da janela, o lugar dela na tela). Vale também para a que está atrás de outra. Vazio se agora não
        dá: o programa está ocupado, ou ainda não se desenhou. None se ela não se deixa fotografar assim."""
        try:
            return _a_parte(lambda: _fotografar(_numero(janela)), 2)
        except Demorou:
            return ()
        except Exception:
            return None

    _escala_do_monitor = ctypes.WinDLL("shcore").GetDpiForMonitor
    _escala_do_monitor.argtypes = [_P, _I, _P, _P]

    def _esticada(h: int) -> bool:
        """Com a tela em 125% ou 150%, o Windows estica o programa antigo, e a foto dele sai no tamanho de antes."""
        dpi = _N()
        _escala_do_monitor(_u.MonitorFromWindow(h, 2), 0, ctypes.byref(dpi), ctypes.byref(_N()))
        return _u.GetDpiForWindow(h) != dpi.value

    def _fotografar(h: int) -> tuple | None:
        from PIL import Image

        with _pixels_reais():
            if not _u.IsWindow(h) or _u.IsIconic(h) or _esticada(h):
                return None
            if _perguntar(h, 0, prazo=500) < 0:  # a foto ficaria esperando por ele
                return ()
            r, v = wintypes.RECT(), wintypes.RECT()
            _u.GetWindowRect(h, ctypes.byref(r))
            if _dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(v), ctypes.sizeof(v)):  # sem a borda invisível
                return None
            largura, altura = r.right - r.left, r.bottom - r.top
            corte = (v.left - r.left, v.top - r.top, v.right - r.left, v.bottom - r.top)
            if not (0 <= corte[0] < corte[2] <= largura and 0 <= corte[1] < corte[3] <= altura):
                return None
            tela = _u.GetDC(None)
            dc, papel = _g.CreateCompatibleDC(tela), _g.CreateCompatibleBitmap(tela, largura, altura)
            antes = _g.SelectObject(dc, papel)
            try:
                foi = _u.PrintWindow(h, dc, 2)  # PW_RENDERFULLCONTENT: também o que a placa de vídeo desenha
                _g.SelectObject(dc, antes)
                cabeca = (ctypes.c_uint32 * 11)(40, largura, 0x100000000 - altura, 1 | 32 << 16)
                dados = ctypes.create_string_buffer(largura * altura * 4)
                linhas = _g.GetDIBits(dc, papel, 0, altura, dados, cabeca, 0)
            finally:
                _g.DeleteObject(papel)
                _g.DeleteDC(dc)
                _u.ReleaseDC(None, tela)
        if not foi or linhas != altura:
            return None
        imagem = Image.frombuffer("RGB", (largura, altura), dados, "raw", "BGRX", 0, 1).crop(corte)
        menor, maior = imagem.convert("L").getextrema()
        if menor == maior:  # uma cor só: o programa não se desenhou nela
            return ()
        return imagem, {"x": v.left, "y": v.top, "width": imagem.width, "height": imagem.height}

    # --- botões e campos do próprio Windows ---

    BOTAO = re.compile(r"button|btn", re.IGNORECASE)
    DE_APERTAR = {0, 1, 0xB, 0xC, 0xD, 0xE, 0xF}  # o resto da família é caixa de marcar, bolinha ou moldura

    def _alvo_do_mouse(janela: str, x: float, y: float) -> int:
        """O controle em que um clique nesse ponto cairia, se a janela estivesse na frente. Zero se ele, ou o que está
        em volta dele, está desligado: com uma pergunta aberta por cima, é a janela inteira."""
        alvo, r = _numero(janela), wintypes.RECT()
        ponto = (round(y) & 0xFFFF) << 16 | round(x) & 0xFFFF

        def visitar(h, _):  # de cima para baixo, e cada um antes do que está dentro dele
            nonlocal alvo
            if _u.GetAncestor(h, 1) == alvo and _u.IsWindowVisible(h):
                _u.GetWindowRect(h, ctypes.byref(r))
                # WM_NCHITTEST: a moldura e o texto solto respondem que o clique passa por eles.
                if r.left <= x < r.right and r.top <= y < r.bottom:
                    alvo = h if _u.GetWindow(h, 5) or _perguntar(h, 0x0084, 0, ponto) != -1 else alvo
            return True

        with _pixels_reais():
            _u.EnumChildWindows(alvo, _VISITA(visitar), None)
        acima = alvo
        while acima:
            if not _u.IsWindowEnabled(acima):
                return 0
            acima = _u.GetAncestor(acima, 1)
        return alvo

    def do_windows(janela: str) -> bool:
        """É uma janela de pergunta, como “Salvar como” e “Confirma?”. Tudo o que ela tem está à vista."""
        return _classe(_numero(janela)) == "#32770"

    def _de_apertar(h: int) -> bool:
        """Entende a mensagem de apertar? Há programa que chama de botão o que só desenhou."""
        se_diz_botao = _perguntar(h, 0x0087)  # WM_GETDLGCODE
        return se_diz_botao > 0 and bool(se_diz_botao & 0x2000) and _u.GetWindowLongW(h, -16) & 0xF in DE_APERTAR

    def _escrito_no_botao(h: int) -> str:
        texto = ctypes.create_unicode_buffer(200)
        return texto.value if _perguntar(h, 0x000D, 200, ctypes.cast(texto, _P)) >= 0 else ""  # WM_GETTEXT

    def apertar(janela: str, x: float, y: float, nome: str) -> bool:
        """Aperta o botão com esse nome nesse ponto, com a mensagem que ele mesmo entende. Não usa o mouse nem traz a
        janela para a frente. Falso se ali não há esse botão, ou se ela está atrás de outra e o programa é dos que
        perdem esse clique. Então nada foi apertado."""
        h = _alvo_do_mouse(janela, x, y)
        classe = _classe(h) if h else ""
        if not BOTAO.search(classe) or not _de_apertar(h) or not _mesmo_nome(_escrito_no_botao(h), nome):
            return False
        if do_windows(janela):  # o que o próprio botão manda a ela quando é apertado: WM_COMMAND com BN_CLICKED
            return bool(_u.PostMessageW(_u.GetAncestor(h, 1), 0x0111, _u.GetDlgCtrlID(h) & 0xFFFF, h))
        # O botão comum pega o cursor ao ser apertado. A janela de trás acorda com isso, devolve o cursor a quem o
        # tinha, e o clique se perde.
        if not classe.startswith("WindowsForms") and _u.GetForegroundWindow() != _numero(janela):
            return False
        return bool(_u.PostMessageW(h, 0x00F5, 0, 0))  # BM_CLICK

    def _campo_em(janela: str, x: float, y: float) -> int:
        h = _alvo_do_mouse(janela, x, y) if do_windows(janela) else 0
        return h if h and _classe(h) == "Edit" else 0

    def escrito(janela: str, x: float, y: float) -> str | None:
        """O que está escrito no campo que há nesse ponto de uma janela de pergunta. None se não há, ou se é senha."""
        h = _campo_em(janela, x, y)
        return _texto_de(h, 300) if h else None

    def escrever(janela: str, x: float, y: float, texto: str) -> bool:
        """Troca o que está escrito num campo de uma janela de pergunta, como o nome em “Salvar como”, e confere com
        ele. Falso se ali não há um campo, ou se ele não ficou com o texto."""
        h = _campo_em(janela, x, y)
        return bool(h) and trocar_texto(h, texto)

    def trocar_texto(h: int, texto: str) -> bool:
        if _u.GetWindowLongW(h, -16) & 0x800 or _texto_de(h, 300) is None:  # ES_READONLY, ou de senha
            return False
        novo = ctypes.create_unicode_buffer(texto)
        _perguntar(h, 0x00B1, 0, _P(-1))  # EM_SETSEL: tudo
        _perguntar(h, 0x00C2, 1, ctypes.cast(novo, _P), 1000)  # EM_REPLACESEL: como se a pessoa digitasse
        return _texto_de(h, 300) == texto

    def escolher_na_lista(h: int, opcao: str) -> bool:
        """Falso se não é uma lista do Windows, ou se não há nela uma só opção com esse nome."""
        estilo = _u.GetWindowLongW(h, -16)
        # Desenhada pelo programa (CBS_OWNERDRAW), e sem os textos (CBS_HASSTRINGS)?
        if "combobox" not in _classe(h).lower() or estilo & 0x30 and not estilo & 0x200:
            return False
        nome = ctypes.create_unicode_buffer(opcao)
        qual = _perguntar(h, 0x0158, -1, ctypes.cast(nome, _P), 1000)  # CB_FINDSTRINGEXACT, do começo
        if qual < 0 or _perguntar(h, 0x0158, qual, ctypes.cast(nome, _P), 1000) != qual:
            return False
        if _perguntar(h, 0x014E, qual, prazo=1000) != qual:  # CB_SETCURSEL
            return False
        # O que ela diria à janela se a pessoa escolhesse: WM_COMMAND com CBN_SELCHANGE. É aí que o programa reage.
        _perguntar(_u.GetAncestor(h, 1), 0x0111, 1 << 16 | _u.GetDlgCtrlID(h) & 0xFFFF, h, 1000)
        return True

    # --- o que há num ponto da página ---

    _oleacc = ctypes.WinDLL("oleacc")
    _da_janela = _oleacc.AccessibleObjectFromWindow
    _da_janela.argtypes, _da_janela.restype = [_P, _D, _P, _P], ctypes.HRESULT
    # IID_IDispatch
    _DESPACHO = (ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex("0004020000000000c000000000000046"))
    _soltar = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
    DESLIGADO, COM_FOCO, SO_LER, FORA, FOCAVEL = 0x1, 0x4, 0x40, 0x18000, 0x100000
    # O programa não faz isso, ou aquilo já não existe. Qualquer outro erro pode ter vindo depois de o clique valer.
    RECUSAS = {-2147352573, -2147467263, -2147024809, -2147467259, -2147220995}
    DE_ESCREVER = {42, 46, 52}  # caixa de texto, lista e número
    DE_CLICAR = {12, 30, 34, 36, 37, 42, 43, 44, 45, 46, 56, 57, 62}  # botão, link, item de menu e de lista, aba, campo

    class _Parte:
        """Um pedaço da tela, pela acessibilidade antiga do Windows. O navegador responde em um milésimo."""

        def __init__(self, controle, filho: int = 0):
            self.controle, self.filho = controle, filho

        def saber(self, o_que: int):
            return self.controle.Invoke(o_que, 0, 2, True, self.filho)

        nome = property(lambda self: str(self.saber(-5003) or ""))
        papel = property(lambda self: self.saber(-5006))
        estado = property(lambda self: self.saber(-5007) or 0)
        valor = property(lambda self: str(self.saber(-5004) or ""))
        acao = property(lambda self: self.saber(-5013) or "")  # o que o clique faz: “press”, “jump”, “click ancestor”

        def lugar(self) -> tuple[int, int, int, int]:
            inteiro = (16387, 2)  # um número que ele devolve
            tipos = (inteiro, inteiro, inteiro, inteiro, (12, 1))
            return self.controle.InvokeTypes(-5015, 0, 1, (24, 0), tipos, 0, 0, 0, 0, self.filho)

        def pai(self) -> _Parte | None:
            if self.filho:
                return _Parte(self.controle)
            acima = self.controle.Invoke(-5000, 0, 2, True)
            return _Parte(acima) if acima is not None else None

        def agir(self) -> None:
            self.controle.Invoke(-5018, 0, 1, False, self.filho)

        def focar(self) -> None:
            self.controle.Invoke(-5014, 0, 1, False, 1, self.filho)

    def _no_ponto(h: int, x: float, y: float) -> _Parte | None:
        """O que há nesse ponto, perguntado à própria janela: não importa se outra está por cima."""
        import pythoncom

        ponteiro = _P()
        _da_janela(h, 0xFFFFFFFC, _DESPACHO, ctypes.byref(ponteiro))  # OBJID_CLIENT
        try:
            controle = pythoncom.ObjectFromAddress(ponteiro.value, pythoncom.IID_IDispatch)
        finally:
            _soltar(ponteiro)
        for _ in range(60):  # cada resposta é um pedaço menor
            achado = controle.Invoke(-5017, 0, 1, True, round(x), round(y))
            if achado is None:
                return None
            if isinstance(achado, int):
                return _Parte(controle, achado)
            controle = achado
        return None

    def _por_cima_no_ponto(h: int, x: float, y: float) -> _Parte | None:
        """O que está mesmo por cima nesse ponto. O Chrome, ocupado, responde com um palpite, que não conhece as barras
        paradas por cima do que rola, e só então pergunta à página. A resposta dela vem da vez seguinte."""
        _no_ponto(h, x, y)
        time.sleep(0.005)
        return _no_ponto(h, x, y)

    def _de_baixo_para_cima(parte: _Parte | None, quantos: int = 5):
        for _ in range(quantos):
            if parte is None:
                return
            yield parte
            parte = parte.pai()

    def acionar(janela: str, x: float, y: float, nome: str) -> bool:
        """Clica, na página, no que tem esse nome nesse ponto. Não usa o mouse, não traz a janela para a frente e vale
        para a que está atrás de outra. Falso se ali há outra coisa, e então nada foi clicado."""
        if _classe(_numero(janela)) == "MozillaWindowClass":
            return False  # o Firefox diz que clicou e, se a janela está tapada, não clica
        gatilho = Gatilho()

        def fazer() -> bool:
            with _pixels_reais():
                partes = _de_baixo_para_cima(_no_ponto(_numero(janela), x, y))
                parte = next((p for p in partes if _mesmo_nome(p.nome, nome) and p.acao), None)
                if not parte or parte.estado & (DESLIGADO | FORA) or not gatilho.puxar():
                    return False
                parte.agir()
                return True

        try:
            return _a_parte(fazer, 1.5)
        except Exception as erro:  # sem resposta no prazo, ou recusado
            if gatilho.desistir() or getattr(erro, "hresult", 0) in RECUSAS:
                return False
            raise SemResposta from erro

    def _campo_no_ponto(janela: str, x: float, y: float) -> _Parte | None:
        partes = _de_baixo_para_cima(_no_ponto(_numero(janela), x, y), 3)
        return next((p for p in partes if p.papel in DE_ESCREVER and p.estado & FOCAVEL), None)

    def focar(janela: str, x: float, y: float, nome: str, caixa: tuple[float, float, float, float]) -> bool:
        """Põe o cursor no campo da página que está nesse ponto, se for mesmo ele: o do mesmo lugar, do mesmo tamanho e
        com o mesmo nome, quando o site diz um."""

        def fazer() -> bool:
            with _pixels_reais():
                parte = _campo_no_ponto(janela, x, y)
                if not parte or parte.estado & (DESLIGADO | FORA | SO_LER):
                    return False
                if any(abs(a - b) > 3 for a, b in zip(parte.lugar(), caixa, strict=True)):
                    return False
                if (dele := normalizar(limpar_rotulo(parte.nome))) and dele not in normalizar(nome):
                    return False
                parte.focar()
                limite = time.monotonic() + 1  # ocupado, o navegador demora, e o outro caminho demora muito mais
                while not parte.estado & COM_FOCO:
                    if time.monotonic() > limite:
                        return False
                    time.sleep(0.02)
                return True

        try:
            return _a_parte(fazer, 1.5)
        except Exception:
            return False

    def esta_la(janela: str, x: float, y: float, caixa: tuple[float, float, float, float]) -> bool:
        """O que está nesse ponto da página, sem nada por cima, é o que tem esse lugar e esse tamanho?"""

        def fazer() -> bool:
            with _pixels_reais():
                partes = _de_baixo_para_cima(_por_cima_no_ponto(_numero(janela), x, y))
                return any(all(abs(a - b) <= 3 for a, b in zip(p.lugar(), caixa, strict=True)) for p in partes)

        try:
            return _a_parte(fazer, 1)
        except Exception:
            return False

    def chegou(janela: str, x: float, y: float, texto: str, era: str = "") -> bool:
        """Espera o que foi digitado aparecer inteiro no campo da página que está nesse ponto. As teclas vão para uma
        fila, e o que se pede por aqui passa na frente delas: com o navegador ocupado, o cursor já estaria no campo
        seguinte, e o fim do texto cairia lá."""

        def fazer() -> bool:
            with _pixels_reais():
                parte = _campo_no_ponto(janela, x, y)
            if parte and paciencia(texto, era, parte.valor) and not parte.estado & COM_FOCO:
                time.sleep(0.3)  # o cursor foi para outro lugar, e não dá para ver as letras
                return False
            visto, desde = None, time.monotonic()
            limite = desde + 3
            while parte and time.monotonic() < limite:
                if (tem := parte.valor) != visto:
                    visto, desde = tem, time.monotonic()
                espera = paciencia(texto, era, tem)
                if not espera or time.monotonic() - desde > espera:
                    return not espera
                time.sleep(0.01)
            return False

        try:
            return _a_parte(fazer, 4)
        except Exception:
            return False

    def nomes_no_ponto(janela: str, x: float, y: float) -> list[str]:
        """O que está escrito no botão, link ou campo que há nesse ponto da página. Vazio se não há um."""

        def fazer() -> list[str]:
            nomes = []
            with _pixels_reais():
                for parte in _de_baixo_para_cima(_por_cima_no_ponto(_numero(janela), x, y)):
                    nomes.append(parte.nome)
                    if parte.papel in DE_CLICAR:
                        return nomes
            return []

        try:
            return [limpar_rotulo(n) for n in _a_parte(fazer, 1) if n.strip() and len(n) <= 120]
        except Exception:
            return []

else:

    def janelas() -> list[dict] | None:
        return None

    def foto(janela: str) -> tuple | None:
        return None

    def do_windows(janela: str) -> bool:
        return False

    def apertar(janela: str, x: float, y: float, nome: str) -> bool:
        return False

    def escrito(janela: str, x: float, y: float) -> str | None:
        return None

    def escrever(janela: str, x: float, y: float, texto: str) -> bool:
        return False

    def acionar(janela: str, x: float, y: float, nome: str) -> bool:
        return False

    def focar(janela: str, x: float, y: float, nome: str, caixa: tuple[float, float, float, float]) -> bool:
        return False

    def esta_la(janela: str, x: float, y: float, caixa: tuple[float, float, float, float]) -> bool:
        return True

    def chegou(janela: str, x: float, y: float, texto: str, era: str = "") -> bool:
        return False

    def nomes_no_ponto(janela: str, x: float, y: float) -> list[str]:
        return []
