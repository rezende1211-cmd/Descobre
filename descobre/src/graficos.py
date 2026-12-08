"""Geometria dos gráficos de barras em SVG (calculada aqui, desenhada no template).

Gráfico gerado no servidor: funciona sem JavaScript, sem internet, e é testável.
"""
import math

from regras import formatar_compacto, formatar_reais

LARGURA, ALTURA = 640, 280
ESQ, DIR, TOPO, BASE = 66, 12, 14, 34


def eixo_y(minimo, maximo, intervalos=4):
    """Escolhe um passo 'redondo' (1, 2, 2,5 ou 5 × 10^k) e devolve
    (base, topo, ticks), todos em centavos."""
    base, topo = min(minimo, 0), max(maximo, 0)
    if topo == base:
        topo = 10_000
    bruto = (topo - base) / intervalos
    magnitude = 10 ** math.floor(math.log10(bruto)) if bruto >= 1 else 1
    passo = magnitude
    for m in (1, 2, 2.5, 5, 10):
        passo = m * magnitude
        if passo >= bruto:
            break
    passo = max(1, int(passo))
    base_final = math.floor(base / passo) * passo
    topo_final = math.ceil(topo / passo) * passo
    return base_final, topo_final, list(range(base_final, topo_final + 1, passo))


def barras_agrupadas(rotulos, series, formato=formatar_reais):
    """series: lista de (nome, valores, classe_css). Devolve o que o template precisa."""
    todos = [v for _, valores, _ in series for v in valores]
    base, topo, ticks = eixo_y(min(todos, default=0), max(todos, default=0))
    area_l, area_a = LARGURA - ESQ - DIR, ALTURA - TOPO - BASE

    def y(valor):
        return TOPO + (topo - valor) * area_a / (topo - base)

    y0 = y(0)
    por_grupo = area_l / max(len(rotulos), 1)
    largura = min(28, por_grupo * 0.7 / len(series))
    folga = 4
    ocupado = len(series) * largura + (len(series) - 1) * folga

    grupos = []
    for i, rotulo in enumerate(rotulos):
        centro = ESQ + (i + 0.5) * por_grupo
        barras = []
        for j, (nome, valores, classe) in enumerate(series):
            v = valores[i]
            alto = y0 - y(v) if v >= 0 else y(v) - y0
            barras.append({
                "x": round(centro - ocupado / 2 + j * (largura + folga), 1),
                "y": round(y(v) if v >= 0 else y0, 1),
                "largura": round(largura, 1),
                "altura": round(max(alto, 1 if v else 0), 1),
                "classe": classe + (" negativa" if v < 0 else ""),
                "titulo": f"{rotulo}: {nome} {formato(v)}",
            })
        grupos.append({"rotulo": rotulo, "x": round(centro, 1), "barras": barras})

    return {
        "largura": LARGURA, "altura": ALTURA, "esquerda": ESQ, "direita": LARGURA - DIR,
        "y_zero": round(y0, 1), "y_rotulo": ALTURA - 10,
        "ticks": [{"y": round(y(t), 1), "rotulo": formatar_compacto(t)} for t in ticks],
        "grupos": grupos,
        "legenda": [{"nome": nome, "classe": classe} for nome, _, classe in series],
        "colunas": [nome for nome, _, _ in series],
        "tabela": [(rotulo, [formato(valores[i]) for _, valores, _ in series])
                   for i, rotulo in enumerate(rotulos)],
        "descricao": "Gráfico de barras com " + "; ".join(
            f"{rotulo}: " + ", ".join(f"{nome} {formato(valores[i])}" for nome, valores, _ in series)
            for i, rotulo in enumerate(rotulos)),
    }
