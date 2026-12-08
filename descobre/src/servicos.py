"""Serviços do Descobre: regras de negócio e acesso ao banco, sem Flask.

As rotas (app.py) só traduzem HTTP para chamadas daqui. Convenções:
- `db` é uma conexão de banco.abrir_banco; as transações são feitas aqui.
- Textos digitados (valor, data) chegam crus e são validados aqui.
- Entrada inválida levanta ErroDeNegocio (a mensagem já é para o usuário);
  registro inexistente ou de outro usuário levanta NaoEncontrado.
- Toda consulta é filtrada pelo perfil_id: um perfil nunca enxerga dados de outro.
- Totais e gráficos somam só lançamentos PAGOS (realizados). Os pendentes
  aparecem à parte, como previsão (contas a pagar e a receber).
"""
import csv
import io
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from werkzeug.security import check_password_hash, generate_password_hash

import assistente
from banco import transacao
from regras import (DataInvalida, ValorInvalido, converter_data,
                    converter_para_centavos, deslocar_mes, limites_do_mes,
                    mes_de, mes_anterior, percentual, rotulo_curto,
                    ultimos_meses)

TIPOS_DE_PERFIL = ("pessoal", "empresarial")
PERFIL_PADRAO = {"pessoal": "Pessoal", "empresarial": "Minha empresa"}
MAX_PERFIS = 5
MIN_SENHA = 8
MAX_FALHAS = 5
BLOQUEIO = timedelta(minutes=15)
TIPOS_DE_INVESTIMENTO = ("Renda fixa", "Tesouro Direto", "Poupança", "Ações", "Fundos", "Outros")
TIPOS_DE_META = {"economia": "Economia", "limite_gasto": "Limite de gastos",
                 "faturamento": "Objetivo de faturamento"}
ALERTA_LIMITE = 80                   # % do limite em que a meta passa a "atenção"

CATEGORIAS_PADRAO = {
    "pessoal": {
        "receita": ("Salário", "Renda extra", "Outras receitas"),
        "despesa": ("Moradia", "Alimentação", "Transporte", "Saúde", "Educação",
                    "Lazer", "Contas e assinaturas", "Outras despesas"),
    },
    "empresarial": {
        "receita": ("Faturamento", "Outras receitas"),
        "despesa": ("Fornecedores", "Folha de pagamento", "Impostos",
                    "Aluguel e contas", "Marketing", "Outras despesas"),
    },
}

MSG_LOGIN = "E-mail ou senha incorretos."
MSG_BLOQUEIO = "Muitas tentativas erradas. Tente de novo em alguns minutos."
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HASH_FALSO = generate_password_hash("descobre-senha-falsa")   # iguala o tempo de resposta


class ErroDeNegocio(Exception):
    """Entrada inválida ou operação não permitida; str(e) é para o usuário."""


class ContaJaExiste(ErroDeNegocio):
    """Já existe conta com esse e-mail."""


class NaoEncontrado(Exception):
    """O registro não existe ou não pertence a este perfil."""


# ---------- conversões ----------

def _valor(texto, permitir_negativo=False):
    try:
        return converter_para_centavos(texto, permitir_negativo=permitir_negativo)
    except ValorInvalido as e:
        raise ErroDeNegocio(str(e)) from None


def _data(texto):
    try:
        return converter_data(texto)
    except DataInvalida as e:
        raise ErroDeNegocio(str(e)) from None


def _inteiro(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _texto(valor, maximo, vazio_ok=False, rotulo="O texto"):
    t = (valor or "").strip()
    if not t and not vazio_ok:
        raise ErroDeNegocio(f"{rotulo} não pode ficar em branco.")
    if len(t) > maximo:
        raise ErroDeNegocio(f"{rotulo} pode ter até {maximo} caracteres.")
    return t


# ---------- contas ----------

def criar_conta(db, nome, email, senha, tipo_perfil="pessoal", nome_perfil=""):
    """Cria o usuário e o primeiro perfil (com as categorias padrão). Devolve (usuario_id, perfil_id)."""
    nome = _texto(nome, 80, rotulo="O nome")
    email = (email or "").strip().lower()
    if not _EMAIL.match(email) or len(email) > 120:
        raise ErroDeNegocio("Informe um e-mail válido.")
    if len(senha or "") < MIN_SENHA:
        raise ErroDeNegocio(f"A senha deve ter pelo menos {MIN_SENHA} caracteres.")
    if tipo_perfil not in TIPOS_DE_PERFIL:
        raise ErroDeNegocio("Escolha o tipo de perfil: pessoal ou empresarial.")
    nome_perfil = _texto(nome_perfil, 60, vazio_ok=True, rotulo="O nome do perfil") or PERFIL_PADRAO[tipo_perfil]
    try:
        with transacao(db):
            usuario_id = db.execute(
                "INSERT INTO usuarios (nome, email, senha_hash) VALUES (?, ?, ?)",
                (nome, email, generate_password_hash(senha))).lastrowid
            perfil_id = _inserir_perfil(db, usuario_id, tipo_perfil, nome_perfil)
    except sqlite3.IntegrityError:
        raise ContaJaExiste("Já existe uma conta com esse e-mail. Entre com sua senha.") from None
    return usuario_id, perfil_id


def autenticar(db, email, senha, agora=None):
    """Devolve o usuário se e-mail e senha conferem. Cinco erros seguidos
    bloqueiam o e-mail por 15 minutos. A mensagem não revela se o e-mail existe."""
    agora = agora or datetime.now(timezone.utc)
    u = db.execute("SELECT * FROM usuarios WHERE email = ?",
                   ((email or "").strip().lower(),)).fetchone()
    if u is None:
        check_password_hash(_HASH_FALSO, senha or "")
        raise ErroDeNegocio(MSG_LOGIN)
    if u["bloqueio_ate"] and datetime.fromisoformat(u["bloqueio_ate"]) > agora:
        raise ErroDeNegocio(MSG_BLOQUEIO)
    if not check_password_hash(u["senha_hash"], senha or ""):
        falhas = u["falhas_login"] + 1
        bloqueio = (agora + BLOQUEIO).isoformat() if falhas >= MAX_FALHAS else None
        db.execute("UPDATE usuarios SET falhas_login = ?, bloqueio_ate = ? WHERE id = ?",
                   (0 if bloqueio else falhas, bloqueio, u["id"]))
        raise ErroDeNegocio(MSG_BLOQUEIO if bloqueio else MSG_LOGIN)
    db.execute("UPDATE usuarios SET falhas_login = 0, bloqueio_ate = NULL WHERE id = ?", (u["id"],))
    return u


def buscar_usuario(db, usuario_id):
    if not usuario_id:
        return None
    return db.execute("SELECT id, nome, email FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()


# ---------- perfis e categorias ----------

def _inserir_perfil(db, usuario_id, tipo, nome):
    perfil_id = db.execute("INSERT INTO perfis (usuario_id, tipo, nome) VALUES (?, ?, ?)",
                           (usuario_id, tipo, nome)).lastrowid
    for tipo_cat, nomes in CATEGORIAS_PADRAO[tipo].items():
        db.executemany("INSERT INTO categorias (perfil_id, nome, tipo) VALUES (?, ?, ?)",
                       [(perfil_id, n, tipo_cat) for n in nomes])
    return perfil_id


def listar_perfis(db, usuario_id):
    return db.execute("SELECT * FROM perfis WHERE usuario_id = ? ORDER BY id", (usuario_id,)).fetchall()


def criar_perfil(db, usuario_id, tipo, nome):
    if tipo not in TIPOS_DE_PERFIL:
        raise ErroDeNegocio("Escolha o tipo de perfil: pessoal ou empresarial.")
    nome = _texto(nome, 60, rotulo="O nome do perfil")
    if len(listar_perfis(db, usuario_id)) >= MAX_PERFIS:
        raise ErroDeNegocio(f"Você pode ter até {MAX_PERFIS} perfis.")
    try:
        with transacao(db):
            return _inserir_perfil(db, usuario_id, tipo, nome)
    except sqlite3.IntegrityError:
        raise ErroDeNegocio("Você já tem um perfil com esse nome.") from None


def listar_categorias(db, perfil_id, tipo=None):
    sql, args = "SELECT * FROM categorias WHERE perfil_id = ?", [perfil_id]
    if tipo in ("receita", "despesa"):
        sql, args = sql + " AND tipo = ?", args + [tipo]
    return db.execute(sql + " ORDER BY tipo DESC, nome COLLATE NOCASE", args).fetchall()


def criar_categoria(db, perfil_id, nome, tipo):
    if tipo not in ("receita", "despesa"):
        raise ErroDeNegocio("Escolha se a categoria é de receita ou de despesa.")
    nome = _texto(nome, 40, rotulo="O nome da categoria")
    try:
        db.execute("INSERT INTO categorias (perfil_id, nome, tipo) VALUES (?, ?, ?)",
                   (perfil_id, nome, tipo))
    except sqlite3.IntegrityError:
        raise ErroDeNegocio("Já existe uma categoria com esse nome.") from None


def excluir_categoria(db, perfil_id, categoria_id):
    if _categoria(db, perfil_id, categoria_id) is None:
        raise NaoEncontrado()
    usada = db.execute(
        "SELECT (SELECT COUNT(*) FROM movimentacoes WHERE categoria_id = ?) + "
        "(SELECT COUNT(*) FROM metas WHERE categoria_id = ?)", (categoria_id, categoria_id)).fetchone()[0]
    if usada:
        raise ErroDeNegocio("Esta categoria tem lançamentos ou metas e não pode ser excluída.")
    db.execute("DELETE FROM categorias WHERE id = ? AND perfil_id = ?", (categoria_id, perfil_id))


def _categoria(db, perfil_id, categoria_id):
    return db.execute("SELECT * FROM categorias WHERE id = ? AND perfil_id = ?",
                      (_inteiro(categoria_id), perfil_id)).fetchone()


# ---------- receitas e despesas ----------

def _dados_movimentacao(db, perfil_id, categoria_id, valor_texto, data_texto, descricao):
    cat = _categoria(db, perfil_id, categoria_id)
    if cat is None:
        raise ErroDeNegocio("Escolha uma categoria da lista.")
    return (cat["id"], cat["tipo"], _valor(valor_texto), _data(data_texto).isoformat(),
            _texto(descricao, 120, vazio_ok=True, rotulo="A descrição"))


def registrar_movimentacao(db, perfil_id, categoria_id, valor_texto, data_texto,
                           descricao="", pago=True):
    """O tipo (receita ou despesa) vem da categoria escolhida."""
    cat_id, tipo, valor, data, desc = _dados_movimentacao(
        db, perfil_id, categoria_id, valor_texto, data_texto, descricao)
    return db.execute(
        "INSERT INTO movimentacoes (perfil_id, categoria_id, tipo, valor_centavos, data, descricao, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (perfil_id, cat_id, tipo, valor, data, desc, "pago" if pago else "pendente")).lastrowid


def buscar_movimentacao(db, perfil_id, movimentacao_id):
    return db.execute(
        "SELECT m.*, c.nome AS categoria FROM movimentacoes m JOIN categorias c ON c.id = m.categoria_id "
        "WHERE m.id = ? AND m.perfil_id = ?", (_inteiro(movimentacao_id), perfil_id)).fetchone()


def editar_movimentacao(db, perfil_id, movimentacao_id, categoria_id, valor_texto,
                        data_texto, descricao="", pago=True):
    cat_id, tipo, valor, data, desc = _dados_movimentacao(
        db, perfil_id, categoria_id, valor_texto, data_texto, descricao)
    alterou = db.execute(
        "UPDATE movimentacoes SET categoria_id = ?, tipo = ?, valor_centavos = ?, data = ?, "
        "descricao = ?, status = ? WHERE id = ? AND perfil_id = ?",
        (cat_id, tipo, valor, data, desc, "pago" if pago else "pendente",
         _inteiro(movimentacao_id), perfil_id)).rowcount
    if not alterou:
        raise NaoEncontrado()


def excluir_movimentacao(db, perfil_id, movimentacao_id):
    if not db.execute("DELETE FROM movimentacoes WHERE id = ? AND perfil_id = ?",
                      (_inteiro(movimentacao_id), perfil_id)).rowcount:
        raise NaoEncontrado()


def marcar_como_paga(db, perfil_id, movimentacao_id):
    if not db.execute("UPDATE movimentacoes SET status = 'pago' WHERE id = ? AND perfil_id = ?",
                      (_inteiro(movimentacao_id), perfil_id)).rowcount:
        raise NaoEncontrado()


def listar_movimentacoes(db, perfil_id, mes, tipo=None, status=None, categoria_id=None):
    de, ate = limites_do_mes(mes)
    sql = ("SELECT m.*, c.nome AS categoria FROM movimentacoes m JOIN categorias c ON c.id = m.categoria_id "
           "WHERE m.perfil_id = ? AND m.data BETWEEN ? AND ?")
    args = [perfil_id, de, ate]
    if tipo in ("receita", "despesa"):
        sql, args = sql + " AND m.tipo = ?", args + [tipo]
    if status in ("pago", "pendente"):
        sql, args = sql + " AND m.status = ?", args + [status]
    if _inteiro(categoria_id):
        sql, args = sql + " AND m.categoria_id = ?", args + [_inteiro(categoria_id)]
    return db.execute(sql + " ORDER BY m.data DESC, m.id DESC", args).fetchall()


# ---------- totais ----------

def _soma(db, perfil_id, tipo, de, ate, status="pago", categoria_id=None):
    sql = ("SELECT COALESCE(SUM(valor_centavos), 0) FROM movimentacoes "
           "WHERE perfil_id = ? AND tipo = ? AND status = ? AND data BETWEEN ? AND ?")
    args = [perfil_id, tipo, status, de, ate]
    if categoria_id:
        sql, args = sql + " AND categoria_id = ?", args + [categoria_id]
    return db.execute(sql, args).fetchone()[0]


def resumo_periodo(db, perfil_id, mes):
    """Receitas, despesas e resultado do mês (pagos) + a receber e a pagar (pendentes)."""
    de, ate = limites_do_mes(mes)
    receitas = _soma(db, perfil_id, "receita", de, ate)
    despesas = _soma(db, perfil_id, "despesa", de, ate)
    return {"receitas": receitas, "despesas": despesas, "resultado": receitas - despesas,
            "a_receber": _soma(db, perfil_id, "receita", de, ate, "pendente"),
            "a_pagar": _soma(db, perfil_id, "despesa", de, ate, "pendente")}


def saldo_disponivel(db, perfil_id, ate="9999-12-31"):
    """Tudo que já foi recebido menos tudo que já foi pago, até a data."""
    return (_soma(db, perfil_id, "receita", "0000-01-01", ate)
            - _soma(db, perfil_id, "despesa", "0000-01-01", ate))


def serie_mensal(db, perfil_id, mes_final, n=6):
    meses = ultimos_meses(mes_final, n)
    linhas = db.execute(
        "SELECT substr(data, 1, 7) AS mes, "
        "COALESCE(SUM(CASE WHEN tipo = 'receita' THEN valor_centavos END), 0) AS receitas, "
        "COALESCE(SUM(CASE WHEN tipo = 'despesa' THEN valor_centavos END), 0) AS despesas "
        "FROM movimentacoes WHERE perfil_id = ? AND status = 'pago' AND data BETWEEN ? AND ? GROUP BY mes",
        (perfil_id, limites_do_mes(meses[0])[0], limites_do_mes(mes_final)[1])).fetchall()
    por_mes = {l["mes"]: l for l in linhas}
    saida = []
    for mes in meses:
        l = por_mes.get(mes)
        r, d = (l["receitas"], l["despesas"]) if l else (0, 0)
        saida.append({"mes": mes, "rotulo": rotulo_curto(mes), "receitas": r,
                      "despesas": d, "resultado": r - d, "margem": percentual(r - d, r)})
    return saida


def por_categoria(db, perfil_id, mes, tipo="despesa"):
    """[(categoria, total, percentual)] do maior para o menor, só lançamentos pagos."""
    de, ate = limites_do_mes(mes)
    linhas = db.execute(
        "SELECT c.nome, SUM(m.valor_centavos) AS total FROM movimentacoes m "
        "JOIN categorias c ON c.id = m.categoria_id "
        "WHERE m.perfil_id = ? AND m.tipo = ? AND m.status = 'pago' AND m.data BETWEEN ? AND ? "
        "GROUP BY c.id ORDER BY total DESC, c.nome", (perfil_id, tipo, de, ate)).fetchall()
    soma = sum(l["total"] for l in linhas)
    return [(l["nome"], l["total"], percentual(l["total"], soma)) for l in linhas]


def contas_pendentes(db, perfil_id, hoje, limite=8):
    """Pendentes em ordem de vencimento; 'vencida' quando a data já passou."""
    linhas = db.execute(
        "SELECT m.*, c.nome AS categoria FROM movimentacoes m JOIN categorias c ON c.id = m.categoria_id "
        "WHERE m.perfil_id = ? AND m.status = 'pendente' ORDER BY m.data, m.id LIMIT ?",
        (perfil_id, limite)).fetchall()
    return [dict(l, vencida=l["data"] < hoje.isoformat()) for l in linhas]


def _vencidas(db, perfil_id, hoje):
    q, total = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(valor_centavos), 0) FROM movimentacoes "
        "WHERE perfil_id = ? AND status = 'pendente' AND tipo = 'despesa' AND data < ?",
        (perfil_id, hoje.isoformat())).fetchone()
    return q, total


# ---------- gestão empresarial ----------

def indicadores_empresa(db, perfil_id, mes):
    r = resumo_periodo(db, perfil_id, mes)
    return {"faturamento": r["receitas"], "custos": r["despesas"], "lucro": r["resultado"],
            "margem": percentual(r["resultado"], r["receitas"]),
            "situacao": "lucro" if r["resultado"] > 0 else "prejuizo" if r["resultado"] < 0 else "zero"}


def fluxo_de_caixa(db, perfil_id, mes_final, n=6):
    """Entradas, saídas e saldo ao fim de cada mês (saldo acumulado, só pagos)."""
    serie = serie_mensal(db, perfil_id, mes_final, n)
    dia_anterior = (date.fromisoformat(limites_do_mes(serie[0]["mes"])[0]) - timedelta(days=1)).isoformat()
    saldo = saldo_disponivel(db, perfil_id, dia_anterior)
    for s in serie:
        saldo += s["resultado"]
        s["saldo_final"] = saldo
    return serie


# ---------- investimentos ----------

def criar_investimento(db, perfil_id, nome, tipo, valor_texto, data_texto):
    if tipo not in TIPOS_DE_INVESTIMENTO:
        raise ErroDeNegocio("Escolha o tipo do investimento.")
    db.execute("INSERT INTO investimentos (perfil_id, nome, tipo, valor_aplicado_centavos, data) "
               "VALUES (?, ?, ?, ?, ?)",
               (perfil_id, _texto(nome, 80, rotulo="O nome"), tipo, _valor(valor_texto),
                _data(data_texto).isoformat()))


def listar_investimentos(db, perfil_id):
    linhas = db.execute(
        "SELECT i.*, COALESCE((SELECT SUM(valor_centavos) FROM rendimentos r "
        "WHERE r.investimento_id = i.id), 0) AS rendimentos "
        "FROM investimentos i WHERE i.perfil_id = ? ORDER BY i.nome COLLATE NOCASE", (perfil_id,)).fetchall()
    return [dict(l, total=l["valor_aplicado_centavos"] + l["rendimentos"],
                 rentabilidade=round(l["rendimentos"] * 100 / l["valor_aplicado_centavos"], 1))
            for l in linhas]


def resumo_carteira(db, perfil_id):
    itens = listar_investimentos(db, perfil_id)
    aplicado = sum(i["valor_aplicado_centavos"] for i in itens)
    rendimentos = sum(i["rendimentos"] for i in itens)
    return {"aplicado": aplicado, "rendimentos": rendimentos, "total": aplicado + rendimentos,
            "rentabilidade": round(rendimentos * 100 / aplicado, 1) if aplicado else 0.0}


def registrar_rendimento(db, perfil_id, investimento_id, valor_texto, data_texto, descricao=""):
    """Rendimento positivo, ou negativo quando houve perda (ex.: -50,00)."""
    inv = db.execute("SELECT id FROM investimentos WHERE id = ? AND perfil_id = ?",
                     (_inteiro(investimento_id), perfil_id)).fetchone()
    if inv is None:
        raise NaoEncontrado()
    db.execute("INSERT INTO rendimentos (investimento_id, valor_centavos, data, descricao) VALUES (?, ?, ?, ?)",
               (inv["id"], _valor(valor_texto, permitir_negativo=True), _data(data_texto).isoformat(),
                _texto(descricao, 120, vazio_ok=True, rotulo="A descrição")))


def excluir_investimento(db, perfil_id, investimento_id):
    if not db.execute("DELETE FROM investimentos WHERE id = ? AND perfil_id = ?",
                      (_inteiro(investimento_id), perfil_id)).rowcount:
        raise NaoEncontrado()


def evolucao_carteira(db, perfil_id, mes_final, n=6):
    """Valor da carteira (aplicado + rendimentos) ao fim de cada mês."""
    saida = []
    for mes in ultimos_meses(mes_final, n):
        fim = limites_do_mes(mes)[1]
        aplicado = db.execute("SELECT COALESCE(SUM(valor_aplicado_centavos), 0) FROM investimentos "
                              "WHERE perfil_id = ? AND data <= ?", (perfil_id, fim)).fetchone()[0]
        rend = db.execute("SELECT COALESCE(SUM(r.valor_centavos), 0) FROM rendimentos r "
                          "JOIN investimentos i ON i.id = r.investimento_id "
                          "WHERE i.perfil_id = ? AND r.data <= ? AND i.data <= ?",
                          (perfil_id, fim, fim)).fetchone()[0]
        saida.append({"mes": mes, "rotulo": rotulo_curto(mes), "total": aplicado + rend})
    return saida


# ---------- metas ----------

def criar_meta(db, perfil_id, tipo, titulo, valor_texto, categoria_id=None):
    if tipo not in TIPOS_DE_META:
        raise ErroDeNegocio("Escolha o tipo da meta.")
    tipo_perfil = db.execute("SELECT tipo FROM perfis WHERE id = ?", (perfil_id,)).fetchone()["tipo"]
    if tipo == "faturamento" and tipo_perfil != "empresarial":
        raise ErroDeNegocio("Objetivos de faturamento são para perfis empresariais.")
    categoria = None
    if tipo == "limite_gasto" and _inteiro(categoria_id):
        cat = _categoria(db, perfil_id, categoria_id)
        if cat is None or cat["tipo"] != "despesa":
            raise ErroDeNegocio("Escolha uma categoria de despesa para o limite.")
        categoria = cat["id"]
    db.execute("INSERT INTO metas (perfil_id, tipo, titulo, valor_alvo_centavos, categoria_id) "
               "VALUES (?, ?, ?, ?, ?)",
               (perfil_id, tipo, _texto(titulo, 80, rotulo="O título"), _valor(valor_texto), categoria))


def listar_metas(db, perfil_id, mes):
    """Cada meta com o progresso do mês: atual, alvo, percentual e situação."""
    de, ate = limites_do_mes(mes)
    saida = []
    for m in db.execute("SELECT m.*, c.nome AS categoria FROM metas m LEFT JOIN categorias c "
                        "ON c.id = m.categoria_id WHERE m.perfil_id = ? ORDER BY m.id", (perfil_id,)):
        if m["tipo"] == "faturamento":
            atual = _soma(db, perfil_id, "receita", de, ate)
        elif m["tipo"] == "limite_gasto":
            atual = _soma(db, perfil_id, "despesa", de, ate, categoria_id=m["categoria_id"])
        else:
            atual = m["valor_atual_centavos"]
        pct = percentual(atual, m["valor_alvo_centavos"])
        if m["tipo"] == "limite_gasto":
            situacao = "estourou" if atual > m["valor_alvo_centavos"] else \
                "atencao" if pct >= ALERTA_LIMITE else "ok"
        else:
            situacao = "atingida" if atual >= m["valor_alvo_centavos"] else "andamento"
        saida.append(dict(m, tipo_rotulo=TIPOS_DE_META[m["tipo"]], atual=atual,
                          alvo=m["valor_alvo_centavos"], percentual=pct, situacao=situacao))
    return saida


def adicionar_valor_meta(db, perfil_id, meta_id, valor_texto):
    """Guarda (ou retira, com valor negativo) dinheiro de uma meta de economia."""
    valor = _valor(valor_texto, permitir_negativo=True)
    with transacao(db):
        m = db.execute("SELECT * FROM metas WHERE id = ? AND perfil_id = ? AND tipo = 'economia'",
                       (_inteiro(meta_id), perfil_id)).fetchone()
        if m is None:
            raise NaoEncontrado()
        novo = m["valor_atual_centavos"] + valor
        if novo < 0:
            raise ErroDeNegocio("Você não pode retirar mais do que já guardou.")
        db.execute("UPDATE metas SET valor_atual_centavos = ? WHERE id = ?", (novo, m["id"]))


def excluir_meta(db, perfil_id, meta_id):
    if not db.execute("DELETE FROM metas WHERE id = ? AND perfil_id = ?",
                      (_inteiro(meta_id), perfil_id)).rowcount:
        raise NaoEncontrado()


# ---------- visão geral, relatórios e assistente ----------

def visao_geral(db, perfil_id, mes, hoje):
    resumo = resumo_periodo(db, perfil_id, mes)
    return {
        "resumo": resumo,
        "saldo": saldo_disponivel(db, perfil_id),
        "carteira": resumo_carteira(db, perfil_id),
        "serie": serie_mensal(db, perfil_id, mes, 6),
        "pendentes": contas_pendentes(db, perfil_id, hoje),
        "categorias": por_categoria(db, perfil_id, mes)[:5],
        "metas": listar_metas(db, perfil_id, mes)[:4],
    }


def relatorio_mensal(db, perfil_id, mes_final, n=12):
    return serie_mensal(db, perfil_id, mes_final, n)


def _celula_csv(texto):
    """Evita 'injeção de fórmula' ao abrir o CSV no Excel."""
    texto = str(texto)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


def exportar_csv(db, perfil_id, de_texto, ate_texto):
    """CSV em português (separador ';', decimal com vírgula). Devolve (texto, de, ate)."""
    de, ate = _data(de_texto), _data(ate_texto)
    if de > ate:
        raise ErroDeNegocio("A data inicial deve ser anterior à final.")
    if (ate - de).days > 366 * 5:
        raise ErroDeNegocio("Escolha um período de até 5 anos.")
    linhas = db.execute(
        "SELECT m.*, c.nome AS categoria FROM movimentacoes m JOIN categorias c ON c.id = m.categoria_id "
        "WHERE m.perfil_id = ? AND m.data BETWEEN ? AND ? ORDER BY m.data, m.id",
        (perfil_id, de.isoformat(), ate.isoformat())).fetchall()
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Data", "Tipo", "Categoria", "Descrição", "Valor", "Situação"])
    for l in linhas:
        valor = f"{l['valor_centavos'] / 100:.2f}".replace(".", ",")
        escritor.writerow([date.fromisoformat(l["data"]).strftime("%d/%m/%Y"),
                           "Receita" if l["tipo"] == "receita" else "Despesa",
                           _celula_csv(l["categoria"]), _celula_csv(l["descricao"]), valor,
                           "Pago" if l["status"] == "pago" else "Pendente"])
    return saida.getvalue(), de, ate


def analisar_mes(db, perfil_id, mes, hoje):
    """Insights do assistente para o mês (regras simples, sem IA)."""
    perfil = db.execute("SELECT tipo FROM perfis WHERE id = ?", (perfil_id,)).fetchone()
    resumo = resumo_periodo(db, perfil_id, mes)
    anterior = resumo_periodo(db, perfil_id, mes_anterior(mes))
    vencidas_qtd, vencidas_total = _vencidas(db, perfil_id, hoje)
    return assistente.gerar_insights(
        mes=mes, tipo_perfil=perfil["tipo"], receitas=resumo["receitas"], despesas=resumo["despesas"],
        despesas_anterior=anterior["despesas"],
        categorias=[(n, t) for n, t, _ in por_categoria(db, perfil_id, mes)],
        vencidas_qtd=vencidas_qtd, vencidas_total=vencidas_total,
        metas_estouradas=[m["titulo"] for m in listar_metas(db, perfil_id, mes)
                          if m["situacao"] == "estourou"])
