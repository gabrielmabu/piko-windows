"""A conversa com o aplicativo do Claude, linha por linha."""

import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import piko
from piko.assistente.conector import FOLEGO, SemPressa, servir


def conversar(*pedidos):
    texto = "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pedidos)
    saida, usadas = io.StringIO(), []

    def usar(nome, dados, _):
        usadas.append((nome, dados))
        return "ok", False, ""

    servir(io.StringIO(texto), saida, usar)
    return usadas, [json.loads(linha) for linha in saida.getvalue().splitlines()]


CONECTOR = """
import subprocess, sys
from piko.assistente.conector import SemPressa, entrada_reservada, servir

def usar(nome, dados):
    outro = subprocess.run([sys.executable, "-c", "print('abriu')"], stdout=subprocess.PIPE, timeout=20)
    return f"{outro.stdout.decode().strip()} {dados['aba']}", False, ""

servir(entrada_reservada(), sys.stdout, SemPressa(usar))
"""


def test_esperar_o_proximo_pedido_nao_para_quem_trabalha():
    """No Windows, abrir um programa ou carregar uma biblioteca ficava parado até chegar outra mensagem. E o acento tem
    de chegar inteiro, seja qual for a língua do Windows."""
    ambiente = {**os.environ, "PYTHONPATH": str(Path(piko.__file__).parents[1]), "PYTHONUTF8": "0"}
    comando = [sys.executable, "-c", CONECTOR]
    pedido = {"id": 1, "method": "tools/call", "params": {"name": "x", "arguments": {"aba": "LIQUIDAÇÕES"}}}
    with subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=ambiente) as conector:
        limite = threading.Timer(60, conector.kill)
        limite.start()
        conector.stdin.write(json.dumps(pedido, ensure_ascii=False).encode() + b"\n")
        conector.stdin.flush()  # e a entrada continua aberta, como a do aplicativo do Claude
        resposta = json.loads(conector.stdout.readline())
        limite.cancel()
        conector.kill()
    assert resposta["result"]["content"][0]["text"] == "abriu LIQUIDAÇÕES", resposta


def test_pedido_desconhecido_responde_e_aviso_nao():
    usadas, respostas = conversar({"id": 1, "method": "nada"}, {"method": "notifications/initialized"})
    assert not usadas and len(respostas) == 1 and respostas[0]["error"]["code"] == -32601
    ferramentas = conversar({"id": 2, "method": "tools/list"})[1][0]["result"]["tools"]
    assert {"excel_achar", "excel_copiar", "excel_salvar"} <= {f["name"] for f in ferramentas}
    assert ferramentas[0]["name"] == "fazer_varios" and "passos" in ferramentas[0]["inputSchema"]["properties"]
    inicio = conversar({"id": 3, "method": "initialize"})[1][0]["result"]
    assert "fazer_varios" in inicio["instructions"] and "seguir_licao" in inicio["instructions"]
    (listar,) = (f for f in ferramentas if f["name"] == "listar_janelas")
    assert "tarefas que a pessoa já ensinou" in listar["description"] and "já vem" not in listar["description"]


def test_cartao_demorado_nao_estoura_o_prazo_do_claude():
    """O aplicativo do Claude desiste aos 60 segundos e fecha o Piko. A pessoa pode levar mais do que isso."""
    assert FOLEGO < 55
    clicou, cartao, threads, feitas = threading.Event(), ["Salvar a planilha por cima?"], set(), []

    def usar(nome, dados):
        threads.add(threading.get_ident())
        feitas.append(nome)
        if nome == "excel_salvar":
            clicou.wait(5)
        return f"fiz {nome}", False, ""

    sem_pressa = SemPressa(usar, lambda: cartao[0], folego=0.05)
    atender = lambda nome: sem_pressa(nome, {}, time.monotonic())  # noqa: E731
    texto, erro, _ = atender("excel_salvar")
    esperando = json.loads(texto)
    assert not erro and (esperando["situacao"], esperando["cartao"]) == ("espera a pessoa", cartao[0])
    assert esperando["agora"] == "andamento" and esperando["fazendo"] == "excel_salvar"
    texto, erro, _ = atender("excel_ler")
    assert erro and "chame andamento" in texto and feitas == ["excel_salvar"]  # não atropela, nem faz duas vezes
    cartao[0] = ""  # ela já clicou, e agora é o Excel que demora
    assert json.loads(atender("andamento")[0])["situacao"] == "continua"
    clicou.set()
    assert atender("andamento") == ("fiz excel_salvar", False, "")
    assert atender("andamento") == ("fiz andamento", False, "")  # nada esperando: aí é com a ferramenta
    assert len(threads) == 1 and threading.get_ident() not in threads


def test_o_que_acabou_sem_ninguem_perguntar_nao_se_perde():
    pode = threading.Event()
    sem_pressa = SemPressa(lambda nome, dados: (pode.wait(5) and nome, False, ""), folego=0.05)
    atender = lambda nome: sem_pressa(nome, {}, time.monotonic())  # noqa: E731
    atender("excel_copiar")
    pode.set()
    sem_pressa.em_curso[2].result(5)
    assert atender("excel_ler")[1]
    assert atender("andamento")[0] == "excel_copiar" and atender("excel_ler")[0] == "excel_ler"


def test_erro_de_uma_ferramenta_nao_trava_as_outras():
    def usar(nome, dados):
        if nome == "ruim":
            raise ValueError("quebrou")
        return nome, False, ""

    atender = SemPressa(usar)
    with pytest.raises(ValueError, match="quebrou"):
        atender("ruim", {}, time.monotonic())
    assert atender("boa", {}, time.monotonic())[0] == "boa"


def test_varios_pedidos_de_uma_vez_cabem_todos_no_prazo():
    """O segundo espera o primeiro acabar, e o prazo dele no aplicativo do Claude já estava correndo."""
    prazos, pode = [], threading.Event()

    def usar(nome, dados):
        pode.wait(5)
        return nome, False, ""

    sem_pressa = SemPressa(usar, folego=1.5)

    def medir(nome, dados, chegou):
        saida = sem_pressa(nome, dados, chegou)
        prazos.append(time.monotonic() - chegou)
        return saida

    pedidos = [{"id": i, "method": "tools/call", "params": {"name": f"t{i}"}} for i in range(4)]
    texto = "".join(json.dumps(p) + "\n" for p in pedidos)
    saida = io.StringIO()
    servir(io.StringIO(texto), saida, medir)
    respostas = [json.loads(r)["result"] for r in saida.getvalue().splitlines()]
    assert json.loads(respostas[0]["content"][0]["text"])["situacao"] == "continua"
    assert all(r["isError"] and "andamento" in r["content"][0]["text"] for r in respostas[1:])
    assert max(prazos) < 2.5, prazos
    pode.set()
