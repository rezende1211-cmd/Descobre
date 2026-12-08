import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import banco  # noqa: E402
import servicos  # noqa: E402
from app import create_app  # noqa: E402

HOJE = date(2026, 12, 8)
MES = "2026-12"


@pytest.fixture
def db(tmp_path):
    conexao = banco.abrir_banco(str(tmp_path / "t.db"))
    banco.preparar_banco(conexao)
    yield conexao
    conexao.close()


@pytest.fixture
def pessoa(db):
    """Usuária com um perfil pessoal e atalhos para as categorias padrão."""
    uid, pid = servicos.criar_conta(db, "Ana", "ana@exemplo.com", "senha-forte-1", "pessoal")
    cats = {c["nome"]: c["id"] for c in servicos.listar_categorias(db, pid)}
    return {"db": db, "uid": uid, "pid": pid, "cats": cats}


@pytest.fixture
def empresa(db):
    uid, pid = servicos.criar_conta(db, "Beto", "beto@exemplo.com", "senha-forte-1", "empresarial", "Padaria do Beto")
    cats = {c["nome"]: c["id"] for c in servicos.listar_categorias(db, pid)}
    return {"db": db, "uid": uid, "pid": pid, "cats": cats}


class Cli:
    """Cliente de teste que já envia o token CSRF nos POSTs."""

    def __init__(self, app):
        self.c = app.test_client()

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, data=None, **kw):
        with self.c.session_transaction() as s:
            token = s.setdefault("csrf", "tok")
        return self.c.post(url, data={**(data or {}), "_csrf": token}, **kw)

    def cadastrar(self, nome="Ana", email="ana@exemplo.com", senha="senha-forte-1",
                  tipo="pessoal", nome_perfil=""):
        return self.post("/cadastro", {"nome": nome, "email": email, "senha": senha,
                                       "tipo_perfil": tipo, "nome_perfil": nome_perfil})


@pytest.fixture
def app(tmp_path):
    a = create_app(str(tmp_path / "app.db"))
    a.config.update(TESTING=True, HOJE=HOJE)
    return a


@pytest.fixture
def novo(app):
    return lambda: Cli(app)


@pytest.fixture
def ana(novo):
    c = novo()
    c.cadastrar()
    return c
