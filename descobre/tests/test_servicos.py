"""Testes da camada de serviços: sem Flask, sem navegador, sem formulário."""
from datetime import datetime, timedelta, timezone

import pytest

import servicos
from conftest import HOJE, MES
from servicos import ContaJaExiste, ErroDeNegocio, NaoEncontrado


def lancar(p, categoria, valor, data="2026-12-05", pago=True, desc=""):
    return servicos.registrar_movimentacao(p["db"], p["pid"], p["cats"][categoria], valor, data, desc, pago)


# ---------- contas e perfis ----------

def test_criar_conta_cria_perfil_com_categorias_padrao(pessoa):
    nomes = [c["nome"] for c in servicos.listar_categorias(pessoa["db"], pessoa["pid"])]
    assert "Salário" in nomes and "Moradia" in nomes
    perfil = servicos.listar_perfis(pessoa["db"], pessoa["uid"])[0]
    assert perfil["tipo"] == "pessoal" and perfil["nome"] == "Pessoal"


def test_perfil_empresarial_tem_categorias_de_empresa(empresa):
    nomes = {c["nome"] for c in servicos.listar_categorias(empresa["db"], empresa["pid"])}
    assert {"Faturamento", "Fornecedores", "Impostos"} <= nomes and "Salário" not in nomes


def test_senha_fica_com_hash(pessoa):
    h = pessoa["db"].execute("SELECT senha_hash FROM usuarios").fetchone()[0]
    assert "senha-forte-1" not in h


@pytest.mark.parametrize("nome,email,senha,tipo,trecho", [
    ("  ", "a@b.com", "senha-forte-1", "pessoal", "nome"),
    ("Ana", "sem-arroba", "senha-forte-1", "pessoal", "e-mail"),
    ("Ana", "a@b.com", "curta", "pessoal", "8 caracteres"),
    ("Ana", "a@b.com", "senha-forte-1", "outro", "tipo de perfil"),
])
def test_criar_conta_recusa_entrada_invalida(db, nome, email, senha, tipo, trecho):
    with pytest.raises(ErroDeNegocio, match=trecho):
        servicos.criar_conta(db, nome, email, senha, tipo)


def test_email_duplicado_ignora_maiusculas(pessoa):
    with pytest.raises(ContaJaExiste):
        servicos.criar_conta(pessoa["db"], "Outra", "ANA@exemplo.COM", "senha-forte-1")


def test_autenticar_e_mensagem_generica(pessoa):
    db = pessoa["db"]
    assert servicos.autenticar(db, " ANA@exemplo.com ", "senha-forte-1")["nome"] == "Ana"
    for email, senha in [("ana@exemplo.com", "errada"), ("naoexiste@x.com", "qualquer")]:
        with pytest.raises(ErroDeNegocio, match="E-mail ou senha incorretos"):
            servicos.autenticar(db, email, senha)


def test_bloqueio_depois_de_5_senhas_erradas_e_libera_com_o_tempo(pessoa):
    db = pessoa["db"]
    for _ in range(servicos.MAX_FALHAS):
        with pytest.raises(ErroDeNegocio):
            servicos.autenticar(db, "ana@exemplo.com", "errada")
    with pytest.raises(ErroDeNegocio, match="Muitas tentativas"):
        servicos.autenticar(db, "ana@exemplo.com", "senha-forte-1")           # nem a certa passa
    depois = datetime.now(timezone.utc) + servicos.BLOQUEIO + timedelta(seconds=1)
    assert servicos.autenticar(db, "ana@exemplo.com", "senha-forte-1", agora=depois)


def test_criar_perfil_e_limites(pessoa):
    db, uid = pessoa["db"], pessoa["uid"]
    servicos.criar_perfil(db, uid, "empresarial", "Loja da Ana")
    with pytest.raises(ErroDeNegocio, match="já tem um perfil"):
        servicos.criar_perfil(db, uid, "empresarial", "Loja da Ana")
    with pytest.raises(ErroDeNegocio, match="tipo de perfil"):
        servicos.criar_perfil(db, uid, "x", "Outro")
    for i in range(servicos.MAX_PERFIS):
        try:
            servicos.criar_perfil(db, uid, "pessoal", f"P{i}")
        except ErroDeNegocio:
            break
    with pytest.raises(ErroDeNegocio, match="até 5 perfis"):
        servicos.criar_perfil(db, uid, "pessoal", "Excedente")


def test_categorias_criar_e_excluir(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_categoria(db, pid, "Pets", "despesa")
    with pytest.raises(ErroDeNegocio, match="Já existe"):
        servicos.criar_categoria(db, pid, "Pets", "despesa")
    cat = next(c for c in servicos.listar_categorias(db, pid, "despesa") if c["nome"] == "Pets")
    servicos.excluir_categoria(db, pid, cat["id"])
    lancar(pessoa, "Moradia", "100")
    with pytest.raises(ErroDeNegocio, match="não pode ser excluída"):
        servicos.excluir_categoria(db, pid, pessoa["cats"]["Moradia"])


# ---------- receitas e despesas ----------

def test_exemplo_do_book_receita_1000_despesa_300_saldo_700(pessoa):
    lancar(pessoa, "Salário", "1.000,00")
    lancar(pessoa, "Moradia", "300")
    r = servicos.resumo_periodo(pessoa["db"], pessoa["pid"], MES)
    assert (r["receitas"], r["despesas"], r["resultado"]) == (100000, 30000, 70000)
    assert servicos.saldo_disponivel(pessoa["db"], pessoa["pid"]) == 70000


def test_tipo_vem_da_categoria(pessoa):
    lancar(pessoa, "Salário", "10")
    lancar(pessoa, "Moradia", "10")
    tipos = [m["tipo"] for m in servicos.listar_movimentacoes(pessoa["db"], pessoa["pid"], MES)]
    assert sorted(tipos) == ["despesa", "receita"]


@pytest.mark.parametrize("valor,data,trecho", [
    ("abc", "2026-12-05", "Valor inválido"), ("0", "2026-12-05", "maior que zero"),
    ("-5", "2026-12-05", "maior que zero"), ("1,234", "2026-12-05", "duas casas"),
    ("10", "31/02/2026", "data válida"), ("10", "", "data válida"),
])
def test_movimentacao_invalida_nao_grava(pessoa, valor, data, trecho):
    with pytest.raises(ErroDeNegocio, match=trecho):
        servicos.registrar_movimentacao(pessoa["db"], pessoa["pid"], pessoa["cats"]["Moradia"], valor, data)
    assert servicos.listar_movimentacoes(pessoa["db"], pessoa["pid"], MES) == []


def test_categoria_de_outro_perfil_ou_inexistente_e_recusada(pessoa, empresa):
    for categoria in (empresa["cats"]["Faturamento"], 9999, "lixo", None):
        with pytest.raises(ErroDeNegocio, match="categoria"):
            servicos.registrar_movimentacao(pessoa["db"], pessoa["pid"], categoria, "10", "2026-12-01")


def test_data_aceita_formato_brasileiro_e_descricao_longa_nao(pessoa):
    lancar(pessoa, "Moradia", "10", data="05/12/2026")
    assert servicos.listar_movimentacoes(pessoa["db"], pessoa["pid"], MES)[0]["data"] == "2026-12-05"
    with pytest.raises(ErroDeNegocio, match="120 caracteres"):
        lancar(pessoa, "Moradia", "10", desc="x" * 121)


def test_pendente_nao_entra_no_saldo_e_aparece_como_a_pagar(pessoa):
    lancar(pessoa, "Salário", "1000")
    lancar(pessoa, "Moradia", "400", pago=False)
    r = servicos.resumo_periodo(pessoa["db"], pessoa["pid"], MES)
    assert r["resultado"] == 100000 and r["a_pagar"] == 40000
    mid = servicos.listar_movimentacoes(pessoa["db"], pessoa["pid"], MES, status="pendente")[0]["id"]
    servicos.marcar_como_paga(pessoa["db"], pessoa["pid"], mid)
    r = servicos.resumo_periodo(pessoa["db"], pessoa["pid"], MES)
    assert r["resultado"] == 60000 and r["a_pagar"] == 0


def test_editar_e_excluir(pessoa):
    mid = lancar(pessoa, "Moradia", "100")
    servicos.editar_movimentacao(pessoa["db"], pessoa["pid"], mid, pessoa["cats"]["Salário"], "250,50", "2026-11-30", "ajuste", True)
    m = servicos.buscar_movimentacao(pessoa["db"], pessoa["pid"], mid)
    assert (m["tipo"], m["valor_centavos"], m["data"], m["categoria"]) == ("receita", 25050, "2026-11-30", "Salário")
    servicos.excluir_movimentacao(pessoa["db"], pessoa["pid"], mid)
    assert servicos.buscar_movimentacao(pessoa["db"], pessoa["pid"], mid) is None
    with pytest.raises(NaoEncontrado):
        servicos.excluir_movimentacao(pessoa["db"], pessoa["pid"], mid)


def test_um_perfil_nunca_mexe_nos_dados_de_outro(pessoa, empresa):
    mid = lancar(pessoa, "Moradia", "100")
    db = pessoa["db"]
    assert servicos.buscar_movimentacao(db, empresa["pid"], mid) is None
    for acao in (lambda: servicos.excluir_movimentacao(db, empresa["pid"], mid),
                 lambda: servicos.marcar_como_paga(db, empresa["pid"], mid),
                 lambda: servicos.editar_movimentacao(db, empresa["pid"], mid, empresa["cats"]["Impostos"], "1", "2026-12-01")):
        with pytest.raises(NaoEncontrado):
            acao()
    assert servicos.listar_movimentacoes(db, empresa["pid"], MES) == []
    assert servicos.saldo_disponivel(db, empresa["pid"]) == 0


def test_filtros_da_listagem(pessoa):
    lancar(pessoa, "Salário", "1000")
    lancar(pessoa, "Moradia", "300", pago=False)
    lancar(pessoa, "Lazer", "50", data="2026-11-20")           # outro mês
    db, pid = pessoa["db"], pessoa["pid"]
    assert len(servicos.listar_movimentacoes(db, pid, MES)) == 2
    assert len(servicos.listar_movimentacoes(db, pid, MES, tipo="despesa")) == 1
    assert len(servicos.listar_movimentacoes(db, pid, MES, status="pago")) == 1
    assert len(servicos.listar_movimentacoes(db, pid, MES, categoria_id=pessoa["cats"]["Salário"])) == 1
    assert len(servicos.listar_movimentacoes(db, pid, "2026-11")) == 1
    assert len(servicos.listar_movimentacoes(db, pid, MES, tipo="lixo", status="lixo", categoria_id="x")) == 2


def test_serie_mensal_preenche_meses_sem_movimento(pessoa):
    lancar(pessoa, "Salário", "1000", data="2026-10-05")
    lancar(pessoa, "Moradia", "400", data="2026-12-05")
    serie = servicos.serie_mensal(pessoa["db"], pessoa["pid"], MES, 3)
    assert [s["mes"] for s in serie] == ["2026-10", "2026-11", "2026-12"]
    assert [s["receitas"] for s in serie] == [100000, 0, 0]
    assert [s["despesas"] for s in serie] == [0, 0, 40000]
    assert serie[0]["rotulo"] == "out/26" and serie[0]["margem"] == 100


def test_por_categoria_ordenada_com_percentual(pessoa):
    lancar(pessoa, "Moradia", "600")
    lancar(pessoa, "Alimentação", "300")
    lancar(pessoa, "Lazer", "100")
    lancar(pessoa, "Transporte", "999", pago=False)            # pendente não conta
    assert servicos.por_categoria(pessoa["db"], pessoa["pid"], MES) == [
        ("Moradia", 60000, 60), ("Alimentação", 30000, 30), ("Lazer", 10000, 10)]


def test_contas_pendentes_marca_vencidas(pessoa):
    lancar(pessoa, "Moradia", "100", data="2026-12-01", pago=False)     # venceu
    lancar(pessoa, "Saúde", "50", data="2026-12-20", pago=False)        # ainda vai vencer
    p = servicos.contas_pendentes(pessoa["db"], pessoa["pid"], HOJE)
    assert [(x["categoria"], x["vencida"]) for x in p] == [("Moradia", True), ("Saúde", False)]


# ---------- empresa ----------

def test_indicadores_da_empresa(empresa):
    lancar(empresa, "Faturamento", "10000")
    lancar(empresa, "Fornecedores", "6000")
    i = servicos.indicadores_empresa(empresa["db"], empresa["pid"], MES)
    assert (i["faturamento"], i["custos"], i["lucro"], i["margem"], i["situacao"]) == (1000000, 600000, 400000, 40, "lucro")
    lancar(empresa, "Impostos", "9000", data="2026-11-10")
    assert servicos.indicadores_empresa(empresa["db"], empresa["pid"], "2026-11")["situacao"] == "prejuizo"
    assert servicos.indicadores_empresa(empresa["db"], empresa["pid"], "2026-10")["situacao"] == "zero"


def test_fluxo_de_caixa_acumula_o_saldo(empresa):
    lancar(empresa, "Faturamento", "5000", data="2026-09-10")           # antes da janela
    lancar(empresa, "Faturamento", "2000", data="2026-11-10")
    lancar(empresa, "Fornecedores", "3000", data="2026-12-10")
    fluxo = servicos.fluxo_de_caixa(empresa["db"], empresa["pid"], MES, 3)       # out, nov, dez
    assert [f["saldo_final"] for f in fluxo] == [500000, 700000, 400000]


# ---------- investimentos ----------

def test_investimentos_rendimentos_e_carteira(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_investimento(db, pid, "Tesouro Selic", "Tesouro Direto", "1000", "2026-10-15")
    inv = servicos.listar_investimentos(db, pid)[0]
    servicos.registrar_rendimento(db, pid, inv["id"], "12,50", "2026-11-15", "novembro")
    servicos.registrar_rendimento(db, pid, inv["id"], "-2,50", "2026-12-01")      # perda
    inv = servicos.listar_investimentos(db, pid)[0]
    assert (inv["rendimentos"], inv["total"], inv["rentabilidade"]) == (1000, 101000, 1.0)
    assert servicos.resumo_carteira(db, pid)["total"] == 101000
    assert [e["total"] for e in servicos.evolucao_carteira(db, pid, MES, 4)] == [0, 100000, 101250, 101000]


def test_carteira_nao_entra_no_saldo_de_caixa(pessoa):
    servicos.criar_investimento(pessoa["db"], pessoa["pid"], "CDB", "Renda fixa", "5000", "2026-12-01")
    assert servicos.saldo_disponivel(pessoa["db"], pessoa["pid"]) == 0


def test_investimento_invalido_e_de_outro_perfil(pessoa, empresa):
    db = pessoa["db"]
    with pytest.raises(ErroDeNegocio, match="tipo do investimento"):
        servicos.criar_investimento(db, pessoa["pid"], "X", "Cripto 1000x", "10", "2026-12-01")
    with pytest.raises(ErroDeNegocio, match="nome"):
        servicos.criar_investimento(db, pessoa["pid"], " ", "Renda fixa", "10", "2026-12-01")
    servicos.criar_investimento(db, pessoa["pid"], "CDB", "Renda fixa", "100", "2026-12-01")
    iid = servicos.listar_investimentos(db, pessoa["pid"])[0]["id"]
    with pytest.raises(NaoEncontrado):
        servicos.registrar_rendimento(db, empresa["pid"], iid, "1", "2026-12-01")
    with pytest.raises(NaoEncontrado):
        servicos.excluir_investimento(db, empresa["pid"], iid)
    servicos.excluir_investimento(db, pessoa["pid"], iid)
    assert db.execute("SELECT COUNT(*) FROM rendimentos").fetchone()[0] == 0


def test_excluir_investimento_apaga_os_rendimentos(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_investimento(db, pid, "CDB", "Renda fixa", "100", "2026-12-01")
    iid = servicos.listar_investimentos(db, pid)[0]["id"]
    servicos.registrar_rendimento(db, pid, iid, "1", "2026-12-02")
    servicos.excluir_investimento(db, pid, iid)
    assert db.execute("SELECT COUNT(*) FROM rendimentos").fetchone()[0] == 0


# ---------- metas ----------

def test_meta_de_limite_de_gastos_por_categoria(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_meta(db, pid, "limite_gasto", "Mercado", "500", pessoa["cats"]["Alimentação"])
    situacoes = []
    for valor in ("300", "150", "100"):                     # 300 → ok, 450 → atenção, 550 → estourou
        lancar(pessoa, "Alimentação", valor)
        situacoes.append(servicos.listar_metas(db, pid, MES)[0]["situacao"])
    assert situacoes == ["ok", "atencao", "estourou"]
    m = servicos.listar_metas(db, pid, MES)[0]
    assert (m["atual"], m["alvo"], m["percentual"]) == (55000, 50000, 110)
    lancar(pessoa, "Lazer", "999")                          # outra categoria não conta
    assert servicos.listar_metas(db, pid, MES)[0]["atual"] == 55000


def test_meta_de_limite_total_e_categoria_invalida(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_meta(db, pid, "limite_gasto", "Tudo", "1000")
    lancar(pessoa, "Lazer", "300")
    lancar(pessoa, "Moradia", "200")
    assert servicos.listar_metas(db, pid, MES)[0]["atual"] == 50000
    with pytest.raises(ErroDeNegocio, match="categoria de despesa"):
        servicos.criar_meta(db, pid, "limite_gasto", "X", "10", pessoa["cats"]["Salário"])


def test_meta_de_economia_guardar_e_retirar(pessoa):
    db, pid = pessoa["db"], pessoa["pid"]
    servicos.criar_meta(db, pid, "economia", "Viagem", "1000")
    mid = servicos.listar_metas(db, pid, MES)[0]["id"]
    servicos.adicionar_valor_meta(db, pid, mid, "400")
    servicos.adicionar_valor_meta(db, pid, mid, "-100")
    m = servicos.listar_metas(db, pid, MES)[0]
    assert (m["atual"], m["percentual"], m["situacao"]) == (30000, 30, "andamento")
    with pytest.raises(ErroDeNegocio, match="retirar mais"):
        servicos.adicionar_valor_meta(db, pid, mid, "-300,01")
    servicos.adicionar_valor_meta(db, pid, mid, "700")
    assert servicos.listar_metas(db, pid, MES)[0]["situacao"] == "atingida"


def test_meta_de_faturamento_so_para_empresa(pessoa, empresa):
    with pytest.raises(ErroDeNegocio, match="perfis empresariais"):
        servicos.criar_meta(pessoa["db"], pessoa["pid"], "faturamento", "Vender", "1000")
    servicos.criar_meta(empresa["db"], empresa["pid"], "faturamento", "Vender 5 mil", "5000")
    lancar(empresa, "Faturamento", "5000")
    assert servicos.listar_metas(empresa["db"], empresa["pid"], MES)[0]["situacao"] == "atingida"


def test_metas_de_outro_perfil_sao_intocaveis(pessoa, empresa):
    servicos.criar_meta(pessoa["db"], pessoa["pid"], "economia", "Viagem", "1000")
    mid = servicos.listar_metas(pessoa["db"], pessoa["pid"], MES)[0]["id"]
    with pytest.raises(NaoEncontrado):
        servicos.adicionar_valor_meta(empresa["db"], empresa["pid"], mid, "10")
    with pytest.raises(NaoEncontrado):
        servicos.excluir_meta(empresa["db"], empresa["pid"], mid)
    assert servicos.listar_metas(empresa["db"], empresa["pid"], MES) == []


# ---------- visão geral, CSV e assistente ----------

def test_visao_geral_reune_os_numeros(pessoa):
    lancar(pessoa, "Salário", "1000")
    lancar(pessoa, "Moradia", "300")
    lancar(pessoa, "Lazer", "80", data="2026-12-20", pago=False)
    servicos.criar_investimento(pessoa["db"], pessoa["pid"], "CDB", "Renda fixa", "200", "2026-12-01")
    v = servicos.visao_geral(pessoa["db"], pessoa["pid"], MES, HOJE)
    assert v["saldo"] == 70000 and v["resumo"]["resultado"] == 70000
    assert v["carteira"]["total"] == 20000 and len(v["serie"]) == 6
    assert [p["categoria"] for p in v["pendentes"]] == ["Lazer"]
    assert v["categorias"][0][0] == "Moradia"


def test_csv_em_portugues_e_sem_injecao_de_formula(pessoa):
    lancar(pessoa, "Salário", "1.234,56", data="2026-12-01", desc="=HIPERLINK(\"http://x\")")
    lancar(pessoa, "Moradia", "50", data="2026-12-02", pago=False)
    texto, de, ate = servicos.exportar_csv(pessoa["db"], pessoa["pid"], "2026-12-01", "31/12/2026")
    linhas = texto.split("\r\n")
    assert linhas[0] == "Data;Tipo;Categoria;Descrição;Valor;Situação"
    assert linhas[1].startswith("01/12/2026;Receita;Salário;")
    assert linhas[1].endswith(";1234,56;Pago") and "'=HIPERLINK" in linhas[1]
    assert linhas[2].endswith(";50,00;Pendente")
    assert (de.isoformat(), ate.isoformat()) == ("2026-12-01", "2026-12-31")


def test_csv_periodo_invalido(pessoa):
    for de, ate, trecho in [("2026-12-31", "2026-12-01", "anterior"), ("2000-01-01", "2026-12-01", "5 anos"),
                            ("lixo", "2026-12-01", "data válida")]:
        with pytest.raises(ErroDeNegocio, match=trecho):
            servicos.exportar_csv(pessoa["db"], pessoa["pid"], de, ate)


def test_csv_nao_vaza_dados_de_outro_perfil(pessoa, empresa):
    lancar(pessoa, "Moradia", "77", desc="segredo")
    texto, _, _ = servicos.exportar_csv(empresa["db"], empresa["pid"], "2026-12-01", "2026-12-31")
    assert "segredo" not in texto and texto.count("\r\n") == 1


def test_assistente_com_dados_do_mes(pessoa):
    lancar(pessoa, "Salário", "1000", data="2026-11-05")
    lancar(pessoa, "Moradia", "300", data="2026-11-06")
    lancar(pessoa, "Salário", "1000")
    lancar(pessoa, "Moradia", "600")
    lancar(pessoa, "Lazer", "100", data="2026-12-01", pago=False)       # vencida (antes de 08/12)
    servicos.criar_meta(pessoa["db"], pessoa["pid"], "limite_gasto", "Moradia", "500", pessoa["cats"]["Moradia"])
    textos = " | ".join(i["titulo"] + " " + i["texto"] for i in
                        servicos.analisar_mes(pessoa["db"], pessoa["pid"], MES, HOJE))
    assert "Moradia pesa nas despesas" in textos and "Despesas em alta" in textos
    assert "1 conta vencida" in textos and "Limite estourado: Moradia" in textos
