# HANDOFF - automação do fechamento contábil via API do OneFlow

Documento para quem for continuar o projeto (outra sessão do Claude, outro agente ou o próprio Henrique).
Atualizado em 06/12/2026. Tudo aqui foi verificado contra a API real, **exceto** onde estiver marcado
`NÃO TESTADO` ou `HIPÓTESE`.

## 1. Objetivo e contexto

- **Quem**: Henrique Travassos, co-fundador da Travassos Lira Assessoria Contábil (clientes MEI/Simples Nacional, profissionais liberais, ~24 empresas no OneFlow).
- **Sistema**: OneFlow (Omie), contábil + fiscal + folha. API oficial v2.2.0 (swagger no SwaggerHub `oneflowoficial/integracoes/2.2.0`), host `https://rest.oneflow.com.br/api`.
- **Meta**: depois de fechar fiscal e folha de uma competência, um script lê os dados pela API, calcula os lançamentos contábeis manuais do mês (pagamentos de fim de mês) e, numa etapa posterior, os lança via API. O Henrique só confere.
- **Hoje (manual)**: ele preenche a planilha de importação do OneFlow (`templates/OneFlow_Lancamento_Contabil.xlsx`) e importa.

## 2. Estado atual

| Fase | O que faz | Escreve no OneFlow? | Status |
|---|---|---|---|
| 0 | `probe.py`: autentica, lista empresas, chama GETs e salva JSON bruto em `out/` | Não | **Funcionando** (testado pelo Henrique) |
| 1 | `propor.py`: lê `out/<pasta>` e gera CSV/XLSX de pagamentos propostos | Não | **Funcionando offline**; importação do XLSX no OneFlow **NÃO TESTADA** |
| 2 | `POST gerarlancamento` numa empresa com contábil aberto | Sim | **NÃO INICIADA** (aguarda empresa de teste com contábil aberto) |

Pendência investigativa: o `razao` voltou **vazio** para a conta Banco (por código reduzido e por classificação) apesar de o balancete mostrar movimento. O `probe.py` já chama o razão de todas as contas movimentadas (`out/<pasta>/razao_<reduzido>.json`), mas o resultado ainda não foi analisado.

## 3. Arquivos do repositório

| Arquivo | Função |
|---|---|
| `oneflow_auth.py` | Autenticação em 3 camadas, refresh do token do usuário, listagem de empresas, `company_get()` com retry em 401 |
| `probe.py` | CLI de leitura: `--listar-empresas`, ou `COMPETENCIA --cnpj X` / `--apphash X`. Salva em `out/<timestamp>/` |
| `propor.py` | CLI offline: `propor.py out/<pasta> AAAAMM [--despesa-adm V]... [--dividendos saldo-anterior|zerar-banco]` |
| `templates/OneFlow_Lancamento_Contabil.xlsx` | Planilha oficial de importação do OneFlow, sem dados |
| `README.md` | Como rodar e formatos de resposta |
| `.env` (local, **não versionado**) | `ONEFLOW_TOKEN`, `ONEFLOW_REFRESH_TOKEN`, opcional `ONEFLOW_APP_HASH` |

Gitignorados: `.env`, `.tokens.json` (cache de tokens renovados), `out/` (dados de cliente), `propostas/`, `*.xlsx` (exceto `templates/`).

## 4. Autenticação (verificado)

Doc oficial: <https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow>

Três camadas de JWT; **cada empresa tem o seu próprio token**:

1. **Usuário de integração** - `ONEFLOW_TOKEN` (vale 24h) + `ONEFLOW_REFRESH_TOKEN`.
   Renovação: `POST https://app.omie.com.br/api/portal/users/refresh-token/` com `{"token": "<antigo>", "refresh_token": "<refresh>"}`.
2. **Escritório** - `GET https://app.omie.com.br/api/portal/apps/` (Bearer usuário) → item com `app_type == "ONEFLOW"` → `app_hash` →
   `GET https://app.omie.com.br/api/portal/apps/{app_hash}/token/`. Esse token serve para `/oneflow/escritorio/...`.
3. **Empresa** - `GET /oneflow/escritorio/empresas/listar?pagina=N` (Bearer escritório) → `apphash` de cada empresa →
   `GET https://app.omie.com.br/api/portal/apps/{apphash_da_empresa}/token/` (Bearer **usuário**). Esse token serve para `/oneflow/empresa/...`.

Detalhes e armadilhas:

- Header sempre `Authorization: Bearer <token>`.
- Na listagem de empresas a chave é **`apphash`** (sem underscore); na lista de apps é `app_hash`. O código aceita as duas.
- Paginação de `empresas/listar` começa em `pagina=1`; a resposta traz `totalEmpresas` e `totalPaginas`.
- Os endpoints `/empresa/...` **não recebem CNPJ**: a empresa é definida só pelo token. Trocar de empresa = trocar de token.
- A doc **não informa** a validade dos tokens de escritório e de empresa (só a do usuário: 24h). O código renova 1x em 401.
- 403 ao gerar token de app/empresa = usuário sem acesso ao app (a doc manda falar com o suporte).
- A doc cita uma renovação de token de app/empresa por `GET .../apps/{hash}/refresh-token` com body (exemplo estranho). **NÃO implementado/testado**; hoje basta pedir um novo token.
- O código nunca imprime tokens e mascara chaves `*token*` nos JSONs de `out/`.

## 5. Formato geral das respostas (verificado)

Tudo vem como `{"code": "200", "result": {...}, "_req_uuid": "..."}`. A listagem de empresas vem embrulhada em lista: `[{"code","result","_req_uuid"}]`.
O swagger só documenta "201"/"401" sem schema de resposta - **não confie no swagger para o formato de saída**, use os JSONs reais de `out/`.
Convenções de entrada: competência `AAAAMM`; datas em POSTs `DD/MM/AAAA`; CPF/CNPJ com ou sem máscara conforme o endpoint (ver swagger).

## 6. Endpoints: o que foi verificado

**Testados e funcionando (HTTP 200):**

| Endpoint | Observações |
|---|---|
| `GET /oneflow/escritorio/empresas/listar?pagina=` | `result.empresas[{apphash,cnpj,razao}]` |
| `GET /oneflow/empresa/geral/dadosbasicos` | razão, regime tributário, módulos habilitados (`modulos[]` com `competenciaInicial`), CNAE... |
| `GET /oneflow/empresa/moduloprocessostatus?competencia=&modulo=` | **FIS**: `result.apuracoes[{codigoImposto,status,statusData,statusHora,usuario}]`. **CTL/FPG**: `result.status` (`"Fechada"`...) + data/hora/usuário. Usuário `"Integração"` = fechado automaticamente |
| `GET /oneflow/empresa/contabil/balancete?competenciaInicial=&competenciaFinal=&zeramento=S|N` | `result.balancete[]` + `result.idPlanoContas`. Por conta: `classificacao`, `codigoReduzido`, `descricaoConta`, `saldoInicial`+`saldoInicialDC`, `debito`, `credito`, `saldoFinal`+`saldoFinalDC` (D/C). Traz **todos os níveis** (sintéticas e analíticas); sem flag de analítica - a analítica é a conta que não é prefixo de outra |
| `GET /oneflow/empresa/contabil/planocontas/contas?pagina=` | 50 por página (`totalDePaginas`, `totalDeRegistros`; 768 contas / 16 págs no plano padrão). Campos: `classificacao`, `codigoReduzido`, `descricao`, `tipoConta` (`A` analítica / `T` sintética), `operacao` (D/C), `idConta`, `idModelo`, `natureza`. **Atenção**: 1 classificação veio duplicada (`1.1.01.003.001` Banco) - deduplique por classificação |
| `GET /oneflow/empresa/folha/recibos/totais?competencia=&tipoFolha=` | `result.recibos[]` (cpf, nome, matricula, `tipoRecibo` ex. "Pró-laborista", `totalProventos`, `totalDescontos`, `totalLiquido`, `INSSSegurado`, `valorIRPF`, bases...), `status` ("Fechado"), `tipoFolha`, `valorTotal`. `tipoFolha=1` é a mensal |
| `GET /oneflow/empresa/fiscal/apuracao/listar?competencia=` | `result.APURACOES[]`: `CODIGO` (SIMPLES, ST...), `STATUS` (`F`=fechada), `TOTAL_APURADO`, e para o Simples campos `SN_*` (RBT12, RBA, fator R, folha...) |
| `GET /oneflow/empresa/fiscal/documentos/totais?competencia=` | `result.totais[]` (modelo, quantidade, tipoMovimento, valorTotal) |

**Testados, resposta vazia (investigar):**

- `GET /oneflow/empresa/contabil/razao?conta=&competenciaInicial=&competenciaFinal=` → HTTP 200 com `result.lancamentos: []` para o Banco (`1006` e `1.1.01.003.001`) mesmo com movimento no balancete. Hipóteses: (a) o razão só lista lançamentos de determinada origem (ex.: manuais); (b) outro formato de `conta`; (c) o movimento é por integração. Verificar `razao_*.json` das outras contas.

**NÃO TESTADOS:** todos os demais GETs do swagger (folha: trabalhador, eventos, rubrica, jornada, cargo, ocorrência, etc.; fiscal: documentos/listar, porsocio, apuracao/resumo, aliquotas; obrigações; logs de integração) e **todos os POSTs** (inclusive `gerarlancamento`, `excluirlancamento`, `gerartransacao`, `gerarpadrao`, `finalizar`, `cards`, onboardings).

### Contrato de escrita (do swagger, NÃO TESTADO)

`POST /oneflow/empresa/contabil/lancamentos/gerarlancamento` - obrigatórios: `data` (DD/MM/AAAA), `valor` (total), `partidas[]`.
Cada partida: obrigatórios `valor`, `d_c` (`D`/`C`), `historico`; conta por `codigoReduzido` **ou** `classificacao`; opcionais `codigoHp`, `cnpjCli`, `cnpjForn`, `razaoSocial`, `rateios[]` (centro de custo por id/código + percentual ou valor). `documento` opcional.

```json
{
  "data": "30/06/2026",
  "valor": 267.61,
  "documento": "API-PAG-SIMPLES-202606",
  "partidas": [
    {"classificacao": "2.1.05.001.002", "d_c": "D", "valor": 267.61, "historico": "Pagamento Simples Nacional ref. 06/2026"},
    {"codigoReduzido": "1006",           "d_c": "C", "valor": 267.61, "historico": "Pagamento Simples Nacional ref. 06/2026"}
  ]
}
```

- `excluirlancamento` / `excluirtransacao` / `excluirpadrao`: body `{"id": <int>}`. **Não existe endpoint de edição** (corrigir = excluir + recriar) e **não existe "listar lançamentos"** (só o `razao`).
- `gerartransacao` / `gerarpadrao` exigem `codigoLancamento` (código de transação / lançamento padrão) que **não pode ser listado** pela API.
- O swagger só documenta resposta 201/401: **não se sabe** se o POST devolve o `id` do lançamento criado, nem o formato de erro (400/422).
- `POST /oneflow/empresa/finalizar` (`competencia`, `modulo` FIS/CTL/FPG, `rotina` PROCESSAR/FECHAR) fecha módulos. **Não usar nos testes.**
- `cards/gerar` e `cards/alterarstatus`: cards customizados no painel "Minhas empresas" (ideia: card "lançamentos gerados, aguardando conferência").

## 7. Regras de negócio do fechamento

### 7.1 Como o Henrique trabalha

- Clientes do Simples Nacional (profissionais liberais) **esvaziam a conta da empresa todo mês**. No **fim do mês** ele lança, à mão, os **pagamentos** das obrigações e despesas, creditando a conta **Banco**. A meta contábil é deixar o Banco só com os impostos a pagar, ou zerado.
- Datas: último dia da competência (ex.: 30/06/2026).
- O **OneFlow gera sozinho**, a partir do fiscal e da folha: receita (Clientes Nacionais × Receita), apuração do Simples (despesa de imposto × Simples a Recolher), despesa de pró-labore (× INSS retido a recolher + Pró-labore a pagar) e **Adiantamentos Diversos × Dividendos a Pagar pelo resultado do mês**.
- São **manuais**: os pagamentos (abaixo) e a **despesa administrativa** (sempre manual, valor não existe na API).

### 7.2 Lançamentos de pagamento (cada um: D conta de passivo/despesa, C Banco)

| Histórico (modelo) | Débito (classificação, plano padrão) | Valor / fonte na API |
|---|---|---|
| `Pagamento Simples Nacional ref. MM/AAAA` | `2.1.05.001.002` Simples a Recolher | `fiscal/apuracao/listar` → `TOTAL_APURADO` do `CODIGO=SIMPLES` |
| `Pagamento Inss Retido a Recolher ref. MM/AAAA` | `2.1.05.001.014` Inss Retido a Recolher | soma `INSSSegurado` dos recibos (`folha/recibos/totais`, tipoFolha 1) |
| `Pagamento Pró-Labore ref. MM/AAAA` | `2.1.05.003.006` Pró Labore a Pagar | soma `totalLiquido` dos recibos |
| `Pagamento de Dividendos` | `2.1.06.001.001` Dividendos a Pagar | ver 7.3 |
| `Pagamento Despesa Administrativa` | `5.1.01.006.001.003` Assessoria Técnica/Administrativa | **entrada manual** (valor informado pelo usuário) |

Crédito sempre no Banco: classificação `1.1.01.003.001` / código reduzido `1006` (no plano padrão OneFlow). Na planilha o Henrique usa classificação no débito e `1006` no crédito.
Histórico: no máximo 60 caracteres (limite da planilha de importação). Conta: 1 a 20 caracteres.

### 7.3 Dividendos (dois modos; `HIPÓTESE` de qual é o padrão por cliente)

- `saldo-anterior` (padrão do script): paga o **saldo inicial** de "Dividendos a Pagar" (a provisão do mês anterior). Validado em jun/2026.
- `zerar-banco`: paga tudo o que sobrar no Banco depois dos demais pagamentos (deixa a conta zerada).
- A provisão do mês é feita pelo OneFlow: `resultado = faturamento - Simples - pró-labore bruto`; D Adiantamentos Diversos / C Dividendos a Pagar.

### 7.4 Validação feita (empresa de teste, jun/2026, mês já lançado à mão)

Banco: saldo inicial 2.101,39 D; débitos 4.460,00 (recebimentos = faturamento de NFS-e); **créditos 3.990,00** =
267,61 (Simples) + 178,31 (INSS) + 1.442,69 (pró-labore líquido) + 2.101,39 (dividendos = saldo inicial de Dividendos a Pagar). Saldo final 2.571,39 = provisão de dividendos do mês
(4.460,00 − 267,61 − 1.621,00 pró-labore bruto = 2.571,39). O `propor.py` reproduz exatamente os 4 valores.
Isso foi validado em **uma empresa e um mês**; confirmar com outras antes de automatizar a escrita.

### 7.5 Pré-condições e alertas que o `propor.py` já implementa

- Contábil `Fechada` → alerta (não dá para lançar sem reabrir; **comportamento da API ao lançar em mês fechado: NÃO TESTADO**).
- Folha ou apuração fiscal não fechadas → alerta (valores podem mudar).
- Já existe **débito** na conta de passivo no balancete → alerta de possível lançamento duplicado.
- Total proposto > saldo final do Banco → alerta (Banco negativo).
- Recibos que não sejam pró-labore são ignorados com aviso (só pró-labore tem regra). IRRF de pró-labore (`valorIRPF` > 0) e apurações diferentes de SIMPLES com valor: **só avisam, não propõem** (regra/conta a definir com o Henrique).

## 8. Descobertas e armadilhas (resumo)

1. O swagger não tem schemas de resposta; descobrimos tudo olhando JSON real.
2. `apphash` (listagem de empresas) vs `app_hash` (lista de apps).
3. Token por empresa; endpoints `/empresa/...` não recebem CNPJ.
4. Balancete: todos os níveis, sem flag de analítica; saldos com sinal em campo separado (`D`/`C`); valores numéricos (float).
5. Plano de contas: 50 por página, 1 duplicata por classificação; usar `tipoConta == "A"` para analíticas.
6. `moduloprocessostatus` tem formato diferente no FIS (lista por imposto) e em CTL/FPG (objeto simples).
7. Fiscal `STATUS` = `F` (fechada); módulos usam texto `"Fechada"`; folha usa `"Fechado"` nos recibos.
8. Razão vazio apesar de movimento (ver seção 2) - não dá, por ora, para confiar nele para detectar duplicidade; use o balancete.
9. O `.xlsx` gerado pelo `propor.py` passa pelo openpyxl, que descarta uma "Data Validation extension" do template; se o OneFlow recusar a importação, usar o `.csv` (copiar/colar nas colunas B:F a partir da linha 7).

## 9. Plano para a Fase 2 (escrita) - sugerido

Regras de segurança: **empresa de teste com contábil ABERTO**, nunca uma empresa real fechada; documento com prefixo `TESTE-API`; valor pequeno; excluir logo depois; nunca chamar `finalizar`.

1. Rodar `probe.py` na empresa de teste e `propor.py` para ver o que seria lançado.
2. `POST gerarlancamento` com **um** lançamento de teste. Registrar: HTTP, corpo da resposta (tem `id`?), formato de erro com payload inválido (partida desbalanceada, conta inexistente).
3. Conferir o efeito no balancete e se o `razao` passa a listar o lançamento (e com quais campos: `id`, `documento`).
4. `excluirlancamento` com o `id` obtido; conferir que o balancete voltou.
5. Testar o comportamento em competência com contábil fechado (esperado: erro).
6. Só então: modo `--aplicar` no `propor.py` com `--dry-run` por padrão, trava de duplicidade (chave = `documento` + checagem de débito no balancete), log em arquivo e confirmação explícita por lote.
7. Depois: multi-empresa (um token por empresa, loop pelas empresas habilitadas no módulo Contábil), card de conferência via `cards/gerar`, agendamento.

Questões abertas para o Henrique: padrão de dividendos por cliente; conta/regra de IRRF de pró-labore; origem das despesas administrativas (hoje entrada manual); qual empresa serve de teste de escrita; o que o OneFlow responde ao importar o `.xlsx` gerado.

## 10. Como trabalhar neste projeto

- **Fluxo combinado**: o Claude altera o código e dá commit + push direto em `main`; o Henrique faz `git pull` na máquina dele (Windows, PowerShell, `py`, venv `.venv`) e testa. Os resultados voltam como zip dos arquivos de `out/` ou como texto do terminal.
- **Segredos** só no `.env` (gitignorado). Nunca imprimir tokens, nunca commitar `out/`, `propostas/`, `.tokens.json`.
- **Dados de cliente** (CNPJ, razão, CPF, valores) aparecem em `out/` e `propostas/` locais; não devem ir para o repositório nem para documentação.
- Estilo pedido pelo Henrique: **simples e direto**; um passo de cada vez; documentar os testes no "Diário de testes" do README.
- Rodar sempre com `python -I -m py_compile` antes do commit; as funções de rede estão concentradas em `oneflow_auth.http()` (fácil de simular com mock).
- Commits terminam com as linhas de atribuição exigidas pelo ambiente do Claude Code.

## 11. Referências

- Swagger: `https://app.swaggerhub.com/apis-docs/oneflowoficial/integracoes/2.2.0` (v2.2.0, contato suporte@oneflow.com.br)
- Autenticação: <https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow>
- Repositório: <https://github.com/hermes08101988/automacao-contabilidade-oneflow>
