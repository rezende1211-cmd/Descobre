import pytest

import assistente
import graficos
from regras import (DataInvalida, ValorInvalido, converter_data, converter_para_centavos, deslocar_mes,
                    formatar_compacto, formatar_reais, limites_do_mes, normalizar_mes, percentual,
                    rotulo_curto, rotulo_mes, ultimos_meses)


@pytest.mark.parametrize("texto,esperado", [
    ("30", 3000), ("30,50", 3050), ("1.234,56", 123456), ("R$ 200,00", 20000), ("12.5", 1250),
    ("1.500", 150000), ("1.234.567", 123456700), ("1.5", 150), ("0.500", 50), ("+5", 500),
])
def test_converter_valores_validos(texto, esperado):
    assert converter_para_centavos(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", "-5", "0", "0,00", "1,234", "nan", "inf", "1e5", "--5", "5,5,5", "1000000000000"])
def test_converter_valores_invalidos(texto):
    with pytest.raises(ValorInvalido):
        converter_para_centavos(texto)


def test_negativo_so_quando_permitido():
    assert converter_para_centavos("-12,50", permitir_negativo=True) == -1250
    for ruim in ("-0", "-0,00", "--1"):
        with pytest.raises(ValorInvalido):
            converter_para_centavos(ruim, permitir_negativo=True)


def test_formatar():
    assert formatar_reais(123456) == "R$ 1.234,56" and formatar_reais(5) == "R$ 0,05"
    assert formatar_reais(-70000) == "-R$ 700,00"
    assert [formatar_compacto(c) for c in (0, 50000, 150000, 600000, 250000000, -150000)] == [
        "R$ 0", "R$ 500", "R$ 1,5 mil", "R$ 6 mil", "R$ 2,5 mi", "-R$ 1,5 mil"]
    assert percentual(1, 3) == 33 and percentual(5, 0) == 0


def test_datas():
    assert converter_data("2026-12-08").isoformat() == "2026-12-08"
    assert converter_data("08/12/2026").isoformat() == "2026-12-08"
    for ruim in ("", "31/02/2026", "2026-13-01", "01/01/1999", "01/01/2101", "ontem"):
        with pytest.raises(DataInvalida):
            converter_data(ruim)


def test_meses():
    assert deslocar_mes("2026-01", -1) == "2025-12" and deslocar_mes("2026-12", 1) == "2027-01"
    assert ultimos_meses("2026-02", 3) == ["2025-12", "2026-01", "2026-02"]
    assert limites_do_mes("2024-02") == ("2024-02-01", "2024-02-29")       # ano bissexto
    assert limites_do_mes("2026-12") == ("2026-12-01", "2026-12-31")
    assert rotulo_mes("2026-03") == "março de 2026" and rotulo_curto("2026-03") == "mar/26"
    assert normalizar_mes("2026-07", "x") == "2026-07"
    for ruim in (None, "", "2026-13", "26-01", "1999-01", "2026-1", "2026-01-05"):
        assert normalizar_mes(ruim, "padrao") == "padrao"


# ---------- gráficos ----------

def test_eixo_y_escolhe_passos_redondos():
    assert graficos.eixo_y(0, 520000)[2] == [0, 200000, 400000, 600000]
    assert graficos.eixo_y(-30000, 120000)[2] == [-50000, 0, 50000, 100000, 150000]
    assert graficos.eixo_y(0, 0)[2][0] == 0 and graficos.eixo_y(0, 0)[1] > 0      # tudo zero não quebra
    base, topo, ticks = graficos.eixo_y(0, 37)                                      # valores minúsculos
    assert topo >= 37 and ticks[0] == 0


def test_barras_agrupadas_geometria_e_valores_negativos():
    g = graficos.barras_agrupadas(["a", "b"], [("R", [100000, 0], "receitas"), ("D", [50000, -20000], "despesas")])
    assert len(g["grupos"]) == 2 and len(g["grupos"][0]["barras"]) == 2
    b = g["grupos"]
    assert b[0]["barras"][0]["altura"] > b[0]["barras"][1]["altura"] > 0           # 1000 > 500
    assert b[1]["barras"][0]["altura"] == 0                                         # zero não desenha
    negativa = b[1]["barras"][1]
    assert "negativa" in negativa["classe"] and negativa["y"] == g["y_zero"]        # desce a partir do zero
    for barra in (x for grupo in b for x in grupo["barras"]):
        assert 0 <= barra["y"] <= g["altura"] and barra["y"] + barra["altura"] <= g["altura"]
    assert g["tabela"][0] == ("a", ["R$ 1.000,00", "R$ 500,00"]) and "R$ 1.000,00" in g["descricao"]


# ---------- assistente ----------

def insights(**kw):
    base = dict(mes="2026-12", tipo_perfil="pessoal", receitas=0, despesas=0, despesas_anterior=0,
                categorias=[], vencidas_qtd=0, vencidas_total=0, metas_estouradas=[])
    return assistente.gerar_insights(**{**base, **kw})


def titulos(itens):
    return [i["titulo"] for i in itens]


def test_assistente_sem_dados():
    [i] = insights()
    assert i["nivel"] == "info" and "Sem lançamentos" in i["titulo"]


def test_assistente_folga_boa_moderada_pequena_e_negativa():
    assert "Boa folga no mês" in titulos(insights(receitas=100000, despesas=70000))      # 30%
    assert "Folga moderada" in titulos(insights(receitas=100000, despesas=85000))        # 15%
    assert "Folga pequena" in titulos(insights(receitas=100000, despesas=95000))         # 5%
    neg = insights(receitas=100000, despesas=130000)
    assert "Despesas acima das receitas" in titulos(neg) and neg[0]["nivel"] == "alerta"


def test_assistente_categoria_tendencia_vencidas_e_metas():
    t = insights(receitas=100000, despesas=60000, despesas_anterior=40000,
                 categorias=[("Moradia", 30000), ("Lazer", 30000)], vencidas_qtd=2, vencidas_total=15000,
                 metas_estouradas=["Mercado"])
    assert {"Moradia pesa nas despesas", "Despesas em alta", "2 contas vencidas", "Limite estourado: Mercado"} <= set(titulos(t))
    assert "Despesas em queda" in titulos(insights(receitas=1, despesas=30000, despesas_anterior=60000))
    assert "Despesas estáveis" in titulos(insights(receitas=1, despesas=61000, despesas_anterior=60000))
    assert "Maior gasto do mês" in titulos(insights(receitas=1, despesas=100, categorias=[("A", 30)]))


def test_assistente_usa_linguagem_de_empresa():
    [resumo, *_] = insights(tipo_perfil="empresarial", receitas=100000, despesas=120000)
    assert "prejuízo" in resumo["texto"] and "faturou" in resumo["texto"]
