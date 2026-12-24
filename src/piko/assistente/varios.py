"""Vários passos num pedido só.

Pelo aplicativo do Claude, cada ferramenta custa uma volta até a IA, de alguns segundos, e exportar um relatório leva
umas quatro. Aqui ela manda a sequência inteira. Cada passo é a ferramenta de sempre, com as mesmas conferências e os
mesmos cartões, e o primeiro que não sair como devia para tudo.
"""

from __future__ import annotations

import inspect
import json
import time

from ..executor import NaoDeu
from .mesa import ComATela

MAXIMO = 12
ESPERA = 30  # segundos para abrir a janela, ou chegar o arquivo, de que o próximo passo precisa
# Estas escolhem um ponto numa imagem que a IA precisa ter visto, ou só fazem sentido sozinhas.
DE_FORA = {"clicar_em", "arrastar", "apontar", "desenhar", "pedir_para_mostrar", "andamento", "fazer_varios"}
# O aviso destas só informa. O das outras quer dizer que algo pode não ter saído como devia.
INFORMAM = ("ler_", "ver_", "olhar", "excel_ler", "excel_achar", "excel_apagar", "excel_salvar")
# No meio do caminho, a tela inteira só gastaria. O que a IA pediu para saber vai como veio.
INTEIRAS = ("ler_", "ver_", "excel_", "procurar_", "resumir_", "listar_", "seguir_")
SOBRAM = ("tela", "conteudo_da_tela", "janela_nova", "janelas")


def esquema(objeto, texto) -> dict:
    return {
        "name": "fazer_varios",
        "description": (
            "Faz vários passos seguidos, sem voltar aqui entre um e outro. É bem mais rápido: use sempre que já souber "
            "os próximos, como preencher e clicar em Buscar, ou exportar, dar o nome do arquivo e salvar. Cada passo é "
            "uma das outras ferramentas, com os mesmos dados e cartões, menos as que usam um ponto da imagem. Se um "
            "não der certo, para nele e conta. Onde o id ainda não existe, use janela=nova para a que um passo abrir "
            "(o seguinte espera ela aparecer, e o campo vai pelo nome, como Nome), arquivo=novo para o único que "
            "procurar_arquivos achar e planilha=nova para a de ver_planilha."
        ),
        "input_schema": objeto(
            passos={
                "type": "array",
                "items": objeto(
                    ferramenta=texto("nome da ferramenta"),
                    dados={"type": "object", "description": "o que essa ferramenta pede"},
                ),
            }
        ),
    }


def _usa_novo(passo: dict, chave: str) -> bool:
    """A IA ainda não sabe o id: é o que um passo desta sequência trouxer."""
    return (passo.get("dados") or {}).get(chave) in ("nova", "novo")


class Varios:
    """Parte das Ferramentas que encadeia as outras."""

    def encadear(self, dados: dict) -> tuple[str, bool]:
        """(resposta em JSON, deu erro?), como em usar. Quem anota no histórico e pede o cartão é cada passo."""
        self.imagem = ""
        try:
            return json.dumps(self._em_sequencia(dados.get("passos")), ensure_ascii=False), False
        except NaoDeu as erro:
            return json.dumps({"erro": str(erro), **getattr(erro, "lida", {})}, ensure_ascii=False), True

    def _em_sequencia(self, passos: list) -> dict:
        self._conferir_passos(passos)
        total, contados, saida = len(passos), [], {}
        novos: dict[str, str] = {}  # janela, planilha e arquivo que os passos trouxeram
        abriu_no = 0  # o passo que abriu a janela nova
        for n, passo in enumerate(passos, 1):
            nome, dados = passo["ferramenta"], dict(passo.get("dados") or {})
            seguinte = passos[n] if n < total else {}
            if self.parou():
                raise ComATela(f"parei antes do passo {n} de {total}, a pedido da pessoa", {"passos": contados})
            if nome == "esperar" and abriu_no and abriu_no == n - 1 and _usa_novo(seguinte, "janela"):
                contados.append({"passo": n, "ferramenta": nome, "feito": "ela já tinha aberto"})
                abriu_no = n
                continue
            if _usa_novo(passo, "janela") and "janela" not in novos and len(saida.get("janelas_novas") or []) < 2:
                novos |= self._a_que_vai_abrir()
            for chave in ("janela", "planilha", "arquivo"):
                if _usa_novo(passo, chave):
                    if chave not in novos:
                        falta = f"parei antes do passo {n} de {total}: nenhum passo trouxe um só para {chave}"
                        raise ComATela(falta, {"passos": contados})
                    dados[chave] = novos[chave]
            self.fazendo(nome)
            saida, erro = self._um_passo(nome, dados, _usa_novo(seguinte, "arquivo"))
            if saida.get("janela_fechou") and dados.get("janela") == novos.get("janela"):
                novos.pop("janela", None)
            if trouxe := _o_que_trouxe(nome, saida):
                novos |= trouxe
                abriu_no = n if "janela" in trouxe else abriu_no
            # “Nada mudou ainda” é o normal de um Exportar que demora: o passo seguinte já ia esperar a janela.
            vai_esperar = _usa_novo(seguinte, "janela") and (abriu_no == n or "janela" not in novos)
            vai_esperar |= seguinte.get("ferramenta") == "esperar"
            if motivo := _por_que_parar(nome, saida, erro, seguinte, vai_esperar):
                feitos = {"passos": contados, **({"este": saida} if saida else {})}
                raise ComATela(f"parei no passo {n} de {total}, {nome}: {motivo}", feitos)
            if seguinte:
                contados.append({"passo": n, "ferramenta": nome, **_resumir(nome, saida)})
                if self.imagem:  # a IA não vai ver esta: um ponto escolhido numa de antes cairia no lugar errado
                    self.fotos.clear()
        return {"feitos": total, "passos": contados, "ultimo": saida}

    def _conferir_passos(self, passos: list) -> None:
        """Antes do primeiro: descobrir no quarto que faltava um dado deixaria o serviço pela metade."""
        if not isinstance(passos, list) or not 1 <= len(passos) <= MAXIMO:
            raise NaoDeu(f"mande de 1 a {MAXIMO} passos")
        for n, passo in enumerate(passos, 1):
            nome, dados = (passo.get("ferramenta"), passo.get("dados") or {}) if isinstance(passo, dict) else ("", {})
            if not isinstance(nome, str) or nome not in self.aceitam or nome in DE_FORA or not isinstance(dados, dict):
                raise NaoDeu(f"não fiz nada: no passo {n}, {nome or 'sem ferramenta'} não vai dentro desta")
            pede = inspect.signature(getattr(self, f"_{nome}")).parameters.values()
            if faltam := [p.name for p in pede if p.default is p.empty and p.name not in dados]:
                raise NaoDeu(f"não fiz nada: no passo {n}, {nome}, falta {', '.join(faltam)}")

    def _um_passo(self, nome: str, dados: dict, espera_arquivo: bool = False) -> tuple[dict, bool]:
        limite = time.monotonic() + ESPERA
        while True:
            texto, erro = self.usar(nome, dados)
            saida = json.loads(texto)
            if erro or self.parou():
                return saida, erro
            if saida.get("situacao") == "continua":  # o Excel ainda está nisso
                nome, dados = "andamento", {}
            elif espera_arquivo and saida.get("total") == 0 and time.monotonic() < limite:
                time.sleep(1)  # o download ainda está chegando
            else:
                return saida, erro

    def _a_que_vai_abrir(self) -> dict[str, str]:
        limite, saida = time.monotonic() + ESPERA, {}
        while time.monotonic() < limite and not self.parou() and not saida.get("janelas_novas"):
            saida, _ = self._um_passo("esperar", {"segundos": 10})
        return _o_que_trouxe("esperar", saida)


def _o_que_trouxe(nome: str, saida: dict) -> dict[str, str]:
    """O que o passo seguinte pode usar sem a IA ter visto: só quando é um, e não dá para confundir."""
    if nome == "ver_planilha" and (id_ := saida.get("planilha")):
        return {"planilha": id_}
    if nome == "procurar_arquivos" and saida.get("total") == 1:
        return {"arquivo": saida["conteudo_da_tela"]["arquivos"][0]["codigo"]}
    if lida := saida.get("janela_nova"):
        return {"janela": lida["janela"]}
    if len(novas := saida.get("janelas_novas") or []) == 1:
        return {"janela": novas[0]["id"]}
    return {"janela": saida["janela"]} if saida.get("aberto") and saida.get("janela") else {}


def _por_que_parar(nome: str, saida: dict, erro: bool, seguinte: dict, vai_esperar: bool) -> str:
    if erro:
        return str(saida.pop("erro", "deu erro"))
    if saida.get("situacao") == "continua":
        return "a pessoa mandou parar"
    if not seguinte:  # era o último: o que ele tem a dizer já vai na resposta
        return ""
    if tortos := [c["nome"] for c in saida.get("campos", []) if not c.get("conferido", True)]:
        return f"não confirmei {', '.join(tortos)}"
    if falta := saida.get("agora_e_com_voce"):  # a lição tem um passo que só a IA sabe fazer
        return str(falta)
    if nome == "procurar_arquivos" and _usa_novo(seguinte, "arquivo") and saida.get("total") != 1:
        return f"achei {saida.get('total', 0)} arquivos, e precisava de um só"
    if vai_esperar or "aviso" not in saida or nome.startswith(INFORMAM):
        return ""
    return str(saida["aviso"])


def _resumir(nome: str, saida: dict) -> dict:
    return saida if nome.startswith(INTEIRAS) else {k: v for k, v in saida.items() if k not in SOBRAM}
