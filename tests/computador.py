"""Um computador de mentira, com o que uma tarefa de escritório atravessa: o Chrome com um sistema na web, a pasta
Downloads e o Bloco de Notas. A pessoa mexe nele, e o Piko também, pelas mesmas portas do Windows de verdade."""

import time

from arvores import no, texto

from piko.mao import ErroMao
from piko.teclado import Gesto

ENDERECO = "https://app.saibweb.com.br"
LISTA = "Escolha um módulo do sistema"
MOLDURA = {"x": 0, "y": 0, "width": 1000, "height": 700}


class Computador:
    def __init__(self, downloads):
        self.downloads = downloads
        self.abertas = []  # as janelas, da mais antiga para a mais nova
        self.logado, self.senha = False, ""
        self.valores = {}
        self.exportados = []
        self.na_barra = False
        self.foco = ""
        self.numero = 0
        self.diario = []  # o que chegou às mãos do Piko
        self.pergunta = self.protege = False  # o que o Excel faz ao abrir um arquivo da internet
        self.extensao, self.salvos = "txt", []
        self.modulos, self.modulo, self.filtro = (), "", ""  # a lista que o próprio site desenha
        self.aberta, self.de_botao = False, False

    # --- janelas ---

    def nova(self, titulo, programa, **mais):
        self.numero += 1
        j = {"id": f"w-{self.numero}", "title": titulo, "app_name": f"{programa}.exe", "pid": 100 + self.numero}
        self.abertas.append({**j, "bounds": MOLDURA, "pagina": "", "texto": "", **mais})
        self.frente = j["id"]
        return self.abertas[-1]

    def de(self, id_):
        return next(j for j in self.abertas if j["id"] == id_)

    def janelas(self):
        return [{**j, "is_focused": j["id"] == self.frente} for j in reversed(self.abertas)]

    def trazer_para_frente(self, id_):
        self.frente = id_

    def fechar_tudo(self):
        self.abertas, self.frente = [], ""

    # --- o Chrome e o sistema ---

    def abrir_chrome(self):
        return self.nova("Nova guia - Google Chrome", "chrome")

    def ir_para(self, endereco):
        self.na_barra = False
        chrome = next(j for j in reversed(self.abertas) if j["app_name"] == "chrome.exe")
        caminho = endereco.removeprefix(ENDERECO) or "/"
        if endereco.startswith("https://www.google"):
            chrome.update(title="saibweb - Pesquisa Google - Google Chrome", pagina=endereco)
            return
        caminho = caminho if self.logado else "/login"
        caminho = "/inicio" if caminho == "/" or self.logado and caminho == "/login" else caminho
        nome = {"/login": "Login", "/inicio": "Início", "/vendas": "Base de vendas"}[caminho]
        chrome.update(title=f"Saibweb - {nome} - Google Chrome", pagina=ENDERECO + caminho)
        self.valores = {"Usuário": "", "De": "", "Até": ""}

    # --- o Excel ---

    def abrir_no_excel(self, caminho, vazio=False):
        """O que ele faz com arquivo da internet: abre vazio, às vezes pergunta, e o mostra sem deixar mexer."""
        self.chegando = str(caminho).replace(chr(92), "/").split("/")[-1]
        j = self.nova("Excel", "excel")
        if self.pergunta:
            self.nova("Microsoft Excel", "excel")
        elif not vazio:
            self.mostrar_no_excel()
        return j

    def mostrar_no_excel(self):
        self.abertas = [j for j in self.abertas if j["title"] != "Microsoft Excel"]
        j = next(j for j in reversed(self.abertas) if j["title"] == "Excel")
        j["title"] = f"{self.chegando}{'  -  Modo de Exibição Protegido' if self.protege else ''} - Excel"
        self.frente = j["id"]

    def itens_do_excel(self, j):
        if j["title"] == "Microsoft Excel":
            return [("Sim", "button", 40, 200), ("Não", "button", 220, 200), ("Deseja abri-lo?", "texto", 40, 90)]
        faixa = [("Página Inicial", "tab", 10, 40), ("Inserir", "tab", 180, 40), ("Fórmulas", "tab", 350, 40)]
        return faixa + ([("Habilitar Edição", "button", 600, 80)] if "Protegido" in j["title"] else [])

    def itens(self, j):
        """(nome, papel, x, y) do que a página mostra. O menu é feito de blocos soltos, como em muito sistema."""
        if j["app_name"] == "excel.exe":
            return self.itens_do_excel(j)
        pagina = j["pagina"].removeprefix(ENDERECO)
        if j["pagina"].startswith("https://www.google"):
            return [("Saibweb | Sistema de gestão", "link", 40, 140)]
        menu = [
            ("Relatórios", "bloco", 40, 120),
            ("Cadastros", "bloco", 160, 120),
            ("Base de vendas", "texto", 40, 160),
        ]
        return {
            "": [],
            "/login": [("Usuário", "textfield", 40, 140), ("Senha", "senha", 40, 180), ("Entrar", "button", 40, 220)],
            "/inicio": menu,
            "/vendas": [
                *menu,
                ("De", "textfield", 40, 220),
                ("Até", "textfield", 260, 220),
                ("Exportar para Excel", "button", 40, 280),
                *([(LISTA, "lista", 40, 360)] if self.modulos else []),
                *((f"opção {nome}", "option", 40, 400 + 30 * i) for i, nome in enumerate(self.as_opcoes())),
            ],
        }[pagina]

    def as_opcoes(self):
        return [m for m in self.modulos if self.filtro.lower() in m.lower()] if self.aberta else []

    def lista(self, x, y):
        """Uma de duas: a caixa de escrever, bem fina, com o que foi escolhido num texto solto ao lado, ou um botão. Com
        a lista do botão aberta, o resto da página some para quem lê a tela."""
        estado = "expanded" if self.aberta else "collapsed"
        if self.de_botao:
            return [texto(LISTA, x, y - 28), no("menubutton", self.modulo or "\u200b", x, y, 300, ref_id="@s:lista")]
        caixa = no("combobox", LISTA, x + 8, y, 4, ref_id="@s:lista", states=[estado], value=self.filtro)
        return [texto(LISTA, x, y - 28), caixa, texto(self.modulo or "Selecione...", x + 8, y)]

    def arvore(self, id_, prazo_ms=0):
        j = self.de(id_)
        if j["app_name"] == "excel.exe":
            filhos = [
                texto(nome, x, y) if papel == "texto" else no(papel, nome, x, y, 160, ref_id=f"@s:{nome}")
                for nome, papel, x, y in self.itens(j)
            ]
        else:
            filhos = self.arvore_do_chrome(j) if j["app_name"] == "chrome.exe" else self.arvore_da_nota(j)
        raiz = no("window", j["title"], 0, 0, 1000, 700, children=filhos)
        return {"complete": True, "window": {"id": id_, "title": j["title"]}, "tree": raiz}

    def arvore_do_chrome(self, j):
        barra = {"states": ["focused"]} if self.na_barra else {}
        escrito = j["pagina"].removeprefix("https://")
        moldura = [
            no("textfield", "Barra de endereço e de pesquisa", 200, 40, 500, ref_id="@s:barra", value=escrito, **barra)
        ]
        dentro, opcoes = [], []
        for nome, papel, x, y in self.itens(j):
            foco = {"states": ["focused"]} if nome == self.foco else {}
            if papel == "option":
                opcoes.append(no("option", nome[6:], x, y, 300, 30, ref_id=f"@s:{nome}"))
            elif papel == "lista":
                dentro += self.lista(x, y)
            elif papel == "bloco":
                dentro.append(
                    no("group", "", x, y, 100, 30, ref_id=f"@s:{nome}", children=[texto(nome, x + 10, y + 8)])
                )
            elif papel == "texto":
                dentro.append(no("group", "", x, y, 100, 30, children=[texto(nome, x + 10, y + 8)]))
            elif papel == "senha":
                dentro.append(no("textfield", nome, x, y, 200, ref_id="@s:Senha", states=["secure"]))
            elif papel == "textfield":
                valor = {"value": self.valores[nome]} if self.valores.get(nome) else {}
                dentro.append(no("textfield", nome, x, y, 200, ref_id=f"@s:{nome}", **valor, **foco))
            else:
                dentro.append(no(papel, nome, x, y, 160, ref_id=f"@s:{nome}"))
        if opcoes:
            aberta = no("listbox", "", 40, 400, 300, 30 * len(opcoes), children=opcoes)
            dentro = [aberta] if self.de_botao else [*dentro, aberta]
        pagina = no("document", j["title"].removesuffix(" - Google Chrome"), 0, 90, 1000, 610, children=dentro)
        pagina |= {
            "native_id": {"kind": "automation_id", "value": "RootWebArea"},
            "value": j["pagina"] or "chrome://newtab",
        }
        return [no("toolbar", "", 0, 30, 1000, 40, children=moldura), pagina]

    def arvore_da_nota(self, j):
        menu = [texto(nome, 10 + 80 * i, 35) for i, nome in enumerate(("Arquivo", "Editar", "Exibir"))]
        return [*menu, no("textfield", "Editor de texto", 0, 60, 1000, 600, ref_id="@s:nota", value=j["texto"])]

    def acionar(self, nome):
        if nome.startswith("opção "):
            self.modulo = nome[6:]
        self.aberta, self.filtro = nome == LISTA and not self.aberta, ""
        if nome == "Entrar" and self.senha:
            self.logado, self.senha = True, ""
            self.ir_para(ENDERECO + "/inicio")
        elif nome == "Base de vendas":
            self.ir_para(ENDERECO + "/vendas")
        elif nome.startswith("Saibweb |"):
            self.ir_para(ENDERECO + "/")
        elif nome == "Sim":
            self.mostrar_no_excel()
        elif nome == "Habilitar Edição":  # ele fecha a janela protegida e abre outra, com o mesmo arquivo
            self.abertas = [j for j in self.abertas if j["id"] != self.frente]
            self.nova(f"{self.chegando} - Excel", "excel")
        elif nome == "Exportar para Excel":
            self.exportados.append((self.valores["De"], self.valores["Até"]))
            arquivo = self.downloads / f"base_vendas_{20261222 + len(self.exportados)}.{self.extensao}"
            arquivo.write_text("Produto;Valor\nÁgua 20L;12,50\n", encoding="utf-8")

    def abrir_arquivo(self, caminho):
        if str(caminho).endswith((".xls", ".xlsx")):
            return self.abrir_no_excel(caminho)
        with open(caminho, encoding="utf-8") as f:
            escrito = f.read()
        return self.nova(
            f"{str(caminho).replace(chr(92), '/').split('/')[-1]} - Bloco de Notas", "notepad", texto=escrito
        )

    # --- as mãos do Piko ---

    def escolher(self, ref, valor):
        raise ErroMao("INVALID_ARGS", "esta lista não deixa")

    def clicar(self, ref):
        self.diario.append(("clicar", ref[3:]))
        self.acionar(ref[3:])

    def clicar_no_ponto(self, x, y, botao="left", vezes=1):
        largo = lambda papel: 300 if papel in ("lista", "option") else 100  # noqa: E731
        itens = self.itens(self.de(self.frente))
        nome = next((n for n, papel, bx, by in itens if bx <= x <= bx + largo(papel) and by <= y < by + 30), "")
        self.diario.append(("ponto", nome))
        self.acionar(nome)

    def focar(self, ref):
        self.foco = ref[3:]

    def digitar(self, valor, pid):
        if self.aberta:
            self.filtro = valor
            return
        self.diario.append(("digitar", self.foco, valor))
        self.valores[self.foco] = valor

    def escrever(self, ref, valor):
        self.de(self.frente)["texto"] = valor

    def teclas(self, teclas, id_, trazer=True):
        self.diario.append(("teclas", teclas))
        self.aberta, self.filtro = self.aberta and teclas != "escape", ""
        if teclas == "ctrl+s":
            self.salvar(self.de(id_))

    def salvar(self, j):
        if j["app_name"] == "excel.exe":
            self.salvos.append(j["title"])
            return
        (self.downloads / j["title"].removesuffix(" - Bloco de Notas")).write_text(j["texto"], encoding="utf-8")

    def abrir(self, programa, argumentos, prazo, pasta=""):
        self.diario.append(("abrir", programa))
        return {"window": self.abrir_chrome()}

    def abrir_endereco(self, endereco):
        self.diario.append(("site", endereco))
        if not any(j["app_name"] == "chrome.exe" for j in self.abertas):
            self.abrir_chrome()
        self.ir_para(endereco)
        return True


class Pessoa:
    """Faz as coisas devagar, como quem ensina, e avisa quem está olhando, como o Windows avisaria."""

    def __init__(self, pc):
        self.pc, self.ver = pc, None

    def espera(self, segundos=0.25):
        time.sleep(segundos)

    def pela_barra_de_tarefas(self):
        self.ver(Gesto("fora", "w-900", hora=time.monotonic()))

    def abre_o_chrome(self):
        self.pela_barra_de_tarefas()
        self.pc.abrir_chrome()
        self.espera()

    def vai_para(self, endereco):
        self.pc.na_barra = True
        self.ver(
            Gesto(
                "clique", self.pc.frente, 300, 50, "Barra de endereço e de pesquisa", "textfield", hora=time.monotonic()
            )
        )
        self.espera(0.1)
        self.ver(Gesto("teclas", self.pc.frente, teclas="enter", hora=time.monotonic()))
        self.pc.ir_para(endereco)
        self.espera()

    def clica(self, nome):
        j = self.pc.de(self.pc.frente)
        _, papel, x, y = next(i for i in self.pc.itens(j) if i[0] == nome)
        # O Windows não sabe o que é um bloco solto, e chama o campo da senha de campo.
        papel = {"senha": "textfield", "bloco": "", "texto": ""}.get(papel, papel)
        self.ver(Gesto("clique", j["id"], x + 20, y + 12, nome if papel else "", papel, hora=time.monotonic()))
        self.espera(0.03)
        self.pc.acionar(nome)
        self.espera()

    def escolhe(self, opcao, filtro="", rapida=False):
        """Abre a lista do site pela seta, longe de onde se escreve. Clica na opção, ou filtra e dá Enter."""
        id_ = self.pc.frente
        self.ver(Gesto("clique", id_, 240, 372, hora=time.monotonic()))
        self.espera(0.03)
        self.pc.aberta = True
        self.espera(0 if rapida else 0.25)
        if filtro:
            self.pc.filtro = filtro
            self.ver(Gesto("digitou", id_, hora=time.monotonic()))
            self.espera(0.15)
            self.ver(Gesto("teclas", id_, teclas="enter", hora=time.monotonic()))
        else:
            y = 412 + 30 * self.pc.as_opcoes().index(opcao)
            self.ver(Gesto("clique", id_, 60, y, opcao, "listitem", hora=time.monotonic()))
        self.pc.acionar(f"opção {opcao}")
        self.espera()

    def escreve(self, campo, valor):
        self.clica(campo)
        self.pc.foco = campo
        if campo == "Senha":
            self.pc.senha = valor
        else:
            self.pc.valores[campo] = valor
        self.ver(Gesto("digitou", self.pc.frente, hora=time.monotonic()))
        self.espera(0.15)

    def abre_o_arquivo(self, caminho, devagar=False):
        self.pela_barra_de_tarefas()
        j = self.pc.abrir_arquivo(caminho)
        if devagar:
            pronta = dict(j)
            j.update(title="Sem título - Bloco de Notas", texto="")
            self.espera()
            j.update(pronta)
        self.espera()

    def abre_no_excel(self, caminho):
        """Dois cliques no arquivo baixado. O Excel leva um tempo vazio antes de mostrar."""
        self.pela_barra_de_tarefas()
        self.pc.abrir_no_excel(caminho, vazio=True)
        self.espera(0.2)
        if self.pc.pergunta:
            self.clica("Sim")
        else:
            self.pc.mostrar_no_excel()
            self.espera()
        if self.pc.protege:
            self.clica("Habilitar Edição")

    def muda_a_nota(self, escrito):
        j = self.pc.de(self.pc.frente)
        self.ver(Gesto("clique", j["id"], 300, 300, "Editor de texto", "textfield", hora=time.monotonic()))
        self.espera(0.1)
        j["texto"] = escrito
        self.ver(Gesto("digitou", j["id"], hora=time.monotonic()))
        self.espera(0.15)

    def aperta(self, teclas):
        id_ = self.pc.frente
        self.ver(Gesto("teclas", id_, teclas=teclas, hora=time.monotonic()))
        if teclas == "ctrl+s":
            self.pc.salvar(self.pc.de(id_))
        self.espera(0.15)
