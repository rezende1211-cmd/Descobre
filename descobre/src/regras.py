"""Regras puras do Descobre: valores, datas e períodos. Sem banco e sem Flask.

Todo dinheiro é inteiro em centavos (evita erro de arredondamento de float).
Meses são textos 'AAAA-MM'; datas, 'AAAA-MM-DD'.
"""
import calendar
import re
from datetime import date, datetime
from decimal import Decimal

VALOR_MAXIMO = 99_999_999_999          # R$ 999.999.999,99
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro")
MESES_CURTOS = ("jan", "fev", "mar", "abr", "mai", "jun",
                "jul", "ago", "set", "out", "nov", "dez")


class ValorInvalido(ValueError):
    """Texto digitado não vira valor em reais."""


class DataInvalida(ValueError):
    """Texto digitado não vira data."""


# ---------- dinheiro ----------

def converter_para_centavos(texto, permitir_negativo=False):
    """'1.234,56' -> 123456. Aceita 'R$', vírgula ou ponto decimal.
    Zero nunca é aceito; negativo só com permitir_negativo (ex.: perda)."""
    t = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not t:
        raise ValorInvalido("Informe um valor.")
    negativo = t.startswith("-")
    if negativo or t.startswith("+"):
        t = t[1:]
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", t):
        t = t.replace(".", "")            # '1.500' = mil e quinhentos, não 1,5
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        raise ValorInvalido("Valor inválido. Use números, como 25,90.")
    valor = Decimal(t)
    if valor == 0 or (negativo and not permitir_negativo):
        raise ValorInvalido("O valor deve ser maior que zero.")
    centavos = valor * 100
    if centavos != centavos.to_integral_value():
        raise ValorInvalido("Use no máximo duas casas decimais.")
    if centavos > VALOR_MAXIMO:
        raise ValorInvalido("Valor muito alto.")
    return -int(centavos) if negativo else int(centavos)


def formatar_reais(centavos):
    """123456 -> 'R$ 1.234,56'."""
    sinal = "-" if centavos < 0 else ""
    inteiro, resto = divmod(abs(centavos), 100)
    return f"{sinal}R$ {inteiro:,}".replace(",", ".") + f",{resto:02d}"


def formatar_compacto(centavos):
    """Para eixos de gráfico: 150000 -> 'R$ 1,5 mil'."""
    sinal = "-" if centavos < 0 else ""
    reais = abs(centavos) / 100
    if reais >= 1_000_000:
        numero, sufixo = reais / 1_000_000, " mi"
    elif reais >= 1_000:
        numero, sufixo = reais / 1_000, " mil"
    else:
        return f"{sinal}R$ {round(reais)}"
    texto = f"{numero:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{sinal}R$ {texto}{sufixo}"


def percentual(parte, total):
    """Percentual inteiro; 0 quando não há total."""
    return round(parte * 100 / total) if total else 0


# ---------- datas e meses ----------

def converter_data(texto):
    t = (texto or "").strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            d = datetime.strptime(t, formato).date()
        except ValueError:
            continue
        if 2000 <= d.year <= 2100:
            return d
    raise DataInvalida("Informe uma data válida, como 25/12/2026.")


def mes_de(d):
    return d.strftime("%Y-%m")


def normalizar_mes(texto, padrao):
    """Devolve o mês 'AAAA-MM' se for válido; senão, o padrão."""
    if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto or "") and 2000 <= int(texto[:4]) <= 2100:
        return texto
    return padrao


def deslocar_mes(mes, n):
    posicao = int(mes[:4]) * 12 + int(mes[5:7]) - 1 + n
    return f"{posicao // 12:04d}-{posicao % 12 + 1:02d}"


def mes_anterior(mes):
    return deslocar_mes(mes, -1)


def mes_seguinte(mes):
    return deslocar_mes(mes, 1)


def limites_do_mes(mes):
    """('2026-12-01', '2026-12-31')."""
    ultimo = calendar.monthrange(int(mes[:4]), int(mes[5:7]))[1]
    return f"{mes}-01", f"{mes}-{ultimo:02d}"


def ultimos_meses(mes_final, n):
    """Do mais antigo ao mais novo, terminando em mes_final."""
    return [deslocar_mes(mes_final, -(n - 1 - i)) for i in range(n)]


def rotulo_mes(mes):
    return f"{MESES[int(mes[5:7]) - 1]} de {mes[:4]}"


def rotulo_curto(mes):
    return f"{MESES_CURTOS[int(mes[5:7]) - 1]}/{mes[2:4]}"


def data_br(iso):
    """'2026-12-08' -> '08/12/2026'."""
    return date.fromisoformat(iso).strftime("%d/%m/%Y")
