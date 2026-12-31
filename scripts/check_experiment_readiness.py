#!/usr/bin/env python3
"""
Checklist Determinístico de Prontidão Pré-Experimento SBES (GamificaEdu).

Valida 12 controles de configuração, banco de dados, segurança, pool de chaves Gemini
e bundle frontend — sem jamais imprimir valores literais de segredos.

Uso:
    python3 scripts/check_experiment_readiness.py --strict-prod
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

EXPECTED_ALEMBIC_HEAD = "f4b8c9d2e1a0"
WEAK_MARKERS = ("dev-secret", "dev-jwt", "changeme", "default", "example", "123456")

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
if not BACKEND_DIR.exists() and (REPO_ROOT / "app").exists():
    # Quando executado dentro do container Docker em /app/scripts/
    BACKEND_DIR = REPO_ROOT

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _is_strong_secret(value: str, min_len: int = 32) -> bool:
    if not value or len(value) < min_len:
        return False
    low = value.lower()
    return not any(marker in low for marker in WEAK_MARKERS)


def run_checks(strict_prod: bool = False) -> tuple[int, int, int]:
    from sqlalchemy import inspect, text

    from app import create_app
    from app.extensions import db
    from app.services.experiment_sandbox_service import GeminiChatAdapter

    results: list[tuple[str, str, str]] = []

    def record(level: str, name: str, detail: str) -> None:
        results.append((level, name, detail))
        print(f"[{level}] {name}: {detail}")

    # 1. FLASK_ENV
    flask_env = (os.environ.get("FLASK_ENV") or "").strip().lower()
    if flask_env == "production":
        record("OK", "FLASK_ENV", "production")
    elif strict_prod:
        record("FAIL", "FLASK_ENV", f"valor='{flask_env or 'ausente'}' (esperado: production)")
    else:
        record("WARN", "FLASK_ENV", f"valor='{flask_env or 'ausente'}'")

    # 2. SECRET_KEY
    secret_key = os.environ.get("SECRET_KEY") or ""
    if _is_strong_secret(secret_key, 32):
        record("OK", "SECRET_KEY", f"presente e forte (len={len(secret_key)})")
    else:
        record("FAIL" if strict_prod else "WARN", "SECRET_KEY", f"ausente ou fraca (len={len(secret_key)}, min=32)")

    # 3. JWT_SECRET_KEY
    jwt_secret = os.environ.get("JWT_SECRET_KEY") or ""
    if _is_strong_secret(jwt_secret, 32):
        record("OK", "JWT_SECRET_KEY", f"presente e forte (len={len(jwt_secret)})")
    else:
        record("FAIL" if strict_prod else "WARN", "JWT_SECRET_KEY", f"ausente ou fraca (len={len(jwt_secret)}, min=32)")

    # 4. GEMINI_API_KEY
    primary_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if primary_key and len(primary_key) >= 20 and "," not in primary_key:
        record("OK", "GEMINI_API_KEY", f"chave primária única válida (len={len(primary_key)})")
    elif primary_key and len(primary_key) >= 20:
        record("WARN", "GEMINI_API_KEY", "contém múltiplas chaves; prefira chave única em GEMINI_API_KEY e pool em GEMINI_API_KEYS")
    else:
        record("FAIL", "GEMINI_API_KEY", "ausente ou curta")

    app = create_app()
    with app.app_context():
        # 5. GEMINI_API_KEYS_POOL
        pool = GeminiChatAdapter.resolve_api_keys()
        if len(pool) >= 2:
            record("OK", "GEMINI_API_KEYS_POOL", f"{len(pool)} chaves únicas prontas para rotação")
        elif len(pool) == 1:
            record("FAIL" if strict_prod else "WARN", "GEMINI_API_KEYS_POOL", "apenas 1 chave configurada (recomendado >= 2 para contingência)")
        else:
            record("FAIL", "GEMINI_API_KEYS_POOL", "nenhuma chave Gemini encontrada")

        # 6. GEMINI_SANDBOX_MODEL
        configured_model = (os.environ.get("GEMINI_SANDBOX_MODEL") or "").strip()
        resolved_model = GeminiChatAdapter.resolve_model(pool[0] if pool else "")
        if configured_model == "gemini-2.5-flash" and resolved_model == "gemini-2.5-flash":
            record("OK", "GEMINI_SANDBOX_MODEL", f"configurado e resolvido ({resolved_model})")
        elif configured_model and resolved_model == configured_model:
            record("WARN", "GEMINI_SANDBOX_MODEL", f"configurado como '{configured_model}' (padrão recomendado: gemini-2.5-flash)")
        else:
            record("FAIL" if strict_prod else "WARN", "GEMINI_SANDBOX_MODEL", f"configurado='{configured_model or 'ausente'}' resolvido='{resolved_model}'")

        # 7. DATABASE_CONNECTION
        db_uri = app.config.get("SQLALCHEMY_DATABASE_URI") or ""
        try:
            db.session.execute(text("SELECT 1"))
            is_pg = db_uri.lower().startswith("postgres")
            if is_pg:
                record("OK", "DATABASE_CONNECTION", "PostgreSQL conectado (SELECT 1 OK)")
            elif strict_prod:
                record("FAIL", "DATABASE_CONNECTION", "SQLite detectado em modo --strict-prod")
            else:
                record("WARN", "DATABASE_CONNECTION", "SQLite conectado (modo dev/teste)")
        except Exception as exc:
            record("FAIL", "DATABASE_CONNECTION", f"falha ao conectar: {type(exc).__name__}")

        # 8. ALEMBIC_HEAD
        try:
            rev = db.session.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            if rev == EXPECTED_ALEMBIC_HEAD:
                record("OK", "ALEMBIC_HEAD", f"{rev} (head)")
            else:
                record("FAIL", "ALEMBIC_HEAD", f"atual='{rev}' esperado='{EXPECTED_ALEMBIC_HEAD}'")
        except Exception as exc:
            record("FAIL" if strict_prod else "WARN", "ALEMBIC_HEAD", f"alembic_version indisponível ({type(exc).__name__})")

        # 9. EXPERIMENT_SCHEMA
        try:
            tables = set(inspect(db.engine).get_table_names())
            missing = sorted({"experiment_participant_pins", "teacher_access_codes"} - tables)
            if not missing:
                record("OK", "EXPERIMENT_SCHEMA", "tabelas experiment_participant_pins e teacher_access_codes presentes")
            else:
                record("FAIL", "EXPERIMENT_SCHEMA", f"tabelas ausentes: {', '.join(missing)}")
        except Exception as exc:
            record("FAIL", "EXPERIMENT_SCHEMA", f"erro ao inspecionar schema: {type(exc).__name__}")

        # 10. MEDALS_SEEDED
        try:
            medal_count = int(db.session.execute(text("SELECT COUNT(*) FROM medal")).scalar() or 0)
            if medal_count >= 20:
                record("OK", "MEDALS_SEEDED", f"{medal_count} medalhas cadastradas")
            else:
                record("FAIL" if strict_prod else "WARN", "MEDALS_SEEDED", f"apenas {medal_count} medalhas (esperado >= 20; rode flask seed-medals)")
        except Exception as exc:
            record("FAIL", "MEDALS_SEEDED", f"erro ao consultar medalhas: {type(exc).__name__}")

    # 11. SANDBOX_SECURITY_CONFIG
    admin_key = os.environ.get("SANDBOX_ADMIN_KEY") or ""
    trust_proxy = (os.environ.get("TRUST_PROXY_HEADERS") or "").strip().lower() in ("1", "true", "yes", "on")
    jwt_hours_raw = (os.environ.get("JWT_ACCESS_TOKEN_HOURS") or "").strip()
    try:
        jwt_hours_ok = 1 <= int(jwt_hours_raw) <= 24
    except ValueError:
        jwt_hours_ok = False
    issues = []
    if len(admin_key) < 24:
        issues.append(f"SANDBOX_ADMIN_KEY curta/ausente (len={len(admin_key)})")
    if not trust_proxy:
        issues.append("TRUST_PROXY_HEADERS não está true")
    if not jwt_hours_ok:
        issues.append(f"JWT_ACCESS_TOKEN_HOURS inválido ('{jwt_hours_raw or 'ausente'}')")
    if not issues:
        record("OK", "SANDBOX_SECURITY_CONFIG", f"SANDBOX_ADMIN_KEY ok (len={len(admin_key)}), TRUST_PROXY_HEADERS=true, JWT_HOURS={jwt_hours_raw}")
    else:
        record("FAIL" if strict_prod else "WARN", "SANDBOX_SECURITY_CONFIG", "; ".join(issues))

    # 12. FRONTEND_BUNDLE
    candidates = [
        os.environ.get("FRONTEND_DIST_DIR"),
        str(REPO_ROOT / "frontend_dist"),
        str(REPO_ROOT / "frontend" / "dist"),
        "/app/frontend_dist",
    ]
    dist_found = None
    for cand in candidates:
        if cand and (Path(cand) / "index.html").is_file() and (Path(cand) / "assets").is_dir():
            dist_found = cand
            break
    if dist_found:
        record("OK", "FRONTEND_BUNDLE", f"index.html e assets/ encontrados em {dist_found}")
    else:
        record("FAIL" if strict_prod else "WARN", "FRONTEND_BUNDLE", "bundle frontend/dist não localizado")

    oks = sum(1 for lvl, _, _ in results if lvl == "OK")
    warns = sum(1 for lvl, _, _ in results if lvl == "WARN")
    fails = sum(1 for lvl, _, _ in results if lvl == "FAIL")
    total = len(results)
    print(f"--- RESUMO READINESS SBES -> {oks}/{total} [OK] | WARN={warns} | FAIL={fails} ---")
    return oks, warns, fails


def main() -> int:
    parser = argparse.ArgumentParser(description="Checklist pré-experimento SBES (GamificaEdu)")
    parser.add_argument("--strict-prod", action="store_true", help="Falha se houver qualquer WARN ou FAIL")
    args = parser.parse_args()

    oks, warns, fails = run_checks(strict_prod=args.strict_prod)
    if fails > 0 or (args.strict_prod and warns > 0):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
