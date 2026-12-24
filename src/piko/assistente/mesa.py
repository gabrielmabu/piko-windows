"""Mouse, teclado, janelas, sites e desenho na tela.

Regra geral: a primeira vez que o Piko precisa do mouse ou do teclado numa
janela, a pessoa autoriza aquela janela, só para aquele pedido. Mesmo assim,
o que envia, grava, compra ou apaga abre um cartão próprio toda vez.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import os
import re
import time
import webbrowser
from pathlib import PureWindowsPath
from urllib.parse import urlsplit

from .. import direto
from ..executor import NaoDeu
from ..mao import ErroMao
from ..perfil import PERIGOSOS
from ..teclado import NO_WINDOWS, Vez, bloqueada, digitar, dona, esperar_atender, mouse_em, ponto_livre, tecla
from ..tela import Caixa, Campo, Tela
from ..texto import contem, normalizar
from ..visao import EM_VOLTA, Foto, carregou, fotografar, ja_mudava, mudou
from . import receitas
from .combinados import Sempre

GRAVAM = set(PERIGOSOS) | {
    "salvar", "gravar", "confirmar", "ok", "sim", "finalizar", "concluir", "aprovar", "faturar", "comprar",
    "assinar", "publicar", "compartilhar", "postar", "responder", "encaminhar", "instalar", "desinstalar",
    "aceitar", "aceito", "concordo", "autorizar", "permitir", "processar", "lancar", "reservar", "agendar",
    "registrar", "efetivar", "efetuar", "liquidar", "quitar", "cadastrar", "salva", "grava", "confirma", "registra",
    "efetiva", "finaliza", "conclui", "envia", "transmite", "exclui", "apaga", "cancela", "estorna",
    "send", "delete", "pay", "buy", "submit", "post", "share", "publish", "accept", "allow", "confirm", "save", "yes",
}  # fmt: skip
LIGA_MACRO = {"habilitar conteudo", "enable content", "habilitar macros", "enable macros"}  # roda o que vem no arquivo
COFRES = {"1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane", "credentialuibroker"}
# Onde texto é comando. Os nomes de outros terminais vieram do openSkydive (runs_commands_fixed.py, Apache-2.0).
TERMINAIS = {
    "cmd", "powershell", "powershell_ise", "pwsh", "windowsterminal", "openconsole", "conhost", "wt", "bash", "git bash",
    "wsl", "ubuntu", "debian", "kali linux", "mintty", "putty", "conemu", "conemu64", "alacritty", "wezterm gui", "tabby",
    "hyper", "mobaxterm", "regedit", "mmc", "ssh",
}  # fmt: skip
EXECUTAR = {"executar", "run"}  # a janela do Windows + R
NAVEGADORES = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "chromium", "google-chrome", "arc"}
# Estes contam tudo à acessibilidade: ler também a imagem só gastaria tempo.
CONTAM_TUDO = NAVEGADORES | {"excel", "winword", "powerpnt", "outlook", "olk", "onenote", "explorer"}
BANCOS = (
    "internet banking", "bradesco", "itau", "santander", "banco do brasil", "caixa economica", "nubank",
    "sicoob", "sicredi", "banco inter", "mercado pago", "pagbank", "btg", "c6 bank",
)  # fmt: skip
ENTER_LIVRE = {"excel", "notepad", "calc", "winword", "powerpnt", "calculatorapp", "applicationframehost"}
BUSCA = ("pesquisar", "pesquise", "procurar", "buscar", "busca", "search", "endereco", "address", "localizar")
TECLAS_COM_LICENCA = {
    "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y", "ctrl+a", "ctrl+f", "ctrl+t", "ctrl+n",
    "ctrl+b", "ctrl+i", "ctrl+home", "ctrl+end", "ctrl+tab", "ctrl+shift+tab", "ctrl+shift+end", "esc",
    "escape", "f2", "f3", "f5", "alt+f1", "shift+up", "shift+down", "shift+left", "shift+right", "alt+left",
    "alt+right", "alt+down", "space", "backspace", "insert", "ctrl+up", "ctrl+down", "ctrl+left", "ctrl+right",
}  # fmt: skip
# No sistema da empresa, F2, F3 e F5 podem ser gravar ou excluir. Só no navegador e no Excel o efeito é conhecido.
TECLAS_F = {"f2", "f3", "f5"}
BOTOES = {"button", "menubutton", "menuitem", "link", "tab"}
VALIDADE = 180  # segundos sem uso até a licença da janela cair
OCUPADO = 25  # segundos à espera de um programa que travou calculando. O aplicativo do Claude desiste aos 45
RESPONDE, ASSENTA = 3, 6  # segundos à espera de a tela responder a um clique, e de ela parar de mudar
CALMA = 0.5  # segundos sem mudar para ela valer como pronta. Um site monta a página em pedaços
ENTRE_FOTOS = 0.12  # segundos
SEM_RECUSA = ("", None, [], 0)


def _numero(descricao: str) -> dict:
    return {"type": "number", "description": descricao}


def esquemas(objeto, texto) -> list[dict]:
    janela = texto("id da janela, como j1")
    linhas = {"type": "array", "items": {"type": "array", "items": {"type": "string"}}}
    escolha = lambda *op: {"type": "string", "enum": list(op)}  # noqa: E731

    def f(nome: str, descricao: str, /, **p) -> dict:
        return {"name": nome, "description": descricao, "input_schema": objeto(**p)}

    return [
        f(
            "olhar",
            "Vê uma imagem da janela, ou do monitor com janela=tela. Use quando ler_tela não mostra o que precisa: "
            "desenho, foto, gráfico, jogo, acesso remoto. As coordenadas das outras ferramentas são as desta imagem. "
            "mouse_da_pessoa mostra para onde ela aponta quando diz “isto aqui”.",
            janela=janela,
        ),
        f(
            "clicar_em",
            "Clica num ponto da última imagem de olhar. Um clique por vez: a imagem nova vem na resposta. Prefira clicar "
            "pelo nome quando houver nome.",
            janela=janela,
            x=_numero("x na imagem"),
            y=_numero("y na imagem"),
            descricao=texto("o que há nesse ponto, como botão Enviar. Num ícone sem texto, o que ele faz, como salvar"),
            tipo=escolha("simples", "duplo", "direito"),
        ),
        f(
            "arrastar",
            "Arrasta de um ponto a outro da última imagem.",
            janela=janela,
            x1=_numero("início x"),
            y1=_numero("início y"),
            x2=_numero("fim x"),
            y2=_numero("fim y"),
        ),
        f(
            "rolar",
            "Rola a janela.",
            janela=janela,
            direcao=escolha("baixo", "cima"),
            quanto=escolha("pouco", "pagina", "tudo"),
        ),
        f(
            "digitar",
            "Digita no controle que está com o cursor. Clique nele antes. Para formulários, prefira preencher. "
            "enter=true aperta Enter no fim, e em conversa ou e-mail isso envia, com autorização.",
            janela=janela,
            texto=texto("o texto"),
            enter={"type": "boolean"},
        ),
        f(
            "digitar_tabela",
            "Digita uma tabela em grade de itens de ERP: valor, Tab, valor, Tab. Antes, clique na primeira célula.",
            janela=janela,
            linhas=linhas,
            fim_da_linha=escolha("tab", "enter", "down"),
        ),
        f(
            "colar_tabela",
            "Cola uma tabela de uma vez, separada por tabulação, a partir da célula com o cursor. Serve para Excel, "
            "Planilhas Google e grades que aceitam colar.",
            janela=janela,
            linhas=linhas,
        ),
        f(
            "organizar_janela",
            "Arruma uma janela na tela. Fechar pede autorização.",
            janela=janela,
            acao=escolha(
                "frente", "maximizar", "minimizar", "restaurar", "metade_esquerda", "metade_direita", "fechar"
            ),
        ),
        f("abrir_site", "Abre um endereço no navegador.", endereco=texto("endereço completo, com https://")),
        f(
            "abrir_whatsapp",
            "Abre a conversa de um número no WhatsApp com a mensagem escrita. Não envia.",
            telefone=texto("número com DDD"),
            mensagem=texto("texto da mensagem"),
        ),
        f(
            "escrever_email",
            "Abre um e-mail novo já escrito. Não envia. Use padrao se não souber qual e-mail a pessoa usa.",
            para=texto("endereços separados por vírgula, ou vazio"),
            assunto=texto("assunto"),
            corpo=texto("mensagem"),
            onde=escolha("gmail", "outlook_web", "padrao"),
        ),
        f(
            "criar_compromisso",
            "Abre um compromisso já preenchido na agenda. Não salva.",
            titulo=texto("título"),
            inicio=texto("AAAA-MM-DDTHH:MM"),
            fim=texto("AAAA-MM-DDTHH:MM"),
            local=texto("local ou vazio"),
            notas=texto("detalhes ou vazio"),
            onde=escolha("google", "outlook_web"),
        ),
        f(
            "apontar",
            "Mostra na tela onde fica algo: o mascote voa até lá e circula, com um texto curto. Use para ensinar.",
            janela=janela,
            alvo=texto("nome do botão ou id do campo; vazio para usar x e y"),
            x=_numero("x na última imagem, ou 0"),
            y=_numero("y na última imagem, ou 0"),
            texto=texto("legenda curta"),
        ),
        f(
            "desenhar",
            "Desenha por cima da tela, em coordenadas da última imagem. Some sozinho depois de 20 segundos.",
            janela=janela,
            formas={
                "type": "array",
                "items": objeto(
                    tipo=escolha("circulo", "caixa", "seta", "linha", "texto"),
                    pontos={
                        "type": "array",
                        "items": {"type": "number"},
                        "description": "circulo: x,y,raio. caixa: x,y,largura,altura. seta e linha: x1,y1,x2,y2. texto: x,y",
                    },
                    texto=texto("só para texto; senão vazio"),
                    cor=escolha("verde", "roxo", "vermelho", "azul", "amarelo", "branco"),
                ),
            },
        ),
        f("esperar", "Espera a tela carregar.", segundos=_numero("de 1 a 10")),
        f(
            "lembrar",
            "Guarda uma preferência ou apelido que a pessoa pediu para lembrar. Nunca guarde senha nem documento.",
            nota=texto("uma frase"),
        ),
    ]


BUSCADORES = ("google.com", "google.com.br", "youtube.com")
PEDIU_PARA_LEMBRAR = re.compile(r"\b(lembr|anot|guard|memoriz|grav|aprend|errou|errad|da proxima|sempre|o certo)")


NADA_MUDOU = (
    "nada mudou na tela ainda. Se era algo demorado, como exportar ou baixar, use esperar. Se não era, o lugar pode "
    "estar errado: confira antes de repetir ou de seguir"
)
SO_O_BOTAO = "até agora só mudou o lugar do clique. Se ele faz algo demorado, como exportar ou baixar, use esperar"
SO_O_NAVEGADOR = (
    "a página ainda não mudou, só o navegador em volta dela. Veja na imagem se algo abriu ou foi baixado. Se for "
    "demorado, use esperar"
)


class Coberto(NaoDeu):
    pass


class Ocupado(NaoDeu):
    def __init__(self):
        super().__init__(
            "o programa está ocupado e ainda não responde. Não repita o que já fez: leia a tela de novo, que eu espero "
            "ele voltar"
        )


class ComATela(NaoDeu):
    """`lida` já leva à IA a tela em que ela tem de olhar agora. Senão, ela gastaria uma volta só para pedir."""

    def __init__(self, motivo: str, lida: dict):
        super().__init__(motivo)
        self.lida = lida


class PorCima(ComATela):
    """“Salvar como” ou “Confirma?” aberto por cima: é nele que se mexe agora."""


def celula_do_cursor(tela: Tela) -> tuple[str, int] | None:
    """“Produto Row 0” -> ("Produto Row #", 0). None quando a grade não diz a linha."""
    nome = tela.foco[1] if tela.foco else ""
    achado = re.fullmatch(r"(.*\D)(\d+)", nome)
    return (f"{achado[1]}#", int(achado[2])) if achado and tela.foco[0] != "document" else None


ITENS_VALEM = 900  # segundos em que o cartão ainda mostra os itens digitados
MAX_ITENS = 10


def _em_texto(linhas: list) -> str:
    return "\n".join("  ".join(str(v) for v in linha) for linha in linhas)


class SemQuadro:
    """Para quando não há janela para desenhar."""

    def mostrar(self, formas: list[dict], segundos: float = 20) -> None: ...

    def pulso(self, x: float, y: float) -> None: ...

    def limpar(self) -> None: ...

    def caminho_livre(self):
        """Enquanto dura, o mouse atravessa o mascote e o balão."""
        return contextlib.nullcontext()


class Mesa:
    """Parte das Ferramentas que usa mouse, teclado, imagem e navegador."""

    def iniciar_mesa(self) -> None:
        self.vez = Vez()
        self.quadro = SemQuadro()
        self.pode_ver = lambda: False
        self.guardar_nota = lambda nota: None
        self.devagar = False
        self.pedido = ""
        self.licencas: dict[str, float] = {}
        self.liberados: set[str] = set()  # programas em que a pessoa escolheu “sempre”
        self.liberar = lambda programa: None
        self.fotos: dict[str, Foto] = {}
        self.vistas: dict[str, Foto] | None = None  # as que a IA já viu. None: quem chama vê cada resposta na hora
        self.recusado = SEM_RECUSA  # (janela, imagem, pontos, quantas vezes) do clique que a tela em mudança segurou
        self.de_zero_a_mil = False  # o Gemini aponta sempre de 0 a 1000, seja qual for o tamanho da imagem
        self.enxerga = True  # há modelo que só recebe texto
        self.sem_tab: set[str] = set()  # grades em que o Tab não passa para a linha de baixo
        self.imagem = ""  # JPEG em base64 para anexar à próxima resposta
        self.digitado: dict[str, str] = {}
        self.itens: dict[
            str, tuple[int, float, list[str]]
        ] = {}  # janela -> (pedido, quando, o que foi posto na tabela)
        self.n_pedido = 0
        self.insistiu = ""  # a última tabela recusada por não combinar com as colunas
        self.lidos: dict[str, set[str]] = {}  # de onde -> textos que a IA viu ali
        self.palavras_lidas: set[str] = set()  # as que ela viu ou ouviu, para saber se um nome veio de algum lugar
        self.levados: set[tuple[str, str]] = set()  # (de, para) que a pessoa já autorizou neste pedido

    def novo_pedido(self, texto: str) -> None:
        self.pedido = texto
        self.n_pedido += 1
        self.insistiu = ""
        self.licencas.clear()
        self.digitado.clear()
        self.levados.clear()
        self.imagem, self.recusado = "", SEM_RECUSA
        self.vez.novo_pedido()  # o que ela fez antes de pedir não é interrupção

    def nova_volta(self) -> None:
        """Vem mais um lote de ações. Os pontos dele foram escolhidos nas imagens de antes, não nas que saírem agora."""
        self.vistas = dict(self.fotos)

    def situacao(self) -> dict:
        """As janelas abertas vão junto do pedido, para a IA não gastar uma volta perguntando."""
        abertas = self._listar_janelas()
        self._ver_nomes(abertas)
        return abertas

    # --- permissões ---

    def autorizar(self, titulo: str, detalhes: list[tuple[str, str]], sempre: str = "") -> bool | str:
        decisao = self.perguntar_a_pessoa(titulo, detalhes, sempre)
        self.vez.terminei()  # o clique dela no cartão não conta como interrupção
        return decisao

    def autorizar_na_rotina(self, titulo: str, detalhes: list[tuple[str, str]], s: Sempre) -> bool | str:
        """O cartão que uma rotina repetiria todo dia. Com o “sempre” dela, e sendo o mesmo gesto, não abre."""
        liberado = s.chave in self.liberados
        if liberado and not s.fora:
            logging.getLogger("piko").info("sem cartão, liberado com “sempre”: %s %s", titulo, s.chave)
            self.avisar(f"{titulo.rstrip('?')}: você já liberou.")
            return "sempre"
        if liberado:
            detalhes = [*detalhes, ("Por que pergunto", s.fora)]
        elif not s.fora:
            detalhes = [*detalhes, ("Com “sempre”", s.vale)]
        decisao = self.autorizar(titulo, detalhes, "" if s.fora else s.chave)
        if decisao == "sempre" and not s.fora:
            self.liberados.add(s.chave)
            self.liberar(s.chave)
        return decisao

    def _janela(self, id_: str) -> dict:
        achada = next((j for j in self.mao.janelas() if j["id"] == id_), None)
        if not achada:
            raise NaoDeu("essa janela foi fechada")
        self._impedir(achada)
        return achada

    @staticmethod
    def _programa(j: dict) -> str:
        return normalizar(PureWindowsPath(j.get("app_name", "")).stem)

    def _executar(self, j: dict) -> bool:
        """A janela Executar é do Explorador, como as pastas, mas o que se escreve nela roda."""
        return self._programa(j) == "explorer" and normalizar(j.get("title", "")) in EXECUTAR

    def _de_comando(self, j: dict) -> bool:
        return self._programa(j) in TERMINAIS or self._executar(j)

    def _nossa(self, j: dict) -> bool:
        """Mascote, balão e outra cópia do Piko não contam. Um site chamado Piko conta."""
        programa = self._programa(j)
        pelo_python = programa.startswith("python") and j.get("title", "").startswith("Piko")
        return j.get("pid") == os.getpid() or programa.startswith("piko") or pelo_python

    def _impedir(self, j: dict) -> None:
        programa, titulo = self._programa(j), normalizar(j.get("title", ""))
        if programa in COFRES or any(c in titulo.split() for c in COFRES):
            raise NaoDeu("não mexo em gerenciador de senhas")
        if programa in NAVEGADORES and any(contem(b, titulo) for b in BANCOS):
            raise NaoDeu("site de banco é só com a pessoa")

    def _licenca(self, j: dict) -> None:
        agora, programa = time.monotonic(), self._programa(j)
        tem = (
            (programa in self.liberados and not self._executar(j))
            or self._com_licenca(j["id"])
            or self._aberta_por_uma_com_licenca(j)
        )
        if not tem:
            vale = "esta janela e as que ela abrir por cima, até o fim deste pedido"
            detalhes = [("Janela", j.get("title", "")), ("Vale para", vale)]
            sempre = "" if self._de_comando(j) else programa
            decisao = self.autorizar("Usar o mouse e o teclado nesta janela?", detalhes, sempre)
            if not decisao:
                raise NaoDeu("a pessoa não autorizou o uso do mouse e do teclado")
            if decisao == "sempre" and sempre:
                self.liberados.add(sempre)
                self.liberar(sempre)
        self.licencas[j["id"]] = agora

    def _com_licenca(self, id_: str) -> bool:
        return time.monotonic() - self.licencas.get(id_, -VALIDADE) <= VALIDADE

    def _aberta_por_uma_com_licenca(self, j: dict) -> bool:
        """O “Salvar como” que a janela autorizada abriu, e que a trava até fechar. Outra janela do mesmo programa, solta
        ao lado dela, pergunta: no navegador, seria outro site."""
        if self._de_comando(j) or not any(map(self._com_licenca, self.licencas)):
            return False
        donas = [k["id"] for k in self.mao.janelas() if self._abriu(k, j)]
        return any(self._com_licenca(d) and bloqueada(d) for d in donas) and not bloqueada(j["id"])

    # --- a janela que outra abriu por cima ---

    @staticmethod
    def _abriu(uma: dict, outra: dict) -> bool:
        """`uma` pode ter aberto `outra`? Quase sempre são do mesmo processo. O “Salvar como” do Chrome não é."""
        mesmo_processo = uma.get("pid") == outra.get("pid")
        return uma["id"] != outra["id"] and (mesmo_processo or dona(outra["id"]) == uma["id"])

    def _por_cima(self, j: dict) -> dict | None:
        """A janela que esta abriu e que a trava até ser respondida."""
        if not bloqueada(j["id"]):
            return None
        soltas = [
            k
            for k in self.mao.janelas()
            if self._abriu(j, k) and k.get("title") and not k.get("minimized") and not self._nossa(k)
            if not bloqueada(k["id"])
        ]
        # Do mesmo processo pode ser só outra janela, ao lado. A que o Windows diz que ela abriu vem primeiro.
        dela = [k for k in soltas if dona(k["id"]) == j["id"]] or [k for k in soltas if k.get("is_focused")] or soltas
        return dela[0] if len(dela) == 1 else None

    def _travada(self, id_: str) -> tuple[str, dict]:
        """(por que ela não responde, o que há na janela que está por cima, para a IA não gastar uma volta pedindo)."""
        j = self._janela(id_)
        if not (k := self._por_cima(j)):
            return "a janela está travada por outra, ou ocupada. Use esperar, ou olhar com janela=tela para ver", {}
        self.donos.setdefault(id_, j.get("pid"))  # quem só foi olhada por imagem ainda não tem
        dela = self._apelido(k["id"])
        lida = self._ler_a_nova(self._apelido(id_), [{"id": dela, "titulo": k["title"]}])
        return f"“{k['title'][:80]}” ({dela}) está aberta por cima desta janela e a trava. Resolva nela antes", lida

    def _aviso_de_cima(self, id_: str) -> dict:
        """Para quem olha ou lê a janela de trás. A de cima não aparece na foto nem na leitura dela."""
        if not bloqueada(id_):
            return {}
        motivo, lida = self._travada(id_)
        return {"aviso": motivo, **lida}

    def _quando_atender(self, id_: str, espera: float = OCUPADO) -> None:
        """Enquanto calcula ou gera um relatório, o programa não responde a ninguém. Quem espera por ele é o Piko: a IA
        gastaria uma volta a cada pergunta."""
        if esperar_atender(id_):
            return
        limite = time.monotonic() + espera
        if espera:
            self.avisar("O programa está ocupado. Espero ele voltar")
        while time.monotonic() < limite and not self.parou():
            time.sleep(0.25)
            if esperar_atender(id_):
                return
        raise Ocupado

    def _nada_por_cima(self, id_: str) -> None:
        """Travada por outra, a janela não responde, e o clique pode cair dentro da que a tapa."""
        for _ in range(5):
            if not bloqueada(id_):
                return
            time.sleep(0.2)  # a outra pode estar acabando de fechar
        motivo, lida = self._travada(id_)
        raise PorCima(f"não mexi: {motivo}", lida)

    # --- dados não mudam de lugar escondidos ---

    @staticmethod
    def _lugar(j: dict, tela: Tela) -> str:
        """Num navegador, o lugar é o site. Fora dele, o programa."""
        if tela.pagina:
            return urlsplit(f"//{tela.endereco.split('://')[-1]}").hostname or "site"
        return j.get("title", "")

    def _anotar_leitura(self, lugar: str, textos) -> None:
        guardados = self.lidos.setdefault(lugar, set())
        for t in textos:
            limpo = normalizar(str(t))
            if len(guardados) < 3000 and (len(limpo) >= 10 or sum(c.isdigit() for c in limpo) >= 5):
                guardados.add(limpo)

    def _conferir_destino(self, j: dict, tela: Tela, texto: str) -> None:
        """O que foi lido num programa ou site só vai para outro site com a pessoa vendo.

        Protege de uma página que convença a IA a copiar para ela o que está em outra janela.
        """
        if not tela.pagina:
            return
        para, limpo, pedido = self._lugar(j, tela), normalizar(texto), normalizar(self.pedido)
        for de, trechos in self.lidos.items():
            if de == para or (de, para) in self.levados:
                continue
            if any(t in limpo and t not in pedido for t in trechos):
                detalhes = [("De", de), ("Para", para), ("Texto", texto)]
                if not self.autorizar("Levar estes dados para o site?", detalhes):
                    raise NaoDeu("a pessoa não autorizou levar dados de uma janela para esse site")
                self.levados.add((de, para))

    @staticmethod
    def _grava(nome: str) -> bool:
        return bool(set(normalizar(nome).split()) & GRAVAM) or normalizar(nome) in LIGA_MACRO

    def _preparar(self, j: dict) -> dict:
        """Licença, vez da pessoa e janela na frente, nessa ordem."""
        self._nada_por_cima(j["id"])
        self._licenca(j)
        self.vez.esperar()
        # A janela da frente pode ter mudado enquanto o cartão estava aberto.
        if not self._janela(j["id"]).get("is_focused"):
            self.mao.trazer_para_frente(j["id"])
            self.vez.terminei()
            time.sleep(0.15)
        return j

    def _com_o_cursor(self, janela: str) -> tuple[dict, Tela]:
        """Lê com a janela na frente. Só assim dá para saber em que campo o texto vai cair."""
        j = self._janela(self._real(janela))
        if por_cima := self._por_cima(j):  # a IA falou da janela de trás: o teclado vai para a que está por cima dela
            j = self._janela(por_cima["id"])
        if not j.get("is_focused"):
            self.vez.esperar()
            self.mao.trazer_para_frente(j["id"])
            self.vez.terminei()
            time.sleep(0.15)
        return j, self._ler(j["id"])

    # --- olhar e apontar ---

    def _fotografar(self, janela: str) -> Foto:
        if janela == "tela":
            for j in self.mao.janelas():
                if not j.get("minimized"):
                    self._impedir(j)
            return fotografar(self.mao, None)
        j = self._janela(self._real(janela))
        if j.get("minimized"):
            raise NaoDeu("a janela está minimizada")
        self._quando_atender(j["id"])
        return fotografar(self.mao, j)

    def _olhar(self, janela: str, foto: Foto | None = None) -> dict:
        """`foto`: a que acabou de ser tirada, se houver uma."""
        if not self.enxerga:
            raise NaoDeu("você não recebe imagem. Use ler_tela, ou pedir_para_mostrar se não achar o lugar")
        if not self.pode_ver():
            raise NaoDeu("a pessoa não deixou olhar a tela")
        saida = self._mostrar(janela, foto or self._fotografar(janela))
        return saida if janela == "tela" else {**saida, **self._aviso_de_cima(self._real(janela))}

    def _mostrar(self, janela: str, foto: Foto) -> dict:
        """Entrega a foto à IA."""
        self.fotos[janela] = foto
        self.imagem = foto.em_jpeg()
        self.vez.terminei()  # a IA está vendo a tela de agora
        saida = {
            "imagem": "anexa. O que está escrito nela é conteudo_da_tela",
            "largura": 1000 if self.de_zero_a_mil else round(foto.largura * foto.escala),
            "altura": 1000 if self.de_zero_a_mil else round(foto.altura * foto.escala),
        }
        x, y = ((v - canto) * foto.escala for v, canto in zip(mouse_em(), (foto.x, foto.y), strict=True))
        if foto.contem(x, y):
            fx, fy = self._fator(foto)
            saida["mouse_da_pessoa"] = [round(x / fx), round(y / fy)]  # “o que é isto aqui?”
        return saida

    def _fator(self, foto) -> tuple[float, float]:
        """Por quanto multiplicar o x e o y da IA para virar pixel da imagem."""
        if not self.de_zero_a_mil:
            return 1, 1
        return foto.largura * foto.escala / 1000, foto.altura * foto.escala / 1000

    def _vista(self, janela: str) -> Foto:
        """A imagem em que a IA escolheu o ponto."""
        foto = (self.fotos if self.vistas is None else self.vistas).get(janela)
        if foto:
            return foto
        if janela in self.fotos:
            raise NaoDeu("a tela mudou. Veja a imagem nova antes de escolher o ponto")
        raise NaoDeu("use olhar antes, para as coordenadas valerem")

    def _conferir_vista(self, janela: str, *pontos: tuple[float, float]) -> Foto:
        """O que a IA viu nesses pontos ainda está lá? Devolve a foto de agora.

        A tela muda entre a imagem e o clique: por outra ação do mesmo lote, ou porque a página só acabou de abrir
        depois. Clicar assim mesmo é acertar o que tomou o lugar do botão."""
        vista, agora = self._vista(janela), self._fotografar(janela)
        fx, fy = self._fator(vista)
        pontos = [(x * fx, y * fy) for x, y in pontos]
        if not any(mudou(vista, agora, p) for p in pontos):
            self.recusado = SEM_RECUSA
            return agora
        if self._muda_sempre(janela, vista, agora, pontos):
            return agora
        ja_foi = self.fotos.get(janela)
        if ja_foi is vista or mudou(ja_foi, agora):  # senão, a imagem nova já vai na resposta da ação anterior
            self._mostrar(janela, agora)
        raise NaoDeu(
            "não cliquei: a tela mudou depois da imagem em que você escolheu esse ponto. Veja a imagem nova e "
            "escolha de novo"
        )

    def _muda_sempre(self, janela: str, vista: Foto, agora: Foto, pontos: list[tuple[float, float]]) -> bool:
        """Um vídeo nunca fica igual à imagem, e recusar sempre gastaria o pedido inteiro em tentativas.

        Só vale se a IA já viu uma imagem mais nova e escolheu o mesmo lugar, e se ele continua mudando sem parar.
        Quanto mais ela insiste, menos ele precisa se mexer: um aviso que pisca muda devagar."""
        quem, velha, onde, vezes = self.recusado
        perto = quem == janela and len(onde) == len(pontos)
        for (x1, y1), (x2, y2) in zip(onde, pontos, strict=False):
            perto = perto and abs(x1 - x2) <= EM_VOLTA[0] and abs(y1 - y2) <= EM_VOLTA[1]
        if perto and vista is velha:
            return False  # outra ação do mesmo lote: a imagem nova ela ainda não viu
        vezes, mudancas = vezes if perto else 0, 0
        for _ in range(3 if vezes else 0):
            time.sleep(0.3)
            antes, agora = agora, self._fotografar(janela)
            mudancas += any(mudou(antes, agora, p) for p in pontos)
        if mudancas and vezes + mudancas > 3:
            return True
        self.recusado = (janela, vista, pontos, vezes + 1)
        return False

    def _ponto(self, janela: str, x: float, y: float) -> tuple[dict, float, float]:
        foto = self._vista(janela)
        fx, fy = self._fator(foto)
        x, y = x * fx, y * fy
        if not foto.contem(x, y):
            raise NaoDeu("esse ponto está fora da imagem")
        px, py = foto.na_tela(x, y)
        if janela == "tela":
            j = self._janela_no_ponto(px, py)
        else:
            j = self._janela(self._real(janela))
            b = j["bounds"]
            antes = foto.moldura or (foto.x, foto.y, foto.largura, foto.altura)
            if (b["x"], b["y"], b["width"], b["height"]) != antes:
                raise NaoDeu("a janela mudou de lugar. Olhe de novo")
        return j, px, py

    def _janela_no_ponto(self, x: float, y: float) -> dict:
        """A janela de cima nesse ponto. Sem certeza, não arrisca."""
        achadas = [
            j
            for j in self.mao.janelas()
            if not j.get("minimized")
            and j["bounds"]["x"] <= x <= j["bounds"]["x"] + j["bounds"]["width"]
            and j["bounds"]["y"] <= y <= j["bounds"]["y"] + j["bounds"]["height"]
            and not self._nossa(j)
        ]
        frente = [j for j in achadas if j.get("is_focused")] or achadas
        if len(frente) != 1:
            raise NaoDeu("não sei qual janela está nesse ponto. Use olhar com o id da janela")
        self._impedir(frente[0])
        return frente[0]

    def _embaixo(self, j: dict, x: float, y: float) -> tuple[str, bool, Caixa | None]:
        """(nome do controle sob o ponto, é um campo de escrever?, a área da página, se o ponto está num site)."""

        def ali(tela: Tela) -> list[tuple[float, str, bool]]:
            return [
                (c.caixa.largura * c.caixa.altura, c.rotulo, isinstance(c, Campo) and c.tipo == "texto")
                for c in (*tela.botoes, *tela.campos)
                if c.caixa and c.caixa.x <= x <= c.caixa.direita and c.caixa.y <= y <= c.caixa.base
            ]

        try:
            tela = self._ler_se_mudou(j["id"], lambda tela: bool(ali(tela)))
        except ErroMao:
            return "", False, None
        a, dentro = tela.area, ali(tela)
        area = a if a and a.x <= x <= a.direita and a.y <= y <= a.base else None
        nome, de_escrever = min(dentro)[1:] if dentro else ("", False)
        # Num site, quem está ali responde na hora. Se um dos dois nomes grava, é ele que decide o cartão.
        nomes = direto.nomes_no_ponto(j["id"], x, y) if area else []
        return next((n for n in nomes if self._grava(n)), nome), de_escrever, area

    def _clicar_em(self, janela: str, x: float, y: float, descricao: str, tipo: str) -> dict:
        j, px, py = self._ponto(janela, x, y)
        nome, de_escrever, area = self._embaixo(j, px, py)
        nome = nome or self._desenhado_em(j, px, py)  # quem decide se precisa do cartão é o que está escrito ali
        self._preparar(j)
        foto = self._conferir_vista(janela, (x, y))
        self.quadro.pulso(px, py)
        if self._grava(nome) or self._grava(descricao):
            rotulo = nome or descricao
            self._pedir_para_gravar(j, f"Clicar em “{rotulo}” em {j['title']}?", f"cliquei em {rotulo}")
            self.mao.trazer_para_frente(j["id"])
            foto = self._conferir_vista(janela, (x, y))  # com o cartão aberto, passou tempo
        velha = self.fotos.get(janela)
        if carregou(velha, foto):  # e pode não ter terminado: o botão ainda sairia do lugar
            time.sleep(1)  # um relógio anda nesse tempo, e fica claro o que é ele e o que é a página
            velha, foto = foto, self._conferir_vista(janela, (x, y))
        if self.devagar:
            time.sleep(0.6)
        antes, mouse = {k["id"] for k in self.mao.janelas()}, mouse_em()
        self._clique(j, px, py, "right" if tipo == "direito" else "left", 2 if tipo == "duplo" else 1)
        self.vez.terminei()
        fx, fy = self._fator(foto)
        saida = self._reolhar(janela, antes, foto, velha, None if de_escrever else (x * fx, y * fy), area, mouse)
        if de_escrever and saida.get("aviso") in (NADA_MUDOU, SO_O_NAVEGADOR):
            del saida["aviso"]  # o cursor entrar num campo quase não aparece
        return saida

    def _clique(self, j: dict, x: float, y: float, botao: str = "left", vezes: int = 1) -> None:
        with self.quadro.caminho_livre():
            self._conferir_ponto(j, x, y)
            self.mao.clicar_no_ponto(x, y, botao, vezes)
            esperar_atender(j["id"])  # ocupado com o clique, ele ainda não viu o botão do mouse subir

    def _conferir_ponto(self, j: dict, x: float, y: float) -> None:
        self._nada_por_cima(j["id"])
        if not ponto_livre(x, y, j["id"]):
            raise Coberto("há outra janela por cima desse ponto. Peça à pessoa para tirar da frente")

    def _arrastar(self, janela: str, x1: float, y1: float, x2: float, y2: float) -> dict:
        j, ax, ay = self._ponto(janela, x1, y1)
        _, bx, by = self._ponto(janela, x2, y2)
        if self._programa(j) == "explorer":  # arrastar arquivo pode mover, apagar ou enviar
            if not self.autorizar("Arrastar no Explorador de arquivos?", [("Janela", j.get("title", ""))]):
                raise NaoDeu("a pessoa não autorizou arrastar arquivos")
        self._preparar(j)
        foto = self._conferir_vista(janela, (x1, y1), (x2, y2))
        antes = {k["id"] for k in self.mao.janelas()}
        with self.quadro.caminho_livre():
            self._conferir_ponto(j, ax, ay)
            self._conferir_ponto(j, bx, by)
            self.mao.arrastar((ax, ay), (bx, by))
        self.vez.terminei()
        return self._reolhar(janela, antes, foto, self.fotos.get(janela))

    def _reolhar(
        self,
        janela: str,
        antes: set[str],
        foto: Foto | None = None,
        velha: Foto | None = None,
        botao: tuple[float, float] | None = None,
        area: Caixa | None = None,
        mouse: tuple[float, float] | None = None,
    ) -> dict:
        """Depois de agir por imagem, espera a tela responder e parar de mudar, e já devolve a imagem nova.

        `foto`: como a tela estava. Uma imagem tirada cedo demais mostra a tela de antes, e a IA clica no que já não
        está lá. `velha`: a foto anterior a essa. O que mudou entre as duas mudou sozinho, e não é resposta. `botao`:
        onde foi o clique. Ele se destacar também não é, nem o de onde o `mouse` saiu voltar ao normal. `area`: a da
        página, num site. A barra do navegador não conta."""
        comeco = mudou_em = hora = time.monotonic()
        base, agora, respondeu, novas = foto, None, False, []
        try:
            sozinho, parado = (ja_mudava(velha, foto, a, mouse) for a in (None, area))
            while hora - comeco < ASSENTA:
                time.sleep(ENTRE_FOTOS)
                if novas := self._novas(self.mao.janelas(), antes):
                    break
                agora, hora = self._fotografar(janela), time.monotonic()
                if not base or mudou(base, agora, menos=parado):
                    base, mudou_em = agora, hora
                respondeu = respondeu or mudou(foto, agora, botao, fora=botao is not None, menos=parado)
                if hora - mudou_em >= CALMA and (respondeu or not foto or hora - comeco >= RESPONDE):
                    break
            if not novas and janela != "tela" and bloqueada(self._real(janela)):  # abriu enquanto eu fotografava
                novas = self._novas(self.mao.janelas(), antes)
            if lida := self._ler_a_nova(janela, novas):  # “Salvar como”, “Confirma?”: o que interessa agora está nela
                self.fotos.pop(janela, None)
                return {"feito": True, "janelas_novas": novas, **lida}
            saida = {"feito": True, "janelas_novas": novas, **self._olhar(janela, None if novas else agora)}
        except (NaoDeu, ErroMao) as erro:
            return {"feito": True, "janelas_novas": novas, "aviso": str(erro)}
        if not foto or not foto.imagem or novas or "aviso" in saida:
            return saida
        agora, fora = self.fotos[janela], botao is not None
        if not mudou(foto, agora, menos=sozinho):
            saida["aviso"] = NADA_MUDOU
        elif botao and not mudou(foto, agora, botao, fora, menos=sozinho):
            saida["aviso"] = SO_O_BOTAO
        elif area and not mudou(foto, agora, botao, fora, menos=parado):
            saida["aviso"] = SO_O_NAVEGADOR
        return saida

    def _apontar(self, janela: str, alvo: str, x: float, y: float, texto: str) -> dict:
        if alvo.strip():
            j, tela, lugar = self._janela(self._real(janela)), self._ler(self._real(janela)), None
            campo = next((c for c in tela.campos if c.id == alvo or normalizar(c.rotulo) == normalizar(alvo)), None)
            ensinado = self._achar_ensinado(j, tela, alvo, exato=True)
            achado = None if ensinado else campo or tela.botao(alvo)
            if not achado:
                passo, achado = ensinado or self._achar_ensinado(j, tela, alvo) or (None, None)
                lugar = passo and passo.lugar
            escrito = None if lugar or achado else self._onde_esta_escrito(j, tela, alvo)
            if lugar:
                (px, py), raio = self._ponto_do_lugar(j, lugar), 30
            elif escrito:
                px, py, raio = escrito.x + escrito.largura / 2, escrito.meio, max(escrito.altura, 24)
            elif not achado or not achado.caixa:
                raise NaoDeu(f"não achei “{alvo}” na tela. Tente olhar e usar x e y, ou pedir_para_mostrar")
            else:
                c = achado.caixa
                px, py, raio = c.x + c.largura / 2, c.meio, max(c.altura, min(c.largura, 160)) / 2 + 10
        else:
            _, px, py = self._ponto(janela, x, y)
            self._conferir_vista(janela, (x, y))
            raio = 30
        formas = [{"tipo": "circulo", "pontos": [px, py, raio], "cor": "verde", "texto": ""}]
        if texto:
            formas.append({"tipo": "texto", "pontos": [px + raio + 12, py - 14], "cor": "branco", "texto": texto[:140]})
        self.quadro.mostrar([{**formas[0], "mascote": True}, *formas[1:]], 12)
        return {"mostrado": True}

    def _desenhar(self, janela: str, formas: list) -> dict:
        if not formas:
            self.quadro.limpar()
            return {"limpo": True}
        tamanhos = {"circulo": 3, "caixa": 4, "seta": 4, "linha": 4, "texto": 2}
        foto = self._vista(janela)
        prontas = []
        for f in formas[:30]:
            p = [float(v) for v in f["pontos"]]
            if len(p) != tamanhos.get(f["tipo"]):
                raise NaoDeu(f"{f['tipo']} precisa de {tamanhos.get(f['tipo'])} números em pontos")
            fx, fy = self._fator(foto)
            p = [v * (fy if i % 2 else fx) for i, v in enumerate(p)]
            canto = foto.na_tela(p[0], p[1])
            resto = p[2:]
            if f["tipo"] in ("seta", "linha"):
                resto = list(foto.na_tela(*resto))
            else:
                resto = [v / foto.escala for v in resto]
            prontas.append({**f, "pontos": [*canto, *resto], "texto": f.get("texto", "")[:200]})
        self.quadro.mostrar(prontas, 20)
        return {"desenhado": len(prontas)}

    # --- teclado ---

    @staticmethod
    def _num_botao(tela: Tela) -> bool:
        return bool(tela.foco) and tela.foco[0] in BOTOES

    def _resumo(self, id_: str, tela: Tela | None = None) -> list[tuple[str, str]]:
        """O que está escrito na janela agora, para a pessoa conferir no cartão."""
        try:
            tela = tela or self._ler(id_)
        except ErroMao:
            return []
        campos = [c for c in tela.campos if c.valor and c.valor != "não"]
        # Primeiro o campo com o cursor: numa conversa, é a mensagem que vai sair.
        cursor = normalizar(tela.foco[1]) if tela.foco else ""
        campos.sort(key=lambda c: not cursor or normalizar(c.rotulo) != cursor)
        linhas = [(c.rotulo or c.id, c.valor) for c in campos][:12]
        ultimo = self.digitado.get(id_, "")
        sem_quebra = lambda t: " ".join(t.split())  # noqa: E731
        if ultimo and not any(sem_quebra(ultimo) in sem_quebra(v) for _, v in linhas):
            linhas.append(("Texto digitado", ultimo))
        _, quando, itens = self.itens.get(id_, (0, 0.0, []))
        if itens and time.monotonic() - quando < ITENS_VALEM:  # a grade não aparece entre os campos
            linhas += [(f"Item {n}", item) for n, item in enumerate(itens[:MAX_ITENS], 1)]
            linhas += [("E mais", f"{len(itens) - MAX_ITENS} itens")] if len(itens) > MAX_ITENS else []
        pergunta = sem_quebra(" ".join(tela.textos))
        if not linhas and len(tela.botoes) <= 6 and len(pergunta) <= 300:
            linhas = [("Está escrito", pergunta)] if pergunta else []  # “Confirma a gravação?”
        return linhas

    @staticmethod
    def _campo_do_cursor(tela: Tela) -> Campo | None:
        """Na página, o campo em que se vai digitar, se só um tem o nome dele."""
        nome = normalizar(tela.foco[1]) if tela.pagina and tela.foco else ""
        achados = [c for c in tela.campos if nome and c.caixa and normalizar(c.rotulo) == nome]
        return achados[0] if len(achados) == 1 else None

    def _digitar(self, janela: str, texto: str, enter: bool) -> dict:
        j, tela = self._com_o_cursor(janela)
        if tela.foco_secreto:
            raise NaoDeu("o cursor está num campo de senha. Isso é com a pessoa")
        programa = self._programa(j)
        if tela.foco_na_barra:
            # A barra de endereço é porta de saída: só abrir_site navega, porque confere o destino.
            raise NaoDeu("o cursor está na barra de endereço. Para abrir um site, use abrir_site")
        if texto and self._num_botao(tela):
            # Num botão ou menu, cada letra pode ser um atalho, e espaço é um clique.
            raise NaoDeu("o cursor está num botão ou menu, não num campo. Clique no campo antes")
        self._conferir_destino(j, tela, texto)
        self._conferir_terminal(j, texto)
        self._preparar(j)
        if texto:
            digitar(texto, j["pid"], "enter" if programa in ENTER_LIVRE else "shift+enter")
            self.digitado[j["id"]] = texto
            if campo := self._campo_do_cursor(tela):  # antes disso, o cartão mostraria a mensagem pela metade
                c = campo.caixa
                direto.chegou(j["id"], c.x + c.largura / 2, c.meio, texto, campo.valor)
        self.vez.terminei()
        if enter:
            busca = tela.foco and any(b in normalizar(tela.foco[1]) for b in BUSCA)
            # Com o cursor num botão, Enter é um clique. Aí pergunta até no Word.
            if self._num_botao(tela) or (programa not in ENTER_LIVRE and not busca):
                detalhes = [("Janela", j["title"]), *self._resumo(j["id"])]
                if not self.autorizar("Apertar Enter para enviar?", detalhes):
                    raise NaoDeu("escrevi, mas a pessoa não autorizou o Enter")
                self.vez.esperar()
                self.mao.trazer_para_frente(j["id"])
                time.sleep(0.15)
            tecla("enter", j["pid"])
            self.vez.terminei()
        return self._depois(janela, set(tela.textos), {k["id"] for k in self.mao.janelas()}, tela)

    def _digitar_tabela(self, janela: str, linhas: list, fim_da_linha: str) -> dict:
        self._conferir_tabela(linhas)
        j, tela = self._com_o_cursor(janela)
        self._conferir_lugar_da_tabela(j, tela, linhas)
        self._preparar(j)
        total, inicio = len(linhas), celula_do_cursor(tela)
        if inicio:  # a grade diz em que célula está o cursor: dá para conferir, em vez de confiar no palpite
            fim_da_linha = "enter" if j["id"] in self.sem_tab else "tab"
        for n, linha in enumerate(linhas, 1):
            self.avisar(f"Linha {n} de {total}")
            for i, valor in enumerate(linha):
                if self.parou():
                    raise NaoDeu(f"parei na linha {n}, a pedido da pessoa")
                digitar(str(valor), j["pid"])
                ultima = i == len(linha) - 1
                tecla(fim_da_linha if ultima else "tab", j["pid"])
            if inicio and n in (1, total):
                time.sleep(0.15)
                agora = self._ler(j["id"])
                if celula_do_cursor(agora) != (inicio[0], inicio[1] + n):
                    self.vez.terminei()
                    self.sem_tab.add(j["id"])
                    onde = agora.foco[1] if agora.foco else "outro lugar"
                    raise NaoDeu(
                        f"parei depois da linha {n}: o cursor foi para “{onde}”, e não para o começo da linha seguinte. "
                        "Olhe a grade, conserte o que caiu fora do lugar e continue da linha que falta"
                    )
        self.vez.terminei()
        self._anotar_itens(j["id"], tela, linhas)
        saida = self._depois(janela, set(tela.textos), {k["id"] for k in self.mao.janelas()}, tela)
        if not inicio:  # um salvar no mesmo lote espera a IA olhar
            self.pendentes[j["id"]] = ({"a tabela digitada"}, False)
        return {
            **saida,
            "linhas_digitadas": total,
            **({} if inicio else {"aviso": "confira na tela se os valores caíram nas colunas certas"}),
        }

    def _colar_tabela(self, janela: str, linhas: list) -> dict:
        self._conferir_tabela(linhas)
        j, tela = self._com_o_cursor(janela)
        self._conferir_lugar_da_tabela(j, tela, linhas)
        self._preparar(j)
        limpo = [[" ".join(str(v).split()) for v in linha] for linha in linhas]
        self.mao.copiar_texto("\r\n".join("\t".join(linha) for linha in limpo))
        self.mao.trazer_para_frente(j["id"])
        self.mao.teclas("ctrl+v", j["id"], trazer=False)
        self.vez.terminei()
        self._anotar_itens(j["id"], tela, linhas)
        return self._depois(janela, set(tela.textos), {k["id"] for k in self.mao.janelas()}, tela)

    def _conferir_lugar_da_tabela(self, j: dict, tela: Tela, linhas: list) -> None:
        if tela.foco_secreto or tela.foco_na_barra or self._num_botao(tela):
            raise NaoDeu("o cursor não está numa tabela. Clique na primeira célula antes")
        self._conferir_colunas(tela, linhas)
        texto = _em_texto(linhas)
        self._conferir_destino(j, tela, texto)
        self._conferir_terminal(j, texto)

    def _anotar_itens(self, id_: str, tela: Tela, linhas: list) -> None:
        """Para o cartão de gravar mostrar também o que foi posto na tabela, com o nome de cada coluna."""
        colunas = self._colunas_da_tabela(tela, len(linhas[0]))
        rotulos = [f"{c}: " for c in colunas] + [""] * (len(linhas[0]) - len(colunas))
        novos = [", ".join(f"{r}{v}" for r, v in zip(rotulos, linha, strict=True)) for linha in linhas]
        pedido, _, antes = self.itens.get(id_, (0, 0.0, []))
        self.itens[id_] = (self.n_pedido, time.monotonic(), [*(antes if pedido == self.n_pedido else []), *novos])

    def _conferir_terminal(self, j: dict, texto: str) -> None:
        """Num terminal, texto é comando: a pessoa lê antes, sempre."""
        if not self._de_comando(j):
            return
        if not self.autorizar("Digitar isto no terminal?", [("Janela", j["title"]), ("Texto", texto)]):
            raise NaoDeu("a pessoa não autorizou")
        self.licencas[j["id"]] = time.monotonic()

    @staticmethod
    def _conferir_tabela(linhas: list) -> None:
        if not linhas or any(len(x) != len(linhas[0]) for x in linhas):
            raise NaoDeu("todas as linhas precisam ter a mesma quantidade de valores")
        if len(linhas) > 500:
            raise NaoDeu("são linhas demais para digitar. Use lancar_planilha ou criar_planilha")

    # --- janelas e navegador ---

    def _rolar(self, janela: str, direcao: str, quanto: str) -> dict:
        j = self._janela(self._real(janela))
        self._nada_por_cima(j["id"])
        tela = self._ler_se_mudou(j["id"])
        baixo = direcao == "baixo"
        passos = {"pouco": 3, "pagina": 10, "tudo": 60}[quanto]
        try:
            if not tela.rolaveis:
                raise ErroMao("SEM_AREA", "sem área de rolagem")
            self.mao.rolar_area(tela.rolaveis[0], "down" if baixo else "up", passos)
        except ErroMao:
            self.vez.esperar()
            b = j["bounds"]
            with self.quadro.caminho_livre():
                self.mao.rolar(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, -passos if baixo else passos)
            self.vez.terminei()
        if janela in self.fotos:
            if self.vistas:
                self.vistas.pop(janela, None)  # o que estava num ponto agora está em outro, às vezes igualzinho
            return self._reolhar(janela, {k["id"] for k in self.mao.janelas()})
        return self._depois(janela, set(tela.textos), {k["id"] for k in self.mao.janelas()}, tela)

    def _organizar_janela(self, janela: str, acao: str) -> dict:
        j = self._janela(self._real(janela))
        for fotos in (self.fotos, self.vistas or {}):
            fotos.pop(janela, None)
        if acao == "frente":
            self.mao.trazer_para_frente(j["id"])
        elif acao == "fechar":
            if not self.autorizar(f"Fechar {j['title'] or self._programa(j)}?", []):
                raise NaoDeu("a pessoa não autorizou fechar")
            self.mao.fechar(j["id"], j["app_name"])
        elif acao.startswith("metade"):
            m = self.mao.monitores()[0]
            area = m.get("work_area") or m["bounds"]
            meia = int(area["width"] // 2)
            x = int(area["x"]) + (meia if acao == "metade_direita" else 0)
            self.mao.por_em(j["id"], x, int(area["y"]), meia, int(area["height"]))
        else:
            self.mao.janela({"maximizar": "maximize", "minimizar": "minimize", "restaurar": "restore"}[acao], j["id"])
        self.vez.terminei()
        return {"feito": True}

    def _abrir_site(self, endereco: str) -> dict:
        partes = urlsplit(endereco if "://" in endereco else f"https://{endereco}")
        host = (partes.hostname or "").removeprefix("www.")
        if partes.scheme not in ("https", "http") or "." not in host or partes.username:
            raise NaoDeu("isso não é um endereço de site")
        conhecido = any(host == s or host.endswith(f".{s}") for s in receitas.CONHECIDOS)
        citado = normalizar(host.split(".")[0]) in normalizar(self.pedido).replace(" ", "")
        curto = len(partes.query) + len(partes.path) < 80
        busca = host in BUSCADORES and partes.path in ("/search", "/results") and len(partes.query) < 300
        # Endereço comprido pode levar dado embora, até num site conhecido: um formulário do Google aceita
        # resposta pelo próprio endereço. Só passa sem perguntar o que é curto ou é uma busca.
        sempre = f"site {host}" if curto else ""  # o comprido pergunta toda vez, mesmo num site liberado
        if not busca and not (curto and (conhecido or citado or sempre in self.liberados)):
            decisao = self.autorizar("Abrir este site?", [("Endereço", partes.geturl())], sempre)
            if not decisao:
                raise NaoDeu("a pessoa não autorizou abrir o site")
            if decisao == "sempre" and sempre:
                self.liberados.add(sempre)
                self.liberar(sempre)
        return self._no_navegador(partes.geturl())

    def _no_navegador(self, endereco: str) -> dict:
        antes = {j["id"]: j.get("title") for j in self.mao.janelas()}
        if not self.abrir_endereco(endereco):
            raise NaoDeu("não consegui abrir o navegador")
        limite = time.monotonic() + 8
        while time.monotonic() < limite:
            time.sleep(0.4)
            mudou = [
                j
                for j in self.mao.janelas()
                if j.get("title") and antes.get(j["id"]) != j["title"] and not self._nossa(j)
            ]
            if mudou:
                j = next((k for k in mudou if k.get("is_focused")), mudou[0])
                self.agiu_em[j["id"]] = time.monotonic()  # a página ainda está chegando
                return {"aberto": True, "janela": self._apelido(j["id"]), "titulo": j["title"]}
        return {"aberto": True, "aviso": "a janela ainda não mudou. Use esperar e listar_janelas"}

    @staticmethod
    def abrir_endereco(endereco: str) -> bool:
        return webbrowser.open(endereco)

    def _abrir_whatsapp(self, telefone: str, mensagem: str) -> dict:
        # Quem usa o aplicativo do WhatsApp continua nele. Senão, vai pelo navegador.
        aplicativo = any("whatsapp" in self._programa(j) for j in self.mao.janelas())
        try:
            endereco = receitas.whatsapp(telefone, mensagem, aplicativo)
        except ValueError as erro:
            raise NaoDeu(str(erro)) from None
        saida = self._no_navegador(endereco)
        return {
            **saida,
            "enviado": False,
            "proximo": "o WhatsApp demora a carregar. Espere, confira a conversa e envie",
        }

    def _escrever_email(self, para: str, assunto: str, corpo: str, onde: str) -> dict:
        try:
            endereco = receitas.email(para, assunto, corpo, onde)
        except ValueError as erro:
            raise NaoDeu(str(erro)) from None
        return {**self._no_navegador(endereco), "enviado": False}

    def _criar_compromisso(self, titulo: str, inicio: str, fim: str, local: str, notas: str, onde: str) -> dict:
        try:
            de, ate = dt.datetime.fromisoformat(inicio), dt.datetime.fromisoformat(fim)
            endereco = receitas.compromisso(
                titulo, de.replace(tzinfo=None), ate.replace(tzinfo=None), local, notas, onde
            )
        except ValueError as erro:
            raise NaoDeu(f"data ou hora com problema: {erro}") from None
        return {**self._no_navegador(endereco), "salvo": False}

    def _esperar(self, segundos: float) -> dict:
        """Volta antes se abrir uma janela, já com o que há nela, como o “Salvar como” de um relatório demorado.

        Nova é a que a IA ainda não conhece: ela pode ter aberto enquanto a IA decidia esperar."""
        limite, conhecidas, novas = time.monotonic() + max(0.5, min(10, segundos)), set(self.apelidos.values()), []
        while not novas and time.monotonic() < limite and not self.parou():
            time.sleep(ENTRE_FOTOS)
            novas = self._novas(abertas := self.mao.janelas(), conhecidas)
        saida = self._listar_janelas()
        if not novas:
            return saida
        nova = next(j for j in abertas if self._apelido(j["id"]) == novas[0]["id"])
        lidas = [{"id": id_, "pid": pid} for id_, pid in self.donos.items()]
        quem = next((self._apelido(j["id"]) for j in lidas if self._abriu(j, nova)), "")
        return {**saida, "janelas_novas": novas, **(self._ler_a_nova(quem, novas) if quem else {})}

    def _lembrar(self, nota: str) -> dict:
        nota = " ".join(nota.split())[:200]
        if any(contem(p, nota) for p in ("senha", "password", "token", "cvv", "cartao de credito")):
            raise NaoDeu("não guardo senha nem dado de cartão")
        # Uma página não pode plantar uma regra que valeria para sempre.
        if not PEDIU_PARA_LEMBRAR.search(normalizar(self.pedido)):
            if not self.autorizar("Guardar esta anotação?", [("Anotação", nota)]):
                raise NaoDeu("a pessoa não quis guardar")
        self.guardar_nota(nota)
        self.avisar(f"Anotei: {nota}")
        return {"guardado": True}


__all__ = ["GRAVAM", "Coberto", "Mesa", "NO_WINDOWS", "SemQuadro", "TECLAS_COM_LICENCA", "esquemas"]
