#!/usr/bin/env python3
"""Fase 0 - sonda SOMENTE LEITURA da API do OneFlow.

Chama alguns GETs para uma competencia e salva a resposta bruta em
out/<timestamp>/<nome>.json, para vermos os schemas reais (o swagger nao
documenta o corpo das respostas).

Uso:
    python probe.py 202606
    python probe.py 202606 --conta 1006      # conta p/ o razao (cod. reduzido ou classificacao)
    python probe.py 202606 --tipo-folha 1

Nenhum POST e feito. Nada e escrito no OneFlow.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_URL = "https://rest.oneflow.com.br/api"


class Client:
    def __init__(self, token: str):
        self.token = token.strip()
        self.session = requests.Session()
        self.use_bearer = None  # descobre no primeiro 401

    def _header(self, bearer: bool) -> dict:
        value = f"Bearer {self.token}" if bearer else self.token
        return {"Authorization": value, "Accept": "application/json"}

    def get(self, path: str, params: dict | None = None) -> requests.Response:
        url = BASE_URL + path
        if self.use_bearer is None:
            # tenta o token "cru" e, se der 401, tenta com prefixo Bearer
            r = self.session.get(url, params=params, headers=self._header(False), timeout=60)
            if r.status_code == 401:
                r2 = self.session.get(url, params=params, headers=self._header(True), timeout=60)
                if r2.status_code != 401:
                    self.use_bearer = True
                    return r2
            else:
                self.use_bearer = False
            return r
        return self.session.get(url, params=params, headers=self._header(self.use_bearer), timeout=60)


def build_calls(comp: str, conta: str, tipo_folha: str) -> list[tuple[str, str, dict]]:
    return [
        ("empresa_dadosbasicos", "/oneflow/empresa/geral/dadosbasicos", {}),
        ("status_FIS", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "FIS"}),
        ("status_CTL", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "CTL"}),
        ("status_FPG", "/oneflow/empresa/moduloprocessostatus", {"competencia": comp, "modulo": "FPG"}),
        ("balancete", "/oneflow/empresa/contabil/balancete",
         {"competenciaInicial": comp, "competenciaFinal": comp, "zeramento": "N"}),
        ("planocontas_p1", "/oneflow/empresa/contabil/planocontas/contas", {"pagina": 1}),
        ("razao", "/oneflow/empresa/contabil/razao",
         {"conta": conta, "competenciaInicial": comp, "competenciaFinal": comp}),
        ("folha_recibos_totais", "/oneflow/empresa/folha/recibos/totais",
         {"competencia": comp, "tipoFolha": tipo_folha}),
        ("fiscal_apuracao_listar", "/oneflow/empresa/fiscal/apuracao/listar", {"competencia": comp}),
        ("fiscal_documentos_totais", "/oneflow/empresa/fiscal/documentos/totais", {"competencia": comp}),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("competencia", help="AAAAMM, ex.: 202606")
    ap.add_argument("--conta", default="1006", help="conta p/ o razao (padrao: 1006 = banco no exemplo)")
    ap.add_argument("--tipo-folha", default="1", help="tipo de folha p/ recibos/totais (padrao: 1 = mensal)")
    args = ap.parse_args()

    load_dotenv()
    token = os.getenv("ONEFLOW_TOKEN")
    if not token:
        print("ERRO: defina ONEFLOW_TOKEN no arquivo .env (veja .env.example)", file=sys.stderr)
        return 1

    out_dir = Path("out") / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    client = Client(token)
    print(f"Competencia {args.competencia} -> salvando em {out_dir}/\n")
    for name, path, params in build_calls(args.competencia, args.conta, args.tipo_folha):
        try:
            r = client.get(path, params)
            try:
                body = r.json()
            except ValueError:
                body = r.text
            record = {"url": r.url, "status": r.status_code, "body": body}
            info = f"HTTP {r.status_code}, {len(r.content)} bytes"
        except requests.RequestException as e:
            record = {"url": BASE_URL + path, "status": None, "error": str(e)}
            info = f"ERRO de rede: {e}"
        (out_dir / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {name:28s} {info}")

    scheme = {True: "Bearer <token>", False: "<token> puro", None: "indefinido"}[client.use_bearer]
    print(f"\nAuthorization que funcionou: {scheme}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
