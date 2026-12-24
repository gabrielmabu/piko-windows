import threading
import time

import pytest


@pytest.fixture(autouse=True)
def tela_de_mentira_responde_na_hora(monkeypatch):
    """O programa de verdade leva um instante para mudar depois do clique. O de mentira, não: esperar só atrasa."""
    for espera in ("PACIENCIA", "CHEGANDO"):
        monkeypatch.setattr(f"piko.assistente.ferramentas.{espera}", 0.3)


@pytest.fixture
def tempo_de_mentira(tela_de_mentira_responde_na_hora, monkeypatch):
    """Esperar só adianta o relógio: uma demora de dez segundos passa na hora, e as esperas valem por inteiro."""
    de_verdade, dormir_mesmo, este, dormido = time.monotonic, time.sleep, threading.get_ident(), [0.0]

    def dormir(segundos):
        if threading.get_ident() != este:  # o que ficou rodando de outro teste adiantaria o relógio deste
            return dormir_mesmo(segundos)
        dormido[0] += segundos

    monkeypatch.setattr(time, "sleep", dormir)
    monkeypatch.setattr(time, "monotonic", lambda: de_verdade() + dormido[0])
    for espera, segundos in (("PACIENCIA", 2.5), ("CHEGANDO", 8)):
        monkeypatch.setattr(f"piko.assistente.ferramentas.{espera}", segundos)
    return dormido
