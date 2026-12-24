"""Os “sempre” que deixam uma rotina andar sem cartão.

Cada um vale para um arquivo e um gesto, ou para uma tarefa ensinada, do tamanho do que a pessoa viu no cartão em que
clicou. Quem confere se ainda é o mesmo gesto é o código, na hora de fazer. Se não for, o cartão volta e diz por quê. A
IA não cria, não alarga e não apaga nenhum: eles nascem do clique da pessoa e saem em Ajustes.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import errno
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

LINHAS = 5000  # de uma vez, sem cartão. Uma semana de vendas tem umas mil
CELULAS = 10  # escritas uma a uma, sem cartão
COPIAS = 3  # do mesmo arquivo, como estava antes de cada salvamento
ENTRE = "*"  # não pode haver um no nome de uma aba nem no de um arquivo: duas chaves diferentes nunca ficam iguais

BOTOES = {
    "colar": "Sempre entre estas abas",
    "escrever": "Sempre no fim desta aba",
    "excluir": "Sempre as linhas do dia",
    "renomear": "Sempre este arquivo",
    "salvar": "Sempre, com cópia de antes",
    "tarefa": "Sempre esta tarefa",
}


@dataclass(frozen=True)
class Sempre:
    """O que o terceiro botão de um cartão libera."""

    chave: str
    vale: str  # dito à pessoa, no cartão
    fora: str = ""  # por que desta vez não é o mesmo gesto. Aí o cartão abre, sem o botão, mesmo já liberado


def chave(gesto: str, caminho: str | Path, *partes: str) -> str:
    return f"{gesto} {ENTRE.join((_lugar(str(caminho)), *partes))}"


def _lugar(caminho: str) -> str:
    """O mesmo arquivo dá o mesmo texto, aberto pela letra da unidade ou pelo endereço da rede."""
    if "://" not in caminho:
        with contextlib.suppress(OSError, ValueError):
            return os.path.realpath(caminho)
    return caminho


def nome(chave: str) -> str:
    """Como o “sempre” aparece em Ajustes. Vazio para os que não são daqui."""
    gesto, _, resto = chave.partition(" ")
    if gesto not in BOTOES:
        return ""
    caminho, *partes = resto.split(ENTRE)
    arquivo = PureWindowsPath(caminho).name
    return {
        "colar": "colar {0} no fim de {1}, em {arquivo}",
        "escrever": "escrever no fim de {0}, em {arquivo}",
        "excluir": "excluir as linhas do dia de {0}, em {arquivo}",
        "renomear": "trocar o {0} da pasta {arquivo}",
        "salvar": "salvar {arquivo}, com cópia de antes",
        "tarefa": "fazer a tarefa “{0}”",
    }[gesto].format(*partes, arquivo=arquivo)


def guardar_copia(arquivo: Path, pasta: Path) -> Path:
    """O arquivo como está no disco, antes de alguém salvar por cima. Ficam só as últimas cópias dele."""
    dados = arquivo.stat()
    quando = dt.datetime.fromtimestamp(dados.st_mtime)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"{arquivo.stem} em {quando:%Y-%m-%d %Hh%M}{arquivo.suffix}"
    if not destino.exists():
        if shutil.disk_usage(pasta).free < 3 * dados.st_size:
            raise OSError(errno.ENOSPC, "o disco está quase cheio")
        parte = destino.with_name(f"{destino.name}.parte")  # interrompida no meio, não passa por cópia boa
        try:
            shutil.copy2(arquivo, parte)
            parte.replace(destino)
        except OSError:
            parte.unlink(missing_ok=True)
            raise
    desta = re.compile(rf"{re.escape(arquivo.stem)} em \d{{4}}-\d\d-\d\d \d\dh\d\d{re.escape(arquivo.suffix)}")
    copias = sorted(p for p in pasta.iterdir() if desta.fullmatch(p.name))
    for velha in copias[:-COPIAS]:
        with contextlib.suppress(OSError):  # aberta em algum lugar: sai na próxima
            velha.unlink()
    return destino
