#!/usr/bin/env python3
"""Fase 0 - sonda SOMENTE LEITURA da API do OneFlow.

Passo 1 - descobrir o hash/CNPJ das empresas do escritório:
    python probe.py --listar-empresas

Passo 2 - sondar uma empresa numa competência (salva o JSON bruto em out/<timestamp>/):
    python probe.py 202606 --cnpj 00000000000000
    python probe.py 202606 --cnpj 00000000000000 --conta 1006 --tipo-folha 1
    python probe.py 202606 --apphash joao-6g0j7e11        # direto pelo hash, sem listar empresas

Nenhum POST de negócio é feito (o único POST é o refresh do token). Nada é escrito no OneFlow.
Tokens nunca são impressos nem salvos em out/. Veja oneflow_auth.py para o fluxo de autenticação.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from oneflow_auth import AuthError, OneFlowAuth, body_of, digits, mask

import requests


def new_out_dir() -> Path:
    d = Path("out") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    return d


def listar_empresas(auth: OneFlowAuth) -> int:
    companies = auth.list_companies()
    out = new_out_dir()
    (out / "_empresas_listar.json").write_text(
        json.dumps(mask(auth.last_raw_pages), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(companies)} empresa(s) (resposta bruta em {out}/_empresas_listar.json)\n")
    print(f"{'CNPJ':16s} {'APP_HASH':40s} RAZAO")
    for c in companies:
        print(f"{c['cnpj']:16s} {c['app_hash']:40s} {c['nome']}")
    return 0


def build_calls(comp: str, conta: str, conta_classif: str, tipo_folha: str) -> list[tuple[str, str, dict]]:
    return [
        ("empresa_dadosbasicos", "/oneflow/empresa/geral/dadosbasicos", {}),
        ("status_FIS", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "FIS"}),
        ("status_CTL", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "CTL"}),
        ("status_FPG", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "FPG"}),
        ("balancete", "/oneflow/empresa/contabil/balancete",
         {"competenciaInicial": comp, "competenciaFinal": comp, "zeramento": "N"}),
        ("razao", "/oneflow/empresa/contabil/razao",
         {"conta": conta, "competenciaInicial": comp, "competenciaFinal": comp}),
        ("razao_classif", "/oneflow/empresa/contabil/razao",
         {"conta": conta_classif, "competenciaInicial": comp, "competenciaFinal": comp}),
        ("folha_recibos_totais", "/oneflow/empresa/folha/recibos/totais",
         {"competencia": comp, "tipoFolha": tipo_folha}),
        ("fiscal_apuracao_listar", "/oneflow/empresa/fiscal/apuracao/listar", {"competencia": comp}),
        ("fiscal_documentos_totais", "/oneflow/empresa/fiscal/documentos/totais", {"competencia": comp}),
    ]


def plano_completo(auth: OneFlowAuth, cnpj: str) -> tuple[list, str]:
    """Baixa todas as páginas do plano de contas (50 por página)."""
    contas, info = [], ""
    for pagina in range(1, 100):
        r = auth.company_get(cnpj, "/oneflow/empresa/contabil/planocontas/contas", {"pagina": pagina})
        if r.status_code != 200:
            return contas, f"HTTP {r.status_code} na página {pagina}"
        res = body_of(r).get("result", {})
        contas += res.get("planoContas", [])
        if pagina >= int(res.get("totalDePaginas", 1)):
            break
    return contas, f"{len(contas)} contas"


def razao_movimentadas(auth: OneFlowAuth, cnpj: str, comp: str, out: Path):
    """O razão veio vazio p/ o banco; testa todas as contas analíticas com movimento no balancete."""
    try:
        rows = json.loads((out / "balancete.json").read_text(encoding="utf-8"))["body"]["result"]["balancete"]
    except Exception:
        return
    cls = [r["classificacao"] for r in rows]
    folhas = [r for r in rows if (r["debito"] or r["credito"])
              and not any(o.startswith(r["classificacao"] + ".") for o in cls)]
    for r in folhas:
        resp = auth.company_get(cnpj, "/oneflow/empresa/contabil/razao",
                                {"conta": r["classificacao"], "competenciaInicial": comp, "competenciaFinal": comp})
        body = body_of(resp)
        n = len(body.get("result", {}).get("lancamentos", [])) if isinstance(body, dict) else "?"
        (out / f"razao_{r['codigoReduzido']}.json").write_text(
            json.dumps({"url": resp.url, "status": resp.status_code, "body": body}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"  razao_{r['codigoReduzido']:<22s} HTTP {resp.status_code}, {n} lançamentos  ({r['descricaoConta']})")


def sondar(auth: OneFlowAuth, cnpj: str, comp: str, conta: str, conta_classif: str, tipo_folha: str) -> int:
    out = new_out_dir()
    print(f"Empresa {cnpj} | competência {comp} -> {out}/\n")
    for name, path, params in build_calls(comp, conta, conta_classif, tipo_folha):
        try:
            r = auth.company_get(cnpj, path, params)
            record = {"url": r.url, "status": r.status_code, "body": mask(body_of(r))}
            info = f"HTTP {r.status_code}, {len(r.content)} bytes"
        except requests.RequestException as e:
            record = {"url": path, "status": None, "error": str(e)}
            info = f"ERRO de rede: {e}"
        (out / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {name:28s} {info}")
    razao_movimentadas(auth, cnpj, comp, out)
    contas, info = plano_completo(auth, cnpj)
    (out / "planocontas.json").write_text(json.dumps(contas, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  {'planocontas (todas as págs)':28s} {info}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("competencia", nargs="?", help="AAAAMM, ex.: 202606")
    ap.add_argument("--listar-empresas", action="store_true", help="lista CNPJ/app_hash das empresas e sai")
    ap.add_argument("--cnpj", help="CNPJ da empresa (com ou sem máscara)")
    ap.add_argument("--apphash", help="app_hash da empresa (alternativa ao --cnpj)")
    ap.add_argument("--conta", default="1006", help="conta p/ o razão (padrão: 1006 = banco no exemplo)")
    ap.add_argument("--conta-classif", default="1.1.01.003.001",
                    help="mesma conta do razão, pela classificação (padrão: banco do plano OneFlow)")
    ap.add_argument("--tipo-folha", default="1", help="tipo de folha p/ recibos/totais (padrão: 1 = mensal)")
    args = ap.parse_args()

    if not args.listar_empresas and not (args.competencia and (args.cnpj or args.apphash)):
        ap.error("informe --listar-empresas, ou então COMPETENCIA e (--cnpj ou --apphash)")

    load_dotenv()
    try:
        auth = OneFlowAuth()
        if args.listar_empresas:
            return listar_empresas(auth)
        key = digits(args.cnpj) if args.cnpj else "hash"
        if args.apphash:
            auth.register_hash(key, args.apphash)
        return sondar(auth, key, args.competencia, args.conta, args.conta_classif, args.tipo_folha)
    except AuthError as e:
        print(f"ERRO de autenticação: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
