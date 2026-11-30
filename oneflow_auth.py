"""Autenticação em camadas do OneFlow (JWT).

Doc: https://ajuda.omie.com.br/pt-BR/articles/9113296-autenticacao-para-utilizacao-de-apis-do-oneflow

    usuário de integração  --(GET apps/)-->  app OneFlow (escritório)  -->  empresa (app_hash)
    token do usuário (24h)                  token do escritório            token da empresa

- Token do usuário: vem do .env (ONEFLOW_TOKEN + ONEFLOW_REFRESH_TOKEN) e é renovado via
  POST /api/portal/users/refresh-token/ quando expira.
- Token do escritório: usado em /oneflow/escritorio/... (lista de empresas e seus app_hash).
- Token da empresa: usado em /oneflow/empresa/... (balancete, lançamentos, etc.).

Os formatos exatos das respostas dos endpoints de token NÃO estão na doc, então a extração
é defensiva (procura pelas chaves por nome). Tokens nunca são impressos nem salvos em out/.
Tokens renovados ficam em .tokens.json (gitignored).
"""
import base64
import json
import os
import re
import time
from pathlib import Path

import requests

PORTAL = "https://app.omie.com.br/api/portal"
REST = "https://rest.oneflow.com.br/api"
CACHE = Path(".tokens.json")
TIMEOUT = 60


class AuthError(Exception):
    pass


# ---------- helpers ----------
def jwt_exp(token: str) -> float | None:
    """Retorna o 'exp' do JWT (epoch) ou None se não for um JWT legível."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except Exception:
        return None


def is_expired(token: str, margin: int = 300) -> bool:
    exp = jwt_exp(token)
    return exp is not None and exp - margin <= time.time()


def walk(obj):
    """Gera (chave, valor) de todos os níveis de dict/list."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, v
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


def find_str(obj, names: tuple[str, ...]) -> str | None:
    for k, v in walk(obj):
        if isinstance(v, str) and v and str(k).lower() in names:
            return v
    return None


def find_dicts_with(obj, *keys: str) -> list[dict]:
    """Todos os dicts (em qualquer nível) que possuem alguma das chaves `keys`."""
    out = []
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            if any(k in o for k in keys):
                out.append(o)
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return out


def find_str_or_int(obj, name: str) -> int | None:
    for k, v in walk(obj):
        if str(k).lower() == name:
            try:
                return int(v)
            except (TypeError, ValueError):
                return None
    return None


def mask(obj):
    """Cópia do objeto com valores de chaves *token* ocultados (p/ salvar em out/)."""
    if isinstance(obj, dict):
        return {k: ("***" if "token" in str(k).lower() and isinstance(v, str) else mask(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask(v) for v in obj]
    return obj


def digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def http(method: str, url: str, **kw) -> requests.Response:
    return requests.request(method, url, timeout=TIMEOUT, **kw)


def body_of(r: requests.Response):
    try:
        return r.json()
    except ValueError:
        return r.text


# ---------- classe principal ----------
class OneFlowAuth:
    def __init__(self):
        env_token = (os.getenv("ONEFLOW_TOKEN") or "").strip()
        env_refresh = (os.getenv("ONEFLOW_REFRESH_TOKEN") or os.getenv("REFRESH_TOKEN") or "").strip()
        if not env_token:
            raise AuthError("defina ONEFLOW_TOKEN (token do usuário de integração) no .env")
        self.env_token = env_token
        self.user_token, self.user_refresh = env_token, env_refresh
        # cache só vale se foi gerado a partir do mesmo ONEFLOW_TOKEN do .env atual
        if CACHE.exists():
            try:
                c = json.loads(CACHE.read_text())
                if c.get("env_token") == env_token:
                    self.user_token = c["user_token"]
                    self.user_refresh = c.get("user_refresh") or env_refresh
            except Exception:
                pass
        self._office_token: str | None = None
        self._company_tokens: dict[str, str] = {}
        self._hashes: dict[str, str] = {}  # cnpj -> app_hash

    def _save_cache(self):
        CACHE.write_text(json.dumps({"env_token": self.env_token, "user_token": self.user_token,
                                     "user_refresh": self.user_refresh}))
        try:
            CACHE.chmod(0o600)
        except OSError:
            pass

    # --- usuário ---
    def refresh_user(self):
        if not self.user_refresh:
            raise AuthError("token do usuário expirado e ONEFLOW_REFRESH_TOKEN não está no .env")
        r = http("POST", f"{PORTAL}/users/refresh-token/", headers={"Content-Type": "application/json"},
                 json={"token": self.user_token, "refresh_token": self.user_refresh})
        if r.status_code >= 400:
            raise AuthError(f"refresh do usuário falhou: HTTP {r.status_code}")
        data = body_of(r)
        new_token = find_str(data, ("token", "access", "access_token", "jwt"))
        if not new_token:
            keys = sorted({str(k) for k, _ in walk(data)}) if not isinstance(data, str) else "(texto)"
            raise AuthError(f"refresh ok, mas não achei o token na resposta. Chaves: {keys}")
        self.user_token = new_token
        self.user_refresh = find_str(data, ("refresh_token", "refresh")) or self.user_refresh
        self._save_cache()

    def _user_headers(self) -> dict:
        if is_expired(self.user_token):
            self.refresh_user()
        return {"Authorization": f"Bearer {self.user_token}", "Accept": "application/json"}

    def _portal_get(self, path: str):
        r = http("GET", f"{PORTAL}{path}", headers=self._user_headers())
        if r.status_code == 401:  # token pode ter expirado sem ser JWT legível
            self.refresh_user()
            r = http("GET", f"{PORTAL}{path}", headers=self._user_headers())
        if r.status_code == 403:
            raise AuthError(f"HTTP 403 em {path}: usuário sem acesso ao app (ver doc: falar com o suporte)")
        if r.status_code >= 400:
            raise AuthError(f"HTTP {r.status_code} em {path}")
        return body_of(r)

    def _app_token(self, app_hash: str) -> str:
        data = self._portal_get(f"/apps/{app_hash}/token/")
        tok = find_str(data, ("token", "access", "access_token", "jwt"))
        if not tok:
            keys = sorted({str(k) for k, _ in walk(data)}) if not isinstance(data, str) else "(texto)"
            raise AuthError(f"não achei o token na resposta de apps/{app_hash}/token/. Chaves: {keys}")
        return tok

    # --- escritório ---
    def office_token(self, force: bool = False) -> str:
        if self._office_token and not force:
            return self._office_token
        apps = find_dicts_with(self._portal_get("/apps/"), "app_type")
        oneflow = [a for a in apps if str(a.get("app_type")).upper() == "ONEFLOW"]
        wanted = os.getenv("ONEFLOW_APP_HASH")
        if wanted:
            oneflow = [a for a in oneflow if a.get("app_hash") == wanted]
        if not oneflow:
            raise AuthError("nenhum app com app_type=ONEFLOW na lista de apps do usuário")
        if len(oneflow) > 1:
            hashes = [a.get("app_hash") for a in oneflow]
            raise AuthError(f"mais de um app ONEFLOW ({hashes}); defina ONEFLOW_APP_HASH no .env")
        self._office_token = self._app_token(oneflow[0]["app_hash"])
        return self._office_token

    def list_companies(self) -> list[dict]:
        """Todas as empresas do escritório: [{'cnpj','nome','app_hash','raw'}]."""
        companies, seen, raw_pages = [], set(), []
        for pagina in range(1, 200):
            for attempt in (0, 1):  # renova o token do escritório 1x se vier 401
                r = http("GET", f"{REST}/oneflow/escritorio/empresas/listar", params={"pagina": pagina},
                         headers={"Authorization": f"Bearer {self.office_token(force=attempt == 1)}",
                                  "Accept": "application/json"})
                if r.status_code != 401:
                    break
            if r.status_code >= 400:
                raise AuthError(f"empresas/listar pagina={pagina}: HTTP {r.status_code}")
            data = body_of(r)
            raw_pages.append(data)
            items = find_dicts_with(data, "apphash", "app_hash")  # real: "apphash"; doc de apps: "app_hash"
            for i in items:
                h = i.get("apphash") or i.get("app_hash")
                if not h or h in seen:
                    continue
                seen.add(h)
                cnpj = next((v for k, v in i.items() if "cnpj" in k.lower() and isinstance(v, str)), "")
                nome = next((v for k, v in i.items() if k.lower() in ("razao", "razao_social", "razaosocial", "nome", "name")
                             and isinstance(v, str)), "")
                companies.append({"cnpj": digits(cnpj), "nome": nome, "app_hash": h, "raw": i})
            total = find_str_or_int(data, "totalpaginas")
            if not items or (total is not None and pagina >= total):
                break
        self.last_raw_pages = raw_pages
        return companies

    # --- empresa ---
    def company_token(self, cnpj: str, force: bool = False) -> str:
        cnpj = digits(cnpj)
        if cnpj in self._company_tokens and not force:
            return self._company_tokens[cnpj]
        if cnpj not in self._hashes:
            self._hashes.update({c["cnpj"]: c["app_hash"] for c in self.list_companies()})
        if cnpj not in self._hashes:
            raise AuthError(f"CNPJ {cnpj} não encontrado na lista de empresas do escritório")
        self._company_tokens[cnpj] = self._app_token(self._hashes[cnpj])
        return self._company_tokens[cnpj]

    def register_hash(self, key: str, app_hash: str):
        """Usa um app_hash conhecido direto (sem listar empresas). `key` é o rótulo usado em company_get."""
        self._hashes[digits(key)] = app_hash

    def company_get(self, cnpj: str, path: str, params: dict | None = None) -> requests.Response:
        """GET em /oneflow/empresa/... com o token da empresa (renova 1x se 401)."""
        for attempt in (0, 1):
            tok = self.company_token(cnpj, force=attempt == 1)
            r = http("GET", f"{REST}{path}", params=params,
                     headers={"Authorization": f"Bearer {tok}", "Accept": "application/json"})
            if r.status_code != 401:
                break
        return r
