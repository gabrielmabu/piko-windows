"""O programa que trava uns segundos calculando. O Piko espera ele voltar, e não acha que a janela fechou.

Depois de cinco segundos sem resposta, se alguém clica nela, o Windows esconde a janela e põe uma cópia no lugar. Há
também os que travam só para a pessoa: esperando o banco de dados, ainda respondem ao Windows.

Uso: python tests/e2e/ocupado_windows.py
"""

import ctypes
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
from piko import direto  # noqa: E402
from piko.assistente.ferramentas import Ferramentas  # noqa: E402
from piko.mao import Mao  # noqa: E402

TITULO, SOMA = "Sistema que trava", 12
SISTEMA = f"""
Add-Type -AssemblyName System.Windows.Forms
$j = New-Object Windows.Forms.Form -Property @{{
  Text = '{TITULO}'; StartPosition = 'Manual'; Left = 100; Top = 100; Width = 600; Height = 400 }}
$r = New-Object Windows.Forms.Label -Property @{{ Text = 'Nada ainda'; Left = 20; Top = 20; Width = 400 }}
$b = New-Object Windows.Forms.Button -Property @{{ Text = 'Somar'; Left = 20; Top = 60; Width = 120 }}
$c = New-Object Windows.Forms.Button -Property @{{ Text = 'Consultar'; Left = 160; Top = 60; Width = 120 }}
$b.Add_Click({{ $fim = (Get-Date).AddSeconds({SOMA}); while ((Get-Date) -lt $fim) {{}}; $r.Text = 'Somado' }})
$c.Add_Click({{ Start-Sleep {SOMA}; $r.Text = 'Consultado' }})
$j.Controls.AddRange(@($r, $b, $c))
[Windows.Forms.Application]::Run($j)
"""
u = ctypes.windll.user32
problemas = []


def conferir(o_que, certo, extra=""):
    print(f"  {'certo: ' if certo else 'ERRADO:'} {o_que} {'' if certo else extra}", flush=True)
    if not certo:
        problemas.append(o_que)


def usar(nome, **dados):
    comeco = time.monotonic()
    texto, erro = f.usar(nome, dados)
    levou = time.monotonic() - comeco
    print(f"{nome} {levou:.1f}s {'ERRO ' if erro else ''}{texto[:500]}", flush=True)
    return json.loads(texto), levou


def dela():
    return [j for j in direto.janelas() if TITULO in j["title"]]


def impaciente(parar, vistas):
    """A pessoa que clica na janela travada. Anota como a lista de janelas fica."""
    u.SetCursorPos(500, 400)
    while not parar.wait(0.4):
        for apertado in (2, 4):  # o botão do mouse desce e sobe
            u.mouse_event(apertado, 0, 0, 0, 0)
        vistas.append((bool(u.FindWindowW("Ghost", None)), dela()))


def com_a_pessoa_clicando(fazer):
    parar, vistas = threading.Event(), []
    pessoa = threading.Thread(target=impaciente, args=(parar, vistas))
    pessoa.start()
    try:
        return *fazer(), vistas
    finally:
        parar.set()
        pessoa.join()


f = Ferramentas(Mao(), lambda titulo, detalhes, sempre="": True)
programa = subprocess.Popen(["powershell", "-STA", "-Command", SISTEMA])
try:
    limite = time.monotonic() + 40
    while not dela() and time.monotonic() < limite:
        time.sleep(0.3)
    id_ = dela()[0]["id"]
    j = next(x["id"] for x in usar("listar_janelas")[0]["janelas"] if TITULO in x["titulo"])
    usar("ler_tela", janela=j, procurar="")

    print("1. O clique que trava o programa", flush=True)
    saida, levou, vistas = com_a_pessoa_clicando(lambda: usar("clicar", janela=j, botao="Somar"))
    conferir("esperou, e contou o que apareceu no fim", "Somado" in str(saida.get("conteudo_da_tela")), saida)
    conferir("voltou assim que ele voltou", SOMA - 1 < levou < SOMA + 5, levou)
    conferir("o Windows pôs a cópia no lugar dela", any(copia for copia, _ in vistas))
    tortas = [v for _, v in vistas if [x["id"] for x in v] != [id_]]
    conferir("ela não sumiu da lista, nem apareceu duas vezes", not tortas, tortas[:3])

    print("2. Ler enquanto ele está travado", flush=True)
    for botao, dito in (("Somar", "Somado"), ("Consultar", "Consultado")):
        c = next(b for b in f.telas[j].botoes if b.rotulo == botao).caixa
        conferir(f"apertou {botao}", direto.apertar(id_, c.x + c.largura / 2, c.meio, botao))
        time.sleep(6)
        saida, levou = usar("ler_tela", janela=j, procurar="")
        conferir("a leitura esperou por ele", dito in str(saida.get("conteudo_da_tela")) and levou > 3, saida)
        time.sleep(1)
finally:
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(programa.pid)], check=False, capture_output=True)
print("PROBLEMAS:", problemas or "nenhum", flush=True)
sys.exit(bool(problemas))
