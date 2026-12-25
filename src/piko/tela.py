"""O olho: transforma a árvore de acessibilidade em campos com nome.

Entra a árvore que o agent-desktop devolve. Sai uma lista curta: "Cliente,
texto, vazio", "Produto, lista, 3 opções". É só isso que a IA recebe.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Container, Sequence
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from .texto import contem, normalizar

# “Nome” em “Salvar como” e em “Abrir”, do Windows: é uma lista dos nomes já usados, mas aceita qualquer outro.
NOME_DO_ARQUIVO = {"FileNameControlHost", "1148"}
# Nas pastas do Windows, cada coluna de cada arquivo é uma caixa de texto, com um código assim: System.Size.
COLUNA_DE_ARQUIVO, NOME_NA_PASTA = "System.", "System.ItemNameDisplay"
TIPOS = {
    "textfield": "texto",
    "incrementor": "texto",
    "datefield": "texto",
    "timefield": "texto",
    "combobox": "lista",
    "checkbox": "marcar",
    "switch": "marcar",
    "radiobutton": "opcao",
}
ITENS_DE_LISTA = {"menuitem", "option", "listitem", "treeitem"}
# Num site, o item do menu costuma ser um bloco qualquer: dá para clicar nele, mas ele não diz que é botão.
SEM_PAPEL = {"group", "unknown", "image", "listitem", "cell"}
INTERATIVOS = {*TIPOS, "button", "menubutton", "menuitem", "tab", "link", "treeitem"}
# Letras sem largura, que o site põe para guardar lugar.
INVISIVEIS = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))
# “Selecione...” no lugar do valor quer dizer que a lista está vazia.
CONVITE = re.compile(r"(selecion(e|ar)|escolh(a|er)|select|choose|pesquis(e|ar)|busque|buscar|procur(e|ar)|digite)\b")
# Os pedaços de uma data ou de uma hora do próprio navegador, pela primeira palavra do nome de cada um.
PEDACOS = {
    "dia": "dia", "day": "dia", "mes": "mes", "month": "mes", "ano": "ano", "year": "ano",
    "hora": "hora", "horas": "hora", "hour": "hora", "hours": "hora",
    "minuto": "minuto", "minutos": "minuto", "minute": "minuto", "minutes": "minuto",
    "segundo": "segundo", "segundos": "segundo", "second": "segundo", "seconds": "segundo", "am/pm": "am/pm",
}  # fmt: skip
GUARDA = {"dia mes ano": "dia", "mes ano": "mes", "hora minuto": "hora", "dia mes ano hora minuto": "dia e hora"}
MESES = "jan fev/feb mar abr/apr mai/may jun jul ago/aug set/sep out/oct nov dez/dec".split()
SEM_NOME = " (sem nome)"  # o fim do nome que um campo ganha quando ninguém soube dizer qual é

# Campo com um destes nomes nunca é lido, mostrado à IA ou preenchido,
# mesmo que o programa não avise que ele é secreto.
SECRETOS = (
    "senha", "password", "pin", "token", "cvv", "codigo de seguranca",
    "numero do cartao", "assinatura eletronica",
)  # fmt: skip


@dataclass(frozen=True)
class Caixa:
    x: float
    y: float
    largura: float
    altura: float

    @property
    def direita(self) -> float:
        return self.x + self.largura

    @property
    def base(self) -> float:
        return self.y + self.altura

    @property
    def meio(self) -> float:
        return self.y + self.altura / 2


class Pedaco(NamedTuple):
    """O dia, o mês ou o ano de um campo de data do navegador. Cada um recebe o número dele."""

    o_que: str
    nome: str
    valor: str
    ref: str


def _guarda(pedacos: Sequence[Pedaco]) -> str:
    """O que um campo com esses pedaços guarda: dia, mes, hora, ou dia e hora. Vazio se não é um campo desses."""
    tem = [p.o_que for p in pedacos]
    principais = [o for o in ("dia", "mes", "ano", "hora", "minuto") if o in tem]
    return GUARDA.get(" ".join(principais), "") if len(set(tem)) == len(tem) else ""


@dataclass(frozen=True)
class Campo:
    id: str
    rotulo: str
    tipo: str  # texto, lista, marcar ou opcao
    valor: str
    ref: str
    opcoes: tuple[str, ...] = ()
    origem: str = ""  # de onde veio o rótulo: programa, vizinho, imagem, mapa ou "" (sem nome)
    travado: bool = False
    caixa: Caixa | None = None
    grupo: str = ""
    aberto: bool = False  # a lista está aberta
    fora: bool = False  # só rolando para ver
    de_numero: bool = False  # num site, só aceita número
    pedacos: tuple[Pedaco, ...] = ()  # na data e na hora do navegador, na ordem em que aparecem

    @property
    def guarda(self) -> str:
        return _guarda(self.pedacos)


@dataclass(frozen=True)
class Botao:
    rotulo: str
    ref: str
    travado: bool = False
    caixa: Caixa | None = None
    papel: str = "button"  # clicavel: um bloco do site que aceita clique, sem dizer o que é
    menu: str = ""  # o menu em que ele está
    guardado: bool = False  # esse menu está fechado
    fora: bool = False  # só rolando para ver


@dataclass(frozen=True)
class Tela:
    janela: str
    titulo: str
    completa: bool
    campos: tuple[Campo, ...] = ()
    botoes: tuple[Botao, ...] = ()
    textos: tuple[str, ...] = ()
    secretos: int = 0
    escondida: bool = False
    foco: tuple[str, str] | None = None  # (papel, nome) do controle que recebe o teclado
    foco_secreto: bool = False
    rolaveis: tuple[str, ...] = ()  # áreas que rolam, da maior para a menor
    celulas: tuple[str, ...] = ()  # conteúdo das tabelas, só para leitura
    tabelas: tuple[Caixa, ...] = ()  # onde ficam as grades de um programa instalado
    colunas: tuple[str, ...] = ()  # os títulos das colunas das tabelas, na ordem
    pagina: bool = False  # é um site: os campos são da página, não do navegador
    area: Caixa | None = None  # onde a página está, sem as barras do navegador
    endereco: str = ""  # como aparece na barra
    site: str = ""  # o endereço inteiro, como a própria página diz
    escritos: tuple[tuple[str, Caixa], ...] = ()  # os textos da página, com o lugar de cada um
    abas: tuple[Botao, ...] = ()
    abertas: tuple[Botao, ...] = ()  # as opções de uma lista da página que está aberta agora
    foco_na_barra: bool = False
    dentro: str = ""  # em programa com janelas dentro da janela, o título da que está na frente
    atras: tuple[str, ...] = ()  # e o das outras, que não são lidas
    desenhados: tuple[str, ...] = ()  # textos que só dá para ler pela imagem, fora os nomes de campo

    @property
    def assinatura(self) -> str:
        """Muda quando a tela ganha, perde ou troca campos de lugar."""
        return "-".join(c.tipo[0] for c in self.campos)

    @property
    def sem_nome(self) -> list[Campo]:
        return [c for c in self.campos if not c.rotulo]

    def numa_tabela(self, x: float, y: float) -> bool:
        return any(t.x <= x <= t.direita and t.y <= y <= t.base for t in self.tabelas)

    def no_navegador(self, x: float, y: float) -> bool:
        """O ponto é da moldura: voltar, favoritos, downloads."""
        a = self.area
        return a is not None and not (a.x <= x <= a.direita and a.y <= y <= a.base)

    def escrito_em(self, x: float, y: float) -> str:
        """O texto da página nesse ponto, com uma folga pequena. Serve para o menu que não é botão nem link."""
        perto = [
            (c.largura * c.altura, t)
            for t, c in self.escritos
            if c.x - 6 <= x <= c.direita + 6 and c.y - 4 <= y <= c.base + 4
        ]
        return min(perto)[1] if perto else ""

    def onde_esta_escrito(self, nome: str) -> Caixa | None:
        """O lugar desse texto na página, se ele aparecer uma vez só e estiver à vista."""
        a, achados = self.area, [c for t, c in self.escritos if normalizar(t) == normalizar(nome)]
        if len(achados) != 1 or not a:
            return None
        c = achados[0]
        a_vista = a.x <= c.x + c.largura / 2 <= a.direita and a.y <= c.meio <= a.base
        return c if a_vista else None

    def campo_a_vista(self, nome: str) -> Caixa | None:
        """A caixa em que se escreve ou que abre a lista, se só uma tiver esse nome e ela estiver à vista."""
        achados = [c for c in self.campos if normalizar(c.rotulo) == normalizar(nome) and c.tipo in ("texto", "lista")]
        if not normalizar(nome) or len(achados) != 1 or achados[0].travado or not (c := achados[0].caixa):
            return None
        a = self.area
        a_vista = not a or a.x <= c.x + c.largura / 2 <= a.direita and a.y <= c.meio <= a.base
        return c if a_vista else None

    def botao(self, nome: str) -> Botao | None:
        """O botão com esse nome, só se houver exatamente um."""
        for grupo in (self.abertas, self.botoes, self.abas):  # a lista aberta está por cima do resto
            if achados := [b for b in grupo if normalizar(b.rotulo) == normalizar(nome)]:
                return achados[0] if len(achados) == 1 else None
        return None


@dataclass
class _Bruto:
    no: dict
    tipo: str
    nome: str
    valor: str
    ref: str
    opcoes: tuple[str, ...]
    caixa: Caixa | None
    grupo: str
    estados: set[str] = field(default_factory=set)
    pedacos: tuple[Pedaco, ...] = ()


def _caixa(no: dict) -> Caixa | None:
    b = no.get("bounds")
    if not b or b["width"] < 1 or b["height"] < 1:
        return None
    return Caixa(b["x"], b["y"], b["width"], b["height"])


def _descendentes(no: dict):
    for filho in no.get("children") or []:
        yield filho
        yield from _descendentes(filho)


def _codigo(no: dict) -> str:
    return (no.get("native_id") or {}).get("value") or ""


def _e_pagina(no: dict) -> bool:
    return no.get("role") == "webarea" or no.get("role") == "document" and _codigo(no) == "RootWebArea"


# No Firefox, o que fica fora da página: as abas, a barra de endereço e a lista do site, quando está aberta.
ABAS_DO_FIREFOX, BARRA_DO_FIREFOX, LISTA_DO_FIREFOX = "tabbrowser-tabpanels", "urlbar-input", "ContentSelectDropdown"
# Nome da barra de endereço no Chrome e no Edge, em português e inglês.
BARRA = ("barra de endereco", "address and search bar", "address bar", "digite um endereco", "enter address")
MEMORIA = re.compile(r" [-–] (Memory usage|Uso (da|de) mem[óo]ria) [-–] .*$")


@dataclass
class _Moldura:
    """O que o navegador põe em volta da página."""

    sites: list[dict] = field(default_factory=list)
    paginas: list[dict] = field(default_factory=list)  # os sites, e o que o navegador abre por cima deles
    abas: list[Botao] = field(default_factory=list)
    endereco: str = ""
    foco: tuple[str, str] | None = None


def _separar_pagina(arvore: dict) -> _Moldura:
    m, titulo, minimizada = _Moldura(), arvore.get("name") or "", "offscreen" in (arvore.get("states") or [])

    def visitar(no: dict, do_firefox: bool = False) -> None:
        papel, nome, estados = no.get("role", ""), no.get("name") or "", no.get("states") or []
        do_firefox = do_firefox or _codigo(no) == ABAS_DO_FIREFOX
        site = _e_pagina(no) or do_firefox and papel == "document"
        if site and do_firefox and (nome not in titulo if minimizada else "offscreen" in estados):
            return  # ele conta também as páginas das outras abas, fora da vista. A de agora dá o nome à janela
        if site:
            m.sites.append(no)
        if site or no.get("subrole") in ("alertdialog", "dialog") or papel == "dialog":
            m.paginas.append(no)  # um aviso do navegador, como “Tem certeza?”, também interessa
            return
        if papel == "tab" and nome and no.get("ref_id"):
            m.abas.append(Botao(MEMORIA.sub("", limpar_rotulo(nome)), no["ref_id"], False, _caixa(no), "tab"))
            return
        if _codigo(no) == LISTA_DO_FIREFOX:
            m.paginas += no.get("children") or [] if "expanded" in estados else []
            return
        if papel in ("textfield", "combobox"):
            if _codigo(no) == BARRA_DO_FIREFOX or any(b in normalizar(nome) for b in BARRA):
                m.endereco = no.get("value") or ""
                if "focused" in estados:
                    m.foco = (papel, nome)
            return
        for filho in no.get("children") or []:
            visitar(filho, do_firefox)

    visitar(arvore)
    return m if m.sites else _Moldura()


TITULO = {"system", "minimize", "maximize", "restore", "close"}
TITULO |= {"sistema", "minimizar", "maximizar", "restaurar", "fechar"}


def _da_barra_de_titulo(no: dict, nome: str, topo: float) -> bool:
    """Os botões da moldura da janela. Um “Fechar” no meio da tela continua valendo."""
    caixa = _caixa(no)
    return normalizar(nome) in TITULO and caixa is not None and caixa.base - topo < 48


def _texto_dentro(no: dict) -> str:
    """O que está escrito num bloco clicável. Vazio se há outro controle dentro dele: aí o clique é no de dentro."""
    if _tem_controle(no):
        return ""
    textos = [
        d.get("name") or "" for d in _descendentes(no) if d.get("role") in ("statictext", "image", "heading", "label")
    ]
    return " ".join(" ".join(textos).split())


def _tem_controle(no: dict) -> bool:
    return any(d.get("ref_id") or d.get("role") in INTERATIVOS for d in _descendentes(no))


def _titulo_de_coluna(no: dict) -> bool:
    """O Windows diz o papel na língua dele: “column header”, “cabeçalho da coluna”, “item de cabeçalho”."""
    descricao = normalizar(no.get("role_description") or "")
    return "header" in descricao or "cabecalho" in descricao


def _escolhida(no: dict) -> bool:
    return no.get("role") in ITENS_DE_LISTA and "selected" in (no.get("states") or [])


def _opcoes(no: dict) -> list[Botao]:
    """O que dá para escolher numa lista aberta da página."""
    achadas = []
    for d in _descendentes(no):
        dito, estados = limpar_rotulo(str(d.get("name") or "").translate(INVISIVEIS)), d.get("states") or []
        if d.get("role") == "option" and dito and d.get("ref_id"):
            a_vista = None if "offscreen" in estados else _caixa(d)  # mais para baixo na lista, só rolando
            achadas.append(Botao(dito, d["ref_id"], "disabled" in estados, a_vista, "option"))
    return achadas


def no_pedaco(escrito: str) -> str:
    """O que há num pedaço da data: o número dele, com dois dígitos, “am” ou “pm”. Vazio, o navegador diz “0”, “--” ou
    nada. Meia-noite é “00”."""
    dito = normalizar(escrito)
    if m := re.match(r"\d+", dito):
        return "" if m[0] == "0" else m[0].zfill(2)
    if (meio := dito.replace(" ", "")[:2]) in ("am", "pm"):
        return meio
    return next((f"{i:02d}" for i, nomes in enumerate(MESES, 1) if dito and dito[:3] in nomes.split("/")), dito)


def _pedacos(no: dict, fundo: int = 3) -> list[Pedaco]:
    achados = []
    for filho in no.get("children") or []:
        papel, nome = filho.get("role"), filho.get("name") or ""
        if papel == "group" and not nome and fundo:
            achados += _pedacos(filho, fundo - 1)
        elif papel in ("incrementor", "textfield") and filho.get("ref_id"):
            o_que = PEDACOS.get(next(iter(normalizar(nome).split()), ""))
            if o_que and (papel == "incrementor" or o_que == "am/pm"):
                valor = no_pedaco(filho.get("value") or "")
                achados.append(Pedaco(o_que, limpar_rotulo(nome), valor, filho["ref_id"]))
    return achados


def _data_do_navegador(no: dict) -> tuple[Pedaco, ...]:
    """Os pedaços do campo de data ou de hora que o próprio navegador desenha. Vazio se não é um. Ele tem o botão do
    calendário, ou diz o nome do campo em cada pedaço, e mais nada. Três campos soltos, “Dia”, “Mês” e “Ano”, não."""
    papel, nome = no.get("role"), no.get("name")
    pedacos = _pedacos(no) if papel == "textfield" or papel == "group" and nome else []
    if not pedacos or not _guarda(pedacos):
        return ()
    nome, dentro = normalizar(nome), [d.get("role") for d in _descendentes(no) if d.get("role") in INTERATIVOS]
    do_campo = nome and all(normalizar(p.nome).endswith(f" {nome}") for p in pedacos)
    if len(dentro) > len(pedacos) + 1 or papel == "group" and not do_campo and "menubutton" not in dentro:
        return ()
    return tuple(pedacos)


def _nos_pedacos(pedacos: Sequence[Pedaco], valor: str) -> str:
    """“24/12/2026 14:30”, como a pessoa vê. `valor`: o do campo inteiro, que no Chrome é 2026-12-24T14:30, mas ainda é
    o de antes logo depois de mexer num pedaço."""
    tem = {p.o_que: p.valor for p in pedacos if p.o_que != "segundo"}
    if not all(tem.values()):
        return ""  # ainda falta um
    meio = tem.pop("am/pm", "")
    if not all(map(str.isdecimal, tem.values())):  # o mês por extenso, noutra língua
        m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?(?:T(\d{2}:\d{2}))?", valor)
        return "/".join(filter(None, (m[3], m[2], m[1]))) + (f" {m[4]}" if m[4] else "") if m else valor
    if meio:
        tem["hora"] = f"{int(tem['hora']) % 12 + 12 * (meio == 'pm'):02d}"
    data = "/".join(tem[o] for o in ("dia", "mes", "ano") if o in tem)
    hora = ":".join(tem[o] for o in ("hora", "minuto") if o in tem)
    return f"{data} {hora}".strip()


def em_pedacos(valor: str, pedacos: Sequence[Pedaco]) -> list[tuple[Pedaco, str]]:
    """O que tem de ficar em cada pedaço para o campo ter esse valor: “24/12/2026 14:30”. Vazio apaga. Na ordem de
    escrever, do fim para o começo: escrever num pedaço tira do lugar os que vêm depois dele. O AM e o PM ficam por
    último: o Firefox troca um pelo outro conforme a hora."""
    data, hora = (next((p for p in valor.split() if sinal in p), "") for sinal in "/:")
    dito = dict(zip(("ano", "mes", "dia"), reversed(data.split("/")), strict=False)) if data else {}
    if hora:
        dito |= dict(zip(("hora", "minuto"), hora.split(":"), strict=True)) | {"segundo": "00"}
        if any(p.o_que == "am/pm" for p in pedacos):
            horas = int(dito["hora"])
            dito |= {"hora": f"{horas % 12 or 12:02d}", "am/pm": "pm" if horas > 11 else "am"}
    return sorted(((p, dito.get(p.o_que, "")) for p in reversed(pedacos)), key=lambda p: p[0].o_que == "am/pm")


def _listas_de_botao(botoes: list[Botao], textos: list[tuple[str, Caixa | None]]) -> list[_Bruto]:
    """O site fez a lista com um botão, e não disse o nome dela: “Selecione”, com “Módulo” escrito logo acima."""
    achadas = []
    for b in botoes:
        if b.papel != "menubutton" or b.travado or not (c := b.caixa) or c.largura < 100:
            continue
        folga = max(20, c.altura * 0.6)  # com a tela em 150%, tudo fica mais longe
        acima = [
            (c.y - t.base, dito) for dito, t in textos if t and -4 <= c.y - t.base <= folga and abs(t.x - c.x) <= folga
        ]
        if acima and (nome := limpar_rotulo(min(acima)[1])):
            achadas.append(_Bruto({}, "lista", nome, b.rotulo, b.ref, (), c, ""))
    return achadas


def _valor_da_lista(b: _Bruto, textos: list[tuple[str, Caixa | None]]) -> str:
    """Muita lista de site mostra a opção escolhida num texto solto, por cima da caixa de escrever. “Selecione...” e o
    próprio nome dela, no lugar do valor, querem dizer que nada foi escolhido."""
    valor, c = b.valor.strip(), b.caixa
    if not valor and c:
        folga = max(5, c.altura / 3)
        dentro = [t for t, e in textos if e and abs(e.meio - c.meio) <= folga and c.x - 8 <= e.x <= c.direita + 8]
        valor = dentro[0].strip() if len(dentro) == 1 else ""
    limpo = normalizar(valor)
    return "" if CONVITE.match(limpo) or limpo == normalizar(b.nome) else valor


def limpar_rotulo(nome: str) -> str:
    """'&Cliente: *' vira 'Cliente'. O & é a tecla de atalho dos programas antigos."""
    return " ".join((nome or "").replace("&&", "\0").replace("&", "").replace("\0", "&").split()).strip(" :*")


def _com_foco(no: dict) -> bool:
    return any("focused" in (d.get("states") or []) for d in (no, *_descendentes(no)))


def _ilegivel(valor: str) -> bool:
    """Lista desenhada pelo programa devolve lixo no lugar do texto, como “鎠ۈ”."""
    return any(ord(c) > 0x2FF for c in valor) and not any(c.isascii() and c.isalnum() for c in valor)


def _letras(texto: str) -> bool:
    """É palavra, e não um número ou um risco que o leitor de imagem achou parecido com letra?"""
    return sum(c.isalpha() for c in texto) >= 2


def ler(dados: dict, rotulos: list[str] | None = None, escritos: Sequence[tuple[str, Caixa]] = ()) -> Tela:
    """Monta a Tela a partir da resposta do comando `snapshot`.

    `rotulos` são os nomes salvos pelo comando `mapear`, em ordem de leitura. `escritos` são os textos lidos da imagem
    da janela, para o programa que desenha o nome dos campos.
    """
    brutos: list[_Bruto] = []
    botoes: list[Botao] = []
    abertas: list[Botao] = []
    sem_nome: list[Botao] = []  # lista de site em que nada foi escolhido ainda
    textos: list[tuple[str, Caixa | None]] = []
    secretos = 0
    vistos = fora = 0
    foco: tuple[str, str] | None = None
    no_foco: dict | None = None
    foco_secreto = False
    rolaveis: list[tuple[float, str]] = []
    celulas: list[str] = []
    tabelas: list[Caixa] = []
    colunas: list[str] = []
    internas: list[str] = []
    de_tras: list[str] = []

    def visitar(no: dict, grupo: str, menu: str = "") -> None:
        nonlocal secretos, vistos, fora, foco, no_foco, foco_secreto
        papel = no.get("role", "")
        estados = set(no.get("states") or [])
        nome, valor = (str(no.get(k) or "").translate(INVISIVEIS) for k in ("name", "value"))
        codigo = _codigo(no)
        if "hidden" in estados:
            return
        if codigo.startswith(COLUNA_DE_ARQUIVO):  # numa pasta cheia, eles escondiam o campo do nome
            if codigo == NOME_NA_PASTA and valor:
                celulas.append(valor)
            return
        if "focused" in estados:
            foco, no_foco = (papel, limpar_rotulo(nome)), no
            foco_secreto = "secure" in estados or any(contem(s, nome) for s in SECRETOS)
        if papel == "scrollarea" and no.get("ref_id") and (area := _caixa(no)):
            rolaveis.append((area.largura * area.altura, no["ref_id"]))
        if papel == "cell" and (valor or nome):
            celulas.append(valor or nome)
        if papel in ("table", "grid") and (area := _caixa(no)):
            tabelas.append(area)
        if papel == "listbox" and moldura.paginas:
            abertas.extend(_opcoes(no))
            return
        if nome.strip() and _titulo_de_coluna(no) and len(nome) <= 60:
            colunas.append(limpar_rotulo(nome))
        tipo, pedacos = TIPOS.get(papel), _data_do_navegador(no) if moldura.paginas and no.get("children") else ()
        if pedacos:
            tipo, valor = "texto", _nos_pedacos(pedacos, valor)
            if _com_foco(no):  # o cursor fica num pedaço
                foco, no_foco = ("textfield", limpar_rotulo(nome)), no
                foco_secreto = any(contem(s, nome) for s in SECRETOS)
        if tipo == "lista" and codigo in NOME_DO_ARQUIVO:
            tipo = "texto"
        if tipo:
            vistos += 1
            fora += "offscreen" in estados
            ref = no.get("ref_id") or ""
            opcoes: tuple[str, ...] = ()
            if tipo == "lista" and moldura.paginas:
                if "expanded" in estados:
                    abertas.extend(_opcoes(no))
                escrita = next((d for d in _descendentes(no) if d.get("role") == "textfield" and d.get("ref_id")), None)
                if escrita and not nome:  # quem tem nome e valor é a caixa de escrever, que está dentro da lista
                    ref, nome = escrita["ref_id"], escrita.get("name") or ""
                    # Vazia, o Firefox dá como valor o que está escrito em cinza nela.
                    valor = escrita.get("value") or ("" if normalizar(valor) == normalizar(nome) else valor)
            if tipo == "lista":
                opcoes = tuple(
                    dict.fromkeys(
                        d["name"] for d in _descendentes(no) if d.get("role") in ITENS_DE_LISTA and d.get("name")
                    )
                )
                if not valor.strip(" \ufffc"):  # o navegador no Linux não diz o valor, só marca a opção
                    marcadas = [d["name"] for d in _descendentes(no) if d.get("name") and _escolhida(d)]
                    valor = marcadas[0] if len(marcadas) == 1 else ""
            elif papel in ("incrementor", "combobox"):
                # O campo numérico com setinhas costuma guardar a caixa de texto dentro dele. O nome do arquivo também.
                dentro = next((d for d in _descendentes(no) if d.get("role") == "textfield" and d.get("ref_id")), None)
                if dentro:
                    ref, valor = dentro["ref_id"], dentro.get("value") or valor
            if "secure" in estados or any(contem(s, nome) for s in SECRETOS):
                secretos += 1
                return
            if ref:
                # Sem nome próprio, a lista mostra o item escolhido no lugar do nome.
                proprio = limpar_rotulo("" if tipo == "lista" and nome and nome == valor else nome)
                brutos.append(_Bruto(no, tipo, proprio, valor, ref, opcoes, _caixa(no), grupo, estados, pedacos))
            return
        if papel == "button" and _da_barra_de_titulo(no, nome, topo):
            return
        if papel in ("button", "menubutton", "menuitem", "tab", "link") and no.get("ref_id") and nome:
            guardado = bool(menu) and papel == "menuitem" and not _caixa(no)  # item de menu fechado não tem lugar
            travado = "disabled" in estados
            onde = _caixa(no), papel, menu, guardado, "offscreen" in estados
            botoes.append(Botao(limpar_rotulo(nome), no["ref_id"], travado, *onde))
        elif papel == "menubutton" and moldura.paginas and no.get("ref_id"):
            sem_nome.append(Botao("", no["ref_id"], "disabled" in estados, _caixa(no), papel))
        elif papel in ("statictext", "heading", "text", "label") and (nome or valor):
            textos.append((nome or valor, _caixa(no)))
        elif moldura.paginas and papel in SEM_PAPEL and no.get("ref_id"):
            dito = limpar_rotulo(_texto_dentro(no) or ("" if _tem_controle(no) else nome))
            if dito and len(dito) <= 60 and (area := _caixa(no)):
                fora_dela = "offscreen" in estados
                botoes.append(Botao(dito, no["ref_id"], "disabled" in estados, area, "clicavel", fora=fora_dela))
        dentro_de = limpar_rotulo(nome) if papel == "group" and nome else grupo
        filhos = no.get("children") or []
        telas = [f for f in filhos if f.get("role") == "window"]
        if telas and not moldura.paginas:  # ERP que abre as telas dentro da janela principal: vale a da frente
            ativa = next((f for f in telas if _com_foco(f)), telas[0])
            internas.append(limpar_rotulo(ativa.get("name") or ""))
            de_tras.extend(limpar_rotulo(f.get("name") or "") for f in telas if f is not ativa)
            filhos = [f for f in filhos if f.get("role") != "window" or f is ativa]
        no_menu = limpar_rotulo(nome) if papel == "menuitem" else menu
        for filho in filhos:
            visitar(filho, dentro_de, no_menu)

    arvore = dados.get("tree") or {}
    topo = (arvore.get("bounds") or {}).get("y", 0)
    moldura = _separar_pagina(arvore)
    for raiz in moldura.paginas or [arvore]:
        visitar(raiz, "")
    foco = moldura.foco or foco

    if moldura.paginas:
        brutos += _listas_de_botao([*botoes, *sem_nome], textos)
        for b in brutos:
            if b.tipo == "lista":
                b.valor = _valor_da_lista(b, textos)
                if b.valor and b.nome.endswith(f" {b.valor}"):  # depois de escolher, o site junta os dois no nome
                    b.nome = b.nome.removesuffix(b.valor).rstrip(" :*")
    brutos = _ordem_de_leitura(brutos)
    # Da imagem, só interessa o que a acessibilidade não contou: nem o valor dos campos, nem o nome dos botões.
    contados = [c for c in (*(b.caixa for b in brutos + botoes), *tabelas, *(c for _, c in textos)) if c]
    so_na_imagem = [
        (t, c)
        for t, c in escritos
        if not any(d.x <= c.x + c.largura / 2 <= d.direita and d.y <= c.meio <= d.base for d in contados)
    ]
    for b in brutos:
        if b.tipo == "lista" and b.caixa and _ilegivel(b.valor):
            c = b.caixa
            dentro = [t for t, e in escritos if c.x <= e.x + e.largura / 2 <= c.direita and c.y <= e.meio <= c.base]
            b.valor = " ".join(dentro) or "(não consegui ler)"
    vizinhos = _rotulos_vizinhos(brutos, textos)
    da_imagem = _rotulos_vizinhos(brutos, [(t.strip(" .,;|_-"), c) for t, c in so_na_imagem if _letras(t)], vizinhos)
    vizinhos |= da_imagem
    # Um campo pode só revelar que é de senha pelo texto ao lado dele.
    escondidos = {i for i, nome in vizinhos.items() if any(contem(s, nome) for s in SECRETOS)}
    secretos += len(escondidos)

    campos: list[Campo] = []
    for i, b in enumerate(brutos):
        if i in escondidos:
            continue
        nome, origem = b.nome or vizinhos.get(i, ""), "programa"
        if not b.nome:
            origem = "imagem" if i in da_imagem else "vizinho"
        valor = b.valor
        if b.tipo in ("marcar", "opcao"):
            valor = "sim" if b.estados & {"checked", "selected"} else "não"
        if b.no is no_foco and not moldura.foco:
            foco = (foco[0], nome)
        campos.append(
            Campo(
                id=f"c{len(campos) + 1}",
                rotulo=nome,
                tipo=b.tipo,
                valor=valor,
                ref=b.ref,
                opcoes=b.opcoes,
                origem=origem if nome else "",
                travado=bool(b.estados & {"disabled", "readonly"}),
                caixa=b.caixa,
                grupo=b.grupo,
                aberto="expanded" in b.estados,
                fora="offscreen" in b.estados,
                de_numero=bool(moldura.paginas) and b.no.get("role") == "incrementor",
                pedacos=b.pedacos,
            )
        )
    if rotulos:
        if len(rotulos) != len(campos):
            raise TelaMudou(f"o mapa salvo tem {len(rotulos)} campos e a tela tem {len(campos)}")
        campos = [
            replace(c, rotulo=nome, origem="mapa") if nome else c for c, nome in zip(campos, rotulos, strict=True)
        ]

    janela = dados.get("window") or {}
    sites = [(c.largura * c.altura, c, p.get("value") or "") for p in moldura.sites if (c := _caixa(p))]
    _, area, site = max(sites, key=lambda p: p[0], default=(0, None, ""))
    return Tela(
        janela=janela.get("id", ""),
        titulo=janela.get("title", ""),
        completa=bool(dados.get("complete")),
        campos=tuple(_sem_repetidos(campos)),
        botoes=tuple(botoes),
        textos=tuple(t for t, _ in textos),
        secretos=secretos,
        # Num site, campo fora da vista é só questão de rolar.
        escondida=vistos > 0 and fora == vistos and not moldura.paginas,
        foco=foco,
        foco_secreto=foco_secreto,
        rolaveis=tuple(r for _, r in sorted(rolaveis, reverse=True)),
        celulas=tuple(celulas),
        tabelas=() if moldura.paginas else tuple(tabelas),  # site usa tabela também para arrumar os campos
        colunas=tuple(dict.fromkeys(colunas))[:60],
        pagina=bool(moldura.paginas),
        area=area,
        endereco=moldura.endereco,
        site=site if site.startswith("http") else "",
        escritos=tuple((" ".join(t.split()), c) for t, c in textos if c and t.strip()) if moldura.paginas else (),
        abas=tuple(moldura.abas),
        abertas=tuple(abertas),
        foco_na_barra=bool(moldura.foco),
        dentro=next((nome for nome in internas if nome), ""),
        atras=tuple(dict.fromkeys(nome for nome in de_tras if nome)),
        desenhados=tuple(dict.fromkeys(t for t, _ in so_na_imagem if limpar_rotulo(t) not in da_imagem.values())),
    )


class TelaMudou(Exception):
    """A tela não é mais a que foi mapeada ou lida."""


def _ordem_de_leitura(brutos: list[_Bruto]) -> list[_Bruto]:
    """De cima para baixo e da esquerda para a direita, juntando o que está na mesma linha."""
    com = sorted((b for b in brutos if b.caixa), key=lambda b: (b.caixa.meio, b.caixa.x))
    linhas: list[list[_Bruto]] = []
    for b in com:
        if linhas and b.caixa.meio - linhas[-1][0].caixa.meio <= linhas[-1][0].caixa.altura / 2:
            linhas[-1].append(b)
        else:
            linhas.append([b])
    ordenados = [b for linha in linhas for b in sorted(linha, key=lambda b: b.caixa.x)]
    return ordenados + [b for b in brutos if not b.caixa]


def _rotulos_vizinhos(
    brutos: list[_Bruto], textos: list[tuple[str, Caixa | None]], ja_tem: Container[int] = ()
) -> dict[int, str]:
    """Dá nome aos campos mudos pelo texto que está à esquerda ou logo acima."""
    caixas = [b.caixa for b in brutos if b.caixa]
    pares: list[tuple[float, int, int]] = []
    for i, b in enumerate(brutos):
        if b.nome or i in ja_tem or not b.caixa or b.tipo in ("marcar", "opcao"):
            continue
        c = b.caixa
        for j, (texto, t) in enumerate(textos):
            if not t or not limpar_rotulo(texto) or len(texto) > 60:
                continue
            comum = min(c.base, t.base) - max(c.y, t.y)
            a_esquerda = c.x - t.direita
            acima = c.y - t.base
            if comum >= min(c.altura, t.altura) / 2 and -4 <= a_esquerda <= 300:
                # Entre o texto e o campo não pode haver outro campo: o texto seria dele.
                entre = any(
                    o is not c and o.x >= t.direita - 4 and o.direita <= c.x + 4 and o.y < c.meio < o.base
                    for o in caixas
                )
                if not entre:
                    pares.append((max(a_esquerda, 0), i, j))
            elif -4 <= acima <= 30 and t.x < c.direita and t.direita > c.x and abs(t.x - c.x) <= 60:
                # Texto acima perde para texto ao lado na mesma distância.
                pares.append((max(acima, 0) * 3 + 10, i, j))
    nomes: dict[int, str] = {}
    usados: set[int] = set()
    for _, i, j in sorted(pares):
        if i not in nomes and j not in usados:
            nomes[i] = limpar_rotulo(textos[j][0])
            usados.add(j)
    return nomes


def _sem_repetidos(campos: list[Campo]) -> list[Campo]:
    """Dois campos 'Nome' viram 'Cliente › Nome' e 'Entrega › Nome'."""
    vezes = Counter(normalizar(c.rotulo) for c in campos if c.rotulo)
    campos = [
        replace(c, rotulo=f"{c.grupo} › {c.rotulo}") if c.grupo and vezes[normalizar(c.rotulo)] > 1 else c
        for c in campos
    ]
    vezes = Counter(normalizar(c.rotulo) for c in campos if c.rotulo)
    contagem: Counter[str] = Counter()
    saida = []
    for c in campos:
        chave = normalizar(c.rotulo)
        if c.rotulo and vezes[chave] > 1:
            contagem[chave] += 1
            c = replace(c, rotulo=f"{c.rotulo} ({contagem[chave]})")
        saida.append(c)
    return saida
