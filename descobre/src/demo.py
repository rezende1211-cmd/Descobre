"""Popula um banco com dados FICTÍCIOS para demonstração.

Uso:  python src/demo.py            (cria/atualiza descobre.db)
Login: demo@descobre.app / demo-12345
Cria um perfil pessoal e um empresarial com 6 meses de lançamentos, metas e investimentos.
"""
import os
import sys
from datetime import date

import banco
import servicos
from regras import deslocar_mes, mes_de

PESSOAL = {  # categoria: valores dos últimos 6 meses (R$), do mais antigo ao atual
    "Salário": (5000, 5000, 5000, 5200, 5200, 5200),
    "Renda extra": (0, 350, 0, 600, 0, 450),
    "Moradia": (1400, 1400, 1400, 1400, 1450, 1450),
    "Alimentação": (820, 900, 760, 980, 1040, 1180),
    "Transporte": (310, 280, 350, 300, 420, 330),
    "Lazer": (180, 260, 420, 210, 350, 480),
    "Saúde": (0, 140, 0, 90, 0, 210),
    "Contas e assinaturas": (210, 210, 225, 225, 240, 240),
}
EMPRESA = {
    "Faturamento": (17800, 18900, 16200, 19500, 21400, 20300),
    "Fornecedores": (6900, 7300, 6600, 7800, 8200, 7900),
    "Folha de pagamento": (6000, 6000, 6000, 6400, 6400, 6400),
    "Impostos": (1780, 1890, 1620, 1950, 2140, 2030),
    "Aluguel e contas": (2300, 2300, 2300, 2300, 2300, 2300),
    "Marketing": (600, 400, 900, 500, 700, 650),
}


def _lancar_serie(db, perfil_id, dados, hoje):
    cats = {c["nome"]: c["id"] for c in servicos.listar_categorias(db, perfil_id)}
    mes_atual = mes_de(hoje)
    for i in range(6):
        mes = deslocar_mes(mes_atual, i - 5)
        for n, (nome, valores) in enumerate(dados.items()):
            if valores[i]:
                dia = min(3 + 3 * n, 27, hoje.day if mes == mes_atual else 27)
                servicos.registrar_movimentacao(db, perfil_id, cats[nome], str(valores[i]), f"{mes}-{dia:02d}")
    return cats


def popular(db, hoje=None):
    hoje = hoje or date.today()
    atual = mes_de(hoje)
    uid, pessoal = servicos.criar_conta(db, "Bruno (demonstração)", "demo@descobre.app",
                                        "demo-12345", "pessoal", "Minhas finanças")
    cats = _lancar_serie(db, pessoal, PESSOAL, hoje)
    # contas ainda não pagas: uma vencida e uma a vencer
    servicos.registrar_movimentacao(db, pessoal, cats["Contas e assinaturas"], "640", f"{atual}-02", "Fatura do cartão", pago=False)
    servicos.registrar_movimentacao(db, pessoal, cats["Moradia"], "1450", f"{atual}-27", "Aluguel", pago=False)
    servicos.criar_meta(db, pessoal, "limite_gasto", "Mercado do mês", "1000", cats["Alimentação"])
    servicos.criar_meta(db, pessoal, "limite_gasto", "Lazer", "600", cats["Lazer"])
    servicos.criar_meta(db, pessoal, "economia", "Viagem de fim de ano", "3000")
    servicos.adicionar_valor_meta(db, pessoal, servicos.listar_metas(db, pessoal, atual)[-1]["id"], "1200")
    servicos.criar_investimento(db, pessoal, "Tesouro Selic 2029", "Tesouro Direto", "5000", f"{deslocar_mes(atual, -4)}-10")
    servicos.criar_investimento(db, pessoal, "CDB do banco", "Renda fixa", "2000", f"{deslocar_mes(atual, -2)}-15")
    for inv in servicos.listar_investimentos(db, pessoal):
        for k, valor in enumerate(("38,40", "41,10", "39,75", "44,20")):
            mes = deslocar_mes(atual, -3 + k)
            if mes >= inv["data"][:7]:
                servicos.registrar_rendimento(db, pessoal, inv["id"], valor, f"{mes}-28" if mes < atual else f"{mes}-0{min(hoje.day, 9)}")

    _, empresa = uid, servicos.criar_perfil(db, uid, "empresarial", "Padaria Pão Quente")
    ecats = _lancar_serie(db, empresa, EMPRESA, hoje)
    servicos.registrar_movimentacao(db, empresa, ecats["Fornecedores"], "3200", f"{atual}-04", "Farinha e laticínios", pago=False)
    servicos.criar_meta(db, empresa, "faturamento", "Faturar R$ 22 mil", "22000")
    servicos.criar_meta(db, empresa, "limite_gasto", "Marketing", "800", ecats["Marketing"])
    return uid


if __name__ == "__main__":
    caminho = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "descobre.db")
    conexao = banco.abrir_banco(caminho)
    banco.preparar_banco(conexao)
    try:
        popular(conexao)
        print("Dados fictícios criados. Login: demo@descobre.app / demo-12345")
    except servicos.ContaJaExiste:
        print("O usuário de demonstração já existe neste banco.")
