#!/usr/bin/env python3
"""Fase 1 - propõe os lançamentos de PAGAMENTO do fim do mês. 100% offline e somente leitura.

Lê a pasta gerada pelo probe.py (out/<timestamp>/) e gera, em propostas/, um .csv e um .xlsx no
layout da planilha de importação do OneFlow (data | conta devedora | conta credora | histórico | valor).

    python propor.py out/20261130_171314 202606
    python propor.py out/20261130_171314 202606 --despesa-adm 150
    python propor.py out/20261130_171314 202606 --dividendos zerar-banco

Regras (confirmar a cada empresa; hoje validadas só em 1 empresa/mês):
  Simples Nacional      = fiscal/apuracao  TOTAL_APURADO do SIMPLES
  INSS retido           = soma de INSSSegurado dos recibos da folha mensal
  Pró-labore            = soma de totalLiquido dos recibos da folha mensal
  Dividendos            = saldo-anterior: saldo inicial de "Dividendos a Pagar" (padrão)
                          zerar-banco:    tudo que sobra no Banco depois dos demais pagamentos
  Despesa administrativa = informada à mão (--despesa-adm, pode repetir)
Todos creditam a conta Banco, com data no último dia da competência.
"""
import argparse
import calendar
import csv
import json
import sys
from datetime import date
from pathlib import Path

# ---- contas (plano padrão OneFlow, por classificação) ----
BANCO = "1.1.01.003.001"
SIMPLES = "2.1.05.001.002"      # Simples a Recolher
INSS = "2.1.05.001.014"         # Inss Retido a Recolher
PROLABORE = "2.1.05.003.006"    # Pró Labore a Pagar
DIVIDENDOS = "2.1.06.001.001"   # Dividendos a Pagar
DESPESA_ADM = "5.1.01.006.001.003"  # Assessoria Técnica/ Administrativa


def load(d: Path, name: str):
    f = d / f"{name}.json"
    if not f.exists():
        sys.exit(f"ERRO: {f} não existe (rode o probe.py antes)")
    return json.loads(f.read_text(encoding="utf-8"))["body"]["result"]


def r2(x) -> float:
    return round(float(x) + 1e-9, 2)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pasta", help="pasta de saída do probe.py")
    ap.add_argument("competencia", help="AAAAMM")
    ap.add_argument("--dividendos", choices=["saldo-anterior", "zerar-banco"], default="saldo-anterior")
    ap.add_argument("--despesa-adm", type=float, action="append", default=[], help="valor; pode repetir")
    args = ap.parse_args()

    d = Path(args.pasta)
    ano, mes = int(args.competencia[:4]), int(args.competencia[4:])
    data = date(ano, mes, calendar.monthrange(ano, mes)[1])
    ref = f"{mes:02d}/{ano}"
    alertas: list[str] = []

    bal = {r["classificacao"]: r for r in load(d, "balancete")["balancete"]}
    for c in (BANCO, SIMPLES, INSS, PROLABORE, DIVIDENDOS):
        if c not in bal:
            sys.exit(f"ERRO: conta {c} não está no balancete")
    banco = bal[BANCO]

    # --- status dos módulos ---
    if load(d, "status_CTL").get("status") == "Fechada":
        alertas.append("Contábil FECHADO na competência: não dá para lançar sem reabrir.")
    if load(d, "status_FPG").get("status") != "Fechada":
        alertas.append("Folha NÃO está fechada: os valores podem mudar.")
    if any(a.get("status") != "Fechada" for a in load(d, "status_FIS").get("apuracoes", [])):
        alertas.append("Há apuração fiscal NÃO fechada: os valores podem mudar.")

    # --- fonte dos valores ---
    simples = 0.0
    for a in load(d, "fiscal_apuracao_listar")["APURACOES"]:
        if a["CODIGO"] == "SIMPLES":
            simples = a["TOTAL_APURADO"]
        elif a.get("TOTAL_APURADO"):
            alertas.append(f"Apuração {a['CODIGO']} com valor {a['TOTAL_APURADO']} ignorada (sem regra).")
    fol = load(d, "folha_recibos_totais")
    inss = prolabore = irrf = 0.0
    for rc in fol.get("recibos", []):
        if "pró" in rc.get("tipoRecibo", "").lower() or "pro" in rc.get("tipoRecibo", "").lower():
            inss += rc.get("INSSSegurado", 0)
            prolabore += rc.get("totalLiquido", 0)
            irrf += rc.get("valorIRPF", 0)
        else:
            alertas.append(f"Recibo '{rc.get('tipoRecibo')}' de {rc.get('nome')} ignorado (só pró-labore tem regra).")
    if irrf:
        alertas.append(f"IRRF de pró-labore {r2(irrf)} NÃO proposto (conta/regra a definir).")

    props = []  # (conta_devedora, historico, valor)
    props.append((SIMPLES, f"Pagamento Simples Nacional ref. {ref}", r2(simples)))
    props.append((INSS, f"Pagamento Inss Retido a Recolher ref. {ref}", r2(inss)))
    props.append((PROLABORE, f"Pagamento Pró-Labore ref. {ref}", r2(prolabore)))
    for v in args.despesa_adm:
        props.append((DESPESA_ADM, "Pagamento Despesa Administrativa", r2(v)))

    # --- dividendos ---
    if args.dividendos == "saldo-anterior":
        saldo = bal[DIVIDENDOS]
        div = saldo["saldoInicial"] if saldo["saldoInicialDC"] == "C" else 0
    else:
        disp = banco["saldoFinal"] if banco["saldoFinalDC"] == "D" else -banco["saldoFinal"]
        div = disp - sum(v for _, _, v in props)
    if div > 0:
        props.append((DIVIDENDOS, "Pagamento de Dividendos", r2(div)))
    else:
        alertas.append(f"Dividendos: valor calculado {r2(div)} (não proposto).")

    props = [p for p in props if p[2] > 0]

    # --- alerta de possível duplicidade: já existe débito na conta de passivo? ---
    for conta, hist, v in props:
        if conta in (SIMPLES, INSS, PROLABORE, DIVIDENDOS) and bal[conta]["debito"] > 0:
            alertas.append(f"{bal[conta]['descricaoConta']}: já há DÉBITO de {bal[conta]['debito']} no balancete "
                           f"(pode já estar lançado) -> proposta {v}.")
    total = sum(v for _, _, v in props)
    banco_antes = banco["saldoFinal"] if banco["saldoFinalDC"] == "D" else -banco["saldoFinal"]
    if total > banco_antes + 0.005:
        alertas.append(f"Total proposto {r2(total)} maior que o saldo final do Banco {r2(banco_antes)} (banco ficaria negativo).")

    banco_red = banco["codigoReduzido"]
    linhas = [(data, c, banco_red, h[:60], v) for c, h, v in props]

    # --- saída ---
    out = Path("propostas"); out.mkdir(exist_ok=True)
    base = out / f"{d.name}_{args.competencia}"
    with open(base.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "conta_devedora", "conta_credora", "historico", "valor"])
        for dt, c, cr, h, v in linhas:
            w.writerow([dt.strftime("%d/%m/%Y"), c, cr, h, f"{v:.2f}".replace(".", ",")])
    tpl = Path(__file__).parent / "templates" / "OneFlow_Lancamento_Contabil.xlsx"
    if tpl.exists():
        import warnings
        import openpyxl
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(tpl)
        ws = wb["OneFlow_Lancamento_Contabil"]
        for i, (dt, c, cr, h, v) in enumerate(linhas):
            row = 7 + i
            ws[f"B{row}"], ws[f"C{row}"], ws[f"D{row}"], ws[f"E{row}"], ws[f"F{row}"] = dt, c, cr, h, v
            ws[f"B{row}"].number_format = "dd/mm/yyyy"
        wb.save(base.with_suffix(".xlsx"))

    print(f"Competência {ref} | dividendos: {args.dividendos}\n")
    print(f"{'DATA':10s} {'DEVEDORA':20s} {'CREDORA':8s} {'VALOR':>10s}  HISTÓRICO")
    for dt, c, cr, h, v in linhas:
        print(f"{dt.strftime('%d/%m/%Y')} {c:20s} {cr:8s} {v:10.2f}  {h}")
    print(f"{'':41s}{total:10.2f}  TOTAL")
    if alertas:
        print("\nALERTAS:")
        for a in alertas:
            print("  !", a)
    print(f"\nArquivos: {base}.csv" + (f" e {base}.xlsx" if tpl.exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
