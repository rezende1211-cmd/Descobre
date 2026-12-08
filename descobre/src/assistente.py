"""Assistente financeiro: regras simples sobre os lançamentos do mês.

Não usa inteligência artificial nem dá recomendação de investimento: aponta o
que os números do próprio usuário mostram (função pura, fácil de testar).
"""
from regras import formatar_reais, percentual, rotulo_mes

REFERENCIA_FOLGA = 20      # % das receitas que vale reservar
DOMINANCIA = 40            # % das despesas em uma só categoria que merece atenção
VARIACAO = 10              # % de variação das despesas que merece aviso


def _plural(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def gerar_insights(*, mes, tipo_perfil, receitas, despesas, despesas_anterior,
                   categorias, vencidas_qtd, vencidas_total, metas_estouradas):
    """categorias: [(nome, total)] em ordem decrescente de despesa."""
    empresa = tipo_perfil == "empresarial"
    itens = []

    def add(nivel, titulo, texto):
        itens.append({"nivel": nivel, "titulo": titulo, "texto": texto})

    if receitas == 0 and despesas == 0:
        add("info", f"Sem lançamentos pagos em {rotulo_mes(mes)}",
            "Registre receitas e despesas (marcadas como pagas) para o assistente analisar o mês.")
    else:
        resultado = receitas - despesas
        if empresa:
            fecho = "lucro" if resultado >= 0 else "prejuízo"
            texto = (f"A empresa faturou {formatar_reais(receitas)}, teve custos de "
                     f"{formatar_reais(despesas)} e fechou com {fecho} de "
                     f"{formatar_reais(abs(resultado))}.")
        else:
            texto = (f"Você recebeu {formatar_reais(receitas)} e gastou "
                     f"{formatar_reais(despesas)}. O resultado do mês foi {formatar_reais(resultado)}.")
        add("ok" if resultado >= 0 else "alerta", f"Resumo de {rotulo_mes(mes)}", texto)

        sobra = "margem de lucro" if empresa else "o que sobrou"
        if resultado < 0:
            add("alerta", "Despesas acima das receitas",
                f"As despesas superaram as receitas em {formatar_reais(-resultado)}. "
                "Veja a categoria de maior gasto abaixo para decidir onde reduzir.")
        elif receitas > 0:
            taxa = percentual(resultado, receitas)
            if taxa >= REFERENCIA_FOLGA:
                add("ok", "Boa folga no mês",
                    f"A {sobra} foi de {taxa}% das receitas, acima da referência de "
                    f"{REFERENCIA_FOLGA}%.")
            elif taxa < 10:
                add("info", "Folga pequena",
                    f"Só {taxa}% das receitas sobraram. Separe uma parte assim que receber, "
                    "antes de gastar.")
            else:
                add("info", "Folga moderada",
                    f"Sobraram {taxa}% das receitas. Chegar a {REFERENCIA_FOLGA}% dá mais segurança.")

        if categorias and despesas > 0:
            nome, total = categorias[0]
            parte = percentual(total, despesas)
            if parte >= DOMINANCIA:
                add("alerta", f"{nome} pesa nas despesas",
                    f"{nome} foi o maior gasto: {formatar_reais(total)} ({parte}% das despesas). "
                    "Vale revisar esse item primeiro.")
            else:
                add("info", "Maior gasto do mês",
                    f"{nome} foi o maior gasto: {formatar_reais(total)} ({parte}% das despesas).")

        if despesas_anterior > 0:
            variacao = round((despesas - despesas_anterior) * 100 / despesas_anterior)
            if variacao >= VARIACAO:
                add("alerta", "Despesas em alta",
                    f"As despesas subiram {variacao}% em relação ao mês anterior.")
            elif variacao <= -VARIACAO:
                add("ok", "Despesas em queda",
                    f"As despesas caíram {-variacao}% em relação ao mês anterior.")
            else:
                add("info", "Despesas estáveis",
                    f"A variação foi de {variacao}% em relação ao mês anterior.")

    if vencidas_qtd:
        add("alerta", _plural(vencidas_qtd, "conta vencida", "contas vencidas"),
            f"Somam {formatar_reais(vencidas_total)}. Pague ou atualize a data para evitar juros e multa.")
    for titulo in metas_estouradas:
        add("alerta", f"Limite estourado: {titulo}", "O gasto passou do limite definido para este mês.")
    return itens
