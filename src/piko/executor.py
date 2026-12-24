"""O executor: abre a tela, preenche, relê para conferir e só salva com autorização."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PureWindowsPath

from . import direto
from .cerebro import Item
from .formatos import iguais
from .mao import ErroMao, Mao
from .perfil import Perfil, ler_mapa
from .tela import Caixa, Campo, Tela, TelaMudou, ler
from .texto import contem, normalizar


class NaoDeu(Exception):
    """Parada segura, com uma explicação para quem está usando."""


@dataclass(frozen=True)
class Resultado:
    rotulo: str
    esperado: str
    lido: str
    ok: bool
    motivo: str = ""


# --- janela e leitura ----------------------------------------------------------


def achar_janela(mao: Mao, titulo: str) -> dict | None:
    """A única janela com esse pedaço de título. Duas parecidas param tudo: não chuta."""
    procurado = normalizar(titulo)
    achadas = [j for j in mao.janelas() if procurado in normalizar(j.get("title", ""))]
    exatas = [j for j in achadas if normalizar(j["title"]) == procurado]
    if len(exatas) == 1:
        return exatas[0]
    if len(achadas) > 1:
        nomes = "; ".join(j["title"] for j in achadas)
        raise NaoDeu(f"há {len(achadas)} janelas com “{titulo}” no título: {nomes}. Feche as outras")
    return achadas[0] if achadas else None


def ler_janela(
    mao: Mao,
    janela_id: str,
    perfil: Perfil | None = None,
    desenhados: Callable[[Tela, bool], list[tuple[str, Caixa]]] = lambda tela, de_perto: [],
) -> Tela:
    """`desenhados` lê pela imagem o que faltou, se faltou. De perto, se ainda ficou campo sem nome."""

    def arvore(passageiros: tuple[str, ...], **prazo) -> dict:
        try:
            return mao.arvore(janela_id, **prazo)
        except ErroMao as erro:
            if erro.codigo not in passageiros:
                raise
            time.sleep(1)  # ler de novo não muda nada na tela
            return mao.arvore(janela_id, **prazo)

    # Programa que acabou de abrir ainda não responde, ou troca de partes no meio da leitura.
    dados = arvore(("TIMEOUT", "ACTION_FAILED"))
    if not dados.get("complete"):
        # Navegador demora a montar a árvore na primeira leitura.
        dados = arvore(("ACTION_FAILED",), prazo_ms=30000)
    tela = ler(dados)
    mapa = ler_mapa(perfil) if perfil else None
    if mapa:
        if mapa["assinatura"] != tela.assinatura:
            raise NaoDeu(f"a tela mudou desde o mapa. Refaça com: piko mapear {perfil.nome}")
        tela = ler(dados, mapa["rotulos"])
    if escritos := desenhados(tela, False):
        rotulos = mapa["rotulos"] if mapa else None
        lida = ler(dados, rotulos, escritos)
        if any(c.tipo in ("texto", "lista") for c in lida.sem_nome):
            lida = ler(dados, rotulos, desenhados(tela, True))
        return lida
    return tela


def pronta(tela: Tela) -> Tela:
    """Recusa a tela que não dá para preencher com segurança."""
    if tela.escondida:
        raise NaoDeu("a janela está minimizada. Deixe-a aberta na tela")
    if not tela.completa:
        raise NaoDeu("não consegui ler a tela inteira. Espere ela terminar de carregar e tente de novo")
    if not tela.campos:
        raise NaoDeu("não achei nenhum campo nessa janela. Rode “piko diagnostico” para ver as opções")
    return tela


def abrir(mao: Mao, perfil: Perfil, perguntar: Callable[[str], str]) -> str:
    """Deixa a janela do perfil aberta e devolve o id dela. Se já estiver aberta, só usa."""
    if janela := achar_janela(mao, perfil.janela):
        return janela["id"]
    if not perfil.programa and not perfil.passos:
        raise NaoDeu(f"não há janela com “{perfil.janela}” no título. Abra o programa e tente de novo")
    if not perfil.programa:
        raise NaoDeu("os passos de [abrir] precisam de “programa”, para eu saber em qual janela clicar")
    pid = mao.abrir(perfil.programa, list(perfil.argumentos), perfil.espera, perfil.pasta).get("pid")
    seguir(mao, perfil.passos, perfil, perguntar, pid)
    return _esperar_janela(mao, perfil.janela, perfil.espera)["id"]


def _esperar_janela(mao: Mao, titulo: str, segundos: float) -> dict:
    limite = time.monotonic() + segundos
    while True:
        if janela := achar_janela(mao, titulo):
            return janela
        if time.monotonic() > limite:
            raise NaoDeu(f"esperei {segundos:.0f} s e a janela “{titulo}” não apareceu")
        time.sleep(0.2)


def seguir(mao: Mao, passos, perfil: Perfil, perguntar: Callable[[str], str], pid: int | None = None) -> None:
    """Executa os passos do perfil: clicar por nome, atalho, esperar janela ou pausar."""
    for passo in passos:
        ((acao, valor),) = passo.items()
        if acao == "pausar":
            # Login e senha são sempre com a pessoa.
            perguntar(f"{valor} ")
        elif acao == "esperar":
            _esperar_janela(mao, valor, perfil.espera)
        elif acao == "teclas":
            janelas = _janelas_do_programa(mao, perfil, pid)
            if not janelas:
                raise NaoDeu(f"não achei a janela do programa para apertar {valor}")
            mao.teclas(valor, janelas[0]["id"])
        else:
            _clicar_por_nome(mao, valor, perfil, pid)


def _janelas_do_programa(mao: Mao, perfil: Perfil, pid: int | None) -> list[dict]:
    """Só as janelas do programa do perfil. A que está em uso vem primeiro.

    Nunca cai na janela que calhou de estar na frente: um “Salvar” de outro
    programa não pode ser clicado por engano.
    """
    abertas = [j for j in mao.janelas() if not j.get("minimized")]
    titulo = normalizar(perfil.janela)
    executavel = normalizar(PureWindowsPath(perfil.programa).stem) if perfil.programa else ""
    donos = {j["pid"] for j in abertas if titulo in normalizar(j.get("title", ""))}
    if pid is not None:
        donos.add(pid)
    if not donos & {j["pid"] for j in abertas} and executavel:
        donos |= {j["pid"] for j in abertas if normalizar(PureWindowsPath(j.get("app_name", "")).stem) == executavel}
    return sorted((j for j in abertas if j["pid"] in donos), key=lambda j: not j.get("is_focused"))


def _clicar_por_nome(mao: Mao, nome: str, perfil: Perfil, pid: int | None) -> None:
    limite = time.monotonic() + perfil.espera
    while True:
        for janela in _janelas_do_programa(mao, perfil, pid):
            try:
                botao = ler(mao.arvore(janela["id"])).botao(nome)
            except ErroMao:
                continue  # a janela pode ter fechado entre uma leitura e outra
            if botao and not botao.travado:
                mao.clicar(botao.ref)
                return
        if time.monotonic() > limite:
            raise NaoDeu(f"não achei um botão ou menu chamado “{nome}”")
        time.sleep(0.2)


# --- preencher -----------------------------------------------------------------


def preencher(
    mao: Mao, tela: Tela, itens: list[Item], perfil: Perfil, reler: Callable[[], Tela] | None = None
) -> tuple[Tela, list[Resultado]]:
    """Preenche e relê a tela do zero para conferir. Para no primeiro campo que falhar."""
    falha: dict[str, str] = {}
    for posicao, item in enumerate(itens):
        campo = item.campo
        if _ja_esta(campo, item):
            continue
        try:
            _aplicar(mao, tela, campo, item, perfil)
        except ErroMao as erro:
            falha[campo.id] = _explicar(erro)
            if erro.codigo == "ACTION_FAILED":
                continue  # pode ser só máscara: “12345678” virou “12.345.678”. A releitura decide
            falha.update({i.campo.id: "não cheguei nele" for i in itens[posicao + 1 :]})
            break
    depois = reler() if reler else ler_janela(mao, tela.janela, perfil)
    return depois, conferir(tela, depois, itens, falha)


def _ja_esta(campo: Campo, item: Item) -> bool:
    return iguais(item.valor, campo.valor, item.tipo)


def _aplicar(mao: Mao, tela: Tela, campo: Campo, item: Item, perfil: Perfil) -> None:
    modo = perfil.ajuste(campo.rotulo).modo or perfil.modo
    if campo.tipo == "marcar":
        mao.marcar(campo.ref, item.valor == "sim")
    elif campo.tipo == "opcao":
        if item.valor == "sim":  # opção se desliga escolhendo outra
            mao.clicar(campo.ref)
    elif campo.tipo == "lista":
        if not item.valor:
            raise ErroMao("SEM_OPCAO", "não sei esvaziar uma lista")
        try:
            mao.escolher(campo.ref, item.valor)
        except ErroMao as erro:
            # Lista que só abre com foco: repete com teclado, porque nada tinha sido enviado.
            if erro.codigo != "POLICY_DENIED":
                raise
            mao.escolher(campo.ref, item.valor, com_teclado=True)
    elif modo == "teclado":
        mao.digitar(campo.ref, item.valor, tela.janela)
    elif not (c := campo.caixa) or not direto.escrever(tela.janela, c.x + c.largura / 2, c.meio, item.valor):
        mao.escrever(campo.ref, item.valor)


def _explicar(erro: ErroMao) -> str:
    return {
        "ELEMENT_NOT_FOUND": "essa opção não existe na lista",
        "AMBIGUOUS_TARGET": "há outro campo idêntico e não dá para saber qual é",
        "STALE_REF": "o campo sumiu ou mudou antes de eu escrever",
        "POLICY_DENIED": 'o programa só aceita teclado. Use modo = "teclado" no perfil',
        "PERM_DENIED": "o programa roda como administrador. Rode o Piko como administrador também",
        "ACTION_FAILED": "o programa recusou ou trocou o valor",
    }.get(erro.codigo, str(erro))


def conferir(antes: Tela, depois: Tela, itens: list[Item], falha: dict[str, str]) -> list[Resultado]:
    mesma = antes.assinatura == depois.assinatura
    por_id = {c.id: c for c in depois.campos}
    resultados = []
    for item in itens:
        campo = item.campo
        if mesma:
            atual = por_id.get(campo.id)
        else:
            # Apareceu ou sumiu campo no meio do caminho: só vale nome que seja único.
            iguais_ = [c for c in depois.campos if normalizar(c.rotulo) == normalizar(campo.rotulo)]
            atual = iguais_[0] if len(iguais_) == 1 and campo.rotulo else None
        lido = atual.valor if atual else ""
        ok = atual is not None and iguais(item.valor, lido, item.tipo)
        motivo = falha.get(campo.id, "")
        if not ok and not motivo:
            motivo = "não achei o campo para conferir" if atual is None else "o campo ficou com outro valor"
        resultados.append(Resultado(campo.rotulo, item.valor, lido, ok, "" if ok else motivo))
    return resultados


# --- salvar --------------------------------------------------------------------


def salvar(mao: Mao, tela: Tela, itens: list[Item], perfil: Perfil) -> tuple[str, str]:
    """Clica em salvar uma vez e procura a prova. Devolve (estado, explicação).

    Estados: "salvo", "recusado" ou "incerto". Incerto nunca é repetido
    sozinho: repetir poderia gravar o mesmo pedido duas vezes.
    """
    botao = tela.botao(perfil.botao_salvar)
    if not botao:
        raise NaoDeu(f"não achei um único botão “{perfil.botao_salvar}” na tela")
    if botao.travado:
        raise NaoDeu(f"o botão “{botao.rotulo}” está desativado. Falta algum campo?")

    antes = set(_textos_do_programa(mao, tela.janela))
    try:
        mao.clicar(botao.ref)
    except ErroMao as erro:
        if erro.pode_repetir:
            raise NaoDeu(f"não consegui clicar em “{botao.rotulo}”: {_explicar(erro)}") from None
        if erro.codigo != "TIMEOUT":
            return "incerto", f"o clique pode ter ido ou não: {erro}"
        # O programa abriu um aviso e só responde quando ele fechar. A prova está na tela.

    limite = time.monotonic() + perfil.espera_salvar
    while True:
        try:
            agora = _textos_do_programa(mao, tela.janela)
            novos = [t for t in agora if t not in antes]
            if perfil.erro and (achado := _com(perfil.erro, novos)):
                return "recusado", achado
            if perfil.sucesso and (achado := _com(perfil.sucesso, novos)):
                return "salvo", achado
            if perfil.sucesso and _com(perfil.sucesso, agora) and _esvaziou(mao, tela, itens, perfil):
                # A mensagem é sempre igual e já estava lá; a prova é a tela ter sido limpa.
                return "salvo", "a tela foi limpa para o próximo"
        except (ErroMao, TelaMudou, NaoDeu):
            pass  # a janela pode fechar ou se redesenhar logo depois de salvar
        if time.monotonic() > limite:
            break
        time.sleep(0.15)
    if not perfil.sucesso:
        return "incerto", "o perfil não diz qual texto aparece quando salva ([salvar] sucesso)"
    return "incerto", f"cliquei, mas “{perfil.sucesso}” não apareceu em {perfil.espera_salvar} s"


def _textos_do_programa(mao: Mao, janela_id: str) -> list[str]:
    """Textos da janela e dos avisos que o mesmo programa abriu por cima dela."""
    janelas = mao.janelas()
    dono = next((j["pid"] for j in janelas if j["id"] == janela_id), None)
    textos: list[str] = []
    for j in janelas:
        if j["id"] == janela_id or (dono is not None and j["pid"] == dono):
            try:
                textos += ler(mao.arvore(j["id"], prazo_ms=5000)).textos
                if j["id"] != janela_id:
                    textos.append(j.get("title", ""))
            except ErroMao:
                continue
    return textos


def _com(procurado: str, textos) -> str:
    return next((t for t in textos if contem(procurado, t)), "")


def _esvaziou(mao: Mao, tela: Tela, itens: list[Item], perfil: Perfil) -> bool:
    agora = {c.id: c for c in ler_janela(mao, tela.janela, perfil).campos}
    digitados = [i for i in itens if i.valor and i.campo.tipo == "texto"]
    return bool(digitados) and all(i.campo.id in agora and not agora[i.campo.id].valor.strip() for i in digitados)
