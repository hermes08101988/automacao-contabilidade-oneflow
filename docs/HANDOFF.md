# HANDOFF - OneFlow API e fechamento contábil

Registro do que se sabe sobre o problema e sobre a API do OneFlow. Atualizado em 06/12/2026.
Legenda: **[verificado]** = visto em chamada real à API; **[swagger]** = só consta na documentação, não foi testado;
**[observado]** = conclusão tirada de dados reais de uma empresa, sem confirmação em outras.

## 1. O problema

- Escritório: Travassos Lira Assessoria Contábil. Clientes MEI/Simples Nacional, profissionais liberais. O escritório tem 24 empresas cadastradas no OneFlow (contábil, fiscal e folha).
- Todo mês, no **fim do mês**, o Henrique lança **manualmente** os pagamentos de cada cliente, importando uma planilha do OneFlow (`templates/OneFlow_Lancamento_Contabil.xlsx`).
- Segundo o Henrique, esses clientes **esvaziam a conta da empresa todo mês**; por isso o lançamento é feito no fim do mês, e a intenção é deixar a conta **Banco** apenas com os valores de impostos a pagar, ou até zerada.
- O OneFlow **gera sozinho** o lançamento *Adiantamentos Diversos × Dividendos a Pagar* a partir do resultado do mês.
- Lançamentos **feitos à mão** (segundo o Henrique): o pagamento da maioria das despesas, inclusive dividendos. A **despesa administrativa** é sempre um lançamento manual.
- Objetivo em avaliação: usar a API para ler os dados do mês (balancete, fiscal, folha) e montar esses lançamentos e, se a API permitir, lançá-los, restando ao Henrique apenas conferir. Nada disso está decidido; a primeira etapa foi descobrir o que a API oferece e se funciona na prática.

### 1.1 Exemplo de lançamentos mensais (planilha de um cliente)

Layout da planilha de importação: data | conta devedora | conta credora | histórico | valor | centros de custo (opcionais, até 10 por partida).
As contas aceitam classificação, código reduzido ou CNPJ (cliente/fornecedor). Limites da planilha: histórico de 1 a 60 caracteres, conta de 1 a 20 caracteres.

Cada linha tem 1 débito e 1 crédito, todas com data de 30/06/2026 e crédito na conta `1006` (Banco):

| Conta devedora | Histórico |
|---|---|
| `5.1.01.006.001.003` (Assessoria Técnica/Administrativa) | Pagamento Despesa Administrativa |
| `2.1.06.001.001` (Dividendos a Pagar) | Pagamento de Dividendos |
| `2.1.05.001.002` (Simples a Recolher) | Pagamento Simples Nacional ref. 06/2026 |
| `2.1.05.001.014` (Inss Retido a Recolher) | Pagamento Inss Retido a Recolher ref. 06/2026 |
| `2.1.05.003.006` (Pró Labore a Pagar) | Pagamento Pró-Labore ref. 06/2026 |

## 2. Autenticação [verificado]

Documentação oficial: <https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow>

Três camadas de JWT; **cada empresa tem o seu próprio token**.

1. **Usuário de integração**: token com validade de 24h (+ refresh token). Renovação: `POST https://app.omie.com.br/api/portal/users/refresh-token/` com `{"token": "<antigo>", "refresh_token": "<refresh>"}`.
2. **Escritório**: `GET https://app.omie.com.br/api/portal/apps/` (Bearer do usuário) retorna os apps; o de `app_type == "ONEFLOW"` tem um `app_hash`. `GET https://app.omie.com.br/api/portal/apps/{app_hash}/token/` devolve o token do escritório, usado em `/oneflow/escritorio/...`.
3. **Empresa**: `GET /oneflow/escritorio/empresas/listar?pagina=N` (Bearer do escritório) lista as empresas com `apphash`, `cnpj` e `razao`. `GET https://app.omie.com.br/api/portal/apps/{apphash_da_empresa}/token/` (Bearer do usuário) devolve o token da empresa, usado em `/oneflow/empresa/...`.

Pontos observados:

- Header: `Authorization: Bearer <token>`.
- Na listagem de empresas a chave é `apphash` (sem underscore); a doc oficial chama de `app_hash`. A listagem começa em `pagina=1` e traz `totalEmpresas` e `totalPaginas`.
- Os endpoints `/oneflow/empresa/...` não recebem CNPJ: a empresa é definida só pelo token.
- A doc oficial informa a validade apenas do token do usuário (24h). A validade dos tokens de escritório e empresa **não é informada** e não foi medida.
- A doc cita 403 ao gerar token de app/empresa quando o usuário não tem acesso (orienta contatar o suporte).
- A doc descreve uma renovação de token de app/empresa por `GET .../apps/{hash}/refresh-token` com body (exemplo inconsistente com o do usuário, que é POST). Não testado.

## 3. Formato das respostas [verificado]

Respostas vêm como `{"code": "200", "result": {...}, "_req_uuid": "..."}`; a listagem de empresas vem dentro de uma lista: `[{"code","result","_req_uuid"}]`.
O swagger documenta apenas respostas 201/401, **sem schema de corpo**: os formatos abaixo foram obtidos de respostas reais.
Competência é `AAAAMM`. Datas nos corpos dos POSTs de lançamento são `DD/MM/AAAA`.

## 4. Endpoints testados (todos GET, HTTP 200)

### `empresas/listar` - `GET /oneflow/escritorio/empresas/listar?pagina=`
`result.empresas[{apphash, cnpj, razao}]`, `totalEmpresas`, `totalPaginas`.

### `geral/dadosbasicos` - `GET /oneflow/empresa/geral/dadosbasicos`
Razão social, fantasia, CNPJ, CNAE, regime tributário (texto, ex. "Simples Nacional"), tipo de atividade, endereço, contatos, datas e
`modulos[{modulo, status, competenciaInicial, competenciaFinal}]` (Contábil, Fiscal, Folha).

### `moduloprocessostatus` - `GET /oneflow/empresa/moduloprocessostatus?competencia=&modulo=FIS|CTL|FPG`
- **FIS**: `result.apuracoes[{codigoImposto, status, statusData, statusHora, usuario}]` (ex.: SIMPLES, ST; status `"Fechada"`).
- **CTL**: `result.status` (`"Fechada"`).
- **FPG**: `result.status`, `statusData`, `statusHora`, `usuario` (apareceu `"Integração"` como usuário do fechamento).

### `balancete` - `GET /oneflow/empresa/contabil/balancete?competenciaInicial=&competenciaFinal=&zeramento=S|N`
`result.balancete[]` e `result.idPlanoContas`. Por conta: `classificacao`, `codigoReduzido`, `descricaoConta`, `saldoInicial` + `saldoInicialDC`,
`debito`, `credito`, `saldoFinal` + `saldoFinalDC` (D/C). Valores são números; o sinal vem no campo `DC`.
Retorna todos os níveis (sintéticas e analíticas) e **não tem indicador de conta analítica**.
Com `zeramento=N` foram retornadas 41 contas para a empresa testada; o comportamento com `zeramento=S` não foi testado.

### `planocontas/contas` - `GET /oneflow/empresa/contabil/planocontas/contas?pagina=`
Retorna 50 contas por página (`pagina`, `registros`, `totalDePaginas`, `totalDeRegistros`): 768 registros em 16 páginas no plano padrão.
Campos: `classificacao`, `codigoReduzido`, `descricao`, `tipoConta` (`A` analítica / `T` sintética), `operacao` (D/C), `natureza`, `idConta`, `idModelo`, `nomeModelo`, `estrangeiro`, `usadoPorParticipante`.
Foi vista 1 classificação repetida (`1.1.01.003.001`, Banco): 768 registros, 767 classificações únicas.
O swagger também aceita `id` (obrigatório quando `pagina` não é informada); não testado.

### `folha/recibos/totais` - `GET /oneflow/empresa/folha/recibos/totais?competencia=&tipoFolha=`
Testado com `tipoFolha=1` (mensal). `result.recibos[]` com `cpf`, `nome`, `matricula`, `tipoRecibo` (ex.: "Pró-laborista"), `dataPagamento`,
`totalProventos`, `totalDescontos`, `totalLiquido`, `totalInformativos`, `INSSSegurado`, `valorIRPF`, `valorFGTS`, bases (`baseINSS`, `baseINSSPatronal`, `baseIRPF`, `baseFGTS`), `multiploVinculo`;
mais `status` ("Fechado"), `tipoFolha` ("Mensal") e `valorTotal`.

### `fiscal/apuracao/listar` - `GET /oneflow/empresa/fiscal/apuracao/listar?competencia=`
`result.APURACOES[]` com `CODIGO` (SIMPLES, ST), `DESCRICAO`, `STATUS` (`F`), `TOTAL_APURADO`.
Para o Simples também vêm campos `SN_*` (fator R, receita bruta do mês e dos últimos 12 meses por mercado interno/externo, folha, ICMS/ISS fixo).

### `fiscal/documentos/totais` - `GET /oneflow/empresa/fiscal/documentos/totais?competencia=`
`result.totais[{competencia, modelo, quantidade, situacao, tipoEmissao, tipoMovimento, valorTotal}]`.

### `contabil/razao` - `GET /oneflow/empresa/contabil/razao?conta=&competenciaInicial=&competenciaFinal=`
HTTP 200 com `result.lancamentos: []` para o Banco, tanto com `conta=1006` (código reduzido) quanto com `conta=1.1.01.003.001` (classificação),
na mesma competência em que o balancete mostra débitos e créditos nessa conta. **Causa não identificada.**
Foi adicionada ao teste a chamada do razão para todas as contas analíticas com movimento, mas o resultado ainda não foi analisado.

## 5. Endpoints do swagger não testados [swagger]

**OneFlow (gerais)**: `empresa/obrigacoes/geral` (lista obrigações disponíveis), `empresa/obrigacoes/listar`, `empresa/obrigacoes/incluir`, `empresa/obrigacoes/anexos` (guias/declarações por competência e código), `escritorio/empresas/detalhes`, `escritorio/empresas/criar`, `escritorio/empresas/modulos`, `escritorio/empresas/usuarios/{listar,incluir}`, `escritorio/integracoes/logs/listar`, `empresa/geral/quadrosocietario`, `empresa/geral/onboarding`, `empresa/finalizar` (PROCESSAR/FECHAR módulo FIS/CTL/FPG), `empresa/cards/gerar`, `empresa/cards/alterarstatus`.

**Contábil**: `lancamentos/gerarlancamento`, `lancamentos/excluirlancamento`, `lancamentos/gerartransacao`, `lancamentos/excluirtransacao`, `lancamentos/gerarpadrao`, `lancamentos/excluirpadrao`, `contabil/onboarding`.

**Fiscal**: `documentos/{listar,porsocio,quantidade,remover,alterarstatus}`, `apuracao/resumo` (por imposto), `simplesnacional/aliquotas`, `nfse/{nacional,prefeitura,layoutoneflow}`, `fiscal/onboarding`.

**Folha**: `variaveis/incluir`, `trabalhador/{dadosbasicos,eventos,status,cadastrarsemvinculo}`, `trabalhador/multiplovinculo/{listar,incluir,alterarordemcalc,alterarcompfinal}`, `rubrica/dadosbasicos`, `statusfolha`, `datas`, `fatorr`, `localtrabalho`, `beneficio`, `categoria`, `sindicato`, `jornada`, `cargo`, `instituicaoensino`, `trabalhador`, `dependente`, `contrato`, `ocorrencia`, `esocial/configurar`, `folha/onboarding`.

### 5.1 Contrato de escrita do lançamento contábil [swagger]

`POST /oneflow/empresa/contabil/lancamentos/gerarlancamento`
- Obrigatórios: `data` (DD/MM/AAAA), `valor` (total), `partidas[]`; `documento` opcional.
- Partida: obrigatórios `valor`, `d_c` (`D`/`C`), `historico`; conta por `codigoReduzido` **ou** `classificacao`; opcionais `codigoHp` (histórico padrão), `cnpjCli`, `cnpjForn`, `razaoSocial`, `rateios[]` (centro de custo por `idCentroCusto` ou `CodCentroCusto` + `percentual` ou `valor`).
- `excluirlancamento`, `excluirtransacao` e `excluirpadrao` recebem `{"id": <inteiro>}`.
- `gerartransacao` e `gerarpadrao` exigem `codigoLancamento`; o swagger não oferece endpoint para listar esses códigos.
- Não há endpoint de edição de lançamento nem de listagem de lançamentos (além do `razao`).
- O swagger só documenta resposta 201/401 para esses POSTs: **não se sabe** se a resposta devolve o `id` do lançamento criado, nem o formato de erro (400/422).

## 6. Dados de uma empresa de teste (competência 06/2026) [observado]

Empresa de serviços no Simples Nacional, módulos Contábil, Fiscal e Folha habilitados desde 01/2026. Em 06/2026: fiscal (SIMPLES, ST), folha e contábil constavam como `Fechada`/`Fechado`.

Dados da API:
- Fiscal: 3 NFS-e nacionais emitidas (prestadas), valor total 4.460,00. Apuração do Simples: `TOTAL_APURADO` 267,61.
- Folha mensal: 1 recibo de pró-labore, proventos 1.621,00, INSS do segurado 178,31, IRPF 0, líquido 1.442,69.

Balancete de 06/2026 (contas analíticas com movimento):

| Conta | Saldo inicial | Débito | Crédito | Saldo final |
|---|---|---|---|---|
| 1006 Banco (`1.1.01.003.001`) | 2.101,39 D | 4.460,00 | 3.990,00 | 2.571,39 D |
| 1023 Clientes Nacionais | 0 | 4.460,00 | 4.460,00 | 0 |
| 1033 Adiantamentos Diversos | 5.002,17 D | 2.571,39 | 0 | 7.573,56 D |
| 2020 Simples a Recolher | 0 | 267,61 | 267,61 | 0 |
| 2032 Inss Retido a Recolher | 0 | 178,31 | 178,31 | 0 |
| 2039 Pró Labore a Pagar | 0 | 1.442,69 | 1.442,69 | 0 |
| 2048 Dividendos a Pagar | 2.101,39 C | 2.101,39 | 2.571,39 | 2.571,39 C |
| 3053 Serviços Prestados a Terceiros | 12.280,00 C | 0 | 4.460,00 | 16.740,00 C |
| 3056 (-) Simples Nacional | 793,83 D | 267,61 | 0 | 1.061,44 D |
| 5012 Pró Labore | 6.484,00 D | 1.621,00 | 0 | 8.105,00 D |

Coincidências numéricas observadas **nesta empresa e neste mês**:
- Créditos no Banco (3.990,00) = 267,61 + 178,31 + 1.442,69 + 2.101,39. Os quatro valores coincidem, respectivamente, com o `TOTAL_APURADO` do Simples, o `INSSSegurado`, o `totalLiquido` do pró-labore e o saldo inicial de Dividendos a Pagar.
- Débitos no Banco (4.460,00) = valor total das NFS-e do mês.
- Débito em Adiantamentos Diversos e crédito em Dividendos a Pagar (2.571,39) = 4.460,00 − 267,61 − 1.621,00 (faturamento − Simples − proventos do pró-labore).
- Saldo final do Banco (2.571,39) = saldo final de Dividendos a Pagar.
- Despesa de pró-labore (5012): 1.621,00 = INSS 178,31 + líquido 1.442,69.

Não foi verificado se essas relações valem para outras empresas ou meses. Não foi verificado qual lançamento originou cada valor (manual ou automático), exceto o que o Henrique informou na seção 1.

## 7. Plano de contas padrão OneFlow: contas usadas no exemplo

| Classificação | Reduzido | Descrição |
|---|---|---|
| `1.1.01.003.001` | 1006 | Banco |
| `1.1.02.007.001` | 1033 | Adiantamentos Diversos |
| `2.1.05.001.002` | 2020 | Simples a Recolher |
| `2.1.05.001.010` | 2028 | Irrf Retido a Recolher |
| `2.1.05.001.014` | 2032 | Inss Retido a Recolher |
| `2.1.05.003.006` | 2039 | Pró Labore a Pagar |
| `2.1.06.001.001` | 2048 | Dividendos a Pagar |
| `5.1.01.001.001.008` | 5012 | Pró Labore (despesa) |
| `5.1.01.006.001.003` | 5076 | Assessoria Técnica/ Administrativa |

## 8. Lacunas conhecidas

- Resposta e comportamento de **todos os POSTs**, inclusive `gerarlancamento` (se devolve `id`, formato de erros, validações).
- Comportamento ao lançar em competência com o módulo contábil fechado.
- Por que o `razao` veio vazio com movimento no balancete.
- Validade dos tokens de escritório e de empresa.
- Se a planilha `.xlsx` gerada pelo `propor.py` é aceita na importação do OneFlow (o template passa pelo openpyxl, que descarta uma extensão de validação de dados do arquivo).
- Origem do valor da despesa administrativa: não foi encontrado nada na API que a explique.
- Tratamento de IRRF de pró-labore (`valorIRPF` > 0) e de apurações diferentes de SIMPLES com valor: sem informação.

## 9. Registro dos testes

**30/11/2026**
- Listagem de empresas: 24 empresas retornadas (a primeira tentativa mostrou 0 por leitura do campo errado, `app_hash` em vez de `apphash`; corrigido).
- Chamadas à empresa de teste, competência 202606: `dadosbasicos`, `moduloprocessostatus` (FIS, CTL, FPG), `balancete`, `planocontas/contas` (16 páginas), `razao`, `folha/recibos/totais`, `fiscal/apuracao/listar`, `fiscal/documentos/totais`: todas HTTP 200.
- `razao` para o Banco (código reduzido e classificação): HTTP 200, lista vazia.
- Nenhum POST foi executado. Nada foi escrito no OneFlow.

## 10. Referências

- Swagger: <https://app.swaggerhub.com/apis-docs/oneflowoficial/integracoes/2.2.0> (v2.2.0, suporte@oneflow.com.br)
- Autenticação: <https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow>
- Repositório: <https://github.com/hermes08101988/automacao-contabilidade-oneflow>
