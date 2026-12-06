# automacao-contabilidade-oneflow

Testes com a API oficial do OneFlow (swagger v2.2.0, `https://rest.oneflow.com.br/api`) para automatizar
parte do fechamento contábil da Travassos Lira Assessoria Contábil.

## O problema

Todo mês, para cada cliente do Simples Nacional, os lançamentos contábeis de pagamento (impostos, pró-labore,
dividendos e despesas) são feitos à mão numa planilha de importação do OneFlow. A ideia em avaliação é usar a
API para ler os dados do mês (balancete, fiscal, folha) e montar esses lançamentos, e, se a API permitir,
lançá-los diretamente, ficando só a conferência.

Detalhes do problema, o que se sabe da API e os resultados dos testes: [`docs/HANDOFF.md`](docs/HANDOFF.md).

## Conteúdo do repositório

- `oneflow_auth.py`, `probe.py`: autenticação e chamadas de leitura usadas nos testes.
- `propor.py`: rascunho que monta pagamentos a partir dos JSONs salvos pelo `probe.py`.
- `templates/OneFlow_Lancamento_Contabil.xlsx`: planilha de importação do OneFlow, sem dados.
- `docs/HANDOFF.md`: documentação do problema, da API e dos testes.
