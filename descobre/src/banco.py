"""Banco de dados SQLite: esquema, conexão e transações."""
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    senha_hash TEXT NOT NULL,
    falhas_login INTEGER NOT NULL DEFAULT 0,
    bloqueio_ate TEXT
);
CREATE TABLE IF NOT EXISTS perfis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('pessoal', 'empresarial')),
    nome TEXT NOT NULL,
    UNIQUE (usuario_id, nome)
);
CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil_id INTEGER NOT NULL REFERENCES perfis(id),
    nome TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('receita', 'despesa')),
    UNIQUE (perfil_id, tipo, nome)
);
CREATE TABLE IF NOT EXISTS movimentacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil_id INTEGER NOT NULL REFERENCES perfis(id),
    categoria_id INTEGER NOT NULL REFERENCES categorias(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('receita', 'despesa')),
    valor_centavos INTEGER NOT NULL CHECK (valor_centavos > 0),
    data TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('pago', 'pendente'))
);
CREATE INDEX IF NOT EXISTS ix_mov_perfil_data ON movimentacoes (perfil_id, data);
CREATE TABLE IF NOT EXISTS investimentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil_id INTEGER NOT NULL REFERENCES perfis(id),
    nome TEXT NOT NULL,
    tipo TEXT NOT NULL,
    valor_aplicado_centavos INTEGER NOT NULL CHECK (valor_aplicado_centavos > 0),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rendimentos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    investimento_id INTEGER NOT NULL REFERENCES investimentos(id) ON DELETE CASCADE,
    valor_centavos INTEGER NOT NULL CHECK (valor_centavos <> 0),   -- negativo = perda
    data TEXT NOT NULL,
    descricao TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS metas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil_id INTEGER NOT NULL REFERENCES perfis(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('economia', 'limite_gasto', 'faturamento')),
    titulo TEXT NOT NULL,
    valor_alvo_centavos INTEGER NOT NULL CHECK (valor_alvo_centavos > 0),
    valor_atual_centavos INTEGER NOT NULL DEFAULT 0 CHECK (valor_atual_centavos >= 0),
    categoria_id INTEGER REFERENCES categorias(id)
);
"""


def abrir_banco(caminho):
    db = sqlite3.connect(caminho, isolation_level=None)   # autocommit: transações manuais
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def preparar_banco(db):
    db.executescript(SCHEMA)


@contextmanager
def transacao(db):
    """Tudo ou nada: se algo falhar no meio, nada é gravado."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")
