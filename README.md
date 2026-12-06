# automacao-contabilidade-oneflow

> **Continuando o projeto?** Leia [`docs/HANDOFF.md`](docs/HANDOFF.md): regras de negócio, descobertas sobre a API, estado atual e plano da fase 2.

Testes de automação do fechamento contábil usando a API oficial do OneFlow
(swagger v2.2.0, `https://rest.oneflow.com.br/api`).

Objetivo: depois dos fechamentos fiscal e folha, ler o balancete/totais, montar os
lançamentos manuais do mês e (se a API permitir) lançá-los, deixando só a conferência.

## Fases

| Fase | O que faz | Escreve no OneFlow? | Status |
|------|-----------|---------------------|--------|
| 0 | `probe.py`: chama GETs e salva o JSON bruto para vermos os schemas reais | Não | em teste |
| 1 | `propor.py`: lê a saída do probe (offline) e gera CSV/XLSX de pagamentos propostos, no layout de importação do OneFlow | Não | em teste |
| 2 | `POST gerarlancamento` em empresa/competência de teste | Sim | — |

## Fase 1 - propor lançamentos (offline)

```bash
py probe.py 202606 --cnpj <cnpj>                      # baixa os dados (gera out/<timestamp>/)
py propor.py out/<timestamp> 202606 --despesa-adm 150  # gera propostas/*.csv e *.xlsx
py propor.py out/<timestamp> 202606 --dividendos zerar-banco
```

Pagamentos de fim de mês (data = último dia, crédito no Banco): Simples (`TOTAL_APURADO`), INSS retido
(`INSSSegurado`), pró-labore (`totalLiquido`), dividendos e despesa administrativa (valor manual).
Dividendos: `saldo-anterior` paga o saldo inicial de "Dividendos a Pagar" (padrão); `zerar-banco` paga o que sobrar no Banco.
O `.xlsx` usa `templates/OneFlow_Lancamento_Contabil.xlsx` (planilha de importação do OneFlow, sem dados).
O script alerta se o contábil está fechado, se folha/fiscal não estão fechados ou se já há débito na conta (possível duplicidade).

Validação: numa empresa com o mês já lançado à mão (jun/2026), as 4 propostas automáticas bateram com os lançamentos reais.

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

- `balancete` → `result.balancete[]` com `classificacao`, `codigoReduzido`, `descricaoConta`, `saldoInicial`/`saldoInicialDC`,
  `debito`, `credito`, `saldoFinal`/`saldoFinalDC` (todos os níveis, sintéticas e analíticas; sem flag de tipo — a folha é a conta de maior profundidade).
- `planocontas/contas` → `result.planoContas[]` (50 por página; `totalDePaginas`) com `classificacao`, `codigoReduzido`, `descricao`,
  `tipoConta` (`A` analítica / `T` sintética), `operacao`, `idConta`.
- `moduloprocessostatus` → FIS: `result.apuracoes[{codigoImposto,status,...}]`; CTL/FPG: `result.status` (`Fechada`...).
- `fiscal/apuracao/listar` → `result.APURACOES[]` (`CODIGO`, `STATUS` F, `TOTAL_APURADO`, campos `SN_*` do Simples).
- `fiscal/documentos/totais` → `result.totais[]` (`modelo`, `quantidade`, `tipoMovimento`, `valorTotal`).
- `folha/recibos/totais` → `result.recibos[]` (`totalLiquido`, `totalProventos`, `INSSSegurado`, `valorIRPF`...) + `valorTotal`, `status`.
- Todas as respostas vêm como `{"code":"200","result":{...},"_req_uuid":...}`.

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

- 30/11/2026: auth em 3 camadas OK; GETs de status, balancete, plano de contas (768 contas / 16 págs), folha e fiscal OK.
  `razao` voltou vazio para o Banco (cód. reduzido e classificação) apesar de haver movimento no balancete -> probe agora testa todas as contas movimentadas.

_(registrar aqui o resultado de cada teste)_
