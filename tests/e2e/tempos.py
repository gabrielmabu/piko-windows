"""Roda outro teste e mostra para onde foi o tempo de cada ferramenta: as esperas, os comandos e o que sobra.

Uso: python tests/e2e/tempos.py tests/e2e/navegador.py CAMINHO_DO_NAVEGADOR
"""

import atexit
import collections
import os
import runpy
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
from piko import direto, leitura, mao  # noqa: E402
from piko.assistente import ferramentas  # noqa: E402

DE_APOIO = {"_ler", "_ler_tela", "_ler_a_nova", "_ler_quando_montar", "_janela", "_fotografar", "_conferir_vista"}
dormir, chamar, usar, sair = time.sleep, mao.Mao.chamar, ferramentas.Ferramentas.usar, os._exit
partes = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0]))
usos = collections.defaultdict(list)
ferramenta, fio = "", 0


def quem_pediu(quadro) -> str:
    """O passo da ferramenta que pediu isto, sem as funções de apoio no caminho."""
    while quadro:
        nome = quadro.f_code.co_name
        if Path(quadro.f_code.co_filename).parent.name == "assistente" and nome not in DE_APOIO:
            return nome.strip("<>")
        quadro = quadro.f_back
    return "?"


def anotar(o_que: str, segundos: float) -> None:
    if ferramenta and threading.get_ident() == fio:
        soma = partes[ferramenta][o_que]
        soma[0] += 1
        soma[1] += segundos


def dormir_medido(segundos):
    comeco = time.perf_counter()
    dormir(segundos)
    quadro = sys._getframe(1)
    onde = f"{Path(quadro.f_code.co_filename).stem}.{quadro.f_code.co_name}:{quadro.f_lineno}"
    anotar(f"espera   {onde}", time.perf_counter() - comeco)


def chamar_medido(self, *argumentos, **resto):
    comeco = time.perf_counter()
    try:
        return chamar(self, *argumentos, **resto)
    finally:
        comando = next(a for a in argumentos if not a.startswith("--"))
        anotar(f"comando  {comando} ({quem_pediu(sys._getframe(1))})", time.perf_counter() - comeco)


def medir(modulo, nome: str) -> None:
    """O que é feito aqui dentro mesmo, sem comando nem espera."""
    fazer = getattr(modulo, nome)

    def medido(*dados, **resto):
        comeco = time.perf_counter()
        try:
            return fazer(*dados, **resto)
        finally:
            onde = f"{modulo.__name__.rpartition('.')[2]}.{nome}"
            anotar(f"direto   {onde} ({quem_pediu(sys._getframe(1))})", time.perf_counter() - comeco)

    setattr(modulo, nome, medido)


def usar_medido(self, nome, dados):
    global ferramenta, fio
    ferramenta, fio, comeco = nome, threading.get_ident(), time.perf_counter()
    try:
        return usar(self, nome, dados)
    finally:
        usos[nome].append(time.perf_counter() - comeco)
        ferramenta = ""


def contar() -> None:
    print("\nPARA ONDE FOI O TEMPO", flush=True)
    for nome, tempos in sorted(usos.items(), key=lambda par: -sum(par[1])):
        total, daqui = sum(tempos), partes[nome]
        if total < 0.5:
            continue
        print(f"{nome}: {len(tempos)} vezes, {total / len(tempos):.2f} s cada, {total:.1f} s ao todo")
        maiores = sorted(daqui.items(), key=lambda par: -par[1][1])
        for o_que, (vezes, segundos) in maiores[:9]:
            print(f"   {segundos:6.2f} s  {vezes:3d}x  {segundos / vezes * 1000:5.0f} ms  {o_que}")
        print(f"   {total - sum(s for _, s in daqui.values()):6.2f} s  o próprio Piko")
    sys.stdout.flush()


for modulo, nomes in (
    (leitura, ("ler", "focar", "escrever", "marcar", "escolher")),
    (direto, ("foto", "janelas", "acionar", "apertar", "escrever", "escrito", "focar", "chegou", "nomes_no_ponto")),
):
    for nome in nomes:
        medir(modulo, nome)
time.sleep = dormir_medido
mao.Mao.chamar = chamar_medido
ferramentas.Ferramentas.usar = usar_medido
atexit.register(contar)
os._exit = lambda codigo: (contar(), sair(codigo))  # há teste que sai sem se despedir
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
