"""Um navegador só para o teste: perfil novo, sem as boas-vindas e sem as conversas de fundo com a internet."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

DO_CHROME = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-features=Translate,AutofillServerCommunication,OptimizationHints,MediaRouter",
)
DO_FIREFOX = {
    "app.normandy.enabled": False,
    "app.update.enabled": False,
    "browser.aboutwelcome.enabled": False,
    "browser.preonboarding.enabled": False,
    "browser.shell.checkDefaultBrowser": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "browser.translations.automaticallyPopup": False,
    "datareporting.policy.dataSubmissionEnabled": False,
    "termsofuse.bypassNotification": True,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
}


def comando(programa: str, endereco: str, lugar: tuple[int, int, int, int] | None = None) -> list[str]:
    """`lugar`: x, y, largura e altura da janela. Sem ele, maximizada."""
    pasta = tempfile.mkdtemp()
    if Path(programa).stem.lower() == "firefox":
        preferencias = "".join(f"user_pref({json.dumps(n)}, {json.dumps(v)});\n" for n, v in DO_FIREFOX.items())
        Path(pasta, "user.js").write_text(preferencias, encoding="utf-8")
        janela = {"sizemode": "maximized"}
        if lugar:
            x, y, largura, altura = map(str, lugar)
            janela = {"sizemode": "normal", "screenX": x, "screenY": y, "width": largura, "height": altura}
        guardado = {"chrome://browser/content/browser.xhtml": {"main-window": janela}}
        Path(pasta, "xulstore.json").write_text(json.dumps(guardado), encoding="utf-8")
        return [programa, "-no-remote", "-profile", pasta, endereco]
    opcoes = [f"--user-data-dir={pasta}", *DO_CHROME]
    if sys.platform == "linux":
        opcoes += ["--no-sandbox", "--force-renderer-accessibility"]
        lugar = lugar or (20, 20, 1200, 760)
    x, y, largura, altura = lugar or (0, 0, 0, 0)
    opcoes += [f"--window-size={largura},{altura}", f"--window-position={x},{y}"] if lugar else ["--start-maximized"]
    return [programa, *opcoes, endereco]


def fechar(navegador: subprocess.Popen) -> None:
    """Pela pasta do perfil, que é só dele. Quem abre o Firefox é um processo que logo sai de cena, e a janela que
    ficasse aberta estaria na frente no próximo teste."""
    if sys.platform != "win32":
        return navegador.kill()
    pasta = next(Path(a.rpartition("=")[2]).name for a in navegador.args if tempfile.gettempdir() in a)
    matar = f"Get-CimInstance Win32_Process -Filter \"CommandLine LIKE '%{pasta}%'\" | "
    matar += "Where-Object ProcessId -ne $PID | ForEach-Object { Stop-Process $_.ProcessId -Force -ErrorAction Ignore }"
    subprocess.run(["powershell", "-NoProfile", "-Command", matar], check=False, capture_output=True)
    if Path(navegador.args[0]).stem.lower() == "firefox":
        # Ele manda o Windows perguntar “fixar na barra de tarefas?”, e a pergunta fica no canto da tela, por cima de
        # tudo, até alguém responder. Quem a mostra é este programa, que o Windows abre de novo quando precisa.
        subprocess.run(["taskkill", "/F", "/IM", "ShellExperienceHost.exe"], check=False, capture_output=True)
