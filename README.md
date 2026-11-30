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

## Como rodar (fase 0)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # preencha ONEFLOW_TOKEN
python probe.py 202606
```

Saída em `out/<timestamp>/*.json` (ignorado pelo git, pois contém dados de cliente).
O script mostra no final se o header `Authorization` funcionou com o token puro ou com `Bearer `.

## O que observar no resultado

- [ ] Formato do `balancete` (campos de conta, saldo anterior, débito, crédito, saldo atual)
- [ ] `razao` traz `id` e `documento` dos lançamentos? (necessário p/ evitar duplicidade e excluir)
- [ ] `planocontas` traz classificação **e** código reduzido?
- [ ] `moduloprocessostatus` — quais valores indica "fechado"?
- [ ] Token é por empresa? (os endpoints `/empresa/...` não recebem CNPJ)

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
