"""
Suíte TDD / BDD para endurecimento SBES no GamificaEdu:
  - Rotação multi-chave Gemini (GEMINI_API_KEY + GEMINI_API_KEYS) incluindo HTTP 404 e 429
  - Priorização explícita de GEMINI_SANDBOX_MODEL=gemini-2.5-flash
  - Extração defensiva de chave única em AIService
  - Correção de ForeignKeyViolation em delete_expired_drafts (StoreItem vinculado)
  - Comando CLI `flask sandbox-reset-p0` (isola P0 e protege P1..Pn)
  - ProxyFix condicionado a TRUST_PROXY_HEADERS=true
  - Static gates de `.github/workflows/deploy.yml` e `scripts/check_experiment_readiness.py`
"""

from datetime import datetime, timedelta
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import Activity, ExperimentParticipantPin, StoreItem, User
from app.services.activity_service import delete_expired_drafts
from app.services.ai_service import AIService
from app.services.experiment_sandbox_service import GeminiChatAdapter

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_YML = REPO_ROOT / ".github" / "workflows" / "deploy.yml"
READINESS_SCRIPT = REPO_ROOT / "scripts" / "check_experiment_readiness.py"


def test_gemini_adapter_merges_and_deduplicates_env_keys(app, monkeypatch):
    with app.app_context():
        monkeypatch.setenv("GEMINI_API_KEY", "key-one")
        monkeypatch.setenv("GEMINI_API_KEYS", "key-one, key-two;key-three\nkey-four")
        keys = GeminiChatAdapter.resolve_api_keys()
        assert keys[:4] == ["key-one", "key-two", "key-three", "key-four"]
        assert len(keys) == len(set(keys))


def test_gemini_adapter_honors_explicit_sandbox_model(app, monkeypatch):
    with app.app_context():
        monkeypatch.setenv("GEMINI_SANDBOX_MODEL", "gemini-2.5-flash")
        GeminiChatAdapter._resolved_model_cache = "gemini-2.5-flash-lite"
        try:
            assert GeminiChatAdapter.resolve_model("dummy-key") == "gemini-2.5-flash"
        finally:
            GeminiChatAdapter._resolved_model_cache = None


def test_gemini_adapter_rotates_on_404_and_429_until_success(app, monkeypatch):
    with app.app_context():
        monkeypatch.setenv("GEMINI_API_KEY", "k1")
        monkeypatch.setenv("GEMINI_API_KEYS", "k1,k2,k3")
        monkeypatch.setenv("GEMINI_SANDBOX_MODEL", "gemini-2.5-flash")

        seen_keys = []
        statuses = [404, 429, 200]

        class FakeResp:
            def __init__(self, code):
                self.status_code = code
                self.text = "error"

            def json(self):
                return {
                    "modelVersion": "gemini-2.5-flash",
                    "responseId": "resp_ok",
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15},
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                }

        def fake_post(url, headers=None, json=None, timeout=None):
            seen_keys.append(headers["x-goog-api-key"])
            return FakeResp(statuses.pop(0))

        monkeypatch.setattr("app.services.experiment_sandbox_service.requests.post", fake_post)
        res, err, status = GeminiChatAdapter.complete([{"role": "user", "content": "ping"}])
        assert err is None
        assert status == 200
        assert seen_keys == ["k1", "k2", "k3"]
        assert res["model"] == "gemini-2.5-flash"


def test_gemini_adapter_rotates_on_5xx_transient_errors(app, monkeypatch):
    with app.app_context():
        monkeypatch.setenv("GEMINI_API_KEY", "k1")
        monkeypatch.setenv("GEMINI_API_KEYS", "k1,k2,k3")
        monkeypatch.setenv("GEMINI_SANDBOX_MODEL", "gemini-2.5-flash")

        seen_keys = []
        sleeps = []
        statuses = [503, 502, 200]

        class FakeResp:
            def __init__(self, code):
                self.status_code = code
                self.text = "UNAVAILABLE"

            def json(self):
                return {
                    "modelVersion": "gemini-2.5-flash",
                    "responseId": "resp_5xx_ok",
                    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 6, "totalTokenCount": 18},
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                }

        def fake_post(url, headers=None, json=None, timeout=None):
            seen_keys.append(headers["x-goog-api-key"])
            return FakeResp(statuses.pop(0))

        monkeypatch.setattr("app.services.experiment_sandbox_service.requests.post", fake_post)
        monkeypatch.setattr("app.services.experiment_sandbox_service.time.sleep", lambda s: sleeps.append(s))
        res, err, status = GeminiChatAdapter.complete([{"role": "user", "content": "ping"}])
        assert err is None
        assert status == 200
        assert seen_keys == ["k1", "k2", "k3"]
        assert sleeps == [0.5, 0.5]
        assert res["model"] == "gemini-2.5-flash"


def test_ai_service_extracts_single_key_and_prioritizes_25_flash(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "single-primary,secondary-key;third-key")
    svc = AIService()
    assert svc.default_api_key == "single-primary"
    assert svc.MODEL_HIERARCHY[0] == "models/gemini-2.5-flash"


def test_delete_expired_drafts_handles_linked_store_item(app):
    with app.app_context():
        owner = User(name="Prof Draft", email="prof_draft@test.edu", role="professor", password_hash="x")
        db.session.add(owner)
        db.session.flush()

        draft = Activity(
            title="Rascunho Antigo",
            professor_id=owner.id,
            is_draft=True,
            updated_at=datetime.utcnow() - timedelta(days=10),
        )
        db.session.add(draft)
        db.session.flush()

        item = StoreItem(
            activity_id=draft.id,
            name="Item Vinculado",
            price=10,
            item_type="theme",
        )
        db.session.add(item)
        db.session.commit()

        deleted = delete_expired_drafts(days_old=7)
        assert deleted == 1
        assert db.session.get(Activity, draft.id) is None
        assert StoreItem.query.filter_by(activity_id=draft.id).count() == 0


def test_sandbox_reset_p0_resets_only_p0_and_protects_real_participants(app):
    with app.app_context():
        p4 = ExperimentParticipantPin(
            pin="999-888",
            participant_code="P4",
            name="Participante Real",
            email="p4@test.edu",
            turns_used=2,
            status="IN_PROGRESS",
            session_data={"turns": [{"prompt": "preservar"}]},
        )
        db.session.add(p4)
        db.session.commit()

        runner = app.test_cli_runner()

        # Recusa se o PIN informado pertencer a P4
        refused = runner.invoke(args=["sandbox-reset-p0", "--pin", "999-888"])
        assert refused.exit_code != 0

        # Cria P0 com --create-if-missing
        created = runner.invoke(args=["sandbox-reset-p0", "--create-if-missing"])
        assert created.exit_code == 0

        p0 = ExperimentParticipantPin.query.filter_by(participant_code="P0").first()
        assert p0 is not None
        p0.turns_used = 3
        p0.status = "COMPLETED"
        p0.session_data = {"turns": [{"prompt": "smoke"}]}
        db.session.commit()

        # Reseta P0 sem tocar em P4
        reset = runner.invoke(args=["sandbox-reset-p0"])
        assert reset.exit_code == 0

        db.session.refresh(p0)
        db.session.refresh(p4)
        assert p0.turns_used == 0 and p0.status == "ACTIVE" and p0.session_data == {}
        assert p4.turns_used == 2 and p4.status == "IN_PROGRESS"


def test_trust_proxy_headers_enables_proxy_fix(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("RUN_SCHEDULER", "false")
    proxied_app = create_app()
    seen_middlewares = []
    cur = proxied_app.wsgi_app
    for _ in range(5):
        seen_middlewares.append(cur.__class__.__name__)
        nxt = getattr(cur, "wsgi_app", None) or getattr(cur, "app", None)
        if nxt is None or nxt is cur:
            break
        cur = nxt
    assert "ProxyFix" in seen_middlewares, f"ProxyFix ausente na cadeia WSGI: {seen_middlewares}"


def test_deploy_yml_and_readiness_script_security_gates():
    deploy_text = DEPLOY_YML.read_text(encoding="utf-8")
    assert "VPS_KNOWN_HOSTS" in deploy_text
    assert "StrictHostKeyChecking=yes" in deploy_text
    assert "ssh-keyscan" not in deploy_text
    assert "http://127.0.0.1:5002/api/health" in deploy_text

    readiness_text = READINESS_SCRIPT.read_text(encoding="utf-8")
    compile(readiness_text, str(READINESS_SCRIPT), "exec")
    assert "GEMINI_API_KEYS_POOL" in readiness_text
    assert "print(secret_key)" not in readiness_text
    assert "print(jwt_secret)" not in readiness_text
    assert "print(primary_key)" not in readiness_text
