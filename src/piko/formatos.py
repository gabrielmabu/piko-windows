"""Formatos brasileiros: confere e arruma o valor antes de digitar."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

from .texto import normalizar

SIM = {"sim", "s", "true", "verdadeiro", "1", "x", "marcado", "ligado"}
NAO = {"nao", "n", "false", "falso", "0", "", "desmarcado", "desligado"}


class ValorInvalido(ValueError):
    pass


def numero(valor) -> Decimal:
    """Entende 1.234,50, 1234,5, 12.5 e números que vêm prontos do Excel.

    Em texto, "1.234" é mil duzentos e trinta e quatro, como se escreve aqui.
    """
    if isinstance(valor, bool):
        raise ValorInvalido("esperava um número")
    if isinstance(valor, int | float | Decimal):
        return Decimal(str(valor))
    texto = re.sub(r"(?i)r\$|\s", "", str(valor))
    if not re.fullmatch(r"-?[\d.,]*\d", texto):
        raise ValorInvalido(f"“{valor}” não é um número")
    if "," in texto:
        if not re.fullmatch(r"-?(\d+|\d{1,3}(\.\d{3})+),\d+", texto):
            raise ValorInvalido(f"“{valor}” não é um número claro")
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")
    try:
        return Decimal(texto)
    except InvalidOperation:
        raise ValorInvalido(f"“{valor}” não é um número claro") from None


def escrever_numero(valor: Decimal, casas: int | None = None) -> str:
    if casas is not None:
        arredondado = round(valor, casas)
        if arredondado != valor:
            raise ValorInvalido(f"{valor} tem mais de {casas} casas decimais")
        return f"{arredondado:.{casas}f}".replace(".", ",")
    texto = f"{valor:f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def data(valor, hoje: dt.date | None = None) -> dt.date:
    """Entende 22/12/2026, 22/12/26, 22/12, 2026-12-22, hoje, amanhã e datas do Excel."""
    if isinstance(valor, dt.datetime):
        return valor.date()
    if isinstance(valor, dt.date):
        return valor
    hoje = hoje or dt.date.today()
    texto = normalizar(str(valor))
    relativas = {"hoje": 0, "amanha": 1, "depois de amanha": 2, "ontem": -1}
    if texto in relativas:
        return hoje + dt.timedelta(days=relativas[texto])
    bruto = str(valor).strip()
    try:
        if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?", bruto):
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}|\d{2}))?", bruto):
            dia, mes = int(m[1]), int(m[2])
            if m[3]:
                return dt.date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), mes, dia)
            este_ano = dt.date(hoje.year, mes, dia)
            # "05/01" dito em dezembro é janeiro que vem, não onze meses atrás.
            return dt.date(hoje.year + 1, mes, dia) if (hoje - este_ano).days > 180 else este_ano
    except ValueError:
        pass
    raise ValorInvalido(f"“{valor}” não é uma data válida")


def hora(valor) -> str:
    """Entende 14:30, 14h30, 14h e 8:05."""
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2})(?::\d{2})?|\s*h\s*(\d{2})?)", str(valor).strip().lower())
    horas, minutos = (int(m[1]), int(m[2] or m[3] or 0)) if m else (99, 0)
    if horas > 23 or minutos > 59:
        raise ValorInvalido(f"“{valor}” não é uma hora válida")
    return f"{horas:02d}:{minutos:02d}"


# Os campos de data e de hora do próprio navegador, e como a pessoa vê o que está neles.
NO_CALENDARIO = {"dia": "dd/mm/aaaa", "mes": "mm/aaaa", "hora": "hh:mm", "dia e hora": "dd/mm/aaaa hh:mm"}


def do_calendario(valor, guarda: str, hoje: dt.date | None = None) -> str:
    """O valor como a pessoa o vê num desses campos, ou ValorInvalido. `guarda`: um dos NO_CALENDARIO."""
    texto = str(valor).strip()
    if not texto:
        return ""
    if guarda == "hora":
        return hora(texto)
    if guarda == "mes":
        if m := re.fullmatch(r"(\d{4})-(\d{2})", texto):
            texto = f"{m[2]}/{m[1]}"
        return f"{data(f'01/{texto}' if re.fullmatch(r'[0-9]{1,2}/[0-9]{4}', texto) else texto, hoje):%m/%Y}"
    if guarda == "dia e hora":
        m = re.fullmatch(r"(.+?)(?:T|,?\s+(?:[àa]s\s+)?)(\d{1,2}\s*[:hH].*)", texto)
        if not m:
            raise ValorInvalido(f"“{valor}” precisa ter o dia e a hora, como 24/12/2026 14:30")
        return f"{preparar(m[1], 'data', hoje=hoje)} {hora(m[2])}"
    return preparar(texto, "data", hoje=hoje)


def _dv(valores: list[int], pesos: list[int]) -> int:
    resto = sum(v * p for v, p in zip(valores, pesos, strict=True)) % 11
    return 0 if resto < 2 else 11 - resto


def cpf(valor) -> str:
    n = re.sub(r"\D", "", str(valor)).zfill(11) if str(valor).strip() else ""
    if len(n) != 11 or len(set(n)) == 1:
        raise ValorInvalido(f"“{valor}” não é um CPF válido")
    v = [int(c) for c in n]
    if _dv(v[:9], list(range(10, 1, -1))) != v[9] or _dv(v[:10], list(range(11, 1, -1))) != v[10]:
        raise ValorInvalido(f"o CPF “{valor}” tem dígito verificador errado")
    return f"{n[:3]}.{n[3:6]}.{n[6:9]}-{n[9:]}"


def cnpj(valor) -> str:
    """Aceita o CNPJ só de números e o alfanumérico, emitido desde julho de 2026.

    A conta é a mesma para os dois: cada caractere vale seu código ASCII menos 48.
    """
    n = re.sub(r"[^0-9A-Za-z]", "", str(valor)).upper()
    if n.isdigit():
        n = n.zfill(14)  # o Excel come o zero da frente
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", n) or len(set(n)) == 1:
        raise ValorInvalido(f"“{valor}” não é um CNPJ válido")
    v = [ord(c) - 48 for c in n]
    pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    if _dv(v[:12], pesos[1:]) != v[12] or _dv(v[:13], pesos) != v[13]:
        raise ValorInvalido(f"o CNPJ “{valor}” tem dígito verificador errado")
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


def sim_ou_nao(valor) -> str:
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    texto = normalizar(str(valor))
    if texto in SIM:
        return "sim"
    if texto in NAO:
        return "não"
    raise ValorInvalido(f"“{valor}” não é sim nem não")


def adivinhar(rotulo: str) -> str:
    """Tipo do valor pelo nome do campo. Na dúvida, texto: nada é recusado à toa."""
    palavras = set(normalizar(rotulo).replace("/", " ").split())
    if "cnpj" in palavras and "cpf" in palavras:
        return "cpf_cnpj"
    if "cnpj" in palavras:
        return "cnpj"
    if "cpf" in palavras:
        return "cpf"
    if palavras & {"data", "dt", "vencimento", "emissao"}:
        return "data"
    if palavras & {"valor", "preco", "r$", "quantidade", "qtd", "qtde"}:
        return "numero"
    return "texto"


TIPOS_DE_VALOR = ("texto", "numero", "data", "cpf", "cnpj", "cpf_cnpj")


def preparar(valor, tipo: str, formato: str = "", hoje: dt.date | None = None) -> str:
    """Valor pronto para digitar, ou ValorInvalido com o motivo."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return ""
    if tipo == "numero":
        return escrever_numero(numero(valor), int(formato) if formato else None)
    if tipo == "data":
        dia = data(valor, hoje)
        saida = formato or "dd/mm/aaaa"
        trocas = (("dd", f"{dia:%d}"), ("mm", f"{dia:%m}"), ("aaaa", f"{dia.year:04d}"), ("aa", f"{dia:%y}"))
        for de, para in trocas:
            saida = saida.replace(de, para)
        return saida
    if tipo in ("cpf", "cnpj", "cpf_cnpj"):
        if tipo == "cpf_cnpj":
            tipo = "cpf" if len(re.sub(r"[^0-9A-Za-z]", "", str(valor))) <= 11 else "cnpj"
        pronto = cpf(valor) if tipo == "cpf" else cnpj(valor)
        return re.sub(r"[^0-9A-Z]", "", pronto) if formato == "so_numeros" else pronto
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))  # código 1050 no Excel chega como 1050.0
    if isinstance(valor, dt.date):
        return preparar(valor, "data", formato)
    return str(valor).strip()


def iguais(esperado: str, lido: str, tipo: str) -> bool:
    """O campo guardou o que pedimos? Aceita que o programa troque o formato, nunca o valor."""
    esperado, lido = esperado.strip(), (lido or "").strip()
    if esperado.casefold() == lido.casefold():
        return True
    if not esperado or not lido:
        return False
    if any(c.isdigit() for c in esperado) and re.match(rf"0*{re.escape(esperado)}(\s*[-–|:]\s*|\s+)[^\W\d_]", lido):
        return True  # “3” virou “3 - Ana Lima”: o sistema achou o código
    try:
        if tipo == "numero":
            return numero(esperado) == numero(lido)
        if tipo == "data":
            return data(esperado) == data(lido)
    except ValorInvalido:
        return False
    if tipo in ("cpf", "cnpj", "cpf_cnpj"):
        return re.sub(r"\W", "", esperado).upper() == re.sub(r"\W", "", lido).upper()
    return False
