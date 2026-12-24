"""Junta tudo: mascote, microfone, IA, ferramentas, voz e desenho na tela."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import queue
import random
import ssl
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMenu,
    QSystemTrayIcon,
)

from .. import atalhos, letras
from ..avisos import Avisos
from ..executor import NaoDeu
from ..formatos import ValorInvalido, numero
from ..licoes import Licoes
from ..mao import ErroMao, Mao
from ..perfil import PERIGOSOS, pasta_de_dados
from ..teclado import PessoaNoComando, parada_ha, som
from ..texto import normalizar
from . import modelos, registro
from .agente import NADA, SEM_NOME, Agente, pergunta
from .atalho import DoisEsc, escutar_atalho
from .atencao import HA_FALA, PARAR, Atencao, resposta, tirar_nome
from .atividade import Atividade
from .aula import LARGA_ISSO, Aula
from .avatar import Avatar, Balao, Escrever, atravessar, desenhar
from .combinados import nome as nome_do_sempre
from .compativel import (
    AUTOMATICO,
    CAPAZ,
    FILAS,
    JUNTOS,
    LIGEIROS,
    LOTADA,
    NVIDIA,
    PRAZO_DA_PRIMEIRA,
    RESERVA,
    AgenteCompativel,
    Demorou,
    Lotacao,
    Ocupado,
    Recusado,
    pedir,
)
from .config import (
    Config,
    abrir_com_o_windows,
    apagar_chave,
    guardar_chave,
    ler_chave,
    ligado_ao_claude,
    ligar_ao_claude,
)
from .decisao import escolher, escolher_de_graca
from .ferramentas import Ferramentas
from .janelas import ESCUTAS, Ajustes, BoasVindas, Escuta, aviso, pedir_texto, sim_ou_nao
from .juntos import AgenteJunto
from .painel import Painel
from .palco import Palco
from .pelo_celular import PeloCelular
from .quadro import Quadro
from .rapido import (
    alvo_na_tela,
    apelido_dito,
    aula_pedida,
    continua_dito,
    interpretar,
    programa_pedido,
    so_concorda,
)
from .registro import dolar
from .relato import Relato
from .sugestoes import BomSenso, Observador, Sugestao
from .tour import VOLTA, Rotina, Tour

MODELOS = {
    "Claude Sonnet 5.6": "claude-sonnet-5-6",
    "Claude Haiku 5.5, econômico": "claude-haiku-5-5",
    "Claude Opus 5.6, mais caro": "claude-opus-5-6",
}
GEMINI = (AUTOMATICO, "https://generativelanguage.googleapis.com/v1beta/openai")
OLLAMA = "http://localhost:11434/v1"
CHAVE_DO_GEMINI = (
    "Cole sua chave da API do Gemini (aistudio.google.com).\n"
    "Se ela começa com AIza, crie outra lá: o Google está encerrando esse tipo.\n\n"
    "No plano gratuito, o Google pode usar e ler o que for enviado.\n"
    "Com dados da empresa, use uma chave com cobrança ativada."
)

CHAVE_DA_NVIDIA = (
    "Cole sua chave da NVIDIA (build.nvidia.com).\n\n"
    "O acesso grátis é para testar, não para o trabalho de todo dia, e a NVIDIA pode usar o que for enviado.\n"
    "Não mande dado pessoal nem sigiloso."
)

PASSOS = {
    "listar_janelas": "Vendo o que está aberto…",
    "abrir_programa": "Abrindo…",
    "ler_tela": "Lendo a tela…",
    "preencher": "Preenchendo…",
    "clicar": "Clicando…",
    "seguir_licao": "Fazendo como você me ensinou…",
    "pedir_para_mostrar": "Me mostra?",
    "apertar_teclas": "Usando o teclado…",
    "olhar": "Olhando a tela…",
    "clicar_em": "Clicando…",
    "arrastar": "Arrastando…",
    "rolar": "Rolando…",
    "digitar": "Digitando…",
    "digitar_tabela": "Digitando a tabela…",
    "colar_tabela": "Colando a tabela…",
    "abrir_site": "Abrindo o site…",
    "abrir_whatsapp": "Abrindo o WhatsApp…",
    "escrever_email": "Escrevendo o e-mail…",
    "criar_compromisso": "Abrindo a agenda…",
    "apontar": "Mostrando na tela…",
    "desenhar": "Desenhando…",
    "esperar": "Esperando carregar…",
    "excel_ler": "Lendo a planilha…",
    "excel_escrever": "Escrevendo na planilha…",
    "excel_grafico": "Montando o gráfico…",
    "excel_achar": "Procurando na planilha…",
    "excel_copiar": "Copiando entre as abas…",
    "excel_trazer": "Trazendo o arquivo para a planilha…",
    "excel_apagar_linhas": "Procurando as linhas…",
    "excel_atualizar": "Atualizando as tabelas…",
    "excel_calculo": "Mudando o cálculo…",
    "excel_salvar": "Salvando a planilha…",
    "andamento": "Esperando terminar…",
    "lancar_planilha": "Preparando a planilha…",
    "ver_planilha": "Escolha a planilha…",
    "resumir_planilha": "Fazendo as contas…",
    "criar_planilha": "Criando a planilha…",
    "procurar_arquivos": "Procurando…",
    "abrir_arquivo": "Abrindo…",
    "ler_arquivo": "Lendo o arquivo…",
    "anexar_arquivo": "Anexando…",
    "organizar_arquivos": "Montando o plano…",
    "planilha_de_notas": "Lendo as notas…",
    "me_avisar": "Combinando o aviso…",
    "avisos_combinados": "Vendo os avisos…",
}
SEM_SOM = (
    "Não chega som do microfone{nome}. Veja se ele não está mudo: no botão dele e em Configurações > Sistema > Som. "
    "Se não for isso, confira em Privacidade e segurança > Microfone se os aplicativos da área de trabalho podem usar."
)
SEM_MICROFONE = (
    "Não achei microfone neste computador. Dá para falar pelo celular: botão direito em mim > Falar pelo celular. "
    "Se você acabou de ligar um, toque em mim de novo."
)
COMO_SEGUIR = "Quando estiver certo, diga “continua”. Se você já fez esse passo, diga “próximo”."
NOMES = {
    "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "excel": "Excel", "winword": "Word",
    "powerpnt": "PowerPoint", "outlook": "Outlook", "olk": "Outlook", "explorer": "Explorador de arquivos",
}  # fmt: skip
O_QUE_FALTA = (
    "Acabei de contar o meu dia. Está em <preferencias>. Em uma frase, diga o que você já consegue fazer por mim. "
    "Depois faça uma pergunta só: o que ainda não entendeu ou o que falta para você executar a tarefa que eu mais "
    "repito. Não use ferramenta agora. Quando eu responder, guarde com lembrar o que for regra."
)
AQUI = "Aqui no mascote, vale o que está marcado em Modelo."
PAUSA_NO_TOUR = 2500  # milissegundos. Quem conta do próprio trabalho para no meio da frase para pensar
ATRAVESSA = 700  # milissegundos em que o mouse ainda passa pelo mascote depois de um clique do Piko
CONTINUACAO = 4  # segundos em que o Gemini ainda ouve depois de um pedido, para quem fez uma pausa no meio
CARTAO_NO_CLAUDE = 600  # segundos. Ali a pessoa pode ter saído, e um sim de horas depois já não seria para isto
DEMOROU = 8  # segundos sem resposta da IA. Daí em diante, a tela conta a espera
SEM_CREDITO = 600  # segundos sem procurar o Gemini, depois que o crédito dele acabou
ENQUANTO_ISSO = ("Deixa comigo.", "Um instante.", "Já estou vendo.", "Tá, vou fazer.")
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


class Assistente(Aula, Atividade, PeloCelular, QObject):
    """As threads só conversam com a janela por estes sinais."""

    parcial = Signal(str)
    final = Signal(str, bool)
    nivel_mic = Signal(float)
    nivel_voz = Signal(float)
    pedaco = Signal(str)
    passo = Signal(str)
    respondeu = Signal(str)
    falhou = Signal(str)
    voz_acabou = Signal()
    voz_pronta = Signal(object)
    andamento = Signal(str)
    pergunta = Signal(str, list, str)
    fecha_pergunta = Signal()
    pede_lugar = Signal(str, list)
    pede_aula = Signal(str, bool)
    passos_vistos = Signal(object)  # (passos, o nome da etapa que vai começar)
    pede_conferir = Signal(list)
    licao_andou = Signal(object, int, str)
    fez = Signal(str, str)  # o que ele fez, e o que impediu
    sugestao = Signal(object)
    pede_arquivo = Signal()
    faz_na_janela = Signal(str)
    chamado = Signal()
    chave_testada = Signal(str, str)
    encerrar = Signal()
    aviso = Signal(str)
    do_celular = Signal(dict)

    def __init__(self, cliente=None, mao=None, conector: bool = False):
        super().__init__()
        self.registro = registro.iniciar()
        self.gastos = registro.Gastos()
        self.config = Config.ler()
        self.relato = Relato(self.config.historico)
        self.cliente, self.mao, self.conector = cliente, mao, conector
        self.ferramentas: Ferramentas | None = None
        self.agente: Agente | None = None
        self.ouvido = self.voz = self.eco = None
        self.troca: tuple[str, str] | None = None  # o modelo escolhido no meio de um pedido
        self.lotacao = Lotacao()  # a mesma para todos os agentes: a fila é da NVIDIA
        self.sem_gemini_ate = 0.0  # com os dois juntos e o Gemini sem crédito, até quando ela segue sozinha
        self.contados = 0  # segundos de espera pela IA que a tela já mostra
        self.levou = 0.0  # segundos para entender a última fala
        self.conversa = False  # transcrição pelo Gemini: a pessoa chamou e a conversa ainda não acabou
        self.tocou = False  # o próximo pedido vem logo depois de um toque: é com ele, com certeza
        self.atencao = Atencao()
        self._ajustar_atencao()
        self.fila: queue.Queue = queue.Queue()
        self.ocupado = False
        self.resposta = ""
        self.preparando = False
        self.atalho = ""
        self.ultimo_uso = 0.0
        self.interrompido_em = -60.0
        self._sim: bool | str = False
        self._decidiu = threading.Event()
        self._voz_vale = "sim"  # sim, enviar ou nada: o que a voz pode autorizar no cartão aberto
        self.cartao_aberto = ""  # o título dele, para o aplicativo do Claude saber o que falta
        self._arquivo = ""
        self._ponto: tuple[float, float] | None = None  # o lugar que a pessoa mostrou
        self.nome_da_aula = ""  # se ela trocar o nome da tarefa enquanto ensina
        self.ultimo_pedido = self.resposta_anterior = ""
        self.tour: Tour | None = None
        self.do_tour: list[str] = []  # os pedaços da resposta que a pessoa está falando
        self.observador: Observador | None = None
        self._ao_decidir: Callable[[str], None] | None = None  # cartão que não vem da thread do agente
        self._parar = threading.Event()

        self.avatar, self.balao, self.escrever, self.quadro = Avatar(), Balao(), Escrever(), Quadro()
        self.painel = Painel()
        self._preparar_aula()
        self._preparar_atividade()
        self._preparar_celular()
        self.balao.acompanhar(self.avatar)
        self.avatar.tocado.connect(self.tocar)
        self.avatar.menu.connect(self.abrir_menu)
        self.avatar.mudou_de_lugar.connect(self.balao.acompanhar)
        self.quadro.voar.connect(self.avatar.voar)
        # Quem pede é a thread das ferramentas, e ela só clica depois que a janela mudou.
        self.quadro.vidro.connect(self._vidro, Qt.ConnectionType.BlockingQueuedConnection)
        self.escrever.enviado.connect(self._enviou)
        self.escrever.fechou.connect(self._sem_caixa)
        self.balao.some.timeout.connect(self._sem_pergunta)
        self.escrever.digitou.connect(self._digitou)
        self.balao.respondido.connect(self.decidir)

        self.parcial.connect(self._parcial)
        self.final.connect(self._final)
        self.nivel_mic.connect(lambda n: self._nivel(n, "ouvindo"))
        self.nivel_voz.connect(lambda n: self._nivel(n, "falando"))
        self.pedaco.connect(self._pedaco)
        self.passo.connect(self._passo)
        self.andamento.connect(self._mostrar_andamento)
        self.respondeu.connect(self._respondeu)
        self.falhou.connect(self._falhou)
        self.voz_acabou.connect(self._descansar)
        self.voz_pronta.connect(self._voz_pronta)
        self.pergunta.connect(self._perguntar)
        self.fecha_pergunta.connect(self._fechar_pergunta)
        self.pede_lugar.connect(self._abrir_mira)
        self.sugestao.connect(self._sugerir)
        self.pede_arquivo.connect(self._escolher)
        self.faz_na_janela.connect(self._na_janela)
        self.chamado.connect(self._atalho)
        self.chave_testada.connect(self._chave_testada)
        self.encerrar.connect(self.sair)
        self.aviso.connect(self._tocar_aviso)

        self.dois_esc = DoisEsc()
        self.vigia = QTimer(self)
        self.vigia.timeout.connect(self._vigiar)
        self.porteiro = QTimer(self)
        self.porteiro.timeout.connect(self._porta)
        self.juntar = QTimer(self, singleShot=True)
        self.juntar.timeout.connect(self._fechar_resposta_do_tour)
        self.volta = QTimer(self, singleShot=True, interval=ATRAVESSA)  # o mascote segura o mouse de novo
        self.volta.timeout.connect(self._segurar_o_mouse)
        self.demora = QTimer(self, singleShot=True)
        self.demora.timeout.connect(self._avisar_demora)
        self.palco = Palco()
        self.rodizio = QTimer(self, interval=1000)
        self.rodizio.timeout.connect(self._ver_o_palco)
        threading.Thread(target=self._trabalhar, daemon=True, name="agente").start()

    # --- começo ---

    def mostrar(self) -> None:
        tela = QGuiApplication.primaryScreen().availableGeometry()
        x, y = self.config.x, self.config.y
        if x is None or y is None or QGuiApplication.screenAt(QPoint(x + 60, y + 60)) is None:
            x, y = tela.right() - self.avatar.width() - 24, tela.bottom() - self.avatar.height() - 24
        self.avatar.move(x, y)
        self.rodizio.start()
        if not self.conector:  # o Claude abre um para cada conversa: esses só aparecem quando trabalham
            self.avatar.show()
        self.registro.info("abriu %s", "pelo aplicativo do Claude" if self.conector else self.config.modelo)
        if self.conector:
            self.avatar.mudar("repouso")
            return
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.bandeja = QSystemTrayIcon(icone(), self)
            self.bandeja.setToolTip("Piko")
            self.bandeja.activated.connect(lambda _: self.abrir_menu(self.avatar.pos()))
            self.bandeja.show()
        self.atalho = escutar_atalho(self.chamado.emit)
        if self.config.celular:
            self.ligar_celular()
        with contextlib.suppress(ErroMao):
            if self._arquivo_de_avisos().exists():  # o que foi combinado antes de reiniciar o computador
                self._ferramentas()
            if self.config.observar:
                self._observar(True)
        if not self.config.apresentado and not self.cliente:
            QTimer.singleShot(500, self.boas_vindas)
        elif self.config.escuta == "celular":
            self.balao.mostrar("", "Oi! Abra a página no celular para falar comigo.", 8)
        elif self.config.microfone_ligado:
            self.ligar_microfone()
        else:
            self.balao.mostrar("", "Oi! Toque em mim para eu começar a ouvir.", 8)

    def _ver_o_palco(self) -> None:
        """Um mascote por vez na tela: o de quem está trabalhando."""
        if self.ocupado or self.balao.perguntando or self.ensinando or self.escrever.isVisible():
            self.palco.entrar()
            self._aparecer(True)
        elif self.conector:
            self._aparecer(self.palco.sou_eu())
        else:
            self._aparecer(not self.palco.ha_outro())

    def _aparecer(self, sim: bool) -> None:
        if self.avatar.isVisible() == sim:
            return
        self.avatar.setVisible(sim)
        if not sim:
            self.balao.hide()

    def boas_vindas(self) -> None:
        janela = BoasVindas()
        if not janela.exec():
            self.balao.mostrar("", "Quando quiser escolher, use o botão direito em mim > Modelo.", 10)
            return
        escolhido = {
            "claude": self.pedir_chave,
            "gemini": self.usar_gemini,
            "nvidia": self.usar_nvidia,
            "juntos": self.usar_juntos,
            "app": self.ligar_ao_claude,
            "local": self.pedir_outro_modelo,
        }[janela.escolha]()
        if escolhido and janela.escolha == "app":
            self._apresentado()

    def _apresentado(self) -> None:
        self.config.apresentado = True
        self.config.salvar()

    # --- chaves e modelos ---

    def _pedir_chave(self, texto: str, conta: str) -> bool:
        chave = pedir_texto(texto, segredo=True)
        if not chave:
            return False
        try:
            guardar_chave(chave, conta)
        except Exception as erro:
            self.registro.warning("não guardei a chave (%s): %s", conta, registro.sem_chave(str(erro)))
            self._falhou(f"Não consegui guardar a chave: {erro}")
            return False
        self.registro.info("chave guardada (%s)", conta)
        self.agente = self.cliente = None
        return True

    def pedir_chave(self) -> bool:
        texto = "Cole sua chave da API do Claude (platform.claude.com).\nEla fica no cofre do sistema."
        if not self._pedir_chave(texto, "anthropic"):
            return False
        if self.config.url:
            self.config.modelo, self.config.url = "claude-sonnet-5-6", ""
            self.config.salvar()
        self._testar_chave()
        return True

    def usar_gemini(self, modelo: str = AUTOMATICO) -> bool:
        if not ler_chave("gemini") and not self._pedir_chave(CHAVE_DO_GEMINI, "gemini"):
            return False
        if self.trocar_modelo(modelo, GEMINI[1]):
            self._testar_chave()
        return True

    def trocar_chave_do_gemini(self) -> None:
        if not self._pedir_chave(CHAVE_DO_GEMINI, "gemini"):
            return
        if self.nuvem and self.ouvido:
            self._largar_ouvido()  # ele ainda tem a chave antiga
            self.ligar_microfone()
        if self.config.url == GEMINI[1]:
            self._testar_chave()

    def usar_nvidia(self) -> bool:
        if not ler_chave("nvidia") and not self._pedir_chave(CHAVE_DA_NVIDIA, "nvidia"):
            return False
        if self.trocar_modelo(*NVIDIA):
            self._testar_chave()
        return True

    def usar_juntos(self) -> bool:
        """A NVIDIA começa, de graça, e o Gemini entra no que ela não dá conta."""
        for conta, texto in (("nvidia", CHAVE_DA_NVIDIA), ("gemini", CHAVE_DO_GEMINI)):
            if not ler_chave(conta) and not self._pedir_chave(texto, conta):
                return False
        if self.trocar_modelo(JUNTOS, GEMINI[1]):
            self._testar_chave()
        return True

    def _nome_do_modelo(self) -> str:
        return "NVIDIA" if self._conta() == "nvidia" else self.config.modelo

    def _conta(self) -> str:
        """Em que gaveta do cofre está a chave do modelo em uso."""
        return {GEMINI[1]: "gemini", NVIDIA[1]: "nvidia"}.get(self.config.url, "outro")

    def pedir_outro_modelo(self) -> bool:
        atual = self.config.url if self.config.url and self._conta() == "outro" else OLLAMA
        url = pedir_texto("Endereço da API. Para o Ollama neste computador, deixe como está.", atual)
        modelo = pedir_texto("Nome do modelo:") if url else ""
        if not modelo:
            return False
        if url.startswith("https") and not self._pedir_chave("Chave dessa API:", "outro"):
            return False
        if self.trocar_modelo(modelo, url):
            self._testar_chave()
        return True

    def trocar_modelo(self, modelo: str, url: str = "") -> bool:
        """Falso quando a troca fica para o fim do pedido que está em andamento."""
        if self.ocupado:
            self.troca = (modelo, url)
            self.balao.mostrar(texto="Troco assim que terminar este pedido. Para trocar já, toque em mim.")
            return False
        self._trocar_ja(modelo, url)
        self.balao.mostrar("", f"Agora uso {self._nome_do_modelo()}.", 5)
        return True

    def _trocar_ja(self, modelo: str, url: str) -> None:
        self.troca, self.agente, self.sem_gemini_ate = None, None, 0.0
        self.config.modelo, self.config.url = modelo, url
        self.config.salvar()

    def _testar_chave(self) -> None:
        """Confere a chave na hora, quase sem gastar: a lista de modelos e uma palavra, que só vem se houver crédito."""
        modelo, url, conta = self.config.modelo, self.config.url, self._conta()
        juntos = url == GEMINI[1] and modelo == JUNTOS
        self.balao.mostrar("", "Conferindo as duas chaves…" if juntos else "Conferindo a chave…")

        def dizer_oi(conta: str, modelo: str) -> None:
            oi = {"model": modelo, "messages": [{"role": "user", "content": "oi"}], "max_tokens": 1}
            base = NVIDIA[1] if conta == "nvidia" else url.rstrip("/")
            pedir(f"{base}/chat/completions", ler_chave(conta), oi, prazo=20)

        def conferir(conta: str) -> str:
            """O que a pessoa precisa saber mesmo com a chave certa."""
            if conta == "nvidia":  # a lista de modelos deles aparece até sem chave
                if self.lotacao.medir(ler_chave(conta), PRAZO_DA_PRIMEIRA):
                    return ""
                reserva = " Enquanto isso, atende o reserva, que acerta menos."
                try:
                    dizer_oi(conta, RESERVA)  # sem fila, ele diz se a chave é boa
                except Recusado as erro:
                    if erro.codigo not in (403, 404):
                        raise
                    reserva = ""  # esta conta não tem o reserva
                if juntos:
                    return "Só que a NVIDIA está cheia agora. Por enquanto, quem atende é o Gemini, que é pago."
                return f"Só que o principal da NVIDIA está cheio agora.{reserva}"
            if url:
                lista = pedir(url.rstrip("/") + "/models", ler_chave(conta), prazo=30).get("data") or []
                nomes = [str(m.get("id", "")).removeprefix("models/") for m in lista]
                if nomes and modelo not in (*nomes, *FILAS):
                    raise RuntimeError(f"A chave funciona, mas não achei o modelo {modelo}")
                if conta == "gemini":  # a lista vem até sem crédito. Uma palavra não chega a um milésimo de centavo
                    try:
                        dizer_oi(conta, LIGEIROS[0][0])
                    except RuntimeError as erro:  # cheio, lento ou sem esse modelo: há outros na fila
                        if getattr(erro, "codigo", 0) == 402:
                            raise
            else:
                cliente_do_claude(ler_chave(), 30).models.retrieve(modelo)
            return ""

        def fio() -> None:
            nota = ""
            for da_vez in ("nvidia", "gemini") if juntos else (conta,):
                try:
                    nota = conferir(da_vez) or nota
                except Exception as erro:
                    self.registro.warning("teste da chave (%s): %s", da_vez, registro.sem_chave(explicar(erro)))
                    if juntos and da_vez == "nvidia" and not isinstance(erro, Recusado):
                        nota = "Só que a NVIDIA está cheia agora. Por enquanto, quem atende é o Gemini, que é pago."
                        continue
                    dela, dito = {"gemini": "Gemini", "nvidia": "NVIDIA"}.get(da_vez, ""), explicar(erro)
                    if juntos and dela not in dito:
                        dito = f"{dela}: {dito}"
                    if da_vez == "nvidia" and isinstance(erro, Demorou):
                        dito += f" {LOTADA}."
                    if juntos and getattr(erro, "codigo", 0) == 402:
                        ela = ", e ela está lenta agora" if nota else ""
                        dito += f" Até lá, só faço o que a NVIDIA consegue{ela}."
                    if dela and self._esquecer_chave_recusada(erro, da_vez):
                        dito += f" Para colar outra, escolha Modelo > {JUNTOS + ' juntos' if juntos else dela}."
                    self.chave_testada.emit(dito, "")
                    return
            self.chave_testada.emit("", nota)

        threading.Thread(target=fio, daemon=True).start()

    @staticmethod
    def _esquecer_chave_recusada(erro: Exception, conta: str = "gemini") -> bool:
        """A chave não foi aceita: apaga, para pedir outra na próxima vez em vez de insistir na errada."""
        if isinstance(erro, Recusado) and erro.codigo in (400, 401, 403):
            apagar_chave(conta)
            return True
        return False

    def _chave_testada(self, erro: str, nota: str = "") -> None:
        primeira, nota = not self.config.apresentado, f" {nota}" if nota else ""
        if not erro:
            self._apresentado()
            QTimer.singleShot(20_000, self, self._convidar_para_o_tour)
        if erro:
            self.balao.mostrar("", erro, 15)
        elif primeira and not self.ouvido:
            self.balao.mostrar("", f"Tudo certo com a chave!{nota}", 12 if nota else 6)
            QTimer.singleShot(6000 if nota else 900, self, self.ligar_microfone)
        elif self._ao_alcance():
            self.balao.mostrar("", f"Tudo certo. Pode falar comigo.{nota}", 12 if nota else 6)
        else:
            self.balao.mostrar("", f"Tudo certo com a chave. Toque em mim para eu ouvir.{nota}", 12 if nota else 8)

    def ligar_ao_claude(self) -> bool:
        if ligado_ao_claude():
            self.balao.mostrar("", f"Já está ligado: lá, quem responde é o Claude, com o seu plano. {AQUI}", 15)
            return True
        texto = (
            "Acrescentar o Piko ao aplicativo do Claude?\n\n"
            "Antes, feche o Claude por completo: botão direito no ícone dele, perto do relógio, e Sair. "
            "Aberto, ele pode desfazer a mudança."
        )
        if not sim_ou_nao(texto, "Acrescentar"):
            return False
        try:
            ligar_ao_claude()
        except (OSError, ValueError) as erro:
            self._falhou(f"Não consegui: {erro}")
            return False
        self.balao.mostrar("", f"Pronto. Abra o Claude e peça por lá: “Piko, o que está aberto?”. {AQUI}", 15)
        return True

    # --- a IA e as ferramentas ---

    def _ferramentas(self) -> Ferramentas:
        if not self.ferramentas:
            self.mao = self.mao or Mao()
            f = Ferramentas(self.mao, self.autorizar, self.escolher_arquivo, self.andamento.emit, self._parar.is_set)
            f.quadro, f.pode_ver, f.guardar_nota = self.quadro, self._pode_ver, self._guardar_nota
            f.para_onde = self._para_onde
            guardar_em = None if self.conector else self._arquivo_de_avisos()
            f.avisos = Avisos(self.aviso.emit, f._escrito_em, guardar_em, lambda: self.ocupado)
            f.liberar, f.sem_pedido = self._liberar, self.conector
            f.falar, f.mostrar_lugar, f.acompanhar = self._falar, self.mostrar_lugar, self.acompanhar
            f.conferir_aula, f.andou = self.conferir_aula, self.licao_andou.emit
            f.contar, f.fez, f.fazendo = self.relato.ferramenta, self.fez.emit, self.passo.emit
            self.ferramentas = f
        self.config.reler("liberados", "ver_tela")  # a pessoa pode ter tirado em outro Piko aberto
        self.ferramentas.liberados = set(self.config.liberados)
        self.ferramentas.devagar = self.config.devagar
        self.ferramentas.licoes.apelidos = self.config.apelidos()
        return self.ferramentas

    @staticmethod
    def _arquivo_de_avisos() -> Path:
        return pasta_de_dados() / "avisos.json"

    def _tocar_aviso(self, recado: str) -> None:
        if self.balao.perguntando or self.ocupado or (self.voz and self.voz.falando):
            QTimer.singleShot(2000, self, lambda: self._tocar_aviso(recado))  # não atropela o que está em curso
            return
        self.avatar.mudar("falando")
        self.balao.mostrar("Você pediu para eu avisar", recado, 90)
        self._falar(recado)
        if getattr(self, "bandeja", None):
            self.bandeja.showMessage("Piko", recado, icone(), 20000)  # fica na central de notificações do Windows
        if not (self.voz and self.config.falar):
            QTimer.singleShot(4000, self, self._voltar_ao_repouso)

    def _voltar_ao_repouso(self) -> None:
        if self.avatar.estado == "falando":
            self.avatar.mudar("repouso" if self._ao_alcance() else "dormindo")

    def _para_onde(self) -> str:
        """Quem recebe o que a IA lê. Vazio quando o modelo roda neste computador."""
        if self.conector:
            return "o aplicativo do Claude"
        aqui = self.config.url.startswith(("http://localhost", "http://127.0.0.1"))
        return "" if aqui else self._nome_do_modelo()

    def _pode_ver(self) -> bool:
        if self.config.ver_tela:
            return True
        quem = self._para_onde() or self.config.modelo
        detalhes = [("O que vai", "uma imagem da janela, quando precisar"), ("Para", quem), ("Fica guardada", "não")]
        if self.autorizar("Posso olhar a tela?", detalhes):
            self.config.ver_tela = True
            self.config.salvar()
        return self.config.ver_tela

    def _liberar(self, programa: str) -> None:
        self.config.liberados = sorted({*self.config.liberados, programa})
        self.config.salvar()

    def _proibir(self, programa: str) -> None:
        self.config.liberados = [p for p in self.config.liberados if p != programa]
        self.config.salvar()
        if self.ferramentas:
            self.ferramentas.liberados.discard(programa)

    def _guardar_nota(self, nota: str) -> None:
        self.config.notas = [*[n for n in self.config.notas if n != nota], nota][-60:]
        self.config.salvar()

    def usar_ferramenta(self, nome: str, dados: dict) -> tuple[str, bool, str]:
        """Caminho do aplicativo do Claude. As autorizações são as mesmas."""
        if time.monotonic() - self.interrompido_em < 10:
            return "a pessoa mandou parar. Não continue sem ela pedir", True, ""
        self._parar.clear()
        try:
            f = self._ferramentas()
            if time.monotonic() - self.ultimo_uso > 10:
                f.vez.novo_pedido()  # a pessoa estava conversando no Claude, não interrompendo
            texto, erro = f.usar(nome, dados)
            self.ultimo_uso = time.monotonic()
            return texto, erro, f.imagem
        except ErroMao as falha:
            return explicar(falha), True, ""

    def _agente(self) -> Agente:
        if self.sem_gemini_ate and time.monotonic() > self.sem_gemini_ate:
            self.agente, self.sem_gemini_ate = None, 0.0  # a pessoa pode ter recarregado
        if self.agente:
            return self.agente
        falas = (self._falar, self.pedaco.emit, self.passo.emit)
        comum = {"contexto": self.config.pessoal, "gasto": self.gastos.somar, "pode_gastar": self._cabe_no_limite}
        comum["esperar"] = self.relato.esperar
        if self.config.url:
            comum["lotacao"] = self.lotacao
            dados = self.config.url, ler_chave(self._conta()), self._ferramentas(), *falas, self.config.modelo
            gratis = ler_chave("nvidia") if self.config.modelo == JUNTOS else ""
            if gratis and self.sem_gemini_ate:
                dados = NVIDIA[1], gratis, self._ferramentas(), *falas, NVIDIA[0]
                self.agente = AgenteCompativel(*dados, **comum)
            else:
                self.agente = AgenteJunto(*dados, gratis, **comum) if gratis else AgenteCompativel(*dados, **comum)
            return self.agente
        if not self.cliente:
            chave = ler_chave()
            if not chave:
                raise RuntimeError("Falta a chave da IA. Botão direito em mim > Modelo.")
            self.cliente = cliente_do_claude(chave, 90)
        self.agente = Agente(
            self.cliente, self._ferramentas(), *falas, self.config.modelo, self.config.esforco, **comum
        )
        return self.agente

    def _seguir_sem_o_gemini(self, erro: RuntimeError) -> bool:
        """Com os dois juntos, acabou o crédito dele: ela segue sozinha. Falso se este pedido não pode recomeçar."""
        junto = self.agente
        if not isinstance(junto, AgenteJunto) or getattr(erro, "codigo", 0) != 402:
            return False
        self.sem_gemini_ate, self.agente = time.monotonic() + SEM_CREDITO, None
        self._agente().falas = junto.falas[:-1]  # a última é a deste pedido, que falhou
        junto.ferramentas.avisar(
            "Acabou o crédito do Gemini. Sigo só com a NVIDIA, que não vê a tela. Recarregue em aistudio.google.com."
        )
        return not junto.ferramentas.agiu

    def _quem_pensa(self) -> str:
        if self.config.modelo == JUNTOS and self.agente:
            return "O Gemini" if isinstance(self.agente, AgenteJunto) and not self.agente.na_gratis else "A NVIDIA"
        nomes = {"gemini": "O Gemini", "nvidia": "A NVIDIA"}
        return nomes.get(self._conta(), "O modelo") if self.config.url else "O Claude"

    def _aquecer(self) -> None:
        """Enquanto a pessoa fala ou escreve, a IA já se prepara."""
        if preparar := getattr(self.agente, "aquecer", None):
            preparar()

    # --- microfone ---

    @property
    def nuvem(self) -> bool:
        """A fala é transcrita pelo Gemini. O microfone só abre quando a pessoa chama."""
        return self.config.escuta == "gemini"

    def _acordado(self) -> bool:
        """Dá para falar com ele, com o microfone já aberto ou a um toque de abrir."""
        return bool(self.ouvido and (self.ouvido.vivo or (self.nuvem and self.config.microfone_ligado)))

    def tocar(self) -> None:
        """Um toque: manda parar se estiver trabalhando ou falando; senão, liga ou desliga o microfone."""
        if self.ensinando:
            self._no_painel("sim") if self.olheiro else self.decidir("sim")  # “pronto”
            return
        if self.ocupado or (self.voz and self.voz.falando):
            self.interromper()
        elif self.nuvem and self._acordado():
            self._chamar()
        else:
            self.alternar_microfone()

    def _chamar(self) -> None:
        """Com o Gemini ouvindo: um toque abre a conversa, outro fecha."""
        self.conversa = self.tocou = not self.conversa
        if self.conversa:
            self._aquecer()
            self.atencao.prolongar()
            self.balao.mostrar("", "Pode falar.", 5)
            self.porteiro.start(200)
        else:
            self.ouvido.desligar()
            self.balao.mostrar("", "Microfone fechado.", 2)
        self._porta()

    def _porta(self) -> None:
        """Com o Gemini ouvindo, o microfone só fica aberto na vez da pessoa: nem durante a resposta, nem depois."""
        if not self.ouvido or self.ouvido.em_fala:
            return
        falando = bool(self.voz and self.voz.falando)
        vez_dela = self.conversa and self.atencao.aberta and not falando
        if self.ensinando or self.revisao:  # pediu a aula falando: pode dizer os passos enquanto faz
            vez_dela = self.conversa and not falando
        elif self.balao.perguntando and self._voz_vale == "nada":
            vez_dela = False  # esse cartão só aceita clique
        if vez_dela and not self.ouvido.vivo:
            try:
                self.ouvido.ligar()
            except Exception as erro:
                self.registro.exception("microfone")
                self.conversa = False
                self.balao.mostrar("", f"Não consegui abrir o microfone: {erro}", 12)
            if self.conversa and not self.ocupado:
                self.avatar.mudar("ouvindo")
        elif not vez_dela and self.ouvido.vivo:
            self.ouvido.desligar(largar=False)
        if not (vez_dela or falando or self.ocupado):
            self.conversa = False
            self.porteiro.stop()
            if self.avatar.estado == "ouvindo":
                self.avatar.mudar("repouso")

    def escolher_escuta(self, ha_microfone: bool = True) -> bool:
        janela = Escuta(ha_microfone)
        if not janela.exec():
            self.balao.mostrar("", "Tudo bem. Para escrever, botão direito em mim > Escrever um pedido.", 8)
            return False
        return self._usar_escuta(janela.escolha)

    def _usar_escuta(self, escuta: str) -> bool:
        if escuta == "gemini" and not ler_chave("gemini") and not self._pedir_chave(CHAVE_DO_GEMINI, "gemini"):
            return False
        self._largar_ouvido()
        self.config.escuta = escuta
        self.config.salvar()
        self._ajustar_atencao()
        return True

    def _ajustar_atencao(self) -> None:
        self.atencao.exigir_nome = self.config.chamar_pelo_nome
        self.atencao.segundos = 8 if self.nuvem else 12  # menos conversa alheia indo para fora

    def _trocar_escuta(self, escuta: str) -> None:
        if not self.preparando and self._usar_escuta(escuta):
            self.ligar_microfone()

    def _largar_ouvido(self) -> None:
        self.conversa = False
        self.porteiro.stop()
        if self.ouvido:
            self.ouvido.desligar()
            self.ouvido = None

    def _microfone_do_menu(self) -> None:
        if self.config.escuta == "celular" and self._ha_microfone():
            self.config.escuta = ""  # agora ela quer falar por aqui: escolhe quem transcreve
        self.alternar_microfone()

    def alternar_microfone(self) -> None:
        if self._acordado():
            self.conversa = False
            self.ouvido.desligar()
            self.config.microfone_ligado = False
            self.config.salvar()
            self.avatar.mudar("dormindo")
            self.balao.mostrar("", "Microfone desligado.", 3)
        else:
            self.ligar_microfone()

    def ligar_microfone(self) -> None:
        if self.preparando or (self.ouvido and self.ouvido.vivo):
            return
        ha_microfone = self.config.escuta == "celular" or self._ha_microfone()
        if not self.config.escuta and not self.escolher_escuta(ha_microfone):
            return
        if self.config.escuta == "celular":
            self._ouvir_pelo_celular()
            return
        if not ha_microfone:
            self.avatar.mudar("dormindo")
            self.balao.mostrar("", SEM_MICROFONE, 15)
            return
        if self.nuvem and not ler_chave("gemini") and not self._pedir_chave(CHAVE_DO_GEMINI, "gemini"):
            return
        self.config.microfone_ligado = True
        self.config.salvar()
        if self.ouvido:
            self._voz_pronta(None)
            return
        self.preparando = True
        self.avatar.mudar("pensando")
        self.balao.mostrar("", "Preparando a escuta…")
        threading.Thread(target=self._preparar, daemon=True, name="preparo").start()

    def _ha_microfone(self) -> bool:
        """Antes de perguntar quem transcreve e de baixar 620 MB para nada."""
        from .som import tem_microfone

        return tem_microfone(renovar=not (self.voz and self.voz.falando))

    def _nomes_corrigidos(self) -> list[str]:
        return self.ferramentas.licoes.nomes_corrigidos() if self.ferramentas else []

    def _preparar(self) -> None:
        try:
            from .som import Eco, Ouvido, Transcritor, nome_do_microfone

            self.eco = self.eco or Eco()
            if self.nuvem:
                from .nuvem import TranscritorGemini, nomes_proprios

                modelos.baixar(self.andamento.emit, [modelos.VAD])
                # As anotações só vão junto se já vão para o Google com cada pedido.
                ja_vao = self.config.url == GEMINI[1]
                nomes = nomes_proprios(self.config.pessoal()) if ja_vao else ()
                transcritor = TranscritorGemini(
                    ler_chave("gemini"),
                    nomes,
                    self.gastos.somar,
                    aprendidas=self._nomes_corrigidos if ja_vao else tuple,
                )
                transcritor.conferir()
            else:
                modelos.baixar(self.andamento.emit)
                transcritor = Transcritor()
                self._trazer_a_voz()
            self.ouvido = Ouvido(
                transcritor,
                self.parcial.emit,
                self.final.emit,
                self.nivel_mic.emit,
                lambda: bool(self.voz and self.voz.falando),
                self.calar,
                self.eco,
                lambda: self.andamento.emit(SEM_SOM.format(nome=f" “{n}”" if (n := nome_do_microfone()) else "")),
                lambda erro: self.andamento.emit(f"Não consegui entender a fala: {erro}."),
            )
            self.voz_pronta.emit(None)
        except Exception as erro:
            self.registro.exception("preparo da voz")
            self.voz_pronta.emit(erro)
            return
        if self.config.falar and not self.voz:
            self._baixar_a_voz()

    def _trazer_a_voz(self) -> None:
        from .som import Voz

        self.voz = self.voz or Voz(self.config.voz, self.nivel_voz.emit, self.voz_acabou.emit, self.eco)

    def _baixar_a_voz(self) -> None:
        """A escuta já funciona. A fala chega depois, e até lá a resposta é por escrito."""
        try:
            modelos.baixar(quais=[modelos.FALAR])
            self._trazer_a_voz()
        except Exception:
            self.registro.exception("voz")
            self.andamento.emit("Não consegui baixar a minha voz. Continuo respondendo por escrito.")

    def _voz_pronta(self, erro) -> None:
        self.preparando = False
        if not erro and not self.nuvem:
            try:
                self.ouvido.ligar()
            except Exception as falha:
                self.registro.exception("microfone")
                erro = falha
        if erro:
            outra = self.nuvem and self._esquecer_chave_recusada(erro)
            self.avatar.mudar("dormindo")
            texto = f"Não consegui ligar a escuta: {erro}."
            self.balao.mostrar("", texto + (" Toque em mim para colar outra chave." if outra else ""), 12)
            return
        self._descansar()
        if self.nuvem:
            teclas = f" ou aperte {self.atalho}" if self.atalho else ""
            texto = f"Pronto. Toque em mim{teclas} e fale."
            if self.config.falar and modelos.faltam([modelos.FALAR]):
                texto += " Enquanto a minha voz não chega (123 MB), respondo por escrito."
            self.balao.mostrar("", texto, 10)
            return
        dica = "Diga “Piko” e o pedido." if self.config.chamar_pelo_nome else "Pode falar."
        self.balao.mostrar("", f"Estou ouvindo. {dica}", 6)

    def _nivel(self, nivel: float, estado: str) -> None:
        if self.avatar.estado == estado:
            self.avatar.ouvir_nivel(nivel)

    def _parcial(self, texto: str) -> None:
        if self.balao.perguntando or self.ensinando or self.revisao:
            return
        # Conversa alheia não aparece: só mostra o que é com ele.
        if texto != HA_FALA:
            if self.atencao.filtrar(texto) is None:
                return
            self.atencao.prolongar()  # quem começou a falar dentro do prazo termina a frase
        if self.tour:  # a pergunta continua na tela enquanto a pessoa responde
            self._mostrar_a_resposta_do_tour("" if texto == HA_FALA else texto)
            return
        if not self.escrever.linha.text():
            self.escrever.hide()
        if not self.ocupado:
            self.avatar.mudar("ouvindo")
            self.balao.mostrar(texto, "", 15)

    def _final(self, texto: str, chamou: bool = False) -> None:
        if self.ensinando or self.revisao:
            self._na_aula(texto)
            return
        if self.tour:
            if chamou or self.atencao.aberta or tirar_nome(texto) is not None:
                dito = tirar_nome(texto)
                self.do_tour.append(texto if dito is None else dito)
                self._mostrar_a_resposta_do_tour()
                self.juntar.start(PAUSA_NO_TOUR)
            return
        if self.balao.perguntando:
            decisao = resposta(texto, para_enviar=self._voz_vale == "enviar")
            # Ação perigosa só com clique: a voz pode ser de outra pessoa.
            if decisao is False or (decisao and self._voz_vale != "nada"):
                self.decidir("sim" if decisao else "nao")
            elif decisao is None and (dito := tirar_nome(texto) or (texto if chamou and not self.nuvem else "")):
                self._com_o_cartao_aberto(dito)
            return
        if self.ocupado and normalizar(texto) in PARAR:
            self.interromper()  # “para!” vale sem o nome
            return
        pedido = self.atencao.filtrar(texto, chamou)
        if pedido is None:
            self.relato.ignorou()
            return
        self.levou = getattr(self.ouvido, "levou", 0.0)
        com_ele = chamou or tirar_nome(texto) is not None
        if self.nuvem and pedido:
            com_ele, self.tocou = self.tocou or tirar_nome(texto) is not None, False
            self.atencao.prolongar(0 if self.ocupado else CONTINUACAO)
            if self.ocupado:
                self.ouvido.desligar()
        if self.ocupado:
            if resposta(texto) is False:
                self.interromper()
            elif pedido:
                self._acrescentar(pedido)
            return
        if not pedido:
            self.avatar.mudar("ouvindo")
            self.balao.mostrar("", "Oi! Pode falar.", 5)
            return
        self.pedir(pedido, com_ele)

    def _atalho(self) -> None:
        """O atalho do teclado: a pessoa fala ou escreve, o que for melhor na hora."""
        if self.ensinando:
            self._no_painel("sim") if self.olheiro else self.decidir("sim")
            return
        if self.ocupado:
            self.interromper()
            return
        if self._acordado():
            if not self.nuvem:
                self.atencao.prolongar()
                self.avatar.mudar("ouvindo")
            elif not self.conversa:
                self._chamar()
        self.balao.hide()  # a caixa abre no mesmo lugar
        self.escrever.abrir(self.avatar, self._acordado())

    def _digitou(self) -> None:
        """Começou a escrever: o que se falar na sala agora não é com ele."""
        self.conversa = False
        self._aquecer()
        self.atencao.prolongar(0)
        if self.nuvem:
            self._porta()
        if self.avatar.estado == "ouvindo":
            self.avatar.mudar("repouso")

    # --- pedido e resposta ---

    def pedir(self, pedido: str, com_ele: bool = True, mostrar: str | None = None) -> None:
        """`com_ele` é falso quando ninguém disse o nome: a IA pode decidir que a conversa era outra."""
        if self._ao_decidir:
            self.decidir("ignorou")  # a pessoa pediu outra coisa: a oferta sai da frente
        if com_ele and mostrar is None and self._ordem_da_atividade(pedido):
            return
        if self.ocupado:
            self._acrescentar(pedido)
            return
        if self.voz:
            self.voz.parar()
        self._parar.clear()
        self.ocupado, self.resposta = True, ""
        self.avatar.mudar("pensando")
        self._no_fio("voce", pedido if mostrar is None else mostrar)
        self.balao.mostrar(pedido if mostrar is None else mostrar, "")
        self.vigia.start(50)
        if com_ele and mostrar is None:
            self._nova_etapa(pedido)
        if com_ele:
            self.demora.start(1800)
        self.fila.put((pedido, com_ele))

    def _acrescentar(self, texto: str) -> None:
        """Fala no meio do trabalho corrige o rumo, sem começar de novo. As horas não dependem de quem está ocupado."""
        self._no_fio("voce", texto)
        if dito := self._hora_ou_dia(texto):
            self.relato.avulso(texto, dito)
            self._no_fio("piko", dito)
            self.balao.mostrar(ouvido=texto, texto=dito)
            self._falar(dito)
            return
        self.relato.anotar(f"a pessoa disse no meio: “{texto}”")
        if not self.agente:
            self.balao.mostrar(ouvido=texto, texto="Um instante. Termino este pedido e você repete, por favor.")
            return
        self.agente.acrescentar(texto)
        self._nova_etapa(texto)
        self.balao.mostrar(ouvido=texto, texto="Certo, vou considerar isso.")

    def _com_o_cartao_aberto(self, dito: str) -> None:
        """A pessoa chamou pelo nome e pediu outra coisa. Ficar calado parece defeito."""
        if self._ao_decidir:  # era só uma oferta: o pedido vale mais
            self.pedir(dito)
            return
        if fala := self._hora_ou_dia(dito):
            self.relato.avulso(dito, fala)
        else:
            self.relato.anotar(f"a pessoa disse com o cartão aberto: “{dito}”")
            fala = "Primeiro responda este cartão, por favor: sim ou não?"
        self.balao.lembrar(fala)
        self._falar(fala)

    def _trabalhar(self) -> None:
        while True:
            pedido, com_ele = self.fila.get()
            inicio, chamadas, gasto = time.monotonic(), self.gastos.chamadas(), self.gastos.gasto()
            ouvir, self.levou = self.levou, 0.0
            self.relato.comecar(pedido, com_ele, ouvir)
            como = ""
            try:
                dito, como = self._atender(pedido, com_ele)
                self.respondeu.emit(dito)
                custou = dolar(self.gastos.gasto() - gasto, 3)
                self.registro.info("pedido atendido em %.1f s, %s", time.monotonic() - inicio, custou)
            except (RuntimeError, ErroMao) as erro:  # já vem explicado: o caminho no código não ajudaria ninguém
                dito = explicar(erro)
                self.registro.warning("pedido: %s", registro.sem_chave(dito))
                self.falhou.emit(dito)
            except Exception as erro:
                dito = explicar(erro)
                self.registro.exception("pedido")
                self.falhou.emit(dito)
            calado = dito.strip() == NADA
            if (calado or como == "conversa") and not com_ele:
                self.relato.largar()  # era outra conversa na sala
            else:
                gasto = max(0.0, self.gastos.gasto() - gasto)
                vezes = max(0, self.gastos.chamadas() - chamadas)
                self.relato.terminar("" if calado else dito, como, vezes, gasto)

    def _atender(self, pedido: str, com_ele: bool) -> tuple[str, str]:
        """(a resposta, por onde o pedido foi). O que dá para fazer sem a IA vem antes: é na hora e não custa."""
        if (eco := so_concorda(pedido)) is not None and not pergunta(self.resposta_anterior):
            return self._dizer(eco) if eco and com_ele else "", "conversa"
        if com_ele and (dito := self._continuar(pedido)):
            return dito, "como ensinado, sem IA"
        if com_ele and (aula := aula_pedida(pedido)) and (dito := self._aula(*aula, pedido)):
            return dito, "aula"
        if com_ele and (apelido := apelido_dito(pedido)):
            return self._apelidar(*apelido), "apelido"
        self.ultimo_pedido = pedido
        if rapido := interpretar(pedido):
            return self._na_hora(*rapido), "sem IA"
        if com_ele and (licao := self._ensinada(pedido)) and not licao.muda:
            return self._repetir(pedido, licao), "como ensinado, sem IA"
        nomes = programa_pedido(pedido) if com_ele else ()
        for nome in nomes:
            if dito := self._abrir_ensinado(pedido, nome):
                return dito, "como ensinado, sem IA"
        if com_ele and (alvo := alvo_na_tela(pedido)) and (dito := self._no_alvo(pedido, *alvo)):
            return dito, "botão na tela"
        for nome in nomes:
            if len(atalhos.achar(nome, exato=True, loja=False)) == 1:
                return self._na_hora("abrir", nome), "sem IA"
        self.gastos.pedido()
        agente = self._agente()
        if self.ferramentas:
            self.ferramentas.parada = None  # daqui em diante, “continua” é com a IA
        self.relato.com(agente.modelo)
        fala = pedido if com_ele else f"{pedido}\n{SEM_NOME}"
        try:
            try:
                dito = agente.conversar(fala)
            except RuntimeError as erro:
                if not self._seguir_sem_o_gemini(erro):
                    raise
                agente = self._agente()
                dito = agente.conversar(fala)
        finally:  # se não deu certo, também é preciso saber com quem foi
            self.relato.com(getattr(agente, "quem", agente.modelo))
        if self.config.modelo == JUNTOS and not getattr(agente, "pagas", 0):
            self.gastos.de_graca()
        return dito, getattr(agente, "quem", agente.modelo)

    def _cabe_no_limite(self) -> bool:
        """Passou do limite do dia, só continua com o sim da pessoa. Vale também no meio de um pedido comprido."""
        limite = self.config.limite_diario
        de_graca = self.config.url and self._conta() != "gemini"  # ou cobrado por alguém cujo preço o Piko não conhece
        if de_graca or self.gastos.cabe(limite):
            return True
        detalhes = [("Gasto", self.gastos.hoje()), ("Se continuar", f"pergunto de novo depois de mais {dolar(limite)}")]
        if not self.autorizar("Passei do limite de gasto de hoje. Continuo?", detalhes):
            return False
        self.gastos.liberar()
        return True

    # --- ensinar: a thread do agente espera a pessoa mostrar ---

    def _aula(self, tipo: str, nome: str, pedido: str) -> str:
        """“Vou te ensinar a…”, “deixa eu te mostrar onde fica…” ou só “errou”. Vazio: a IA responde."""
        f = self._ferramentas()
        refazer = ""
        if tipo == "errou":
            if pergunta(self.resposta_anterior) or not self.ultimo_pedido:
                return ""  # era resposta a uma pergunta dele, ou não há o que corrigir
            if f.ultimo_alvo:
                tipo, (refazer, nome) = "onde", f.ultimo_alvo
            else:
                tipo, nome = "como", self.ultimo_pedido
        if not nome:
            nome = self.ultimo_pedido if tipo == "como" and "ver" in pedido else ""
        if not nome:
            falta = "onde fica o botão de dar baixa" if tipo == "onde" else "a dar baixa no boleto"
            verbo = "te mostrar" if tipo == "onde" else "te ensinar"
            return self._dizer(f"Quero aprender! Diga o nome, assim: “vou {verbo} {falta}”.")
        f.novo_pedido(pedido)
        if tipo == "como":
            licao = f.ensinar_como(nome)
            if not licao:
                return self._dizer("Tudo bem, não guardei nada.")
            return self._dizer(f"Aprendi! Da próxima vez, é só pedir: {licao.nome}.")
        licao = f.ensinar_onde(nome)
        if not licao:
            return self._dizer("Tudo bem. Se quiser mostrar depois, é só falar.")
        dito = f"Aprendi: {licao.descrever()}."
        if refazer == "clicar" and (feito := f.no_alvo(pedido, "clicar", normalizar(nome), None)):
            dito = f"Aprendi. {feito}"
        return self._dizer(dito)

    def _ensinada(self, pedido: str):
        """A tarefa que ela pediu, com as mesmas palavras ou com outras. Com outras, ele pergunta uma vez e aprende."""
        f = self._ferramentas()
        if licao := f.licoes.igual(pedido):
            return licao
        if any(f.licoes.aberto_como(nome) for nome in programa_pedido(pedido)):
            return None  # “abre o Saibweb” é só abrir, e não a tarefa que começa por ele
        if f.licoes.tarefas(pedido) or not (licao := f.licoes.talvez(pedido)):
            return None
        f.novo_pedido(pedido)
        return f.confirmar_tarefa(licao, pedido)

    def _abrir_ensinado(self, pedido: str, nome: str) -> str:
        """“Abre o Saibweb”, depois de uma aula em que ela o abriu."""
        f = self._ferramentas()
        if not (passo := f.licoes.aberto_como(nome)):
            return ""
        f.novo_pedido(pedido)
        try:
            f.abrir_ensinado(passo)
        except (NaoDeu, ErroMao, PessoaNoComando) as erro:
            return self._dizer(f"Não consegui abrir: {erro}.")
        return self._dizer(f"Abri {passo.alvo}.")

    def _apelidar(self, apelido: str, nome: str) -> str:
        """“Quando eu falar base de vendas, é o relatório do Saibweb.” Fica nas anotações, onde dá para apagar."""
        self._guardar_nota(f"“{apelido}” é o mesmo que “{nome}”")
        if self.agente:
            self.agente.recomecar()  # as anotações só vão no começo da conversa
        return self._dizer(f"Anotado: quando você falar {apelido}, é {nome}.")

    def _repetir(self, pedido: str, licao) -> str:
        """Uma tarefa ensinada em que nada muda: o programa faz sozinho, sem a IA."""
        f = self._ferramentas()
        f.novo_pedido(pedido)
        return self._ate_o_fim(lambda: f.repetir(licao, {}))

    def _continuar(self, pedido: str) -> str:
        """“Continua”, depois que uma tarefa ensinada parou no meio. Vazio se não for isso."""
        f = self.ferramentas
        if not f or not f.parada or not (como := continua_dito(pedido)):
            return ""
        f.novo_pedido(pedido)
        return self._ate_o_fim(lambda: f.continuar(pula=como == "proximo"))

    def _ate_o_fim(self, fazer: Callable[[], object]) -> str:
        try:
            fazer()
        except PessoaNoComando:
            return self._dizer("Parei porque outra janela veio para a frente. Quando quiser, diga “continua”.")
        except (NaoDeu, ErroMao) as erro:
            porque = str(erro).split(". Resolva esse passo")[0].rstrip(".")
            return self._dizer(f"{porque[:1].upper()}{porque[1:]}. {COMO_SEGUIR}")
        return self._dizer("Pronto, fiz como você me ensinou.")

    def mostrar_lugar(self, fala: str, alvos: list) -> tuple[float, float] | None:
        self._ponto = None
        self._decidiu.clear()
        self.pede_lugar.emit(fala, alvos)
        self._falar(fala)
        self._esperar_a_pessoa()
        return self._ponto

    def _abrir_mira(self, fala: str, alvos: list) -> None:
        self._ao_decidir = None
        self.avatar.mudar("ouvindo")
        self.balao.mostrar("", fala)
        self.quadro.abrir_mira(alvos, lambda x, y: self._mostrou((x, y)), lambda: self._mostrou(None))

    def _mostrou(self, ponto: tuple[float, float] | None) -> None:
        self.quadro.fechar_mira()
        self._ponto = ponto
        self.avatar.mudar("pensando")
        self._decidiu.set()

    def _esperar_a_pessoa(self, prazo: float = 0) -> bool:
        """Falso se passaram tantos segundos sem resposta. Zero: espera o quanto for."""
        desde = time.monotonic()
        while not self._decidiu.wait(0.1):
            venceu = bool(prazo) and time.monotonic() - desde > prazo
            if venceu or self._parar.is_set():
                self._sim = False
                self.fecha_pergunta.emit()
                return not venceu
        return True

    def _fechar_pergunta(self) -> None:
        self.quadro.fechar_mira()
        self.balao.fechar_pergunta()
        if self.painel.modo in ("ensinando", "conferindo"):
            self._fechar_painel()

    def _mostrar_andamento(self, texto: str) -> None:
        """Repetindo uma lição, a lista já diz em que passo ele está."""
        if not (self.painel.modo == "repetindo" and texto.startswith("Passo ")):
            self.balao.mostrar(ouvido="", texto=texto)

    def _no_alvo(self, pedido: str, acao: str, nome: str) -> str:
        """“Onde eu clico?” e “clica em…”: acha o botão sem a IA grande. Vazio quando não dá para ter certeza."""
        decidir, conta, chave = None, self._conta(), ler_chave(self._conta())
        gratis = ler_chave("nvidia") if "nvidia" == conta or self.config.modelo == JUNTOS else ""
        qual = RESERVA if self.lotacao.cheia else NVIDIA[0]
        if gratis and not (self.lotacao.cheia and self.config.modelo == JUNTOS and not self.sem_gemini_ate):
            if acao == "apontar":  # clicar pelo sentido pede certeza, e a NVIDIA não diz a dela

                def decidir(pergunta, opcoes):
                    try:
                        return escolher_de_graca(gratis, pedido, pergunta, opcoes, qual)
                    except (Ocupado, Demorou) as erro:
                        if qual == NVIDIA[0]:  # a IA, que vem em seguida, já não espera por ele de novo
                            self.lotacao.emperrou(getattr(erro, "espera", 0))
                        raise
        elif conta == "gemini" and self.config.modelo in FILAS:
            decidir = lambda pergunta, opcoes: escolher(chave, pedido, pergunta, opcoes, self.gastos.somar)  # noqa: E731
        dito = self._ferramentas().no_alvo(pedido, acao, nome, decidir)
        return self._dizer(dito) if dito else ""

    @staticmethod
    def _hora_ou_dia(pedido: str) -> str:
        """A resposta, quando o pedido inteiro é saber as horas ou o dia."""
        acao, agora = (interpretar(pedido) or ("", ""))[0], dt.datetime.now()
        dias = "segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo".split()
        if acao == "hora":
            return f"São {agora.hour} horas e {agora.minute} minutos."
        return f"Hoje é {dias[agora.weekday()]}, {agora.day} de {MESES[agora.month - 1]}." if acao == "data" else ""

    def _na_hora(self, acao: str, valor: str) -> str:
        """Comando simples, sem IA. O que age na tela passa pelas mesmas regras."""
        agora = dt.datetime.now()
        if acao in ("hora", "data"):
            return self._dizer(self._hora_ou_dia({"hora": "que horas são", "data": "que dia é hoje"}[acao]))
        if acao == "som":
            som(valor)
            return ""
        if acao in ("dormir", "tour", "contar"):
            self.faz_na_janela.emit(acao)
            return ""
        if acao == "limpar":
            self.quadro.limpar()
            return ""
        f = self._ferramentas()
        f.novo_pedido(valor)
        if acao == "lembrar":
            minutos, recado = valor.split("|", 1)
            hora = (agora + dt.timedelta(minutes=int(minutos))).isoformat(timespec="seconds")
            f.usar("me_avisar", {"recado": recado or "Deu a hora que você pediu.", "hora": hora})
            return self._dizer(f"Combinado, às {hora[11:16]} eu aviso.")
        if acao == "avisos":
            volta = json.loads(f.usar("avisos_combinados", {"cancelar": valor})[0])
            if valor:
                return self._dizer("Cancelei os avisos." if volta["cancelados"] else "Não há aviso combinado.")
            return self._dizer("; ".join(volta["avisos"].values()) or "Não há aviso combinado.")
        if acao == "arrumacao":
            texto, erro = f.usar("organizar_arquivos", {"mudancas": [], "desfazer": True})
            if not erro:
                volta = json.loads(texto)
                resto = f" {len(volta['problemas'])} não deram." if volta["problemas"] else ""
                return self._dizer(f"Pronto, voltei {volta['voltaram']} arquivos para o lugar.{resto}")
        elif acao == "abrir":
            texto, erro = f.usar("abrir_programa", {"nome": valor})
        elif acao == "pasta":
            texto, erro = f.usar("procurar_arquivos", {"onde": valor, "palavras": "", "tipo": "qualquer", "desde": ""})
            if not erro:
                codigo = json.loads(texto)["codigo_da_pasta"]
                texto, erro = f.usar("abrir_arquivo", {"arquivo": codigo, "como": "abrir"})
        else:
            janelas = f.situacao()["janelas"]
            alvo = next((j["id"] for j in janelas if j["em_uso"]), None)
            if not alvo:
                return self._dizer("Não sei em qual janela. Clique nela e peça de novo.")
            if acao == "rolar":
                f.usar("ler_tela", {"janela": alvo, "procurar": "\0"})
                texto, erro = f.usar("rolar", {"janela": alvo, "direcao": valor, "quanto": "pagina"})
            elif acao == "janela":
                texto, erro = f.usar("organizar_janela", {"janela": alvo, "acao": valor})
            else:
                texto, erro = f.usar("apertar_teclas", {"janela": alvo, "teclas": valor})
        if erro:
            return self._dizer(f"Não deu: {json.loads(texto)['erro']}.")
        return self._dizer("Abri.") if acao in ("abrir", "pasta") else ""

    def _na_janela(self, acao: str) -> None:
        if acao == "tour":
            self.apresentar()
        elif acao == "contar":
            QTimer.singleShot(50, self, self.comecar_tour)  # depois que este pedido acabar
        elif self._acordado():
            self.alternar_microfone()

    def _dizer(self, texto: str) -> str:
        self.pedaco.emit(texto)
        self._falar(texto)
        return texto

    def _falar(self, frase: str) -> None:
        if self.voz and self.config.falar and frase.strip() != NADA:
            self.voz.falar(frase)

    def _avisar_demora(self) -> None:
        """Silêncio longo parece defeito. Uma palavrinha mostra que ele ouviu."""
        if self.ocupado and not self.resposta and not self.balao.perguntando:
            self._falar(random.choice(ENQUANTO_ISSO))

    def _passo(self, nome: str) -> None:
        if self.conector:
            self.palco.entrar()
            self._aparecer(True)
            self.avatar.mudar("pensando")
            self.vigia.start(50)
        if not self.resposta:
            self.balao.mostrar(texto=PASSOS.get(nome, "Trabalhando…"))

    def _pedaco(self, texto: str) -> None:
        self.resposta += texto
        if NADA.startswith(self.resposta.strip()[: len(NADA)]):
            return  # ainda pode ser o silêncio combinado
        self.balao.mostrar(texto=self.resposta.strip())
        if self.voz and self.config.falar:
            self.avatar.mudar("falando")

    def _desistiu_do_nome(self) -> None:
        """A caixa fechou sem texto. Com texto, quem limpa é `_escreveu_nome`, que vem logo depois de ela fechar."""
        self.nomeando = None

    def _acabou(self) -> None:
        self.ocupado = False
        self.demora.stop()
        if self.troca:  # sem avisar: a resposta deste pedido ainda está na tela
            self._trocar_ja(*self.troca)

    def _respondeu(self, texto: str) -> None:
        self._acabou()
        self._acabou_a_licao()
        self._acabou_a_etapa()
        self.resposta_anterior = texto.strip()
        if texto.strip() == NADA and self.fio:
            self.fio.pop()  # não era com ele: a conversa da sala não vai para o celular
        else:
            self._no_fio("piko", "Parei." if self._parar.is_set() else texto.strip() or "Pronto.")
        self.atencao.prolongar()
        if self._parar.is_set():
            self.balao.mostrar("", "Parei.", 4)
        elif texto.strip() in ("", NADA) and not self.conector:
            self.balao.hide()
        if not (self.voz and self.voz.falando):
            self._descansar()
        if texto.strip() == NADA:
            self.atencao.prolongar(0)  # era conversa de outra pessoa: volta a exigir o nome
        if pergunta(texto) and not self.conector and not self._parar.is_set():
            self._abrir_caixa("Responda aqui, ou fale" if self._acordado() else "Responda aqui e aperte Enter")
            self.balao.some.start(90_000)  # uma pergunta espera a pessoa
        # Com o Gemini ouvindo, só uma pergunta reabre o microfone. Senão, cada resposta mandaria a sala para fora.
        self.conversa = self.conversa and pergunta(texto)

    def _falhou(self, texto: str) -> None:
        self._acabou()
        self._acabou_a_licao(texto)
        self._acabou_a_etapa(falhou=True)
        self.conversa = False
        self._no_fio("piko", texto)
        self._descansar()
        self.balao.mostrar(texto=texto, segundos=15)

    def _descansar(self) -> None:
        if self.ocupado:
            self.avatar.mudar("pensando")
            return
        self.vigia.stop()
        if self.tour or self.balao.perguntando:  # a voz acabou de ler a pergunta: ela continua na tela
            self.avatar.mudar("ouvindo")
            return
        self.avatar.mudar("repouso" if self._ao_alcance() else "dormindo")
        self.atencao.prolongar()
        self.balao.some.start(90_000 if self.escrever.isVisible() else 9000)

    def _vigiar(self) -> None:
        if self.dois_esc.olhar() and not self.ensinando:  # ensinando, o Esc pode ser parte da tarefa
            self.interromper()
        self._contar_a_espera()

    def _contar_a_espera(self) -> None:
        """Um minuto calado parece defeito. A tela diz quem está demorando, há quanto tempo e como desistir."""
        desde = self.relato.desde
        segundos = int(time.monotonic() - desde) if desde else 0
        if segundos == self.contados or self.balao.perguntando or self._parar.is_set():
            return
        if segundos >= DEMOROU:
            demora = f"{self._quem_pensa()} está demorando: {segundos} s. Para desistir, toque em mim."
            self.balao.mostrar(texto=demora)
        elif self.contados >= DEMOROU:
            self.balao.mostrar(texto=self.resposta.strip() or "Trabalhando…")
        self.contados = segundos

    def calar(self) -> None:
        """A pessoa começou a falar por cima: ele se cala, mas continua o trabalho."""
        if self.voz:
            self.voz.parar()

    def interromper(self) -> None:
        """Para de falar e abandona o que ainda não fez."""
        self._parar.set()
        self.relato.anotar("a pessoa mandou parar")
        self.interrompido_em = time.monotonic()
        if self.agente:
            self.agente.cancelar()
        self.calar()
        if self.ocupado:
            self.balao.mostrar(texto="Parando…")

    def _vidro(self, sim: bool) -> None:
        """O programa ainda não viu o botão do mouse subir quando o clique já foi. Se nessa hora o mascote volta a tapar
        o Salvar, é como se a pessoa tivesse soltado fora dele, e nada é salvo. Por isso ele espera um pouco."""
        if not sim:
            self.volta.start()
            return
        self.volta.stop()
        for janela in (self.avatar, self.balao, self.painel):
            atravessar(janela, True)

    def _segurar_o_mouse(self) -> None:
        self.volta.stop()
        for janela in (self.avatar, self.balao, self.painel):
            atravessar(janela, False)

    # --- conversa por escrito, no balão ---

    def _enviou(self, texto: str) -> None:
        if self.nomeando is not None:
            self._escreveu_nome(texto)
        elif self.tour:
            self._esquecer_pedacos()  # escreveu: vale o que está escrito
            self._responder_tour(texto)
        else:
            self.pedir(tirar_nome(texto) or texto)

    def _abrir_caixa(self, exemplo: str = "", focar: bool = False) -> None:
        """A caixa de resposta, entre o mascote e o balão."""
        self.escrever.abrir(self.avatar, self._acordado(), exemplo, focar)
        self.balao.folga = self.escrever.height() + 6
        self.balao.acompanhar()

    def _sem_pergunta(self) -> None:
        """O balão saiu: a caixa de resposta vazia sai junto. A que a pessoa abriu para pedir algo continua."""
        if self.balao.folga and not self.escrever.linha.text():
            self.escrever.hide()

    def _sem_caixa(self) -> None:
        self.painel.folga = 0
        if self.painel.isVisible():
            self.painel.acompanhar()
        QTimer.singleShot(0, self, self._desistiu_do_nome)
        self.balao.folga = 0
        if self.balao.isVisible():
            self.balao.acompanhar()

    def comecar_tour(self) -> None:
        """“Me conta o seu dia”: a pessoa se apresenta, por escrito ou por voz."""
        if self.ocupado or self.balao.perguntando:
            return
        self.tour = Tour(Rotina.de(self.config.rotina))
        self._perguntar_do_tour(
            "Vamos lá! São quatro perguntas rápidas. “Volta” corrige a anterior, e “depois” para.\n\n"
        )

    def _perguntar_do_tour(self, antes: str = "") -> None:
        pergunta, exemplo = self.tour.pergunta
        self.avatar.mudar("ouvindo")
        self.balao.mostrar(self.tour.quanto, antes + pergunta)
        self._falar(pergunta)
        self.atencao.prolongar(60)
        self._abrir_caixa(f"Ex.: {exemplo}", focar=True)

    def _mostrar_a_resposta_do_tour(self, falando: str = "") -> None:
        """O que ele já ouviu, com a pergunta ainda na tela. Se a pessoa voltou a falar, a espera recomeça."""
        self.atencao.prolongar(60)
        self.avatar.mudar("ouvindo")
        self.balao.mostrar(ouvido=" ".join([*self.do_tour, falando]).strip() or self.tour.quanto)
        if self.juntar.isActive():
            self.juntar.start(PAUSA_NO_TOUR)

    def _esquecer_pedacos(self) -> None:
        self.juntar.stop()
        self.do_tour = []

    def _fechar_resposta_do_tour(self) -> None:
        """Passou um tempo sem fala: os pedaços viram uma resposta só."""
        if self.tour and self.ouvido and self.ouvido.em_fala:
            self.juntar.start(PAUSA_NO_TOUR)
            return
        dito = " ".join(self.do_tour)
        self._esquecer_pedacos()
        if self.tour and dito:
            self._responder_tour(dito)

    def _responder_tour(self, texto: str) -> None:
        limpo = normalizar(texto)
        if limpo in LARGA_ISSO | {"depois", "parar", "para", "agora nao"}:
            self._acabar_tour("Tudo bem, guardei o que você já contou. É só me chamar para continuar.")
            return
        if VOLTA.fullmatch(limpo):
            apagou = self.tour.voltar()
            self.config.rotina = asdict(self.tour.rotina)
            self.config.salvar()
            self._perguntar_do_tour("Apaguei a última resposta.\n\n" if apagou else "Esta é a primeira pergunta.\n\n")
            return
        self.tour.responder(texto)
        self.config.rotina = asdict(self.tour.rotina)  # guarda a cada resposta: se parar no meio, nada se perde
        self.config.salvar()
        if not self.tour.acabou:
            self._perguntar_do_tour()
            return
        rotina = self.tour.rotina
        self._acabar_tour("")
        if self.agente:
            self.agente.recomecar()  # a próxima conversa já começa sabendo
        if not rotina.tarefas:
            self.balao.mostrar("", "Obrigado! Agora eu te conheço melhor.", 8)
            return
        nome = rotina.tarefas[0]["nome"]
        linhas = [("", t["nome"]) for t in rotina.tarefas[:5]]
        titulo = f"Obrigado! Quer me ensinar “{nome}” agora? Você faz uma vez, e eu aprendo."
        self.oferecer(titulo, linhas if len(linhas) > 1 else [], ("Depois", "Faz pra eu ver"), self._depois_do_tour)

    def _depois_do_tour(self, resposta: str) -> None:
        if resposta == "sim":
            self.pedir(f"vou te ensinar a {Rotina.de(self.config.rotina).tarefas[0]['nome']}")
        elif not self.config.observar:
            self.oferecer_observar(self._o_que_falta)
        else:
            self._o_que_falta()

    def _o_que_falta(self) -> None:
        """A IA lê o que a pessoa contou e pergunta, no balão, o que ainda não deu para entender."""
        if self.cliente or ler_chave(self._conta() if self.config.url else "anthropic"):
            self.pedir(O_QUE_FALTA, mostrar="Lendo o que você me contou…")

    def _convidar_para_o_tour(self) -> None:
        if self.config.convidado or self.config.rotina or self.ocupado or self.balao.perguntando or self.ensinando:
            return
        self.config.convidado = True
        self.config.salvar()
        convite = "Quer me contar o seu dia? São quatro perguntas rápidas, e eu fico bem mais útil."
        self.oferecer(convite, [], ("Depois", "Vamos"), lambda r: self.comecar_tour() if r == "sim" else None)

    # --- oferecer ajuda, se a pessoa deixar ---

    def oferecer_observar(self, depois: Callable[[], None] = lambda: None) -> None:
        detalhes = [
            ("O que vejo", "em que botões, menus e janelas você clica"),
            ("Não vejo", "o que você digita, senhas e bancos"),
            ("Onde fica", "só na memória deste computador. Nada vai para a IA"),
        ]

        def respondeu(resposta: str) -> None:
            if resposta == "sim":
                self._observar(True)
            depois()

        titulo = "Posso observar, para perceber o que você repete e oferecer ajuda?"
        self.oferecer(titulo, detalhes, ("Agora não", "Pode"), respondeu)

    def _observar(self, sim: bool) -> None:
        self.config.observar = sim
        self.config.salvar()
        if not sim:
            if self.observador:
                self.observador.desligar()
                self.observador.repeticoes.esquecer()
        elif not self.conector:
            if not self.observador:
                f = self._ferramentas()
                self.observador = Observador(
                    self.mao,
                    lambda j: not f._nossa(j) and f._pode_olhar(j),
                    f.licoes,
                    lambda: Rotina.de(self.config.rotina).tarefas,
                    self.sugestao.emit,
                    lambda: self.ocupado,
                    BomSenso(dict(self.config.recusadas)),
                )
            self.observador.ligar()
        extra = " Estou observando os cliques para oferecer ajuda." if sim else ""
        self.avatar.setToolTip(f"Toque para ligar ou desligar o microfone. Botão direito abre o menu.{extra}")

    def _trocar_observar(self) -> None:
        if self.config.observar:
            self._observar(False)
            self.balao.mostrar("", "Parei de observar e esqueci o que tinha visto.", 6)
        else:
            self.oferecer_observar()

    def _sugerir(self, s: Sugestao, tentativas: int = 15) -> None:
        """Espera a pessoa parar um instante. Se ela estiver no meio de algo com ele, desiste."""
        if self.ocupado or self.balao.perguntando or self.ensinando or self.tour or self.escrever.isVisible():
            return
        if parada_ha() < 1.5:
            if tentativas:
                QTimer.singleShot(1500, self, lambda: self._sugerir(s, tentativas - 1))
            return
        if s.tipo == "sei_fazer":
            self.balao.mostrar("", s.texto, 10)
            return

        def respondeu(resposta: str) -> None:
            if resposta == "nao":
                self.observador.senso.recusou(s)
                self.config.recusadas = dict(self.observador.senso.recusadas)
                self.config.salvar()
            elif resposta == "sim":
                nome = s.nome or pedir_texto("Como você chama essa tarefa? Por exemplo: dar baixa no boleto.")
                if nome:
                    self.pedir(f"vou te ensinar a {nome}")

        passos = [(f"{i}.", nome) for i, nome in enumerate(s.passos, 1)]
        self.oferecer(s.texto, passos, ("Agora não", "Faz pra eu ver" if s.nome else "Quero ensinar"), respondeu)
        oferta = self._ao_decidir
        # Ignorou? O cartão sai sozinho, sem contar como recusa.
        QTimer.singleShot(40_000, self, lambda: self._ao_decidir is oferta and self.decidir("ignorou"))

    def _acabar_tour(self, recado: str) -> None:
        self.tour = None
        self._esquecer_pedacos()
        self.escrever.linha.clear()
        self.escrever.hide()
        self.atencao.prolongar(0)
        self._descansar()
        if recado:
            self.balao.mostrar("", recado, 8)

    # --- autorização: a thread do agente espera a pessoa decidir ---

    def autorizar(self, titulo: str, detalhes: list[tuple[str, str]], sempre: str = "") -> bool | str:
        """Devolve False, True ou "sempre", quando a pessoa libera o programa de uma vez."""
        if self._parar.is_set():
            return False
        self._decidiu.clear()
        self._sim, self.cartao_aberto = False, titulo
        self.pergunta.emit(titulo, list(detalhes), NOMES.get(sempre, sempre))
        respondeu = self._esperar_a_pessoa(CARTAO_NO_CLAUDE if self.conector else 0)
        self.cartao_aberto = ""
        self.registro.info("cartão: %s", self._sim or ("não" if respondeu else "sem resposta"))
        self.relato.cartao(titulo, self._sim)
        if not respondeu:
            minutos = CARTAO_NO_CLAUDE // 60
            raise NaoDeu(f"ninguém respondeu o cartão em {minutos} minutos. Fechei sem fazer nada. Avise a pessoa")
        return self._sim

    def _perguntar(self, titulo: str, detalhes: list, sempre: str) -> None:
        self._segurar_o_mouse()  # o clique dela no cartão não pode passar para o programa de trás
        self._ao_decidir = None  # este cartão é de quem está trabalhando: a oferta fica para depois
        palavras = set(normalizar(titulo).split())
        if palavras & (set(PERIGOSOS) - {"enviar"} | {"terminal", "comprar", "site", "executar"}):
            self._voz_vale, dica = "nada", "Só com clique"
        elif "enviar" in palavras:
            self._voz_vale, dica = "enviar", "Clique, ou diga “pode enviar”"
        else:
            self._voz_vale, dica = "sim", "Clique, ou diga “sim”"
        self.avatar.mudar("ouvindo")
        if self.nuvem:
            self.atencao.prolongar()  # abre o microfone para o “sim”
        por_voz = self.ouvido and (self.ouvido.vivo or self.conversa)
        self.balao.perguntar(titulo, detalhes, sempre, dica if por_voz else "")

    def oferecer(self, titulo: str, detalhes: list, botoes: tuple[str, str], fazer: Callable[[str], None]) -> None:
        """Um cartão que não segura ninguém: `fazer` recebe sim, nao ou sempre quando a pessoa clicar."""
        self._segurar_o_mouse()
        self._ao_decidir, self._voz_vale = fazer, "nada"
        self.avatar.mudar("ouvindo")
        self.balao.perguntar(titulo, detalhes, "", "", botoes)

    def decidir(self, resposta: str) -> None:
        if fazer := self._ao_decidir:
            self._ao_decidir = None
            self.balao.fechar_pergunta()
            self._descansar()
            if resposta != "ignorou":
                fazer(resposta)
            return
        self._sim = {"sim": True, "sempre": "sempre"}.get(resposta, False)
        if self.nuvem:
            self.atencao.prolongar(0)
        self.balao.fechar_pergunta()
        if self.painel.modo == "conferindo":
            self._fechar_painel()
        self.avatar.mudar("pensando")
        self._decidiu.set()

    def escolher_arquivo(self) -> str:
        self._decidiu.clear()
        self.pede_arquivo.emit()
        self._decidiu.wait()
        return self._arquivo

    def _escolher(self) -> None:
        filtro = "Planilhas (*.xlsx *.xlsm *.csv)"
        self._arquivo, _ = QFileDialog.getOpenFileName(self.avatar, "Escolha a planilha", "", filtro)
        self._decidiu.set()

    # --- demonstração, sem IA e sem mexer em nada ---

    def apresentar(self) -> None:
        g = QGuiApplication.primaryScreen().geometry()
        dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        ponto = lambda fx, fy: (g.x() + g.width() * dpr * fx, g.y() + g.height() * dpr * fy)  # noqa: E731
        meio, canto = ponto(0.5, 0.42), ponto(0.72, 0.62)
        cenas = (
            (0, "Oi! Eu sou o Piko. Fale comigo ou escreva, e eu uso os programas com você.", None),
            (
                5200,
                "Eu mostro onde fica cada coisa.",
                [
                    {"tipo": "circulo", "pontos": [*meio, 60], "cor": "verde", "texto": "", "mascote": True},
                    {"tipo": "texto", "pontos": [meio[0] + 80, meio[1] - 16], "cor": "branco", "texto": "É aqui!"},
                ],
            ),
            (
                9800,
                "Posso desenhar na tela para explicar.",
                [
                    {"tipo": "seta", "pontos": [*meio, *canto], "cor": "roxo", "texto": ""},
                    {"tipo": "caixa", "pontos": [canto[0], canto[1], 180, 80], "cor": "amarelo", "texto": ""},
                ],
            ),
            (14200, "E antes de salvar, enviar ou apagar, eu sempre pergunto.", None),
        )
        for quando, fala, formas in cenas:

            def cena(fala=fala, formas=formas) -> None:
                self.avatar.mudar("falando")
                self.avatar.ouvir_nivel(0.4)
                self.balao.mostrar("", fala, 5)
                self._falar(fala)
                if formas:
                    self.quadro.mostrar(formas, 4.2)

            QTimer.singleShot(quando, self, cena)
        QTimer.singleShot(18500, self, self._descansar)

    # --- menu ---

    def _menu(self) -> QMenu:
        menu = QMenu()

        def item(destino: QMenu, nome: str, acao, marcado: bool | None = None) -> None:
            novo = QAction(nome, destino)
            if marcado is not None:
                novo.setCheckable(True)
                novo.setChecked(marcado)
            novo.triggered.connect(lambda _=False: acao())
            destino.addAction(novo)

        item(menu, f"Escrever um pedido\t{self.atalho}", lambda: self.escrever.abrir(self.avatar))
        item(menu, "Microfone", self._microfone_do_menu, self._acordado())
        item(menu, "Falar pelo celular…", self.abrir_celular, bool(self.celular))
        item(menu, "Demonstração", self.apresentar)
        ensinar = menu.addMenu("Me ensinar")
        item(ensinar, "Contar o meu dia…", self.comecar_tour)
        item(ensinar, "Faz pra eu ver…", lambda: self._ensinar_pelo_menu("como"))
        item(ensinar, "Mostrar onde fica…", lambda: self._ensinar_pelo_menu("onde"))
        item(ensinar, "O que eu já aprendi…", self.abrir_ajustes)
        if self.ferramentas and self.ferramentas.avisos.lista:
            combinados = menu.addMenu("Avisos combinados")
            for a in self.ferramentas.avisos.lista:
                item(combinados, f"Cancelar: {a.descrever()[:70]}", lambda x=a.codigo: self.ferramentas.avisos.tirar(x))
        menu.addSeparator()
        if self.conector:
            menu.addAction("Quem responde aqui é o Claude, com o seu plano").setEnabled(False)
        m = menu.addMenu("Modelo")
        m.addAction("Quem responde quando você fala com o mascote").setEnabled(False)
        for nome, modelo in MODELOS.items():
            ativo = self.config.modelo == modelo and not self.config.url
            item(m, nome, lambda x=modelo: self._escolher_claude(x), ativo)
        juntos = self.config.url == GEMINI[1] and self.config.modelo == JUNTOS
        item(m, "NVIDIA e Gemini juntos, para gastar menos", self.usar_juntos, juntos)
        for nome, modelo in (("Gemini, econômico", AUTOMATICO), ("Gemini, mais capaz e mais caro", CAPAZ)):
            ativo = self.config.url == GEMINI[1] and self.config.modelo == modelo
            item(m, nome, lambda x=modelo: self.usar_gemini(x), ativo)
        item(m, "NVIDIA, grátis para testar", self.usar_nvidia, self.config.url == NVIDIA[1])
        item(m, "Outro: Ollama…", self.pedir_outro_modelo, bool(self.config.url) and self._conta() == "outro")
        m.addSeparator()
        item(m, "Trocar a chave do Claude", self.pedir_chave)
        if ler_chave("gemini"):
            item(m, "Trocar a chave do Gemini", self.trocar_chave_do_gemini)
        if self.conector:
            m.menuAction().setVisible(False)
        else:
            item(menu, "Usar no aplicativo do Claude, com o meu plano", self.ligar_ao_claude, ligado_ao_claude())
        a = menu.addMenu("Ajustes")
        item(a, "O que eu sei de você…", self.abrir_ajustes)
        escuta = a.addMenu("Quem transforma a fala em texto")
        for chave, nome, _ in ESCUTAS:
            item(escuta, nome, lambda x=chave: self._trocar_escuta(x), self.config.escuta == chave)
        item(a, "Só atender pelo nome", lambda: self._trocar("chamar_pelo_nome"), self.config.chamar_pelo_nome)
        item(a, "Responder em voz alta", lambda: self._trocar("falar"), self.config.falar)
        item(a, "Pode olhar a tela", lambda: self._trocar("ver_tela"), self.config.ver_tela)
        item(a, "Observar e oferecer ajuda", self._trocar_observar, self.config.observar)
        item(a, "Clicar devagar, para eu acompanhar", lambda: self._trocar("devagar"), self.config.devagar)
        if self.config.liberados:
            livres = a.addMenu("Liberados com “sempre”")
            for p in self.config.liberados:
                nome = f"ler a pasta {Path(p[4:]).name}" if p.startswith("ler ") else nome_do_sempre(p)
                item(livres, nome or NOMES.get(p, p), lambda x=p: self._proibir(x), True)
        if getattr(sys, "frozen", False) and sys.platform == "win32":
            ligado = abrir_com_o_windows()
            item(a, "Abrir junto com o Windows", lambda: abrir_com_o_windows(not ligado), ligado)
        teto = self.config.limite_diario
        item(a, f"Limite de gasto por dia: {dolar(teto) if teto else 'sem limite'}…", self.mudar_limite)
        item(a, "Guardar o histórico dos pedidos", self._trocar_historico, self.config.historico)
        item(a, "Copiar diagnóstico", self.copiar_diagnostico)
        if self.config.historico:
            item(a, "Copiar diagnóstico com o histórico", lambda: self.copiar_diagnostico(com_historico=True))
        menu.addSeparator()
        if do_mes := self.gastos.mes():
            menu.addAction(do_mes).setEnabled(False)
        rodape = menu.addAction(self.gastos.hoje())
        rodape.setEnabled(False)
        item(menu, "Sair", self.sair)
        self._menu_aberto = menu  # sem guardar, o Qt apaga o menu
        return menu

    def mudar_limite(self) -> None:
        agora = f"{self.config.limite_diario:.2f}".replace(".", ",")
        dito = pedir_texto("Quantos dólares posso gastar por dia com a IA? Com 0, não tem limite.", agora)
        if not dito:
            return
        try:
            self.config.limite_diario = max(0.0, float(numero(dito)))
        except ValorInvalido:
            self.balao.mostrar("", f"Não entendi “{dito}”. Escreva só o valor, como 1,50.", 8)
            return
        self.config.salvar()

    def _ensinar_pelo_menu(self, tipo: str) -> None:
        como = tipo == "como"
        nome = pedir_texto(
            "O que você vai me ensinar? Por exemplo: dar baixa no boleto."
            if como
            else "O que você vai me mostrar? Por exemplo: o botão de dar baixa."
        )
        if nome:
            self.pedir(f"vou te ensinar a {nome}" if como else f"vou te mostrar onde fica {nome}")

    def _escolher_claude(self, modelo: str) -> None:
        if not self.cliente and not ler_chave() and not self.pedir_chave():
            return
        self.trocar_modelo(modelo)

    def abrir_menu(self, ponto: QPoint | QPointF) -> None:
        menu = self._menu()
        menu.popup(ponto.toPoint() if isinstance(ponto, QPointF) else ponto)
        menu.activateWindow()  # sem isso, no Windows, o menu não fecha ao clicar fora

    def abrir_ajustes(self) -> None:
        licoes = self.ferramentas.licoes if self.ferramentas else Licoes()
        copiar = lambda: QGuiApplication.clipboard().setText(licoes.para_o_projeto())  # noqa: E731
        rotina = Rotina.de(self.config.rotina)
        janela = Ajustes(self.config.instrucoes, self.config.notas, rotina.linhas(), licoes.lista, copiar)
        if janela.exec():
            for licao in janela.apagadas:
                licoes.apagar(licao)
            if janela.esquecidas:
                self.config.rotina = asdict(rotina.sem(janela.esquecidas))
            self.config.instrucoes, self.config.notas = janela.resultado()
            self.config.salvar()
            if self.agente and not self.ocupado:
                self.agente.recomecar()

    def _trocar_historico(self) -> None:
        self._trocar("historico")
        self.relato.ligar(self.config.historico)
        dito = "Vou guardar por uma semana, só aqui." if self.config.historico else "Apaguei e parei de guardar."
        self.balao.mostrar("", dito, 5)

    def copiar_diagnostico(self, com_historico: bool = False) -> None:
        extra = {
            "endereço": "outro" if self.config.url else "Claude",
            "gasto por dia": self.gastos.por_dia(),
            "chamadas à IA hoje": self.gastos.tamanho(),
            "lições": len((self.ferramentas.licoes if self.ferramentas else Licoes()).lista),
            "microfone": f"{self.config.escuta or 'não escolhido'}, {'ligado' if self._acordado() else 'desligado'}",
            "celular": ("com a página aberta" if self.celular.presente else "ligado") if self.celular else "desligado",
            "eco": bool(self.ouvido and self.ouvido.eco and self.ouvido.eco.ativo),
            "atalho": self.atalho or "nenhum",
            "leitor de texto do Windows": letras.situacao(),
        }
        if self.nuvem and self.ouvido:
            extra["transcrição"] = self.ouvido.transcritor.modelos[0]
        with contextlib.suppress(ErroMao):
            extra["agent-desktop"] = ".".join(map(str, (self.mao or Mao()).versao()))
        texto, dito = registro.diagnostico(self.config.modelo, extra), "Copiei. É só colar onde for pedir ajuda."
        if com_historico:
            texto += f"\n\n--- O que foi pedido e o que eu fiz ---\n\n{self.relato.texto() or '(nada ainda)'}"
            dito = "Copiei, com os últimos pedidos. Tire os nomes de clientes antes de colar num lugar público."
        QGuiApplication.clipboard().setText(texto)
        self.balao.mostrar("", dito, 8)

    def _trocar(self, nome: str) -> None:
        setattr(self.config, nome, not getattr(self.config, nome))
        self._ajustar_atencao()
        self.config.salvar()
        if nome == "falar" and self.config.falar and self.ouvido and not self.voz:
            self.balao.mostrar("", "Vou buscar a minha voz (123 MB). Já, já eu falo.", 6)
            threading.Thread(target=self._baixar_a_voz, daemon=True).start()

    def sair(self) -> None:
        if not self.conector:
            casa = self.avatar.casa or self.avatar.pos()
            self.config.x, self.config.y = casa.x(), casa.y()
            self.config.salvar()
        self.palco.sair()
        if self.ouvido:
            self.ouvido.desligar()
        if self.celular:
            self.celular.desligar()  # a chave fica: na volta, a página do celular se liga sozinha
        QApplication.quit()


def cliente_do_claude(chave: str, prazo: float):
    import anthropic

    # Os certificados do próprio Windows: rede de empresa costuma ter um que só está lá.
    rede = anthropic.DefaultHttpxClient(verify=ssl.create_default_context())
    return anthropic.Anthropic(api_key=chave, timeout=prazo, max_retries=2, http_client=rede)


def explicar(erro: Exception) -> str:
    if isinstance(erro, ErroMao):
        return f"{erro.mensagem}. {erro.sugestao}".strip()
    if isinstance(erro, RuntimeError):
        texto = str(erro)
        return texto[:1].upper() + texto[1:] + ("" if texto.endswith(".") else ".")
    return {
        "AuthenticationError": "A chave do Claude não foi aceita. Confira em Modelo > Trocar a chave.",
        "PermissionDeniedError": "Essa chave não tem acesso a esse modelo do Claude.",
        "NotFoundError": "Essa conta não tem esse modelo do Claude. Escolha outro em Modelo.",
        "RateLimitError": "O limite de uso do Claude foi atingido. Tente daqui a pouco.",
        "BadRequestError": "O Claude recusou o pedido. Se for falta de crédito, confira em platform.claude.com.",
        "APIConnectionError": "Sem conexão com o Claude. Confira a internet.",
        "APITimeoutError": "O Claude demorou demais para responder. Tente de novo.",
        "OverloadedError": "O Claude está sobrecarregado agora. Tente de novo em um minuto.",
    }.get(type(erro).__name__, f"Deu errado: {erro}")


def icone() -> QIcon:
    mapa = QPixmap(240, 240)
    mapa.fill(Qt.GlobalColor.transparent)
    p = QPainter(mapa)
    desenhar(p, "repouso", 0, 0)
    p.end()
    return QIcon(mapa)


def rodar() -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Piko")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icone())
    trava = QLockFile(str(pasta_de_dados() / "aberto.lock"))
    if not trava.tryLock(200):
        aviso("O Piko já está aberto. Procure o mascote na tela ou o ícone perto do relógio.")
        return 0
    assistente = Assistente()
    assistente.mostrar()
    return app.exec()
