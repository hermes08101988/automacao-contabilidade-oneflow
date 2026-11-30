# automacao-contabilidade-oneflow

Testes de automação do fechamento contábil usando a API oficial do OneFlow
(swagger v2.2.0, `https://rest.oneflow.com.br/api`).

Objetivo: depois dos fechamentos fiscal e folha, ler o balancete/totais, montar os
lançamentos manuais do mês e (se a API permitir) lançá-los, deixando só a conferência.

## Fases

| Fase | O que faz | Escreve no OneFlow? | Status |
|------|-----------|---------------------|--------|
| 0 | `probe.py`: chama GETs e salva o JSON bruto para vermos os schemas reais | Não | em teste |
| 1 | Gera planilha/CSV de lançamentos propostos a partir de regras | Não | — |
| 2 | `POST gerarlancamento` em empresa/competência de teste | Sim | — |

## Autenticação (3 camadas, tokens JWT)

Doc oficial: <https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow>

1. **Usuário de integração** (`ONEFLOW_TOKEN`, válido 24h) → renovado via `POST app.omie.com.br/api/portal/users/refresh-token/` com `{"token","refresh_token"}`.
2. **Escritório**: `GET /api/portal/apps/` → item com `app_type=ONEFLOW` → `GET /apps/{app_hash}/token/`. Esse token lista as empresas (`/oneflow/escritorio/empresas/listar`), que trazem o `app_hash` de cada uma.
3. **Empresa**: `GET /apps/{app_hash_da_empresa}/token/` → token usado em `/oneflow/empresa/...` (header `Authorization: Bearer <token>`).

Implementado em `oneflow_auth.py`. A doc não mostra o formato das respostas dos endpoints de token,
então a extração procura as chaves por nome (`token`, `refresh_token`, `app_hash`, `app_type`); se não achar,
o erro mostra as chaves recebidas (nunca os valores). Tokens renovados ficam em `.tokens.json` (gitignored).

## Como rodar (fase 0)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # preencha ONEFLOW_TOKEN e ONEFLOW_REFRESH_TOKEN

python probe.py --listar-empresas                      # passo 1: CNPJ + app_hash de cada empresa
python probe.py 202606 --cnpj 00000000000000           # passo 2: sonda uma empresa
python probe.py 202606 --apphash joao-6g0j7e11         # ou direto pelo hash, sem listar
```

Saída em `out/<timestamp>/*.json` (ignorado pelo git, pois contém dados de cliente; tokens são mascarados).

## Formatos reais observados

- `empresas/listar` → `[{"code":"200","result":{"empresas":[{"apphash","cnpj","razao"}],"totalEmpresas":N,"totalPaginas":N}}]`
  (a chave é `apphash`, sem underscore; paginação começa em `pagina=1`).

## O que observar no resultado

- [ ] Formato do `balancete` (campos de conta, saldo anterior, débito, crédito, saldo atual)
- [ ] `razao` traz `id` e `documento` dos lançamentos? (necessário p/ evitar duplicidade e excluir)
- [ ] `planocontas` traz classificação **e** código reduzido?
- [ ] `moduloprocessostatus` — quais valores indica "fechado"?
- [ ] Validade do token do escritório e da empresa (a doc só informa a do usuário: 24h)
- [ ] Formato das respostas de `apps/`, `apps/{hash}/token/` e `empresas/listar`

## Layout do lançamento manual atual (planilha de importação do OneFlow)

Colunas: data | conta devedora | conta credora | histórico | valor | (centros de custo opcionais).
Contas podem ser classificação (`5.1.01.006.001.003`) ou código reduzido (`1006`).
Cada linha = 1 débito + 1 crédito, ou seja, 2 partidas no `gerarlancamento`
(`d_c` = `D`/`C`, `codigoReduzido` ou `classificacao`, `historico`, `valor`).
Limites da planilha: histórico 1–60 caracteres, conta 1–20 caracteres.

Exemplo mensal (valores omitidos): pagamento de despesa administrativa, dividendos,
Simples Nacional, INSS retido, pró-labore — todos creditando a conta `1006` (banco).

## Diário de testes

_(registrar aqui o resultado de cada teste)_
