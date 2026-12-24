"""A mão: conversa com o agent-desktop, que lê e aciona os programas.

O agent-desktop (Vercel Labs, Apache-2.0) lê a tela pela acessibilidade do
Windows (UI Automation), não por imagem. Cada comando devolve um JSON. Este
módulo só chama o programa, entende a resposta e transforma falha em exceção.

A leitura da janela é feita antes por aqui mesmo (ver `leitura`), que é muito
mais rápida. Ele lê quando ela não dá conta, ou quando é ele que vai agir.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import leitura
from .direto import marca_das_janelas
from .teclado import na_frente, tecla_na

VERSAO_MINIMA = (1, 4, 0)
SEMPRE_FALTA = 20  # segundos
LEMBRADAS = 30  # leituras de que ainda vale um endereço. Ninguém guarda uma tela por tanto tempo

# Nenhuma chave de IA passa para o programa que mexe na tela.
_SEGREDOS = ("ANTHROPIC", "OPENAI", "PIKO_CHAVE", "OPENROUTER", "GEMINI", "GOOGLE_API")


class ErroMao(Exception):
    """Falha do agent-desktop. `pode_repetir` só é verdade quando nada foi enviado ao programa."""

    def __init__(self, codigo: str, mensagem: str, sugestao: str = "", pode_repetir: bool = False):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.sugestao = sugestao
        self.pode_repetir = pode_repetir

    def __str__(self) -> str:
        return f"{self.mensagem} [{self.codigo}]"


def _nome_nativo() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    arquitetura = "arm64" if arm else "x64"
    if sys.platform == "win32":
        return f"agent-desktop-win32-{arquitetura}.exe"
    return f"agent-desktop-{'darwin' if sys.platform == 'darwin' else 'linux'}-{arquitetura}"


def achar_programa() -> str:
    """Caminho do executável nativo.

    No Windows o npm instala um atalho .cmd. Ele não serve: o cmd.exe
    interpretaria o que estivesse nos valores digitados. Por isso procuramos
    o .exe de dentro do pacote.
    """
    escolhido = os.environ.get("PIKO_AGENT_DESKTOP")
    if escolhido:
        if Path(escolhido).is_file():
            return escolhido
        raise ErroMao("SEM_AGENT_DESKTOP", f"PIKO_AGENT_DESKTOP aponta para {escolhido}, que não existe")

    if pacote := getattr(sys, "_MEIPASS", None):  # versão instalada: o programa vem junto
        junto = Path(pacote) / _nome_nativo()
        if junto.is_file():
            return str(junto)

    achado = shutil.which("agent-desktop")
    if achado:
        real = Path(achado).resolve()
        for pasta in (real.parent, Path(achado).parent / "node_modules" / "agent-desktop" / "bin"):
            nativo = pasta / _nome_nativo()
            if nativo.is_file():
                return str(nativo)
        if real.suffix.lower() not in (".cmd", ".bat", ".ps1"):
            return str(real)
    raise ErroMao(
        "SEM_AGENT_DESKTOP",
        "Não achei o agent-desktop",
        "Instale o Node.js e rode: npm install -g agent-desktop",
    )


def _partes(no: dict):
    """(endereço, quem é) de cada parte em que dá para mexer, na ordem da tela. O lugar vem por último."""
    if ref := no.get("ref_id"):
        lugar, codigo = no.get("bounds") or {}, (no.get("native_id") or {}).get("value")
        yield ref, (no.get("role"), no.get("name") or "", codigo or "", tuple(lugar.values()))
    for filho in no.get("children") or []:
        yield from _partes(filho)


@dataclass
class _Lida:
    """Uma leitura nossa, e a mesma janela lida pelo agent-desktop, se ele precisou."""

    janela: str
    partes: dict[str, tuple]
    dele: list[tuple[str, tuple]] | None = None


class Mao:
    def __init__(self, programa: str | None = None, prazo: float = 40):
        self.programa = programa or achar_programa()
        self.prazo = prazo
        self.abertas: tuple[tuple | None, list[dict]] = (None, [])  # (a marca de quando foi lida, a lista das janelas)
        self.faltam: dict[int, float] = {}  # janela que o Windows mostra e a lista não traz -> desde quando
        self.lidas: dict[str, _Lida] = {}  # começo do endereço das partes -> a leitura de onde elas vieram

    def chamar(self, *argumentos: str, entrada: str | None = None, prazo: float | None = None):
        """Roda um comando e devolve o campo `data` da resposta."""
        ambiente = {k: v for k, v in os.environ.items() if not k.upper().startswith(_SEGREDOS)}
        opcoes = {}
        if sys.platform == "win32":
            opcoes["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            processo = subprocess.run(
                [self.programa, *argumentos],
                input=(entrada or "").encode("utf-8"),
                capture_output=True,
                timeout=prazo or self.prazo,
                env=ambiente,
                check=False,
                **opcoes,
            )
        except subprocess.TimeoutExpired:
            raise ErroMao("SEM_RESPOSTA", f"O comando {argumentos[0]} não respondeu a tempo") from None
        except OSError as erro:
            raise ErroMao("NAO_ABRE", f"Não consegui rodar o agent-desktop: {erro}") from None

        try:
            resposta = json.loads(processo.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            detalhe = processo.stderr.decode("utf-8", "replace").strip()[:300]
            raise ErroMao("RESPOSTA_INVALIDA", detalhe or "O agent-desktop não devolveu JSON") from None

        if resposta.get("ok"):
            return resposta.get("data")
        erro = resposta.get("error") or {}
        raise ErroMao(
            erro.get("code", "DESCONHECIDO"),
            erro.get("message", "falha sem explicação"),
            erro.get("suggestion", ""),
            (erro.get("disposition") or {}).get("retry") == "safe",
        )

    # --- leitura -----------------------------------------------------------

    def versao(self) -> tuple[int, ...]:
        return tuple(int(p) for p in self.chamar("version")["version"].split("-")[0].split("."))

    def janelas(self) -> list[dict]:
        """Cada ação pergunta por elas umas dez vezes. Se nenhuma abriu, fechou nem mudou, vale a lista de antes."""
        marca, (era, lista) = marca_das_janelas(), self.abertas
        if marca is None or marca != era:
            lista = self.chamar("list-windows") or []
            self.abertas = (marca if marca and self._completa(marca, lista) else None), lista
        return [dict(j) for j in lista]

    def _completa(self, marca: tuple, lista: list[dict]) -> bool:
        """Falta na lista a janela que estava ocupada, ou acabando de abrir, e ela volta sem que mais nada mude. A que
        falta há muito tempo é do próprio Windows, como a área de trabalho."""
        tem, agora = {j["id"] for j in lista}, time.monotonic()
        faltam = [h for h, _, titulo, lugar in marca[1] if titulo and not lugar[-1] and f"w-{h}" not in tem]
        self.faltam = {h: self.faltam.get(h, agora) for h in faltam}
        return all(agora - desde > SEMPRE_FALTA for desde in self.faltam.values())

    def arvore(self, janela_id: str, prazo_ms: int = 15000) -> dict:
        if dados := leitura.ler(janela_id):
            partes = dict(_partes(dados["tree"]))
            if partes:
                self.lidas[next(iter(partes)).partition(":")[0]] = _Lida(janela_id, partes)
            while len(self.lidas) > LEMBRADAS:
                del self.lidas[next(iter(self.lidas))]
            return dados
        return self._arvore_dele(janela_id, prazo_ms)

    def _para_ele(self, ref: str) -> str:
        """O agent-desktop só mexe no que ele mesmo leu. Acha, na leitura dele, a parte que está neste endereço nosso: a
        do mesmo papel, com o mesmo nome e no mesmo lugar. Sem ter certeza, não mexe em nada."""
        if not ref.startswith(leitura.NOSSA):
            return ref
        lida = self.lidas.get(ref.partition(":")[0])
        if lida:
            quem = lida.partes[ref]
            if lida.dele is None:
                lida.dele = list(_partes(self._arvore_dele(lida.janela)["tree"]))
            iguais = [r for r, q in lida.dele if q == quem]
            aqui = [r for r, q in lida.partes.items() if q == quem]
            if iguais and len(iguais) == len(aqui):
                return iguais[aqui.index(ref)]
            # Ela pode ter andado um pouco depois da leitura. Com nome, e sendo a única assim nas duas, é ela.
            iguais = [r for r, q in lida.dele if q[:3] == quem[:3]]
            aqui = [r for r, q in lida.partes.items() if q[:3] == quem[:3]]
            if len(iguais) == len(aqui) == 1 and (quem[1] or quem[2]):
                return iguais[0]
        raise ErroMao("STALE_REF", "A tela mudou depois da leitura, e não mexi em nada", pode_repetir=True)

    def _arvore_dele(self, janela_id: str, prazo_ms: int = 15000) -> dict:
        return self.chamar(
            "snapshot", "--window-id", janela_id, "--include-bounds", "--compact",
            "--max-depth", "128", "--timeout-ms", str(prazo_ms),
            prazo=prazo_ms / 1000 + 10,
        )  # fmt: skip

    def foto_do_monitor(self, numero: int, destino: str) -> dict:
        return self.chamar("screenshot", destino, "--screen", str(numero))

    def monitores(self) -> list[dict]:
        dados = self.chamar("list-displays")
        return dados if isinstance(dados, list) else dados.get("displays", [])

    def foto(self, janela_id: str, destino: str) -> dict:
        return self.chamar("screenshot", destino, "--window-id", janela_id)

    # --- ação --------------------------------------------------------------

    def abrir(self, programa: str, argumentos: list[str], prazo: int, pasta: str = "") -> dict:
        extra = [f"--arg={a}" for a in argumentos]
        if pasta:
            extra += ["--cwd", pasta]
        return self.chamar("launch", programa, "--timeout", str(prazo * 1000), *extra, prazo=prazo + 10)

    def escrever(self, ref: str, valor: str) -> dict:
        """Troca o conteúdo do campo sem mexer no mouse nem no foco.

        O valor vai pela entrada padrão, para não aparecer na lista de
        processos da máquina.
        """
        return self.chamar("set-value", self._para_ele(ref), "--stdin", entrada=valor)

    def digitar(self, ref: str, valor: str, janela_id: str, sair: str = "tab") -> None:
        """Entra no campo, apaga, digita tecla por tecla e sai com Tab ou Enter.

        É o caminho para ERP antigo que só calcula, busca o cliente ou valida
        quando a pessoa sai do campo. Usa o teclado de verdade: não dá para
        usar o computador ao mesmo tempo.
        """
        ref = self._para_ele(ref)
        self.trazer_para_frente(janela_id)
        self.chamar("--headed", "focus", ref)
        self.teclas("home", janela_id, trazer=False)
        self.teclas("shift+end", janela_id, trazer=False)
        if valor:
            self.chamar("--headed", "type", ref, "--stdin", entrada=valor, prazo=self.prazo + len(valor) * 0.05)
        else:
            self.teclas("delete", janela_id, trazer=False)
        self.teclas(sair, janela_id, trazer=False)

    def focar(self, ref: str) -> dict:
        return self.chamar("--headed", "focus", self._para_ele(ref))

    def escolher(self, ref: str, opcao: str, com_teclado: bool = False) -> dict:
        return self.chamar(*(["--headed"] if com_teclado else []), "select", "--", self._para_ele(ref), opcao)

    def marcar(self, ref: str, ligado: bool) -> dict:
        return self.chamar("check" if ligado else "uncheck", self._para_ele(ref))

    def clicar(self, ref: str) -> dict:
        return self.chamar("click", self._para_ele(ref))

    def teclas(self, combinacao: str, janela_id: str, trazer: bool = True) -> dict:
        """Aperta um atalho naquela janela. Se outra tomar a frente, o agent-desktop recusa."""
        if trazer:
            self.trazer_para_frente(janela_id)
        if tecla_na(janela_id, combinacao):
            return {}
        return self.chamar("--headed", "press", combinacao, "--window-id", janela_id)

    def trazer_para_frente(self, janela_id: str) -> dict:
        if na_frente(janela_id):
            return {}
        return self.chamar("--headed", "focus-window", "--window-id", janela_id)

    # --- mouse, janelas e área de transferência ---

    def clicar_no_ponto(self, x: float, y: float, botao: str = "left", vezes: int = 1) -> dict:
        ponto = f"--xy={round(x)},{round(y)}"
        return self.chamar("--headed", "mouse-click", ponto, "--button", botao, "--count", str(vezes))

    def arrastar(self, de: tuple[float, float], ate: tuple[float, float]) -> dict:
        a, b = (f"{round(p[0])},{round(p[1])}" for p in (de, ate))
        return self.chamar("--headed", "drag", f"--from-xy={a}", f"--to-xy={b}", "--duration", "350")

    def rolar(self, x: float, y: float, linhas: int) -> dict:
        """Positivo sobe, negativo desce."""
        return self.chamar("--headed", "mouse-wheel", f"--x={round(x)}", f"--y={round(y)}", f"--dy={linhas}")

    def rolar_area(self, ref: str, direcao: str, quanto: int) -> dict:
        return self.chamar("scroll", self._para_ele(ref), "--direction", direcao, "--amount", str(quanto))

    def copiar_texto(self, texto: str) -> dict:
        return self.chamar("--headed", "clipboard-set", "--stdin", entrada=texto)

    def janela(self, acao: str, janela_id: str) -> dict:
        """maximize, minimize ou restore."""
        return self.chamar(*(["--headed"] if acao == "restore" else []), acao, "--window-id", janela_id)

    def por_em(self, janela_id: str, x: int, y: int, largura: int, altura: int) -> None:
        self.chamar("move-window", "--window-id", janela_id, f"--x={x}", f"--y={y}")
        self.chamar("resize-window", "--window-id", janela_id, "--width", str(largura), "--height", str(altura))

    def fechar(self, janela_id: str, programa: str) -> dict:
        if sys.platform == "win32" and programa.lower() == "explorer.exe":
            # Uma pasta aberta é do mesmo processo da área de trabalho. Fecha só a janela, como o X faria.
            import ctypes

            janela, user32 = ctypes.c_void_p(int(janela_id.removeprefix("w-"))), ctypes.windll.user32
            for _ in range(8):  # pasta que ainda está carregando ignora o pedido
                user32.PostMessageW(janela, 0x0010, 0, 0)  # WM_CLOSE
                time.sleep(0.5)
                if not user32.IsWindow(janela):
                    return {}
            raise ErroMao("NAO_FECHOU", "a pasta não fechou")
        return self.chamar("close-app", "--app", programa, "--window-id", janela_id)
