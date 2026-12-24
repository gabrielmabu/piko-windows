"""Lições: o que a pessoa mostrou uma vez e o Piko passa a fazer do mesmo jeito.

Cada lição é um arquivo de texto na pasta `licoes`. Dá para ler, corrigir à mão e levar para outro computador.
Quem segue os passos é o programa, não a IA: ela só escolhe a lição e diz os valores que mudam.

- onde: “dar baixa” é o botão “Baixar título” da janela Contas a Receber;
- como: os passos de uma tarefa, na ordem em que a pessoa fez;
- valor: em Produto, quando a IA põe “Água 20L”, o certo é “Água 20L Retornável”.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from pathlib import Path

from . import datas
from .perfil import pasta_de_dados
from .texto import normalizar, numeros

ACOES = ("abrir", "clicar", "escrever", "teclas", "completar")
# Partes que não cabem num campo com nome. Quem completa é a IA, com o que a pessoa pediu; a senha, só a pessoa.
NA_TABELA, ITENS = "escolher na tabela", "escrever os itens na tabela"
SEM_CAMPO, SENHA = "escrever num lugar que eu não consigo ler", "a senha"
PLANILHA = "mudar a planilha"
CANTOS = ("cima-esquerda", "cima-direita", "baixo-esquerda", "baixo-direita")
PRONTAS = Path(__file__).parent / "licoes_prontas"  # as que já vêm com o programa
VAZIAS = set(
    "a o as os um uma de do da dos das no na nos nas em e pra para pro por com que eu me te se ai la aqui isso esse "
    "essa este esta favor agora como faz fazer faco dar".split()
)


class LicaoInvalida(Exception):
    pass


@dataclass(frozen=True)
class Lugar:
    """Onde fica o que o programa não dá nome: a distância até o canto mais próximo da janela, e a aparência."""

    canto: str
    x: int
    y: int
    figura: str = ""  # PNG pequeno em base64

    @classmethod
    def de(cls, x: float, y: float, janela: dict, figura: str = "") -> Lugar:
        """`janela` são as medidas dela na tela: x, y, width e height."""
        dx, dy = x - janela["x"], y - janela["y"]
        direita, baixo = dx > janela["width"] / 2, dy > janela["height"] / 2
        canto = f"{'baixo' if baixo else 'cima'}-{'direita' if direita else 'esquerda'}"
        return cls(
            canto, round(janela["width"] - dx if direita else dx), round(janela["height"] - dy if baixo else dy), figura
        )

    def na_tela(self, janela: dict) -> tuple[float, float]:
        x = janela["width"] - self.x if self.canto.endswith("direita") else self.x
        y = janela["height"] - self.y if self.canto.startswith("baixo") else self.y
        return janela["x"] + x, janela["y"] + y


@dataclass(frozen=True)
class Passo:
    acao: str  # abrir, clicar, escrever, teclas ou completar
    alvo: str  # nome do programa, do site ou do arquivo, do botão ou do campo, o atalho ou o que completar
    janela: str = ""  # título da janela em que aconteceu
    # Em escrever: o que foi posto no campo. Em completar: a célula em que ela clicou, ou o que mudou na planilha.
    valor: str = ""
    muda: bool = False  # o valor é outro a cada vez
    duplo: bool = False
    abre: bool = False  # ao ensinar, este clique só abriu a tela onde a pessoa preencheu: não precisa de cartão
    lugar: Lugar | None = None
    programa: str = ""  # vazio: o da lição
    depois: str = ""  # “enter”: em escrever, a pessoa saiu do campo com Enter
    # Os campos que o programa preencheu em seguida. Em escrever, o próprio campo entra se o código virou o nome nele.
    # Em teclas, é o campo em que ela estava, como o do número do pedido.
    calcula: tuple[str, ...] = ()
    etapa: str = ""  # o nome que a pessoa vê na lista, quando um passo dela começa aqui
    endereco: str = ""  # em abrir: o site
    arquivo: str = ""  # em abrir: o documento, com “*” no lugar do que é outro a cada vez
    espera: bool = False  # em abrir: o passo anterior já abre, ou continua aberto de antes. É só esperar aparecer
    entrar: bool = False  # faz parte do login: só acontece se o programa pedir
    # Só na aula: veio de um clique numa tabela, e quem ensina ainda pode dizer se é sempre essa linha.
    da_tabela: bool = field(default=False, compare=False)

    def descrever(self) -> str:
        if self.acao == "abrir":
            return f"abrir {self.alvo}{', o que acabou de baixar' if '*' in self.arquivo else ''}"
        if self.acao == "clicar":
            return f"{'dois cliques' if self.duplo else 'clicar'} em {self.alvo or 'um ponto sem nome'}"
        if self.acao == "teclas":
            return f"apertar {self.alvo}" + (f" em {self.calcula[0]}, que o programa preenche" if self.calcula else "")
        if self.acao == "completar" and self.alvo == PLANILHA:
            return f"{self.alvo}: {self.valor or 'muda a cada vez'}"
        if self.acao == "completar":
            return f"{self.alvo}: {'quem digita é você' if self.alvo == SENHA else 'muda a cada vez'}"
        if self.entrar:
            return f"{self.alvo or 'campo sem nome'}: quem digita é você"
        como = "muda a cada vez" if self.muda else datas.dizer(self.valor) or f"sempre “{self.valor}”"
        return f"{self.alvo or 'campo sem nome'}: {como}"

    def descrever_agora(self) -> str:
        """Enquanto a pessoa faz: o que ela acabou de pôr no campo."""
        if self.acao == "completar":
            return f"{self.alvo}: {self.valor}" if self.alvo == PLANILHA and self.valor else self.alvo
        return f"{self.alvo or 'campo sem nome'}: {self.valor}" if self.acao == "escrever" else self.descrever()


@dataclass(frozen=True)
class Licao:
    tipo: str  # onde, como ou valor
    quando: tuple[str, ...]  # o que a pessoa diz. O primeiro é o nome, e os outros são apelidos
    programa: str = ""
    janela: str = ""
    passos: tuple[Passo, ...] = ()
    campo: str = ""  # em valor
    de: str = ""
    para: str = ""
    criada: str = ""
    nao: tuple[str, ...] = ()  # pedidos parecidos que ela disse que são outra coisa
    arquivo: str = field(default="", compare=False)

    @property
    def nome(self) -> str:
        return self.quando[0] if self.quando else self.campo

    @property
    def alvo(self) -> Passo:
        return self.passos[0]

    @property
    def muda(self) -> bool:
        """Alguma coisa nela é diferente a cada vez? O login não conta: esse é sempre com a pessoa."""
        return any((p.muda or p.acao == "completar") and not p.entrar for p in self.passos)

    def descrever(self) -> str:
        onde = f" ({self.janela})" if self.janela else ""
        if self.tipo == "onde":
            alvo = self.alvo.alvo or "um lugar sem nome"
            return f"“{self.nome}” fica em {alvo}{onde}"
        if self.tipo == "valor":
            return f"{self.campo}: “{self.para}”, e não “{self.de}”{onde}"
        tambem = f" (ou {', '.join(f'“{q}”' for q in self.quando[1:])})" if len(self.quando) > 1 else ""
        return f"{self.nome}{tambem}: " + "; ".join(p.descrever() for p in self.passos)


def etapas(passos: Iterable[Passo]) -> list[tuple[str, list[int]]]:
    """Os passos juntos, como a pessoa vê na lista: (o nome da etapa, as posições dos passos dela)."""
    juntos: list[tuple[str, list[int]]] = []
    for i, p in enumerate(passos):
        if p.etapa or not juntos:
            juntos.append((p.etapa or "Começo", []))
        juntos[-1][1].append(i)
    return juntos


# --- comparar o que a pessoa diz com o que ela ensinou ---


def _comeco(palavra: str) -> str:
    """“baixar”, “baixa” e “baixei” viram “baix”. Verbo curto muda antes: “abrir” e “abre” viram “abr”."""
    p = palavra[:-1] if len(palavra) > 4 and palavra.endswith("s") else palavra
    curto = len(p) == 4 or len(p) == 5 and p.endswith(("ar", "er", "ir"))
    return p[:3] if curto else p[:4]


def _palavras(frase: str) -> list[str]:
    """As que importam, sem repetir. “Dar” e “dá” não contam: o que importa é a baixa."""
    limpas = (p for p in normalizar(frase).split() if p not in VAZIAS and not any(c.isdigit() for c in p))
    return list(dict.fromkeys(limpas))


def radicais(frase: str) -> set[str]:
    """As palavras que importam, só com o começo."""
    return {_comeco(p) for p in _palavras(frase)}


def _mesma(a: str, b: str) -> bool:
    """“Sabweb” e “Saibweb”: quem transcreve a fala escreve o nome do sistema de um jeito diferente a cada vez."""
    if _comeco(a) == _comeco(b):
        return True
    return min(len(a), len(b)) > 4 and a[0] == b[0] and SequenceMatcher(None, a, b).ratio() >= 0.8


def _achadas(ditas: list[str], onde: Iterable[str]) -> set[str]:
    """Quais das palavras ditas estão ali, do mesmo jeito ou quase."""
    onde = list(onde)
    return {p for p in ditas if any(_mesma(p, q) for q in onde)}


def parecidas(ensinado: str, dito: str) -> float:
    """De 0 a 1: quanto do que foi ensinado aparece no que foi dito."""
    a = _palavras(ensinado)
    return len(_achadas(a, _palavras(dito))) / len(a) if a else 0.0


def mesma_janela(ensinada: str, titulo: str) -> bool:
    """O título costuma trazer número de pedido, data e nome de cliente: valem só as palavras fixas.

    Um título pode ter palavras a mais, mas não outras: “Contas a Pagar” não é “Contas a Receber”.
    """
    a, b = (
        {p for p in normalizar(t).split() if p not in VAZIAS and not any(c.isdigit() for c in p)}
        for t in (ensinada, titulo)
    )
    if not a or not b:
        return normalizar(ensinada) == normalizar(titulo)
    return a <= b or b <= a


def generalizar(frase: str, valores: Iterable[str] = ()) -> str:
    """“dar baixa no boleto 4512 da Padaria Sol” vira “dar baixa no boleto”: o que muda não faz parte do nome."""
    limpa = " ".join(frase.split()).strip(" .,!?;:")
    for v in sorted((v for v in valores if len(v.strip()) > 1), key=len, reverse=True):
        limpa = re.sub(re.escape(v.strip()), " ", limpa, flags=re.IGNORECASE)
    limpa = re.sub(r"\S*\d\S*", " ", limpa)
    palavras = limpa.split()
    while palavras and normalizar(palavras[-1]) in VAZIAS:
        palavras.pop()
    return " ".join(palavras)[:80] or " ".join(frase.split())[:80]


def _assunto(licao: Licao) -> set[str]:
    """As palavras dos passos: janelas, menus, campos e o nome que a pessoa deu a cada um."""
    textos = [t for p in licao.passos for t in (p.janela, p.etapa, p.alvo if p.acao != "teclas" else "")]
    return {palavra for t in textos for palavra in _palavras(t)}


# --- arquivo ---


def _aspas(texto: str) -> str:
    return json.dumps(texto, ensure_ascii=False)  # o texto entre aspas do JSON também é TOML


def escrever(licao: Licao, com_exemplos: bool = True) -> str:
    """O texto do arquivo. Sem exemplos, não leva valor que muda nem figura: serve para mostrar a outras pessoas."""
    linhas = [
        "# Lição do Piko. Pode corrigir à mão: ele lê de novo sozinho.",
        f"tipo = {_aspas(licao.tipo)}",
        f"quando = [{', '.join(map(_aspas, licao.quando))}]",
    ]
    if licao.nao:
        linhas.append(f"nao = [{', '.join(map(_aspas, licao.nao))}]  # parecem, mas são outra coisa")
    for nome in ("programa", "janela", "campo", "de", "para", "criada"):
        if valor := getattr(licao, nome):
            linhas.append(f"{nome} = {_aspas(valor)}")
    for p in licao.passos:
        linhas += ["", "[[passos]]"]
        if p.etapa:
            linhas.append(f"etapa = {_aspas(p.etapa)}")
        linhas += [f"janela = {_aspas(p.janela)}", f"{p.acao} = {_aspas(p.alvo)}"]
        if p.endereco and com_exemplos:
            linhas.append(f"endereco = {_aspas(p.endereco)}")
        if p.arquivo and com_exemplos:
            linhas.append(f"arquivo = {_aspas(p.arquivo)}  # o * é a parte que muda: vale o mais novo")
        if p.espera:
            linhas.append("espera = true  # não abre de novo: só espera a janela aparecer")
        if p.entrar:
            linhas.append("entrar = true  # login: só se o programa pedir, e quem digita é a pessoa")
        if p.programa:
            linhas.append(f"programa = {_aspas(p.programa)}")
        if p.acao == "escrever":
            if com_exemplos or not (p.muda or p.entrar):
                linhas.append(f"valor = {_aspas(p.valor)}")
            linhas.append(f"muda = {'true' if p.muda else 'false'}  # true: o valor é outro a cada vez")
        if p.depois:
            linhas.append(f"depois = {_aspas(p.depois)}  # sai do campo com esta tecla")
        if p.calcula:
            nomes = ", ".join(map(_aspas, p.calcula))
            linhas.append(f"calcula = [{nomes}]  # o programa preenche sozinho. Se não preencher, ele para")
        if p.acao == "completar" and p.valor and com_exemplos:
            o_que = (
                "o que a pessoa fez nela" if p.alvo == PLANILHA else "só um exemplo: a célula em que a pessoa clicou"
            )
            linhas.append(f"valor = {_aspas(p.valor)}  # {o_que}")
        if p.duplo:
            linhas.append("duplo = true")
        if p.abre:
            linhas.append("abre = true  # só abre a tela do passo seguinte: não pede autorização")
        if p.lugar:
            figura = f", figura = {_aspas(p.lugar.figura)}" if com_exemplos and p.lugar.figura else ""
            linhas.append(f"lugar = {{ canto = {_aspas(p.lugar.canto)}, x = {p.lugar.x}, y = {p.lugar.y}{figura} }}")
    return "\n".join(linhas) + "\n"


def _texto(dados: dict, nome: str, onde: str) -> str:
    valor = dados.get(nome, "")
    if not isinstance(valor, str):
        raise LicaoInvalida(f"{onde}: “{nome}” é um texto entre aspas")
    return valor


def _passo(dados: dict, onde: str) -> Passo:
    acoes = [a for a in ACOES if a in dados]
    if len(acoes) != 1:
        raise LicaoInvalida(f"{onde}: use um destes: {', '.join(ACOES)}")
    lugar = None
    if bruto := dados.get("lugar"):
        try:
            lugar = Lugar(str(bruto["canto"]), int(bruto["x"]), int(bruto["y"]), str(bruto.get("figura", "")))
        except (KeyError, TypeError, ValueError):
            raise LicaoInvalida(f"{onde}: “lugar” precisa de canto, x e y") from None
        if lugar.canto not in CANTOS:
            raise LicaoInvalida(f"{onde}: “canto” é um destes: {', '.join(CANTOS)}")
    depois, calcula = _texto(dados, "depois", onde), dados.get("calcula", [])
    if depois not in ("", "enter", "tab"):
        raise LicaoInvalida(f"{onde}: “depois” é enter ou tab")
    if not isinstance(calcula, list) or not all(isinstance(c, str) for c in calcula):
        raise LicaoInvalida(f"{onde}: “calcula” é uma lista de campos")
    return Passo(
        acao=acoes[0],
        alvo=_texto(dados, acoes[0], onde),
        janela=_texto(dados, "janela", onde),
        valor=_texto(dados, "valor", onde),
        muda=dados.get("muda") is True,
        duplo=dados.get("duplo") is True,
        abre=dados.get("abre") is True,
        programa=_texto(dados, "programa", onde),
        depois=depois,
        calcula=tuple(calcula),
        lugar=lugar,
        etapa=_texto(dados, "etapa", onde),
        endereco=_texto(dados, "endereco", onde),
        arquivo=_texto(dados, "arquivo", onde),
        espera=dados.get("espera") is True,
        entrar=dados.get("entrar") is True,
    )


def _lista(dados: dict, chave: str, nome: str) -> tuple[str, ...]:
    achada = dados.get(chave, [])
    if not isinstance(achada, list) or not all(isinstance(q, str) for q in achada):
        raise LicaoInvalida(f"{nome}: “{chave}” é uma lista de textos")
    return tuple(q.strip() for q in achada if q.strip())


def interpretar(conteudo: str, nome: str) -> Licao:
    try:
        dados = tomllib.loads(conteudo)
    except tomllib.TOMLDecodeError as erro:
        raise LicaoInvalida(f"{nome}: {erro}") from None
    tipo = dados.get("tipo")
    if tipo not in ("onde", "como", "valor"):
        raise LicaoInvalida(f"{nome}: “tipo” é onde, como ou valor")
    passos = dados.get("passos", [])
    if not isinstance(passos, list) or not all(isinstance(p, dict) for p in passos):
        raise LicaoInvalida(f"{nome}: cada passo começa com [[passos]]")
    licao = Licao(
        tipo=tipo,
        quando=_lista(dados, "quando", nome),
        nao=_lista(dados, "nao", nome),
        passos=tuple(_passo(p, f"{nome}, passo {i}") for i, p in enumerate(passos, 1)),
        arquivo=nome,
        **{n: _texto(dados, n, nome) for n in ("programa", "janela", "campo", "de", "para", "criada")},
    )
    if tipo == "valor" and not (licao.campo and licao.de and licao.para):
        raise LicaoInvalida(f"{nome}: faltam “campo”, “de” e “para”")
    if tipo != "valor" and not (licao.quando and licao.passos):
        raise LicaoInvalida(f"{nome}: faltam “quando” e os passos")
    return licao


class Licoes:
    """As lições guardadas. Lê a pasta de novo quando um arquivo muda."""

    def __init__(self, pasta: Path | None = None, prontas: Path | None = PRONTAS):
        self.pasta = pasta or pasta_de_dados() / "licoes"
        self.prontas = prontas
        self._vistos: tuple | None = None  # None: ler de novo
        self._lista: list[Licao] = []
        self.apelidos: dict[str, str] = {}  # o que a pessoa chama de outro jeito, em todos os pedidos

    def _arquivos(self) -> list[Path]:
        pastas = [p for p in (self.pasta, self.prontas) if p and p.is_dir()]
        return [a for p in pastas for a in sorted(p.glob("*.toml"))]

    @property
    def lista(self) -> list[Licao]:
        """As da pessoa primeiro: se houver uma pronta sobre a mesma coisa, vale a dela."""
        arquivos = self._arquivos()
        vistos = tuple((str(a), a.stat().st_mtime_ns, a.stat().st_size) for a in arquivos)
        if vistos != self._vistos:
            self._lista = []
            for a in arquivos:
                try:
                    licao = interpretar(a.read_text(encoding="utf-8-sig"), a.stem)
                    self._lista.append(replace(licao, arquivo=str(a)))
                except (LicaoInvalida, OSError, UnicodeDecodeError) as erro:
                    logging.getLogger("piko").warning("lição com problema: %s", erro)
            self._vistos = vistos
        return self._lista

    def guardar(self, licao: Licao) -> Licao:
        """Ensinar de novo a mesma coisa troca a lição antiga: vale a última palavra da pessoa."""
        for antiga in list(self.lista):
            if not self._minha(antiga) or not self._mesmo_assunto(antiga, licao):
                continue
            if licao.tipo == "onde" and antiga.alvo == licao.alvo:  # outro jeito de chamar o mesmo botão
                licao = replace(licao, quando=tuple(dict.fromkeys((*antiga.quando, *licao.quando))))
            Path(antiga.arquivo).unlink(missing_ok=True)
        licao = replace(licao, criada=licao.criada or dt.date.today().isoformat())
        self.pasta.mkdir(parents=True, exist_ok=True)
        base = "-".join(normalizar(f"{licao.tipo} {licao.nome}").split())[:50].strip("-") or licao.tipo
        base, n = re.sub(r"[^a-z0-9-]", "", base), 1
        while (arquivo := self.pasta / (f"{base}.toml" if n == 1 else f"{base}-{n}.toml")).exists():
            n += 1
        arquivo.write_text(escrever(licao), encoding="utf-8")
        self._vistos = None  # no Windows, dois arquivos seguidos podem ter a mesma hora e o mesmo tamanho
        return replace(licao, arquivo=str(arquivo))

    def _minha(self, licao: Licao) -> bool:
        return Path(licao.arquivo).parent == self.pasta

    @staticmethod
    def _mesmo_assunto(a: Licao, b: Licao) -> bool:
        if a.tipo != b.tipo or a.programa != b.programa:
            return False
        if a.tipo == "valor":
            mesmo = normalizar(a.campo) == normalizar(b.campo) and mesma_janela(a.janela, b.janela)
            # “A, e não B” cancela “B, e não A”: senão uma desfaria a outra para sempre.
            return mesmo and normalizar(b.de) in (normalizar(a.de), normalizar(a.para))
        if a.tipo == "onde" and a.alvo == b.alvo and mesma_janela(a.janela, b.janela):
            return True
        nomes = {normalizar(q) for q in a.quando} & {normalizar(q) for q in b.quando}
        return bool(nomes) and (a.tipo == "como" or mesma_janela(a.janela, b.janela))

    def apagar(self, licao: Licao) -> None:
        if self._minha(licao):
            Path(licao.arquivo).unlink(missing_ok=True)
            self._vistos = None

    # --- apelidos ---

    def _mudar(self, licao: Licao, **novos) -> Licao:
        """Troca uma parte da lição, no mesmo arquivo."""
        nova = replace(licao, **novos)
        if not self._minha(licao):  # veio com o programa: a mudança fica numa cópia da pessoa
            return self.guardar(nova)
        Path(licao.arquivo).write_text(escrever(nova), encoding="utf-8")
        self._vistos = None
        return nova

    def apelidar(self, licao: Licao, dito: str) -> Licao:
        """A pessoa disse que é a mesma tarefa: da próxima vez, com essas palavras, ele não pergunta mais."""
        apelido = generalizar(dito)
        if not radicais(apelido) or any(radicais(q) == radicais(apelido) for q in licao.quando):
            return licao
        return self._mudar(licao, quando=(*licao.quando, apelido), nao=tuple(q for q in licao.nao if q != apelido))

    def nao_e(self, licao: Licao, dito: str) -> Licao:
        """Não é essa: não pergunta de novo com as mesmas palavras."""
        dito = generalizar(dito)
        return licao if dito in licao.nao else self._mudar(licao, nao=(*licao.nao, dito)[-20:])

    # --- procurar ---

    def _claro(self, dito: str) -> str:
        """Com o nome de sempre no lugar do apelido."""
        for apelido, nome in self.apelidos.items():
            if normalizar(apelido) and f" {normalizar(apelido)} " in f" {normalizar(dito)} ":
                dito = f" {normalizar(dito)} ".replace(f" {normalizar(apelido)} ", f" {nome} ").strip()
        return dito

    def _da_janela(self, tipo: str, programa: str, titulo: str) -> list[Licao]:
        return [
            licao
            for licao in self.lista
            if licao.tipo == tipo
            and (not licao.programa or licao.programa == programa)
            and (not licao.janela or mesma_janela(licao.janela, titulo))
        ]

    def onde(self, nome: str, programa: str, titulo: str, exato: bool = False) -> Licao | None:
        """O lugar que a pessoa já mostrou para isso, nesta janela. `exato`: só se ela usou as mesmas palavras."""
        achadas = self._da_janela("onde", programa, titulo)
        exatas = [x for x in achadas if any(normalizar(q) == normalizar(nome) for q in x.quando)]
        if exato:
            return exatas[0] if exatas else None
        iguais = [x for x in achadas if any(radicais(q) and radicais(q) == radicais(nome) for q in x.quando)]
        return next(iter(exatas or iguais), None)

    def lugares(self, programa: str, titulo: str) -> list[Licao]:
        return self._da_janela("onde", programa, titulo)

    def valores(self, programa: str, titulo: str) -> list[Licao]:
        return self._da_janela("valor", programa, titulo)

    def nomes_corrigidos(self) -> list[str]:
        """O nome certo de cada correção que parece engano de ouvido: “Pradu” virou “Prado”. As mais novas primeiro.

        “Matriz” que virou “Filial” é escolha da pessoa, e não palavra mal entendida."""
        certos = []
        for x in sorted((x for x in self.lista if x.tipo == "valor"), key=lambda x: x.criada, reverse=True):
            de, para = normalizar(x.de), normalizar(x.para)
            if len(para) <= 60 and not re.search(r"\d{3}", para) and SequenceMatcher(None, de, para).ratio() >= 0.6:
                certos.append(x.para)
        return list(dict.fromkeys(certos))

    def tarefas(self, pedido: str) -> list[Licao]:
        """As tarefas que têm a ver com o pedido, da mais parecida para a menos."""
        pedido = self._claro(pedido)
        notas = [(max(parecidas(q, pedido) for q in x.quando), x) for x in self.lista if x.tipo == "como"]
        return [x for nota, x in sorted(notas, key=lambda par: -par[0]) if nota >= 0.6][:4]

    def talvez(self, pedido: str) -> Licao | None:
        """A tarefa de que ela pode estar falando com outras palavras. Só serve para perguntar.

        “Exportar relatório do Saibweb” tem uma palavra só de “exportar a base de vendas”. Mas o nome do sistema e o do
        menu estão nos passos, e contam quase tanto quanto o nome da tarefa."""
        ditas, notas = _palavras(self._claro(pedido)), []
        for x in self.lista:
            if x.tipo != "como" or any(radicais(q) == radicais(pedido) for q in x.nao):
                continue
            no_nome = _achadas(ditas, (p for q in x.quando for p in _palavras(q)))
            no_resto = _achadas([p for p in ditas if p not in no_nome], _assunto(x))
            if no_nome and len(no_nome | no_resto) > 1:
                notas.append(((len(no_nome) + 0.8 * len(no_resto)) / len(ditas), x))
        melhor = max(notas, key=lambda par: par[0], default=(0.0, None))
        return melhor[1] if melhor[0] > 0.59 else None

    def aberto_como(self, nome: str) -> Passo | None:
        """O programa ou o site que ela abriu numa aula, pelo nome que ela usa: “abre o Saibweb”."""
        ditas = _palavras(self._claro(nome))
        for x in self.lista:
            for p in x.passos:
                if p.acao == "abrir" and "*" not in p.arquivo and ditas:
                    if _achadas(ditas, _palavras(f"{p.alvo} {p.etapa}")) == set(ditas):
                        return replace(p, programa=p.programa or x.programa)
        return None

    def igual(self, pedido: str) -> Licao | None:
        """A tarefa que a pessoa pediu com as mesmas palavras. Essa nem precisa da IA, se nada muda nela."""
        dito, quais = radicais(self._claro(pedido)), numeros(pedido)
        for x in self.lista:
            if x.tipo == "como" and dito and any(radicais(q) == dito and quais <= numeros(q) for q in x.quando):
                return x
        return None

    def para_o_projeto(self) -> str:
        """Todas num texto só, sem os valores de exemplo, para mandar a quem cuida do código."""
        return "\n".join(escrever(x, com_exemplos=False) for x in self.lista if self._minha(x))
