"""Rotas Flask do Descobre.

Aqui só ficam: sessão e CSRF, leitura do formulário, chamada de `servicos`
e resposta (HTML ou CSV). Regra de negócio e SQL moram em servicos.py.
"""
import hmac
import os
import secrets
from datetime import date
from functools import wraps

from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)

import banco
import graficos
import servicos
from icones import icone
from regras import (data_br, formatar_compacto, formatar_reais, limites_do_mes,
                    mes_anterior, mes_de, mes_seguinte, normalizar_mes, rotulo_mes)
from servicos import ContaJaExiste, ErroDeNegocio, NaoEncontrado

NOME_APP = "Descobre"
SLOGAN = "Descubra para onde vai o seu dinheiro."
MENU = (  # (id da página, rótulo, ícone, endpoint)
    ("visao_geral", "Visão geral", "grade", "visao_geral"),
    ("movimentacoes", "Receitas e despesas", "setas", "movimentacoes"),
    ("empresa", "Gestão empresarial", "pasta", "empresa"),
    ("investimentos", "Investimentos", "pizza", "investimentos"),
    ("metas", "Metas financeiras", "alvo", "metas"),
    ("relatorios", "Relatórios", "relatorio", "relatorios"),
    ("assistente", "Assistente financeiro", "assistente", "assistente"),
    ("configuracoes", "Configurações", "engrenagem", "configuracoes"),
)


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-troque-em-producao")
    app.config["DATABASE"] = db_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "descobre.db")
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.jinja_env.filters.update(reais=formatar_reais, compacto=formatar_compacto, data_br=data_br,
                                 pct=lambda v: f"{v:.1f}".replace(".", ","))
    app.jinja_env.globals.update(
        icone=icone, NOME_APP=NOME_APP, SLOGAN=SLOGAN, MENU=MENU, rotulo_mes=rotulo_mes,
        mes_anterior=mes_anterior, mes_seguinte=mes_seguinte)

    def hoje():
        return app.config.get("HOJE") or date.today()

    def get_db():
        if "db" not in g:
            g.db = banco.abrir_banco(app.config["DATABASE"])
        return g.db

    @app.teardown_appcontext
    def fechar_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    with app.app_context():
        banco.preparar_banco(get_db())

    # ---------- segurança ----------

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def checar_csrf():
        if request.method == "POST":
            enviado = request.form.get("_csrf", "")
            if not enviado or not hmac.compare_digest(enviado, session.get("csrf", "")):
                abort(400)

    @app.after_request
    def cabecalhos_de_seguranca(resposta):
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "same-origin")
        resposta.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        return resposta

    # ---------- usuário, perfil e período ----------

    def usuario_atual():
        if "usuario" not in g:
            g.usuario = servicos.buscar_usuario(get_db(), session.get("uid"))
        return g.usuario

    def perfil_ativo():
        """O perfil escolhido na sessão, se for do usuário; senão, o primeiro."""
        if "perfil" not in g:
            u = usuario_atual()
            g.perfis = servicos.listar_perfis(get_db(), u["id"]) if u else []
            escolhido = session.get("perfil_id")
            g.perfil = next((p for p in g.perfis if p["id"] == escolhido), g.perfis[0] if g.perfis else None)
        return g.perfil

    @app.context_processor
    def contexto():
        u = usuario_atual()
        return {"usuario": u, "perfil": perfil_ativo() if u else None,
                "perfis": g.get("perfis", []), "hoje_iso": hoje().isoformat()}

    def exige_login(f):
        @wraps(f)
        def wrapper(*a, **k):
            if usuario_atual() is None:
                return redirect(url_for("entrar"))
            return f(*a, **k)
        return wrapper

    def voltar_para(padrao):
        """Destino do formulário, só se for um caminho interno do próprio site."""
        destino = request.form.get("voltar") or ""
        return destino if destino.startswith("/") and not destino.startswith("//") else padrao

    def mes_pedido():
        return normalizar_mes(request.values.get("mes"), mes_de(hoje()))

    def tentar(operacao, *args, ok=None, **kwargs):
        """Chama o serviço; mostra a mensagem de erro ou de sucesso. True se deu certo."""
        try:
            operacao(get_db(), *args, **kwargs)
        except ErroDeNegocio as e:
            flash(str(e), "erro")
            return False
        except NaoEncontrado:
            abort(404)
        if ok:
            flash(ok, "ok")
        return True

    # ---------- conta ----------

    @app.get("/")
    def inicio():
        return redirect(url_for("visao_geral" if usuario_atual() else "entrar"))

    @app.route("/cadastro", methods=["GET", "POST"])
    def cadastro():
        if request.method == "GET":
            return render_template("auth.html", modo="cadastro", tipo=request.args.get("tipo", "pessoal"))
        f = request.form
        try:
            uid, pid = servicos.criar_conta(get_db(), f.get("nome"), f.get("email"), f.get("senha"),
                                            f.get("tipo_perfil"), f.get("nome_perfil"))
        except ContaJaExiste as e:
            flash(str(e), "erro")
            return redirect(url_for("entrar"))
        except ErroDeNegocio as e:
            flash(str(e), "erro")
            return render_template("auth.html", modo="cadastro", tipo=f.get("tipo_perfil") or "pessoal"), 400
        session.clear()
        session.update(uid=uid, perfil_id=pid)
        flash("Conta criada. Bem-vindo(a)!", "ok")
        return redirect(url_for("visao_geral"))

    @app.route("/entrar", methods=["GET", "POST"])
    def entrar():
        if request.method == "GET":
            return render_template("auth.html", modo="entrar")
        try:
            u = servicos.autenticar(get_db(), request.form.get("email"), request.form.get("senha"))
        except ErroDeNegocio as e:
            flash(str(e), "erro")
            return render_template("auth.html", modo="entrar"), 401
        session.clear()
        session["uid"] = u["id"]
        return redirect(url_for("visao_geral"))

    @app.post("/sair")
    def sair():
        session.clear()
        return redirect(url_for("entrar"))

    @app.post("/perfil/trocar")
    @exige_login
    def trocar_perfil():
        perfil_id = request.form.get("perfil_id", type=int)
        if any(p["id"] == perfil_id for p in servicos.listar_perfis(get_db(), usuario_atual()["id"])):
            session["perfil_id"] = perfil_id
        return redirect(voltar_para(url_for("visao_geral")))

    # ---------- visão geral ----------

    def grafico_receitas_despesas(serie):
        return graficos.barras_agrupadas(
            [s["rotulo"] for s in serie],
            [("Receitas", [s["receitas"] for s in serie], "receitas"),
             ("Despesas", [s["despesas"] for s in serie], "despesas")])

    @app.get("/visao-geral")
    @exige_login
    def visao_geral():
        mes = mes_pedido()
        v = servicos.visao_geral(get_db(), perfil_ativo()["id"], mes, hoje())
        return render_template("visao_geral.html", mes=mes, v=v, grafico=grafico_receitas_despesas(v["serie"]))

    # ---------- receitas e despesas ----------

    @app.get("/movimentacoes")
    @exige_login
    def movimentacoes():
        mes, pid = mes_pedido(), perfil_ativo()["id"]
        filtros = {"tipo": request.args.get("tipo", ""), "situacao": request.args.get("situacao", ""),
                   "categoria": request.args.get("categoria", "")}
        lista = servicos.listar_movimentacoes(get_db(), pid, mes, filtros["tipo"], filtros["situacao"],
                                              filtros["categoria"])
        return render_template("movimentacoes.html", mes=mes, lista=lista, filtros=filtros,
                               resumo=servicos.resumo_periodo(get_db(), pid, mes),
                               categorias=servicos.listar_categorias(get_db(), pid), hoje=hoje())

    @app.post("/movimentacoes")
    @exige_login
    def criar_movimentacao():
        f = request.form
        tentar(servicos.registrar_movimentacao, perfil_ativo()["id"], f.get("categoria_id"), f.get("valor"),
               f.get("data"), f.get("descricao"), pago=f.get("pago") == "1", ok="Lançamento registrado.")
        return redirect(url_for("movimentacoes", mes=mes_pedido()))

    @app.route("/movimentacoes/<int:movimentacao_id>/editar", methods=["GET", "POST"])
    @exige_login
    def editar_movimentacao(movimentacao_id):
        pid = perfil_ativo()["id"]
        m = servicos.buscar_movimentacao(get_db(), pid, movimentacao_id)
        if m is None:
            abort(404)
        if request.method == "POST":
            f = request.form
            if tentar(servicos.editar_movimentacao, pid, movimentacao_id, f.get("categoria_id"), f.get("valor"),
                      f.get("data"), f.get("descricao"), pago=f.get("pago") == "1", ok="Lançamento atualizado."):
                return redirect(url_for("movimentacoes", mes=m["data"][:7]))
            return redirect(url_for("editar_movimentacao", movimentacao_id=movimentacao_id))
        return render_template("movimentacao_editar.html", m=m,
                               categorias=servicos.listar_categorias(get_db(), pid))

    @app.post("/movimentacoes/<int:movimentacao_id>/excluir")
    @exige_login
    def excluir_movimentacao(movimentacao_id):
        tentar(servicos.excluir_movimentacao, perfil_ativo()["id"], movimentacao_id, ok="Lançamento excluído.")
        return redirect(url_for("movimentacoes", mes=mes_pedido()))

    @app.post("/movimentacoes/<int:movimentacao_id>/pagar")
    @exige_login
    def pagar_movimentacao(movimentacao_id):
        tentar(servicos.marcar_como_paga, perfil_ativo()["id"], movimentacao_id, ok="Marcado como pago.")
        return redirect(voltar_para(url_for("movimentacoes", mes=mes_pedido())))

    # ---------- gestão empresarial ----------

    @app.get("/empresa")
    @exige_login
    def empresa():
        mes, p = mes_pedido(), perfil_ativo()
        if p["tipo"] != "empresarial":
            return render_template("empresa.html", mes=mes, indicadores=None)
        fluxo = servicos.fluxo_de_caixa(get_db(), p["id"], mes, 6)
        grafico = graficos.barras_agrupadas(
            [f["rotulo"] for f in fluxo], [("Saldo no fim do mês", [f["saldo_final"] for f in fluxo], "saldo")])
        return render_template("empresa.html", mes=mes, fluxo=fluxo, grafico=grafico,
                               indicadores=servicos.indicadores_empresa(get_db(), p["id"], mes),
                               custos=servicos.por_categoria(get_db(), p["id"], mes))

    # ---------- investimentos ----------

    @app.get("/investimentos")
    @exige_login
    def investimentos():
        mes, pid = mes_pedido(), perfil_ativo()["id"]
        evolucao = servicos.evolucao_carteira(get_db(), pid, mes, 6)
        grafico = graficos.barras_agrupadas(
            [e["rotulo"] for e in evolucao], [("Carteira", [e["total"] for e in evolucao], "saldo")])
        return render_template("investimentos.html", mes=mes, grafico=grafico, hoje=hoje(),
                               itens=servicos.listar_investimentos(get_db(), pid),
                               carteira=servicos.resumo_carteira(get_db(), pid),
                               tipos=servicos.TIPOS_DE_INVESTIMENTO)

    @app.post("/investimentos")
    @exige_login
    def criar_investimento():
        f = request.form
        tentar(servicos.criar_investimento, perfil_ativo()["id"], f.get("nome"), f.get("tipo"), f.get("valor"),
               f.get("data"), ok="Investimento cadastrado.")
        return redirect(url_for("investimentos", mes=mes_pedido()))

    @app.post("/investimentos/rendimentos")
    @exige_login
    def registrar_rendimento():
        f = request.form
        tentar(servicos.registrar_rendimento, perfil_ativo()["id"], f.get("investimento_id"), f.get("valor"),
               f.get("data"), f.get("descricao"), ok="Rendimento registrado.")
        return redirect(url_for("investimentos", mes=mes_pedido()))

    @app.post("/investimentos/<int:investimento_id>/excluir")
    @exige_login
    def excluir_investimento(investimento_id):
        tentar(servicos.excluir_investimento, perfil_ativo()["id"], investimento_id, ok="Investimento excluído.")
        return redirect(url_for("investimentos", mes=mes_pedido()))

    # ---------- metas ----------

    @app.get("/metas")
    @exige_login
    def metas():
        mes, pid = mes_pedido(), perfil_ativo()["id"]
        return render_template("metas.html", mes=mes, metas=servicos.listar_metas(get_db(), pid, mes),
                               categorias=servicos.listar_categorias(get_db(), pid, "despesa"),
                               tipos=servicos.TIPOS_DE_META)

    @app.post("/metas")
    @exige_login
    def criar_meta():
        f = request.form
        tentar(servicos.criar_meta, perfil_ativo()["id"], f.get("tipo"), f.get("titulo"), f.get("valor"),
               f.get("categoria_id"), ok="Meta criada.")
        return redirect(url_for("metas", mes=mes_pedido()))

    @app.post("/metas/<int:meta_id>/valor")
    @exige_login
    def valor_da_meta(meta_id):
        tentar(servicos.adicionar_valor_meta, perfil_ativo()["id"], meta_id, request.form.get("valor"),
               ok="Valor da meta atualizado.")
        return redirect(url_for("metas", mes=mes_pedido()))

    @app.post("/metas/<int:meta_id>/excluir")
    @exige_login
    def excluir_meta(meta_id):
        tentar(servicos.excluir_meta, perfil_ativo()["id"], meta_id, ok="Meta excluída.")
        return redirect(url_for("metas", mes=mes_pedido()))

    # ---------- relatórios ----------

    @app.get("/relatorios")
    @exige_login
    def relatorios():
        mes, p = mes_pedido(), perfil_ativo()
        n = 12 if request.args.get("periodo") == "12" else 6
        serie = servicos.relatorio_mensal(get_db(), p["id"], mes, n)
        de, ate = limites_do_mes(mes)
        return render_template("relatorios.html", mes=mes, n=n, serie=serie, grafico=grafico_receitas_despesas(serie),
                               de=de, ate=ate)

    @app.get("/relatorios/movimentacoes.csv")
    @exige_login
    def baixar_csv():
        try:
            texto, de, ate = servicos.exportar_csv(get_db(), perfil_ativo()["id"],
                                                   request.args.get("de"), request.args.get("ate"))
        except ErroDeNegocio as e:
            flash(str(e), "erro")
            return redirect(url_for("relatorios"))
        return Response("\ufeff" + texto, mimetype="text/csv", headers={
            "Content-Disposition": f'attachment; filename="descobre-{de.isoformat()}-a-{ate.isoformat()}.csv"'})

    # ---------- assistente ----------

    @app.get("/assistente")
    @exige_login
    def assistente():
        mes = mes_pedido()
        return render_template("assistente.html", mes=mes,
                               insights=servicos.analisar_mes(get_db(), perfil_ativo()["id"], mes, hoje()))

    # ---------- configurações ----------

    @app.get("/configuracoes")
    @exige_login
    def configuracoes():
        return render_template("configuracoes.html", categorias=servicos.listar_categorias(get_db(), perfil_ativo()["id"]))

    @app.post("/configuracoes/perfis")
    @exige_login
    def criar_perfil():
        f = request.form
        tentar(servicos.criar_perfil, usuario_atual()["id"], f.get("tipo"), f.get("nome"), ok="Perfil criado.")
        return redirect(url_for("configuracoes"))

    @app.post("/configuracoes/categorias")
    @exige_login
    def criar_categoria():
        tentar(servicos.criar_categoria, perfil_ativo()["id"], request.form.get("nome"), request.form.get("tipo"),
               ok="Categoria criada.")
        return redirect(url_for("configuracoes"))

    @app.post("/configuracoes/categorias/<int:categoria_id>/excluir")
    @exige_login
    def excluir_categoria(categoria_id):
        tentar(servicos.excluir_categoria, perfil_ativo()["id"], categoria_id, ok="Categoria excluída.")
        return redirect(url_for("configuracoes"))

    # ---------- erros ----------

    @app.errorhandler(404)
    @app.errorhandler(403)
    @app.errorhandler(400)
    def erro_http(e):
        textos = {400: "Pedido inválido. Atualize a página e tente de novo.",
                  403: "Você não tem acesso a esta página.", 404: "Não encontramos esta página."}
        return render_template("erro.html", codigo=e.code, texto=textos.get(e.code, "Algo deu errado.")), e.code

    return app


if __name__ == "__main__":
    # Porta ocupada? No PowerShell: $env:PORT = 5001; python app.py
    create_app().run(debug=True, port=int(os.environ.get("PORT", 5000)))
