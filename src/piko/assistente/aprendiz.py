"""Aprende olhando: a pessoa faz a tarefa, e ele anota os passos.

O que ela digita não é registrado. Ele compara os campos de antes e de depois, e do teclado só vê atalhos e teclas de
comando. Campo de senha, gerenciador de senha e banco ficam de fora, como em todo o resto. O que ela escreve numa
tabela, ou onde não há campo para ler, vira um passo que a IA completa com o que for pedido.
"""

from __future__ import annotations

import contextlib
import logging
import math
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from ..licoes import ITENS, NA_TABELA, PLANILHA, SEM_CAMPO, SENHA, Lugar, Passo
from ..teclado import DIRETO, Gesto, dona, espiar
from ..tela import SEM_NOME, Botao, Campo, Tela, limpar_rotulo
from ..texto import normalizar
from . import lugares
from .lugares import Onde
from .mesa import NAVEGADORES
from .mudancas import Folha, o_que_mudou

LOG = logging.getLogger("piko.aula")  # só nomes, nunca valores. Fica mudo, a não ser nos testes
CLICAVEIS = {"button", "menuitem", "link", "tab", "treeitem"}
COM_NOME = CLICAVEIS | {"textfield", "combobox", "checkbox", "radiobutton"}
# Copiar e colar aparecem no resultado: o campo ficou com o texto. Aqui só atrapalhariam.
SEM_INTERESSE = {"ctrl+c", "ctrl+v", "ctrl+x", "ctrl+a", "ctrl+z", "ctrl+y", "delete", "insert"}
DA_TABELA = {"enter", "esc", "f2"}  # confirmam ou desistem do que se escreve numa célula
DE_TEXTO = {"colar", "copiar", "recortar", "selecionar tudo", "paste", "copy", "cut", "select all"}  # idem, no menu
DOIS_CLIQUES = 0.6
ASSENTA = 0.35  # segundos para a tela reagir a um clique
PAUSA = 0.3  # de quanto em quanto tempo reler, com a pessoa parada
CORRENDO = 0.08  # idem, enquanto ela mexe
PRAZO = 6  # segundos à espera de uma leitura. Tela de ERP com centenas de controles pode levar dois ou três
AVISO = 0.6  # segundos que o aviso de que ela escreveu pode demorar
ABRIU = 25  # segundos que o programa ou o site aberto por um clique pode levar para aparecer
DE_PLANILHA = 1.5  # de quanto em quanto tempo olhar as células do Excel
# Botões do navegador que valem como passo. Os outros aparecem no que acontece: o site que abre, o arquivo que chega.
DO_NAVEGADOR = {
    "voltar": "alt+left", "back": "alt+left", "avancar": "alt+right", "forward": "alt+right",
    "recarregar": "f5", "atualizar": "f5", "reload": "f5", "refresh": "f5",
}  # fmt: skip

# (começou, acabou, janela, tela, foto). Ler demora, e o que ela faz no meio pode estar ou não na leitura. Sem janela, é
# porque a da frente não pode ser lida.
Leitura = tuple[float, float, dict | None, Tela | None, object]


def controle_em(tela: Tela, x: float, y: float) -> Botao | Campo | None:
    """O menor botão, aba ou campo que contém o ponto. Menu aberto fica por cima de tudo. Há lista de site que também é
    um botão, no mesmo lugar: vale a lista."""
    dentro = [
        (getattr(c, "papel", "") != "menuitem", c.caixa.largura * c.caixa.altura, isinstance(c, Botao), i, c)
        for i, c in enumerate((*tela.botoes, *tela.abas, *tela.campos))
        if c.caixa and c.caixa.x <= x <= c.caixa.direita and c.caixa.y <= y <= c.caixa.base
    ]
    return min(dentro)[4] if dentro else None


def _tem_campo(tela: Tela, x: float, y: float) -> bool:
    return isinstance(controle_em(tela, x, y), Campo) or tela.numa_tabela(x, y)


def _lista_aberta(tela: Tela) -> Campo | None:
    """O campo de quem são as opções que o site está mostrando."""
    return next((c for c in tela.campos if c.aberto and c.tipo == "lista"), None) if tela.abertas else None


def _valores(tela: Tela) -> dict[str, str]:
    return {_chave(c): c.valor.strip() for c in tela.campos if not c.travado}


def _chave(c: Campo) -> str:
    return c.rotulo or f"({c.id})"


class Olheiro:
    """Acompanha a pessoa de `comecar` até `terminar`, que devolve os passos."""

    def __init__(
        self,
        mao,
        ler: Callable[[str], Tela],
        pode: Callable[[dict], bool],
        programa: Callable[[dict], str] = lambda j: "",
        foto: Callable[[dict], object] | None = None,
        recortar: Callable[[object, float, float], str] = lambda *_: "",
        escrito: Callable[[object, float, float], str] = lambda *_: "",
        espiar: Callable[[threading.Event, Callable[[Gesto], None]], None] = espiar,
        onde: Callable[[dict, Tela], Onde | None] = lambda j, tela: None,
        dona: Callable[[str], str] = dona,
        achar: Callable[[str, Onde], Path | None] = lambda id_, aqui: None,
        folha: Callable[[], Folha | None] | None = None,
    ):
        self.mao, self.ler, self.pode, self.programa = mao, ler, pode, programa
        self.foto, self.recortar, self.escrito, self.espiar = foto, recortar, escrito, espiar
        self.onde, self.dona, self.achar, self.folha = onde, dona, achar, folha
        self.contar: Callable[[list[Passo]], None] = lambda passos: None
        self.passos: list[Passo] = []
        self.fila: queue.Queue[Gesto] = queue.Queue()
        self.parar = threading.Event()
        self.janelas: dict[str, dict] = {}
        self.vistas: dict[str, Tela] = {}  # a última leitura de cada janela, feita antes do próximo gesto
        self.base: dict[str, dict[str, str]] = {}  # os valores que já foram contados
        self.tocados: dict[str, set[str]] = {}  # campos em que a pessoa entrou
        self.digitados: dict[str, set[str]] = {}  # e em que ela escreveu
        self.na_chegada: dict[str, dict[str, str]] = {}  # o que havia no campo quando ela entrou nele
        self.no_campo: dict[str, str] = {}  # onde está o cursor
        self.ponto: dict[str, tuple[int, int]] = {}  # idem, na tela
        # Campo do próprio Windows conta o texto dele na hora em que ela sai. Destes, a leitura da tela só dá o nome.
        self.diretos: dict[str, set[str]] = {}
        self.certos: dict[str, dict[str, float]] = {}  # campo e hora em que ele contou, ou em que ela marcou a caixa
        self.fotos: dict[str, object] = {}
        self.leituras: deque[Leitura] = deque(maxlen=60)
        self.chegou = threading.Condition()  # mais uma leitura
        self.acabou = threading.Event()  # não precisa mais ler
        self.hora = 0.0  # a do gesto que está sendo anotado
        self.comecou_em: dict[str, float] = {}
        self.lida_em: dict[str, float] = {}  # a hora do que está em `vistas`
        self.contada_em: dict[str, float] = {}  # a hora do que está em `base`
        self.contou_em: dict[str, float] = {}  # idem, mas a do gesto
        self.letras: deque[float] = deque(maxlen=60)  # quando ela escreveu, nunca o quê
        self.ve_letras = False
        self.frente = ""
        self.escreveu = ""  # janela em que ela digitou desde o último passo
        self.escreveu_em = 0.0
        self.na_tabela = ""  # janela em que ela está mexendo numa tabela
        self.ultimo_clique = -10.0
        self.lista: Campo | None = None  # o último clique abriu esta lista: o seguinte escolhe nela
        self.clicou_em = (-1, 0, 0)  # o último passo que é um clique, e o ponto dele
        self.perdidos = 0  # cliques que não deu para entender. A pessoa fica sabendo
        self.direito = self.menu_do_direito = False  # abriu um menu com o botão direito, e escolheu algo nele
        self.fios: list[threading.Thread] = []
        # Em que programa, site ou documento ela está. Mudar de lugar é um passo, mesmo sem clique para ver.
        self.aqui: Onde | None = None  # o do último passo
        self.primeiros: dict[str, Onde] = {}  # o que havia em cada janela quando ela apareceu
        self.ja_abertas: set[str] = set()  # janelas de antes da aula
        self.passou_por: set[tuple[str, str]] = set()  # lugares em que ela já fez alguma coisa
        self.dia = time.time()  # relógio de parede, para comparar com a hora dos arquivos
        self.saiu_em = -100.0  # quando clicou na barra de tarefas ou na área de trabalho
        self.somou_em = -100.0  # a hora do gesto do último passo
        # A lista que ela vê: cada etapa junta alguns passos. “”: o próximo passo começa uma, e o nome é com ele.
        self.titulo_novo: str | None = ""
        self.baixados: set[str] = set()  # os arquivos que chegaram durante a aula
        self.meus_nomes: set[str] = set()  # os nomes de passo que ela disse, para não se perderem
        self.ordens: queue.SimpleQueue[tuple] = queue.SimpleQueue()  # o que ela pediu na lista
        self.folha_antes: Folha | None = None  # como a planilha estava no último passo
        self.folha_agora: Folha | None = None
        self.olhou_folha = 0.0

    def comecar(self) -> None:
        with contextlib.suppress(Exception):
            self.ja_abertas = {j["id"] for j in self.mao.janelas()}
        if not self._usar(self._ler_agora()):  # quem está na frente é a caixinha do Piko: começa pela de trás dela
            with contextlib.suppress(Exception):
                abertas = [j for j in self.mao.janelas() if j.get("title") and not j.get("minimized") and self.pode(j)]
                if abertas:
                    self._conhecer(abertas[0]["id"])
                    self.frente = abertas[0]["id"] if abertas[0]["id"] in self.vistas else ""
        for alvo, args in ((self.espiar, (self.parar, self.fila.put, True)), (self._olhar, ()), (self._ler_sempre, ())):
            fio = threading.Thread(target=alvo, args=args, daemon=True, name="olheiro")
            fio.start()
            self.fios.append(fio)

    def terminar(self) -> list[Passo]:
        self.parar.set()
        for fio in self.fios[:2]:
            fio.join(40)  # num computador lento, ainda há gestos esperando uma leitura
        self.acabou.set()
        self.fios[2].join(8)
        self._usar(self._ler_agora())
        for id_ in list(self.vistas):
            self._juntar_campos(id_)
        if self.frente:
            self._olhar_planilha(self.frente, ja=True)
        self._obedecer()
        self.fotos.clear()
        self.leituras.clear()
        return self.passos

    # --- ler sem parar, numa thread só para isso ---

    def _ler_sempre(self) -> None:
        """Quem trabalha rápido chega ao terceiro campo antes de um gesto ser entendido. As leituras, com hora, esperam
        por ele: assim nada do que ela escreveu some quando o programa grava e limpa a tela."""
        while not self.acabou.is_set():
            comecou, acabou, *_ = self._ler_agora()
            correndo = not self.fila.empty() or time.monotonic() - self.hora < 2
            # Quem responde à leitura é o próprio programa dela: tela pesada ganha mais folga, para não ficar lenta.
            folga = max(min(CORRENDO, PAUSA), (acabou - comecou) / 2)
            self.acabou.wait(folga if correndo else max(folga, PAUSA))

    def _ler_agora(self) -> Leitura:
        """Lê a janela da frente e guarda."""
        comecou, j, tela, foto = time.monotonic(), None, None, None
        try:
            j = next((j for j in self.mao.janelas() if j.get("is_focused")), None)
            comecou = time.monotonic()
            tela = self.ler(j["id"]) if j and self.pode(j) else None
            if tela and self.foto and len(tela.botoes) < 3:  # janela que não diz o que tem: guarda a aparência
                with contextlib.suppress(Exception):
                    foto = self.foto(j)
        except Exception:  # fechou, travou ou ainda está abrindo: a próxima leitura resolve
            tela = None
        leitura = (comecou, time.monotonic(), j if tela else None, tela, foto)
        with self.chegou:
            if foto is not None:  # foto pesa: só as últimas ficam
                for i, x in enumerate(list(self.leituras)[:-8]):
                    self.leituras[i] = (*x[:4], None)
            self.leituras.append(leitura)
            self.chegou.notify_all()
        if tela:
            LOG.debug("%.2f leu %s, com valor: %s", leitura[1], j["id"], [c.rotulo for c in tela.campos if c.valor])
        return leitura

    def _esperar_leitura(self, hora: float, id_: str = "") -> Leitura | None:
        """A primeira que começou depois dessa hora."""
        limite = time.monotonic() + PRAZO
        while True:
            with self.chegou:
                achada = next(
                    (x for x in self.leituras if x[0] >= hora and (not id_ or x[2] and x[2]["id"] == id_)), None
                )
                falta = limite - time.monotonic()
                if achada or falta <= 0 or self.acabou.is_set():
                    return achada
                self.chegou.wait(min(falta, 0.5))

    def _usar(self, leitura: Leitura | None, foco: bool = True) -> str:
        """Passa a valer esta leitura. Devolve o id da janela, ou vazio se a da frente não pode ser lida."""
        if not leitura or not leitura[2]:
            return ""
        comecou, acabou, j, tela, foto = leitura
        id_ = self.frente = j["id"]
        self.janelas[id_], self.vistas[id_] = j, tela
        self.comecou_em[id_], self.lida_em[id_] = comecou, acabou
        if foto is not None:
            self.fotos[id_] = foto
        if id_ not in self.base:
            self.base[id_], self.contada_em[id_], self.contou_em[id_] = _valores(tela), acabou, self.hora
        nomes = {normalizar(c.rotulo) for c in tela.campos if c.rotulo}
        if foco and tela.foco and normalizar(tela.foco[1]) in nomes:
            self._tocou(id_, tela.foco[1])
        return id_

    def _voltar(self, hora: float) -> None:
        """A leitura que acabou depois do gesto já pode mostrar o efeito dele: vale a anterior."""
        ultima = None
        for x in list(self.leituras):
            if x[1] > hora:
                break
            ultima = x if self._usar(x, foco=False) else ultima
        self._usar(ultima)

    # --- por dentro ---

    def _olhar(self) -> None:
        while not self.parar.is_set() or self.fios[0].is_alive() or not self.fila.empty():
            self._obedecer()
            try:
                gesto = self.fila.get(timeout=PAUSA)
            except queue.Empty:
                self._voltar(time.monotonic())
                with contextlib.suppress(Exception):  # a janela pode ter fechado entre uma leitura e outra
                    if self.frente:
                        self._notar_lugar(self.frente)
                        self._olhar_planilha(self.frente)
                continue
            self.hora = gesto.hora
            try:
                self._anotar(gesto)
            except Exception:  # uma janela que fechou no meio não pode acabar com a aula
                LOG.exception("aula: %s", gesto.tipo)

    def _tocou(self, id_: str, chave: str) -> None:
        self.tocados.setdefault(id_, set()).add(normalizar(chave))

    def _anotar(self, g: Gesto) -> None:
        LOG.debug("%.2f %s em %s: %s %s%s", g.hora, g.tipo, g.janela, g.nome, g.papel, g.teclas)
        self.ve_letras = g.letras is not None
        self.letras += (*(g.letras or ()), *[g.hora] * (g.teclas == "ctrl+v"))
        if g.tipo == "fim":
            return
        if g.tipo == "fora":
            self.saiu_em = g.hora
            return
        if g.tipo in ("digitou", "foco", "campo", "preenchido") and self._na_planilha(g.janela):
            return  # das células do Excel, vale o que mudou nelas
        if g.tipo == "digitou":  # ela parou um instante depois de escrever
            self._voltar(g.hora)
            self.digitados.setdefault(g.janela, set()).add(self.no_campo.get(g.janela, ""))
            tela, ponto = self.vistas.get(g.janela), self.ponto.get(g.janela)
            na_tabela = g.janela == self.na_tabela or bool(tela and ponto and tela.numa_tabela(*ponto))
            if g.papel != DIRETO:
                self.escreveu, self.escreveu_em = g.janela, g.hora
            if na_tabela and tela:
                self._escreveu_na_tabela(g.janela)
            return
        if g.tipo == "campo":
            self._saiu_do_campo(g)
            return
        if g.tipo == "preenchido":
            self._programa_preencheu(g)
            return
        if g.tipo == "direito":
            self.direito = True
            return
        self._voltar(g.hora)
        if g.tipo == "foco":
            self.ponto[g.janela] = g.x, g.y
            if tela := self.vistas.get(g.janela):
                alvo = controle_em(tela, g.x, g.y)
                self.no_campo[g.janela] = chave = _chave(alvo) if isinstance(alvo, Campo) else ""
                if chave:
                    self._tocou(g.janela, chave)
                    if g.papel == DIRETO:
                        self.diretos.setdefault(g.janela, set()).add(chave)
                    self.na_chegada.setdefault(g.janela, {})[chave] = self._na_chegada(g, chave)
            return
        do_menu = g.papel == "menuitem" and g.janela != self.frente
        if g.janela not in self.vistas and not do_menu:
            self._conhecer(g.janela)
        elif g.tipo == "clique" and g.nome and not do_menu:
            self._se_a_tela_trocou(g)
        if g.tipo == "teclas":
            self._teclas(g)
        elif do_menu or g.janela not in self.vistas:
            self._clique_solto(g)
        else:
            self._clique(g)

    def _conhecer(self, id_: str) -> None:
        """Janela que ainda não tinha sido lida antes do gesto. Num computador lento, a pessoa já escreveu nela quando
        ele chega aqui: a primeira leitura guardada conta como era, e ler agora mostraria tudo já preenchido."""
        if primeira := next((x for x in list(self.leituras) if x[2] and x[2]["id"] == id_), None):
            self._usar(primeira, foco=False)
            return
        j = next((j for j in self.mao.janelas() if j["id"] == id_), None)
        if not j or not self.pode(j):
            return
        try:
            comecou = time.monotonic()
            tela = self.ler(id_)
        except Exception:  # fechou com o próprio clique. O nome que o Windows deu na hora ainda vale
            return
        self._usar((comecou, time.monotonic(), j, tela, None), foco=False)

    def _se_a_tela_trocou(self, g: Gesto) -> None:
        """Num computador lento, a página abre e ela já clica, e a última leitura ainda é da página de antes. Vale a
        primeira que mostra, naquele ponto, o que o Windows disse na hora que havia ali."""

        nome = normalizar(limpar_rotulo(_sem_atalho(g.nome)))

        def esta_la(tela: Tela) -> bool:
            alvo = controle_em(tela, g.x, g.y)
            return bool(alvo) and normalizar(alvo.rotulo) == nome

        if g.papel not in COM_NOME or esta_la(self.vistas[g.janela]):
            return
        limite = time.monotonic() + PRAZO
        while True:
            depois = [x for x in list(self.leituras) if x[2] and x[1] > g.hora]
            if certa := next((x for x in depois if x[2]["id"] == g.janela and esta_la(x[3])), None):
                self._usar(certa, foco=False)
                return
            if self.acabou.is_set() or time.monotonic() > limite or any(x[0] >= g.hora for x in depois):
                return
            with self.chegou:
                self.chegou.wait(0.3)

    def _clique_solto(self, g: Gesto) -> None:
        """Menu e lista aberta são janelas soltas, que somem com o clique. O passo é da janela de onde saíram."""
        na_lista, self.lista = self.lista, None
        self.letras.append(g.hora)  # a sugestão, o Colar e o dia no calendário escrevem no campo por ela
        if not self.frente or na_lista or g.papel == "listitem":
            return  # o que foi escolhido na lista aparece no campo
        if self.programa(self.janelas[self.frente]) in NAVEGADORES:
            return  # “Salvar a senha?”, “Traduzir?”: é o navegador falando, e não faz parte da tarefa
        nome = _sem_atalho(g.nome) if g.papel in CLICAVEIS else ""
        if not nome and isinstance(alvo := controle_em(self.vistas[self.frente], g.x, g.y), Botao):
            nome = alvo.rotulo
        if normalizar(nome) in DE_TEXTO:
            self.escreveu, self.escreveu_em = self.frente, g.hora
            return
        if not nome:
            self.perdidos += 1
            return
        self.menu_do_direito, self.direito = self.menu_do_direito or self.direito, False
        self._juntar_campos(self.frente)
        self._somar(self.frente, Passo("clicar", nome, self.janelas[self.frente].get("title", "")))
        self._assentar(self.frente)

    def _teclas(self, g: Gesto) -> None:
        if g.teclas == "ctrl+v" and g.papel != DIRETO:
            self.escreveu, self.escreveu_em = g.janela, g.hora
        if g.teclas in SEM_INTERESSE or g.janela not in self.vistas or self.vistas[g.janela].foco_na_barra:
            return  # na barra de endereço, Enter abre o site, e o passo é esse
        if g.teclas in DA_TABELA and self._na_planilha(g.janela):
            return
        self._juntar_campos(g.janela)
        if g.teclas in DA_TABELA and g.janela == self.na_tabela and self.passos and self.passos[-1].alvo == ITENS:
            return  # confirmou a célula. Já com a linha só escolhida, Enter costuma abrir o registro: é um passo
        self.na_tabela = ""
        tela, titulo = self.vistas[g.janela], self.janelas[g.janela].get("title", "")
        if g.teclas == "enter" and tela.abertas and (campo := _lista_aberta(tela) or self.lista):
            self._assentar(g.janela)  # escreveu para filtrar, e o Enter escolheu: o passo é o que ficou no campo
            ficou = next((c.valor for c in self.vistas[g.janela].campos if c.rotulo == campo.rotulo), "")
            if ficou.strip():
                self._contar(g, self.janelas[g.janela], campo, ficou.strip())
            return
        num_campo = g.papel == DIRETO  # a leitura pode ser de antes, com o cursor ainda no menu
        if (
            g.teclas == "enter"
            and not num_campo
            and tela.foco
            and tela.foco[0] in ("button", "menuitem", "link")
            and tela.foco[1]
        ):
            self._somar(g.janela, Passo("clicar", tela.foco[1], titulo))  # Enter num botão é um clique nele
        else:
            self._somar(g.janela, Passo("teclas", g.teclas, titulo))
        self._assentar(g.janela, saiu_do_campo=g.teclas == "enter")

    def _clique(self, g: Gesto) -> None:
        tela = self.vistas[g.janela]
        self._juntar_campos(g.janela)
        j, alvo = self.janelas[g.janela], controle_em(tela, g.x, g.y)
        na_lista, self.lista = self.lista, None
        if tela.no_navegador(g.x, g.y):
            if teclas := DO_NAVEGADOR.get(normalizar(g.nome)):
                self._somar(g.janela, Passo("teclas", teclas, j.get("title", "")))
            self._assentar(g.janela)
            return
        if self._na_planilha(g.janela) and not (isinstance(alvo, Botao) or g.papel in CLICAVEIS and g.nome):
            return
        if opcao := self._opcao_em(tela, g):
            self._escolheu(g, j, opcao, _lista_aberta(tela) or na_lista)
            return
        if tela.abertas and not alvo:  # fechou a lista sem escolher
            self._assentar(g.janela)
            return
        if g.papel in ("cell", "listitem") or not isinstance(alvo, Botao) and tela.numa_tabela(g.x, g.y):
            if not na_lista or g.papel != "listitem":  # o que se escolhe numa lista aberta aparece no campo dela
                nome = g.nome or (tela.escrito_em(g.x, g.y) if tela.pagina else "")
                self._entrou_na_tabela(g.janela, nome, Lugar.de(g.x, g.y, j["bounds"]))
                if g.hora - self.ultimo_clique < DOIS_CLIQUES and self.passos[-1].alvo == NA_TABELA:
                    self.passos[-1] = replace(self.passos[-1], duplo=True)
                self.ultimo_clique = g.hora
            self._assentar(g.janela)
            return
        self.na_tabela, self.lista = "", alvo if isinstance(alvo, Campo) and alvo.tipo == "lista" else None
        if isinstance(alvo, Campo):
            self._tocou(g.janela, _chave(alvo))
            if alvo.tipo in ("marcar", "opcao"):  # o clique inverte a caixa: não precisa esperar para ver
                estava = self.base.get(g.janela, {}).get(_chave(alvo), alvo.valor) == "sim"
                estava = alvo.tipo == "marcar" and (estava if g.marcado is None else g.marcado)
                self._contar(g, j, alvo, "não" if estava else "sim")
                self._assentar(g.janela)
                return
            self._assentar(g.janela, _chave(alvo), saiu_do_campo=True)
            return
        titulo, duplo = j.get("title", ""), g.hora - self.ultimo_clique < DOIS_CLIQUES
        self.ultimo_clique = g.hora
        nome = alvo.rotulo if alvo else _sem_atalho(g.nome) if g.papel in CLICAVEIS else ""
        if not alvo and tela.secretos and g.papel in ("textfield", "combobox"):
            self._assentar(g.janela)  # entrou no campo da senha, que ele não lê nem mostra
            return
        nome = nome or tela.escrito_em(g.x, g.y)[:60]  # num site, o menu pode ser só um texto que reage ao clique
        lugar = None if nome and (tela.botao(nome) or tela.onde_esta_escrito(nome)) else self._lugar(j, g)
        if not nome and self.fotos.get(j["id"]) is not None:  # botão que é só desenho: vale o que está escrito nele
            nome = self.escrito(self.fotos[j["id"]], g.x - j["bounds"]["x"], g.y - j["bounds"]["y"])
        passo = Passo("clicar", nome, titulo, lugar=lugar)
        antes = self.passos[-1] if self.passos else None
        if duplo and antes and (antes.acao, antes.alvo, antes.janela) == ("clicar", nome, titulo):
            self.passos[-1] = replace(antes, duplo=True)
        else:
            self._somar(g.janela, passo)
            self.clicou_em = len(self.passos) - 1, g.x, g.y
        self._assentar(g.janela)
        if not tela.abertas and (campo := _lista_aberta(self.vistas[g.janela])):
            self.lista = campo  # clicou na seta, ou em “Selecione...”: o Windows só conta onde se escreve
            self._ja_contado(campo)

    def _opcao_em(self, tela: Tela, g: Gesto) -> str:
        """O que ela escolheu na lista que o próprio site abriu por cima da página. O nome que o Windows deu na hora do
        clique vale mais que o lugar: uma faixa do navegador que some empurra a página depois da leitura."""
        if tela.pagina and g.papel == "listitem" and g.nome.strip() and not tela.numa_tabela(g.x, g.y):
            return " ".join(g.nome.split())
        for o in tela.abertas:
            c = o.caixa
            if c and c.x <= g.x <= c.direita and c.y <= g.y <= c.base:
                return o.rotulo
        return ""

    def _escolheu(self, g: Gesto, j: dict, opcao: str, campo: Campo | None) -> None:
        """Numa lista de site, o passo é o valor do campo. Os cliques são só o jeito de chegar a ele."""
        if campo:
            self._ja_contado(campo)
            self._contar(g, j, campo, opcao)
            self._assentar(g.janela)
            return
        antes, passos = {_chave(c): c.valor for c in self.vistas[g.janela].campos}, len(self.passos)
        self._somar(g.janela, Passo("clicar", opcao, j.get("title", "")))
        self._assentar(g.janela)
        dela = [c for c in self.vistas[g.janela].campos if c.tipo == "lista" and c.valor != antes.get(_chave(c), "")]
        campo = next((c for c in dela if normalizar(c.valor) == normalizar(opcao)), None)
        if campo and len(self.passos) == passos + 1:
            self._apagar(passos)
            self._ja_contado(campo)
            self._contar(g, j, campo, opcao)

    def _ja_contado(self, campo: Campo) -> None:
        """Tira o clique que só abriu esta lista: quem repetir vai abri-la de novo."""
        (i, x, y), c = self.clicou_em, campo.caixa
        folga = max(24, c.altura * 0.8) if c else 0
        if c and 0 <= i == len(self.passos) - 1 and abs(y - c.meio) < folga and x > c.x - folga:
            self._apagar(i)
            self.contar(self.passos)

    def _contar(self, g: Gesto, j: dict, campo: Campo, valor: str) -> None:
        """Passo de escrever que não depende de comparar leituras."""
        chave, id_ = _chave(campo), g.janela
        lugar = None if campo.rotulo or not campo.caixa else Lugar.de(campo.caixa.x + 8, campo.caixa.meio, j["bounds"])
        self._somar(id_, Passo("escrever", campo.rotulo, j.get("title", ""), valor, lugar=lugar))
        self.certos.setdefault(id_, {})[chave] = g.hora
        self.base.setdefault(id_, {})[chave] = valor
        self.digitados.setdefault(id_, set()).add(chave)

    def _como_esta(self, id_: str) -> dict[str, str]:
        """O que a leitura diz, menos nos campos que contaram o texto deles depois de ela começar."""
        base, comecou, tela = self.base.get(id_, {}), self.comecou_em[id_], self.vistas[id_]
        certos = {k: base[k] for k, hora in self.certos.get(id_, {}).items() if hora > comecou and k in base}
        atras = base if tela.abertas else {}  # com a lista aberta, há site que esconde o resto da página
        return atras | _valores(tela) | certos

    def _leitura_com(self, g: Gesto) -> Leitura | None:
        """A leitura mais perto do gesto que mostra o campo dele. O texto, o próprio campo já contou: ela só diz o nome.
        Por isso pode ser de antes ou, num computador lento, chegar bem depois. None se nenhuma mostrar campo ali."""

        def sem_nome(x: Leitura) -> bool:
            campo = controle_em(x[3], g.x, g.y)
            return isinstance(campo, Campo) and (not campo.rotulo or campo.rotulo.endswith(SEM_NOME))

        self._voltar(g.hora)
        limite = time.monotonic() + PRAZO
        while True:
            dela = [x for x in list(self.leituras) if x[2] and x[2]["id"] == g.janela]
            boas = [x for x in dela if _tem_campo(x[3], g.x, g.y)]
            chega = self.acabou.is_set() or time.monotonic() > limite or sum(x[0] > g.hora for x in dela) > 1
            if boas and (chega or not all(map(sem_nome, boas))):
                achada = min(boas, key=lambda x: (sem_nome(x), abs(x[0] - g.hora)))
                if g.janela not in self.vistas:
                    self._usar(achada, foco=False)
                return achada
            if chega:
                return None
            with self.chegou:
                self.chegou.wait(0.3)

    def _saiu_do_campo(self, g: Gesto) -> None:
        achada = self._leitura_com(g)
        if not achada:
            if g.janela in self.janelas:
                self._escreveu_sem_nome(g.janela, SEM_CAMPO)
            return
        j, tela = achada[2], achada[3]
        if tela.numa_tabela(g.x, g.y):
            self._escreveu_na_tabela(g.janela)
            return
        campo = controle_em(tela, g.x, g.y)
        self.diretos.setdefault(g.janela, set()).add(_chave(campo))
        self._contar(g, j, campo, g.texto.strip())

    def _programa_preencheu(self, g: Gesto) -> None:
        """Com a tecla dela, o programa pôs algo no campo em que ela estava, como o número do pedido. Passo não é."""
        achada = self._leitura_com(g)
        campo = controle_em(achada[3], g.x, g.y) if achada else None
        if isinstance(campo, Campo):
            chave = _chave(campo)
            self.diretos.setdefault(g.janela, set()).add(chave)
            self.certos.setdefault(g.janela, {})[chave] = g.hora
            self.base[g.janela][chave] = g.texto.strip()
            if not campo.rotulo or not self.passos:
                return
            i, ultimo = self._ultimo_escrito(g.janela), self.passos[-1]
            if i >= 0:
                outros = tuple(n for n in self.passos[i].calcula if n != campo.rotulo)
                if self.passos[i].alvo == campo.rotulo:
                    codigo = not any(map(str.isalpha, self.passos[i].valor))
                    if codigo and any(map(str.isalpha, g.texto)):  # virou o nome. “50” que vira “50,00” não conta
                        self.passos[i] = replace(self.passos[i], calcula=(*outros, campo.rotulo))
                    return
                self.passos[i] = replace(self.passos[i], calcula=outros)  # não veio de ela sair do campo anterior
            if (ultimo.acao, ultimo.alvo) == ("teclas", "enter"):
                self.passos[-1] = replace(ultimo, calcula=(campo.rotulo,))  # este Enter não foi só para passar

    def _entrou_na_tabela(self, id_: str, celula: str = "", lugar: Lugar | None = None) -> None:
        """De uma tabela não se guarda cada célula: vira um passo só, até ela sair dali."""
        titulo, ultimo = self.janelas[id_].get("title", ""), self.passos[-1] if self.passos else None
        if self.na_tabela != id_ or not ultimo or (ultimo.acao, ultimo.janela) != ("completar", titulo):
            self._somar(id_, Passo("completar", NA_TABELA, titulo, " ".join(celula.split())[:80], lugar=lugar))
        self.na_tabela = id_

    def _escreveu_na_tabela(self, id_: str) -> None:
        self._entrou_na_tabela(id_)
        if self.passos[-1].alvo == NA_TABELA:
            self.passos[-1] = replace(self.passos[-1], alvo=ITENS)
            self.contar(self.passos)

    def _lugar(self, j: dict, g: Gesto) -> Lugar:
        figura, foto = "", self.fotos.get(j["id"])
        try:
            if foto is None and self.foto:
                foto = self.foto(j)
            if foto is not None:
                figura = self.recortar(foto, g.x - j["bounds"]["x"], g.y - j["bounds"]["y"])
        except Exception:  # a janela fechou com o clique: fica só a posição
            figura = ""
        return Lugar.de(g.x, g.y, j["bounds"], figura)

    def _o_que_escreveu(self, id_: str) -> dict[str, str]:
        """Quem digita rápido chega ao gesto seguinte antes de ele reler. Nos campos em que ela mexeu, a leitura de
        depois ainda serve: o que ela escreveu continua lá."""
        if self.escreveu != id_ or self.comecou_em[id_] >= self.escreveu_em:
            return {}
        leitura = self._esperar_leitura(self.escreveu_em, id_) if not self.acabou.is_set() else None
        try:
            tela = leitura[3] if leitura else self.ler(id_)
        except Exception:  # fechou com o gesto
            return {}
        tocados = self.tocados.get(id_, set())
        return {k: v for k, v in _valores(tela).items() if v and normalizar(k) in tocados}

    def _juntar_campos(self, id_: str) -> None:
        """O que mudou nos campos desde a última conta vira passo de escrever."""
        tela, base = self.vistas.get(id_), self.base.get(id_, {})
        if not tela or self._na_planilha(id_):  # a caixa de nome e a barra de fórmulas mudam a cada célula
            return
        escritos = self._o_que_escreveu(id_)
        quando = self.lida_em[id_], self.contada_em[id_], self.escreveu_em
        LOG.debug("conta %s %s, mexeu em %s, escreveu %s", id_, quando, self.tocados.get(id_), list(escritos))
        if self.lida_em[id_] < self.contada_em[id_] and not escritos:
            return
        tocados, sozinhos = self.tocados.get(id_, set()), []
        # Num programa instalado, campo que mudou sem a pessoa entrar nele foi o programa que calculou.
        exige, anotou = bool(tocados) and not tela.pagina, False
        diretos, certos = self.diretos.get(id_, set()), self.certos.get(id_, {})
        for c in tela.campos:
            chave = _chave(c)
            valor = escritos.get(chave) or c.valor.strip()
            if c.travado or valor == base.get(chave, "") or not valor or self.comecou_em[id_] < certos.get(chave, 0.0):
                continue
            if tela.abertas and chave not in base:  # a caixa de busca que apareceu junto com a lista
                continue
            if c.caixa and tela.numa_tabela(c.caixa.x + c.caixa.largura / 2, c.caixa.meio):
                self._entrou_na_tabela(id_)  # a caixinha que abre em cima da célula não é um campo da tela
                continue
            so_passou = chave in diretos or c.tipo == "texto" and self._ja_estava(id_, chave, valor)
            if exige and normalizar(chave) not in tocados or so_passou:
                sozinhos.append(c.rotulo)
                continue
            if chave not in escritos and self._veio_sozinho(id_, c):
                sozinhos += [c.rotulo] * (chave in base)
                continue
            j = self.janelas[id_]
            lugar = None if c.rotulo or not c.caixa else Lugar.de(c.caixa.x + 8, c.caixa.meio, j["bounds"])
            if tela.pagina and c.tipo == "lista":
                self._ja_contado(c)
            self._somar(id_, Passo("escrever", c.rotulo, j.get("title", ""), valor, lugar=lugar))
            anotou = True
        if anotou or certos:
            self._calculou(id_, [n for n in sozinhos if n not in certos])
        self.base[id_], self.contada_em[id_] = self._como_esta(id_) | escritos, self.lida_em[id_]
        self.contou_em[id_] = self.hora
        if self.escreveu != id_:
            return
        self.escreveu = ""
        if id_ == self.na_tabela:
            if self.passos and self.passos[-1].alvo == NA_TABELA:
                self.passos[-1] = replace(self.passos[-1], alvo=ITENS)
                self.contar(self.passos)
        elif not anotou and not tela.abertas:  # numa lista aberta, escrever só filtra
            self._escreveu_sem_nome(id_, SENHA if tela.foco_secreto else SEM_CAMPO)

    def _veio_sozinho(self, id_: str, c: Campo) -> bool:
        """A página que demora a abrir já traz campo preenchido, como a data de hoje, e muito site busca o endereço
        depois que ela escolhe o cliente. O que já estava ali antes da primeira letra dela não foi ela que escreveu."""
        chave = _chave(c)
        novo = chave not in self.base[id_]
        if not self.ve_letras or not novo and (c.tipo != "texto" or normalizar(chave) in self.tocados.get(id_, set())):
            return False
        # Num campo que já existia, o que ela escreveu antes do último gesto pode ter demorado a aparecer.
        letra = min((x for x in self.letras if x >= self.contou_em[id_] - (0 if novo else 2)), default=math.inf)
        ate, dela = min(letra, self.lida_em[id_]), [x for x in list(self.leituras) if x[2] and x[2]["id"] == id_]
        antes = next((x for x in reversed(dela) if self.contada_em[id_] < x[1] <= ate), None)
        return bool(antes) and _valores(antes[3]).get(chave) == c.valor.strip()

    def _escreveu_sem_nome(self, id_: str, o_que: str) -> None:
        """Um passo só, por mais que ela escreva ali."""
        falta = Passo("completar", o_que, self.janelas[id_].get("title", ""))
        if not self.passos or self.passos[-1] != replace(falta, programa=self.passos[-1].programa):
            self._somar(id_, falta)

    def _ultimo_escrito(self, id_: str) -> int:
        """O passo do último campo que ela escreveu nessa tela, se depois dele só houve Enter. Ou -1."""
        i = len(self.passos) - 1
        while i >= 0 and (self.passos[i].acao, self.passos[i].alvo) == ("teclas", "enter"):
            i -= 1
        titulo = self.janelas[id_].get("title", "")
        return i if i >= 0 and (self.passos[i].acao, self.passos[i].janela) == ("escrever", titulo) else -1

    def _calculou(self, id_: str, nomes: list[str]) -> None:
        """Guarda, no último campo que ela escreveu, o que o programa preencheu em seguida: nome do cliente, total."""
        i = self._ultimo_escrito(id_)
        if i < 0:
            return
        dela = {p.alvo for p in self.passos if p.acao == "escrever" and p.janela == self.passos[i].janela}
        dela |= {"", *self.passos[i].calcula}
        novos = [n for n in nomes if n not in dela and not n.endswith(SEM_NOME)]
        self.passos[i] = replace(self.passos[i], calcula=tuple(dict.fromkeys((*self.passos[i].calcula, *novos)))[:6])

    def _assentar(self, id_: str, clicado: str = "", saiu_do_campo: bool = False) -> None:
        """Espera a tela reagir e recomeça a conta: o que o programa mudou sozinho não é passo da pessoa."""
        antes, velha = self.base.get(id_, {}).get(clicado), self.vistas.get(id_)
        leitura = self._esperar_leitura(self.hora + ASSENTA)
        agora = self._usar(leitura)
        # Quem digita rápido já está no campo seguinte quando a leitura acontece: o que mudou nele é dela.
        dela = self._adiantou(agora, leitura) if agora else set()
        if saiu_do_campo and velha and agora == id_:
            valores = {c.rotulo: c.valor.strip() for c in velha.campos}
            fora = {clicado, *dela, *self.certos.get(id_, {})}
            campos = [c for c in self.vistas[id_].campos if c.tipo == "texto" and _chave(c) not in fora]
            self._calculou(id_, [c.rotulo for c in campos if c.valor.strip() not in ("", valores.get(c.rotulo, ""))])
        if agora:
            contados = self.base.get(agora, {})
            self.base[agora] = self._como_esta(agora) | {k: contados.get(k, "") for k in dela}
            self.contada_em[agora], self.contou_em[agora] = self.lida_em[agora], self.hora
            self.tocados[agora] = set()
            self.digitados[agora] = set()
        if clicado and agora == id_:  # caixa de marcar e lista mudam com o próprio clique: isso é da pessoa
            self._tocou(id_, clicado)
            if antes is not None:
                self.base[id_][clicado] = antes

    def _na_chegada(self, g: Gesto, chave: str) -> str:
        """O que havia no campo assim que ela entrou nele."""
        if g.papel == DIRETO:
            return g.texto.strip()
        leitura = self._esperar_leitura(g.hora, g.janela)
        return _valores(leitura[3]).get(chave, "") if leitura else ""

    def _ja_estava(self, id_: str, chave: str, valor: str) -> bool:
        """Ela só passou pelo campo: quem preencheu foi o programa, como o cliente depois do código."""
        digitados = self.digitados.get(id_, set())
        percebe = any(self.digitados.values())  # há programa em que não dá para saber quando ela escreve
        return percebe and chave not in digitados and self.na_chegada.get(id_, {}).get(chave) == valor

    def _adiantou(self, id_: str, leitura: Leitura) -> set[str]:
        """Os campos em que ela já escreveu quando esta leitura acabou, pelos gestos que ainda estão na fila."""
        if id_ not in self.diretos:
            time.sleep(max(0.0, min(AVISO, leitura[1] + AVISO - time.monotonic())))
        campo, dela, valores = None, set(), _valores(leitura[3])
        for g in [g for g in list(self.fila.queue) if g.janela == id_]:
            if g.tipo in ("foco", "clique"):
                if g.hora > leitura[1]:
                    break
                alvo = controle_em(leitura[3], g.x, g.y)
                campo = alvo if isinstance(alvo, Campo) else None
                if campo and (
                    campo.tipo != "texto" or self._na_chegada(g, _chave(campo)) != valores.get(_chave(campo))
                ):
                    dela.add(_chave(campo))
            elif g.tipo == "digitou" and campo:
                dela.add(_chave(campo))
            elif g.tipo == "campo" and isinstance(alvo := controle_em(leitura[3], g.x, g.y), Campo):
                dela.add(_chave(alvo))
        return dela

    # --- mudar de programa, de site ou de documento ---

    def _notar_lugar(self, id_: str, agiu: bool = False) -> None:
        """Abrir o Chrome, entrar no sistema e abrir um arquivo também são passos. Quem só passou por uma janela que já
        estava aberta não fez nada, e o site com que o navegador abre também não conta, até ela mexer nele."""
        tela = self.vistas.get(id_)
        if not tela or self.dona(id_) in self.vistas:  # “Salvar como” é da janela que o abriu
            return
        j = self.janelas[id_]
        aqui = self.onde(j, tela)
        if not aqui:
            return
        primeiro = self.primeiros.setdefault(id_, aqui)
        if aqui.mesmo(self.aqui):
            return
        nova, do_clique = id_ not in self.ja_abertas, self._veio_do_clique(id_)
        if nova and aqui.endereco and not do_clique and (not self.aqui or self.aqui.programa != aqui.programa):
            self._abriu(id_, Onde(aqui.programa, lugares.NOMES.get(aqui.programa, "navegador")))
            self.ja_abertas.add(id_)  # daqui em diante, só interessa o que ela fizer nele
            if not agiu:
                return
        elif not agiu and aqui.mesmo(primeiro) and (not nova or aqui.endereco and not do_clique):
            return
        if agiu and not self.aqui and not nova and not aqui.endereco:
            self.aqui = aqui  # o programa que já estava aberto quando a aula começou
            self.passou_por.add((aqui.programa, aqui.chave))
            return
        self._abriu(id_, aqui)

    def _veio_do_clique(self, id_: str) -> bool:
        """Foi o último passo dela que abriu isto? O ícone da barra de tarefas não é um passo, e apaga a dúvida."""
        ultimo = self.passos[-1] if self.passos else None
        if not ultimo or ultimo.acao not in ("clicar", "teclas") or self.somou_em < self.saiu_em:
            return False
        return self.comecou_em.get(id_, 0.0) - self.somou_em < ABRIU

    def _abriu(self, id_: str, aqui: Onde) -> None:
        """Ela chegou a outro lugar. Anota como abrir, e larga o caminho que só serviu para chegar."""
        antes, self.aqui = self.aqui, aqui
        do_clique, chave = self._veio_do_clique(id_), (aqui.programa, aqui.chave)
        voltou = chave in self.passou_por
        self.passou_por.add(chave)
        passo = Passo("abrir", aqui.nome, self.janelas[id_].get("title", ""), endereco=aqui.endereco)
        if aqui.documento and antes and antes.programa == aqui.programa and id_ in self.primeiros:
            if not self.primeiros[id_].mesmo(aqui) and not self._so_abrindo(id_, aqui):
                return  # a mesma janela com outro nome: ela salvou com esse nome, ou abriu por dentro do programa
            self.primeiros[id_] = aqui
        avisos = self._soltar_avisos(aqui.programa) if aqui.documento and not voltou else []
        if aqui.documento and not voltou:
            passo = self._documento(id_, aqui, passo, do_clique)
        elif aqui.endereco and antes and antes.programa == aqui.programa and do_clique and not voltou:
            if not lugares.e_busca(antes):
                self.titulo_novo = "" if self.titulo_novo is None else self.titulo_novo
                return  # o clique na página é que levou ao outro site, e vai levar de novo
            self._largar(lambda p: p.programa == aqui.programa and (p.acao != "abrir" or bool(p.endereco)))
        elif voltou or do_clique:
            passo = replace(passo, espera=True)
        verbo = "Voltar para" if voltou else "Abrir"
        if self.titulo_novo is None or not self.titulo_novo:
            self.titulo_novo = f"{verbo} {self._nome_do_lugar(aqui)}"
        self._somar(id_, passo)
        self.titulo_novo = ""
        if avisos:
            self.passos += avisos
            self.contar(self.passos)

    def _so_abrindo(self, id_: str, aqui: Onde) -> bool:
        """O Excel abre vazio, e o arquivo em que ela deu dois cliques só aparece depois. O Bloco de Notas, num
        computador lento, abre “Sem título”. Mas, se ela já mexeu ali, foi por dentro que ela o abriu, e os cliques é
        que contam."""
        if primeiro := self.primeiros[id_].documento:
            # O Bloco de Notas também põe no título a primeira linha do que se escreve. Aí não há arquivo com esse nome.
            if not lugares.EM_BRANCO.fullmatch(normalizar(primeiro)) or not self.achar(id_, aqui):
                return False
        for p in reversed(self.passos):
            if p.programa != aqui.programa or _vazio(p):
                return True
            if p.acao != "clicar" or not lugares.e_aviso(p.janela):
                return False
        return True

    def _soltar_avisos(self, programa: str) -> list[Passo]:
        """O “Sim” que ela deu numa caixa do Excel antes de o arquivo aparecer. Outro dia, ela também só vem depois de
        mandar abrir: fica depois desse passo. E não pede cartão, porque é parte de abrir."""
        avisos: list[Passo] = []
        while self.passos:
            p = self.passos[-1]
            if p.programa != programa or p.acao != "clicar" or not lugares.e_aviso(p.janela):
                break
            avisos.insert(0, replace(self.passos.pop(), etapa="", abre=True))
        return avisos

    def _documento(self, id_: str, aqui: Onde, passo: Passo, do_clique: bool) -> Passo:
        """O arquivo aberto, e como achar outro igual a ele outro dia."""
        caminho = self.achar(id_, aqui)
        # A pasta em que ela o procurou e o programa que abriu vazio, antes dele, eram só o caminho.
        pasta = "" if aqui.programa == "explorer" else "explorer"
        self._largar(lambda p: p.programa == pasta or p.programa == aqui.programa and _vazio(p))
        if caminho:
            nasceu = caminho.is_file() and lugares.acabou_de_nascer(caminho, self.dia)
            if nasceu:
                self.baixados.add(aqui.nome)
            return replace(passo, arquivo=lugares.com_curinga(caminho) if nasceu else str(caminho))
        return replace(passo, espera=do_clique)

    def _largar(self, serve: Callable[[Passo], bool]) -> None:
        """Tira do fim da lista os passos que não vão fazer falta."""
        while self.passos and serve(self.passos[-1]):
            tirado = self.passos.pop()
            self.titulo_novo = self.titulo_novo or (tirado.etapa if tirado.etapa in self.meus_nomes else "")

    # --- o que ela pede na lista ---

    def pedir(self, *ordem) -> None:
        """("apagar", i, passo), ("novo", nome) ou ("nome", i, nome). Quem mexe na lista é a thread que a escreve."""
        self.ordens.put(ordem)

    def _obedecer(self) -> None:
        mudou = False
        while not self.ordens.empty():
            o_que, *dados = self.ordens.get()
            mudou = True
            if o_que == "novo":
                self.titulo_novo = dados[0]
                self.meus_nomes.add(dados[0])
                continue
            i = dados[0]
            if o_que == "nome" and 0 <= i < len(self.passos):
                self.passos[i] = replace(self.passos[i], etapa=dados[1])
                self.meus_nomes.add(dados[1])
            elif o_que == "apagar":
                # Enquanto ela clicava no ×, pode ter chegado mais um passo: vale o que estava escrito na linha.
                iguais = [k for k, p in enumerate(self.passos) if p == dados[1]]
                if iguais:
                    self._apagar(min(iguais, key=lambda k: abs(k - i)))
        if mudou:
            self.contar(self.passos)

    def _apagar(self, i: int) -> None:
        tirado = self.passos.pop(i)
        if tirado.etapa and i < len(self.passos) and not self.passos[i].etapa:
            self.passos[i] = replace(self.passos[i], etapa=tirado.etapa)
        elif tirado.etapa and i == len(self.passos):
            self.titulo_novo = self.titulo_novo or ("" if tirado.acao == "abrir" else tirado.etapa)

    # --- Excel ---

    def _na_planilha(self, id_: str) -> bool:
        """A janela principal do Excel. As caixas que ele abre por cima são como as de qualquer programa."""
        j = self.janelas.get(id_)
        return bool(self.folha and j and self.programa(j) == "excel" and self.dona(id_) not in self.janelas)

    def _olhar_planilha(self, id_: str, ja: bool = False) -> None:
        """Do Excel, o passo é o que mudou nas células: em que botão ela clicou para isso não importa."""
        agora = time.monotonic()
        if not self._na_planilha(id_) or not ja and agora - self.olhou_folha < DE_PLANILHA:
            return
        self.olhou_folha = agora
        folha = self.folha()
        if not folha:  # ainda abrindo, em modo protegido ou com uma célula sendo editada
            return
        self.folha_agora = folha
        if not self.folha_antes or not self.folha_antes.mesma(folha):
            self.folha_antes = folha
            return
        mudou = o_que_mudou(self.folha_antes, folha)
        ultimo = self.passos[-1] if self.passos else None
        aberto = ultimo and ultimo.alvo == PLANILHA
        if aberto and not mudou:  # ela desfez
            self._apagar(len(self.passos) - 1)
            self.contar(self.passos)
        elif aberto and ultimo.valor != mudou:
            self.passos[-1] = replace(ultimo, valor=mudou)
            self.contar(self.passos)
        elif mudou and not aberto:
            # O botão da faixa em que ela clicou para isso já está contado no que mudou.
            if ultimo and ultimo.acao == "clicar" and ultimo.programa == "excel" and self.hora - self.somou_em < 1:
                self._apagar(len(self.passos) - 1)
            antes = self.folha_antes
            self._somar(id_, Passo("completar", PLANILHA, self.janelas[id_].get("title", ""), mudou))
            self.folha_antes = antes

    # --- a lista ---

    def _somar(self, id_: str, passo: Passo) -> None:
        """Voltar a um campo antes do próximo clique só corrige o valor."""
        if passo.acao != "abrir":
            self._notar_lugar(id_, agiu=True)
            self.folha_antes = self.folha_agora or self.folha_antes
        tela = self.vistas.get(id_)
        no_login = bool(tela and passo.acao != "abrir" and lugares.pede_login(tela))
        passo = replace(passo, programa=self.programa(self.janelas[id_]), entrar=no_login)
        if passo.acao == "escrever":
            for i in range(len(self.passos) - 1, -1, -1):
                p = self.passos[i]
                if p.acao != "escrever":
                    break
                if (p.alvo, p.janela, p.lugar) == (passo.alvo, passo.janela, passo.lugar):
                    self.passos[i] = replace(passo, etapa=p.etapa)
                    self.contar(self.passos)
                    return
        if self.titulo_novo is None and self.passos and self.passos[-1].entrar != no_login:
            self.titulo_novo = ""  # entrar no sistema é uma etapa à parte: outro dia, ele já pode abrir dentro
        if self.titulo_novo is not None:
            passo = replace(passo, etapa=self.titulo_novo or self._titulo(id_, no_login))
            self.titulo_novo = None
        self.passos.append(passo)
        self.somou_em = self.hora
        self.contar(self.passos)

    def _titulo(self, id_: str, no_login: bool) -> str:
        """O nome de uma etapa que ela não nomeou."""
        if not self.aqui:
            return " ".join(self.janelas[id_].get("title", "").split())[:60] or "Começo"
        nome = self._nome_do_lugar(self.aqui)
        onde = f"em {nome}" if nome == self.aqui.nome else f"n{nome}"
        return f"Entrar {onde}" if no_login else onde[:1].upper() + onde[1:]

    def _nome_do_lugar(self, aqui: Onde) -> str:
        """O arquivo baixado tem outro número a cada dia. O de hoje, na lista, confundiria."""
        return "o arquivo baixado" if aqui.nome in self.baixados else lugares.com_artigo(aqui)


def _vazio(p: Passo) -> bool:
    """O passo que só abriu o programa, sem arquivo nenhum."""
    return p.acao == "abrir" and not p.arquivo


def _sem_atalho(nome: str) -> str:
    """O Windows junta o atalho ao nome do menu: “Salvar\\tCtrl+S”."""
    return " ".join(nome.split("\t")[0].replace("&", "").split())
