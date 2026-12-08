import pytest

import banco
import servicos
from conftest import HOJE

PAGINAS = ["/visao-geral", "/movimentacoes", "/empresa", "/investimentos", "/metas",
           "/relatorios", "/assistente", "/configuracoes"]


def categorias(app, perfil_id=1):
    db = banco.abrir_banco(app.config["DATABASE"])
    try:
        return {c["nome"]: c["id"] for c in servicos.listar_categorias(db, perfil_id)}
    finally:
        db.close()


def lancar(cli, categoria_id, valor, data="2026-12-05", descricao="", pago="1"):
    dados = {"categoria_id": categoria_id, "valor": valor, "data": data, "descricao": descricao, "mes": "2026-12"}
    if pago:
        dados["pago"] = pago
    return cli.post("/movimentacoes", dados, follow_redirects=True)


def html(r):
    return r.get_data(as_text=True)


# ---------- acesso ----------

@pytest.mark.parametrize("url", PAGINAS + ["/movimentacoes/1/editar", "/relatorios/movimentacoes.csv"])
def test_sem_login_vai_para_entrar(novo, url):
    r = novo().get(url)
    assert r.status_code == 302 and r.headers["Location"].endswith("/entrar")


def test_raiz_redireciona(novo, ana):
    assert novo().get("/").headers["Location"].endswith("/entrar")
    assert ana.get("/").headers["Location"].endswith("/visao-geral")


def test_cadastro_loga_e_cria_perfil_com_categorias(ana, app):
    r = ana.get("/visao-geral")
    assert r.status_code == 200 and "Visão geral" in html(r) and "dezembro de 2026" in html(r)
    assert "Salário" in categorias(app) and "Moradia" in categorias(app)


def test_cadastro_invalido_e_duplicado(novo, ana):
    c = novo()
    r = c.cadastrar(email="sem-arroba")
    assert r.status_code == 400 and "e-mail válido" in html(r)
    assert "8 caracteres" in html(c.cadastrar(email="x@y.com", senha="curta"))
    r = c.cadastrar(email="ANA@exemplo.com")
    assert r.status_code == 302 and r.headers["Location"].endswith("/entrar")


def test_login_logout_e_senha_errada(novo, ana):
    c = novo()
    r = c.post("/entrar", {"email": "ana@exemplo.com", "senha": "errada"})
    assert r.status_code == 401 and "E-mail ou senha incorretos" in html(r)
    assert c.post("/entrar", {"email": "ana@exemplo.com", "senha": "senha-forte-1"}).status_code == 302
    assert c.get("/visao-geral").status_code == 200
    c.post("/sair")
    assert c.get("/visao-geral").status_code == 302


def test_bloqueio_apos_cinco_erros_no_login(novo, ana):
    c = novo()
    for _ in range(5):
        c.post("/entrar", {"email": "ana@exemplo.com", "senha": "errada"})
    r = c.post("/entrar", {"email": "ana@exemplo.com", "senha": "senha-forte-1"})
    assert r.status_code == 401 and "Muitas tentativas" in html(r)


def test_post_sem_csrf_e_400(app):
    c = app.test_client()
    assert c.post("/entrar", data={"email": "a@b.com", "senha": "x"}).status_code == 400
    assert c.post("/entrar", data={"_csrf": "falso"}).status_code == 400


def test_cabecalhos_de_seguranca(novo):
    h = novo().get("/entrar").headers
    assert "default-src 'self'" in h["Content-Security-Policy"] and "script-src" not in h["Content-Security-Policy"]
    assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff"


def test_todas_as_paginas_abrem_e_marcam_o_menu(ana):
    for url in PAGINAS:
        r = ana.get(url)
        assert r.status_code == 200 and 'aria-current="page"' in html(r), url


def test_pagina_inexistente_e_mes_invalido(ana, novo):
    assert "Não encontramos" in html(ana.get("/nao-existe"))
    assert "Não encontramos" in html(novo().get("/nao-existe"))
    assert ana.get("/visao-geral?mes=lixo").status_code == 200
    assert "dezembro de 2026" in html(ana.get("/movimentacoes?mes=2026-13"))


# ---------- fluxo principal (exemplo do Book) ----------

def test_receita_1000_despesa_300_saldo_700(ana, app):
    c = categorias(app)
    assert "Lançamento registrado" in html(lancar(ana, c["Salário"], "1000"))
    lancar(ana, c["Moradia"], "300")
    pagina = html(ana.get("/visao-geral"))
    assert "R$ 700,00" in pagina and "R$ 1.000,00" in pagina and "R$ 300,00" in pagina


def test_lancamento_invalido_mostra_erro_e_nao_grava(ana, app):
    c = categorias(app)
    assert "Valor inválido" in html(lancar(ana, c["Moradia"], "abc"))
    assert "maior que zero" in html(lancar(ana, c["Moradia"], "-5"))
    assert "categoria" in html(lancar(ana, "", "10"))
    assert "Nenhum lançamento" in html(ana.get("/movimentacoes?mes=2026-12"))


def test_descricao_com_html_e_escapada(ana, app):
    lancar(ana, categorias(app)["Moradia"], "10", descricao="<script>alert(1)</script>")
    pagina = html(ana.get("/movimentacoes?mes=2026-12"))
    assert "<script>alert(1)</script>" not in pagina and "&lt;script&gt;" in pagina


def test_conta_pendente_vencida_e_marcar_como_paga(ana, app):
    lancar(ana, categorias(app)["Moradia"], "400", data="2026-12-01", pago="")
    assert "Vencida" in html(ana.get("/visao-geral")) and "R$ 0,00" in html(ana.get("/visao-geral"))
    ana.post("/movimentacoes/1/pagar", {"mes": "2026-12"})
    pagina = html(ana.get("/visao-geral"))
    assert "Vencida" not in pagina and "R$ 400,00" in pagina


def test_editar_e_excluir(ana, app):
    c = categorias(app)
    lancar(ana, c["Moradia"], "100")
    assert "Editar lançamento" in html(ana.get("/movimentacoes/1/editar"))
    r = ana.post("/movimentacoes/1/editar", {"categoria_id": c["Salário"], "valor": "250,50", "data": "2026-12-06",
                                             "descricao": "ajuste", "pago": "1"}, follow_redirects=True)
    assert "Lançamento atualizado" in html(r) and "+ R$ 250,50" in html(r)
    r = ana.post("/movimentacoes/1/editar", {"categoria_id": c["Salário"], "valor": "zero", "data": "2026-12-06"}, follow_redirects=True)
    assert "Valor inválido" in html(r)
    assert "Lançamento excluído" in html(ana.post("/movimentacoes/1/excluir", {"mes": "2026-12"}, follow_redirects=True))
    assert ana.get("/movimentacoes/1/editar").status_code == 404


# ---------- isolamento entre usuários e perfis ----------

def test_outro_usuario_nao_ve_nem_altera_meus_dados(ana, novo, app):
    lancar(ana, categorias(app)["Moradia"], "123", descricao="segredo da Ana")
    bia = novo()
    bia.cadastrar(nome="Bia", email="bia@exemplo.com")
    assert "segredo da Ana" not in html(bia.get("/movimentacoes?mes=2026-12"))
    assert bia.get("/movimentacoes/1/editar").status_code == 404
    assert bia.post("/movimentacoes/1/excluir", {}).status_code == 404
    assert bia.post("/movimentacoes/1/pagar", {}).status_code == 404
    assert "segredo da Ana" not in html(bia.get("/relatorios/movimentacoes.csv?de=2026-12-01&ate=2026-12-31"))
    assert "segredo da Ana" in html(ana.get("/movimentacoes?mes=2026-12"))


def test_categoria_de_outro_usuario_e_recusada(ana, novo, app):
    bia = novo()
    bia.cadastrar(nome="Bia", email="bia@exemplo.com")
    categoria_da_ana = categorias(app, 1)["Moradia"]
    assert "categoria" in html(lancar(bia, categoria_da_ana, "10"))


def test_criar_perfil_empresarial_e_trocar(ana, app):
    assert "usa um perfil empresarial" in html(ana.get("/empresa"))
    r = ana.post("/configuracoes/perfis", {"nome": "Minha loja", "tipo": "empresarial"}, follow_redirects=True)
    assert "Perfil criado" in html(r) and "Minha loja" in html(r)
    ana.post("/perfil/trocar", {"perfil_id": "2"})
    pagina = html(ana.get("/empresa"))
    assert "Faturamento" in pagina and "Margem de lucro" in pagina
    assert "Faturamento" in html(ana.get("/movimentacoes"))              # categorias do perfil empresarial
    assert "Salário" not in html(ana.get("/movimentacoes"))
    ana.post("/perfil/trocar", {"perfil_id": "1"})
    assert "Salário" in html(ana.get("/movimentacoes"))


def test_nao_troca_para_perfil_de_outro_usuario(ana, novo):
    bia = novo()
    bia.cadastrar(nome="Bia", email="bia@exemplo.com", tipo="empresarial", nome_perfil="Loja da Bia")    # perfil id 2
    ana.post("/perfil/trocar", {"perfil_id": "2"})
    assert "Loja da Bia" not in html(ana.get("/configuracoes"))
    assert "Salário" in html(ana.get("/movimentacoes"))


def test_voltar_nao_e_redirecionamento_aberto(ana):
    for destino in ("//evil.com", "https://evil.com", "javascript:alert(1)"):
        r = ana.post("/perfil/trocar", {"perfil_id": "1", "voltar": destino})
        assert "evil" not in r.headers["Location"] and "javascript" not in r.headers["Location"]
    assert ana.post("/perfil/trocar", {"perfil_id": "1", "voltar": "/metas"}).headers["Location"].endswith("/metas")


# ---------- investimentos, metas, relatórios, assistente, configurações ----------

def test_investimentos(ana):
    r = ana.post("/investimentos", {"nome": "Tesouro Selic", "tipo": "Tesouro Direto", "valor": "1000", "data": "2026-11-10", "mes": "2026-12"}, follow_redirects=True)
    assert "Investimento cadastrado" in html(r) and "Tesouro Selic" in html(r)
    r = ana.post("/investimentos/rendimentos", {"investimento_id": "1", "valor": "12,50", "data": "2026-12-01", "mes": "2026-12"}, follow_redirects=True)
    assert "Rendimento registrado" in html(r) and "R$ 1.012,50" in html(r)
    assert "tipo do investimento" in html(ana.post("/investimentos", {"nome": "X", "tipo": "Golpe", "valor": "1", "data": "2026-12-01"}, follow_redirects=True))
    assert "Investimento excluído" in html(ana.post("/investimentos/1/excluir", {}, follow_redirects=True))


def test_metas(ana, app):
    c = categorias(app)
    ana.post("/metas", {"tipo": "limite_gasto", "titulo": "Mercado", "valor": "500", "categoria_id": c["Alimentação"], "mes": "2026-12"})
    ana.post("/metas", {"tipo": "economia", "titulo": "Viagem", "valor": "1000", "mes": "2026-12"})
    lancar(ana, c["Alimentação"], "600")
    pagina = html(ana.get("/metas?mes=2026-12"))
    assert "Limite estourado" in pagina and "R$ 600,00" in pagina and "Viagem" in pagina
    assert "Valor da meta atualizado" in html(ana.post("/metas/2/valor", {"valor": "250"}, follow_redirects=True))
    assert "retirar mais" in html(ana.post("/metas/2/valor", {"valor": "-999"}, follow_redirects=True))
    assert "perfis empresariais" in html(ana.post("/metas", {"tipo": "faturamento", "titulo": "X", "valor": "10"}, follow_redirects=True))
    assert "Meta excluída" in html(ana.post("/metas/1/excluir", {}, follow_redirects=True))


def test_relatorios_e_csv(ana, app):
    lancar(ana, categorias(app)["Salário"], "1234,56", data="2026-12-02", descricao="=1+1")
    assert "Receitas x despesas" in html(ana.get("/relatorios?periodo=12"))
    r = ana.get("/relatorios/movimentacoes.csv?de=2026-12-01&ate=2026-12-31")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    assert 'attachment; filename="descobre-2026-12-01-a-2026-12-31.csv"' in r.headers["Content-Disposition"]
    texto = r.get_data(as_text=True)
    assert texto.startswith("\ufeffData;Tipo") and "1234,56;Pago" in texto and "'=1+1" in texto
    r = ana.get("/relatorios/movimentacoes.csv?de=2026-12-31&ate=2026-12-01", follow_redirects=True)
    assert "data inicial deve ser anterior" in html(r)


def test_assistente_com_dados(ana, app):
    c = categorias(app)
    lancar(ana, c["Salário"], "1000")
    lancar(ana, c["Moradia"], "900")
    pagina = html(ana.get("/assistente?mes=2026-12"))
    assert "Resumo de dezembro de 2026" in pagina and "Moradia pesa nas despesas" in pagina
    assert "não usam inteligência artificial" in pagina.lower() or "Não usam inteligência artificial" in pagina


def test_configuracoes_categorias(ana, app):
    assert "Categoria criada" in html(ana.post("/configuracoes/categorias", {"nome": "Pets", "tipo": "despesa"}, follow_redirects=True))
    assert "Já existe" in html(ana.post("/configuracoes/categorias", {"nome": "Pets", "tipo": "despesa"}, follow_redirects=True))
    lancar(ana, categorias(app)["Pets"], "30")
    assert "não pode ser excluída" in html(ana.post(f"/configuracoes/categorias/{categorias(app)['Pets']}/excluir", {}, follow_redirects=True))
    assert ana.post("/configuracoes/categorias/9999/excluir", {}).status_code == 404


def test_grafico_e_tabela_acessivel_na_visao_geral(ana, app):
    lancar(ana, categorias(app)["Salário"], "1000")
    pagina = html(ana.get("/visao-geral"))
    assert '<svg viewBox="0 0 640 280" role="img"' in pagina and "Ver os valores em tabela" in pagina
    assert pagina.count('class="barra receitas"') == 6 and pagina.count('class="barra despesas"') == 6


def test_nenhuma_pagina_usa_style_inline_porque_a_csp_bloqueia(ana, app, novo):
    lancar(ana, categorias(app)["Moradia"], "10", pago="")
    for url in PAGINAS + ["/movimentacoes/1/editar", "/nao-existe"]:
        assert 'style="' not in html(ana.get(url)), url
    for url in ("/entrar", "/cadastro", "/nao-existe"):
        assert 'style="' not in html(novo().get(url)), url
