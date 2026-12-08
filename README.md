# Descobre

*Descubra para onde vai o seu dinheiro.* Gestão financeira pessoal e empresarial,
em uma aplicação web responsiva (computador e celular). Evolução do projeto
FinanCerto do Book da Aula 7: mesmos públicos, mesma paleta, mesma arquitetura em
camadas (ADR-001).

## O que tem

| Menu | O que faz |
|---|---|
| Visão geral | Saldo disponível, receitas e despesas do mês, investimentos, gráfico de 6 meses, contas pendentes, maiores despesas e metas |
| Receitas e despesas | Lançar, filtrar, editar e excluir; marcar contas pendentes como pagas; vencidas em destaque |
| Gestão empresarial | Faturamento, custos, lucro ou prejuízo, margem, fluxo de caixa e custos por categoria (perfil empresarial) |
| Investimentos | Cadastro manual, rendimentos (e perdas), rentabilidade e evolução da carteira |
| Metas financeiras | Limite de gastos (total ou por categoria), economia e objetivo de faturamento |
| Relatórios | Comparativo mensal (6 ou 12 meses) e exportação de lançamentos em CSV |
| Assistente financeiro | Observações por regras simples sobre os lançamentos do mês (sem IA) |
| Configurações | Perfis (pessoal e empresarial) e categorias |

Cada conta pode ter até 5 perfis; cada perfil tem lançamentos, categorias, metas e
investimentos próprios.

## Como rodar (PowerShell)

```
cd C:\projetos\descobre
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
python src/demo.py        # opcional: dados fictícios (login demo@descobre.app / demo-12345)
python src/app.py
```
Abra http://127.0.0.1:5000. Porta ocupada? `$env:PORT = 5001` antes de `python src/app.py`.
O banco `descobre.db` é criado sozinho e mantém os dados ao reiniciar.

## Regras principais

- Dinheiro em **centavos inteiros**; `1.500` é lido como R$ 1.500,00.
- O tipo do lançamento (receita ou despesa) vem da categoria escolhida.
- **Saldo, totais, gráficos e relatórios somam só lançamentos pagos.** Pendentes
  aparecem à parte (contas a pagar e a receber) e viram saldo quando marcados como pagos.
- Saldo disponível = tudo que já foi recebido menos tudo que já foi pago.
  Investimentos **não** entram no saldo de caixa (evita dupla contagem).
- Exemplo do Book: receita de R$ 1.000 e despesa de R$ 300 no mês dão saldo de R$ 700.
- Limite de gastos: "perto do limite" a partir de 80% e "estourado" acima de 100%.

## Estrutura

```
src/regras.py       regras puras: valores, datas, meses
src/banco.py        esquema SQLite, conexão e transações
src/servicos.py     regras de negócio e acesso ao banco (sem Flask)
src/assistente.py   regras do assistente financeiro
src/graficos.py     geometria dos gráficos de barras (SVG gerado no servidor)
src/app.py          rotas Flask: sessão, CSRF, formulários e respostas
src/templates/, src/static/   interface (fonte Atkinson Hyperlegible, licença OFL)
src/demo.py         dados fictícios para demonstração
tests/              testes automatizados (pytest)
```

## Segurança

Senhas com hash; bloqueio de 15 minutos após 5 senhas erradas; proteção CSRF;
sessão por cookie; toda consulta filtrada pelo perfil do usuário; CSV protegido
contra injeção de fórmulas; política de segurança de conteúdo (CSP) sem scripts.
Troque `SECRET_KEY` (variável de ambiente) fora do ambiente de desenvolvimento.

## Fora do escopo (por enquanto)

Integração bancária, recomendação de investimentos, inteligência artificial,
aplicativo nativo, recuperação de senha e importação de extratos.

## Trocar o nome

O nome fica na constante `NOME_APP` (e o slogan em `SLOGAN`) no início de `src/app.py`.
