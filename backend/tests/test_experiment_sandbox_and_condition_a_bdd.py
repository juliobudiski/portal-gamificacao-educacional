"""
Testes BDD e Chaos Monkey para Sandbox LLM Controlada por PIN (GPT-4o),
Exportação Científica (CSV/JSON) e Isolamento da Condição A no Wizard (US-28 / RF-18).
"""

import json
import requests
from app.models import db, User, EventLog, ExperimentParticipantPin


class TestExperimentSandboxBDD:
    def _create_pin(self, client, admin_auth_headers, **overrides):
        payload = {
            "name": "Profa. Beatriz Lima",
            "email": "beatriz@uem.br",
            "participant_code": "P2",
            "stratum": "iniciante",
            "first_condition": "LLM",
            "portal_scenario": "B",
            "llm_scenario": "A",
            "send_email": False,
        }
        payload.update(overrides)
        res = client.post(
            "/api/admin/experiment/pins",
            data=json.dumps(payload),
            headers=admin_auth_headers,
        )
        assert res.status_code == 201
        return res.get_json()["pin"]

    def test_sandbox_pin_auth_accepts_formatted_or_plain_pin_and_omits_pii(
        self, client, admin_auth_headers
    ):
        pin_obj = self._create_pin(client, admin_auth_headers)
        plain_pin = pin_obj["pin"].replace("-", "")

        bad_res = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": "000-000"}),
            content_type="application/json",
        )
        assert bad_res.status_code == 404

        auth_res = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": plain_pin}),
            content_type="application/json",
        )
        assert auth_res.status_code == 200
        body = auth_res.get_json()
        assert body["sandbox_token"]
        session = body["session"]
        assert "name" not in session
        assert "email" not in session
        assert session["pin"] == pin_obj["pin"]
        assert session["status"] == "IN_PROGRESS"
        assert "Engenharia de Requisitos" in body["initial_prompt"]
        assert "critérios INVEST" in body["initial_prompt"]

        client.patch(f"/api/admin/experiment/pins/{pin_obj['id']}/revoke", headers=admin_auth_headers)
        revoked_res = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": pin_obj["pin"]}),
            content_type="application/json",
        )
        assert revoked_res.status_code == 403

    def test_sandbox_chat_gpt4o_enforces_4_turns_and_records_telemetry(
        self, client, admin_auth_headers, monkeypatch
    ):
        pin_obj = self._create_pin(client, admin_auth_headers, llm_scenario="B", portal_scenario="A", participant_code="P1")
        auth_res = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": pin_obj["pin"]}),
            content_type="application/json",
        )
        token = auth_res.get_json()["sandbox_token"]

        captured_calls = []

        class FakeResponse:
            status_code = 200

            def json(self):
                return {
                    "modelVersion": "gemini-2.5-flash",
                    "responseId": "fp_abc123",
                    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 250, "totalTokenCount": 370},
                    "candidates": [{"content": {"parts": [{"text": "Sugestão gamificada de TDD sem placar bruto."}]}}],
                }

        def fake_post(url, headers=None, json=None, timeout=None):
            captured_calls.append({"url": url, "json": json, "timeout": timeout})
            return FakeResponse()

        monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-123")
        monkeypatch.setattr("app.services.experiment_sandbox_service.requests.post", fake_post)

        for turn in range(1, 5):
            chat_res = client.post(
                "/api/experiment/sandbox/chat",
                data=json.dumps({"prompt": f"Turno {turn} de planejamento TDD", "client_thinking_time_ms": 1500}),
                headers={"X-Sandbox-Token": token, "Content-Type": "application/json"},
            )
            assert chat_res.status_code == 200
            chat_data = chat_res.get_json()
            assert chat_data["session"]["turns_used"] == turn
            assert chat_data["turn"]["system_fingerprint"] == "fp_abc123"
            assert chat_data["turn"]["total_tokens"] == 370
            assert chat_data["turn"]["thinking_time_ms"] >= 0

        assert len(captured_calls) == 4
        assert "gemini-2.5-flash" in captured_calls[0]["url"]
        assert captured_calls[0]["json"]["generationConfig"]["temperature"] == 0.7

        fifth_res = client.post(
            "/api/experiment/sandbox/chat",
            data=json.dumps({"prompt": "Quinto turno proibido"}),
            headers={"X-Sandbox-Token": token, "Content-Type": "application/json"},
        )
        assert fifth_res.status_code == 400
        assert len(captured_calls) == 4

    def test_sandbox_openai_chaos_failure_does_not_consume_turn(
        self, client, admin_auth_headers, monkeypatch
    ):
        pin_obj = self._create_pin(client, admin_auth_headers)
        token = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": pin_obj["pin"]}),
            content_type="application/json",
        ).get_json()["sandbox_token"]

        def fake_timeout(*args, **kwargs):
            raise requests.exceptions.Timeout("OpenAI timeout")

        monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-123")
        monkeypatch.setattr("app.services.experiment_sandbox_service.requests.post", fake_timeout)

        res = client.post(
            "/api/experiment/sandbox/chat",
            data=json.dumps({"prompt": "Turno 1"}),
            headers={"X-Sandbox-Token": token, "Content-Type": "application/json"},
        )
        assert res.status_code == 502
        db_pin = db.session.get(ExperimentParticipantPin, pin_obj["id"])
        assert db_pin.turns_used == 0

    def test_sandbox_feedback_telemetry_and_artifact_submission_locks_session(
        self, client, admin_auth_headers, monkeypatch
    ):
        pin_obj = self._create_pin(client, admin_auth_headers)
        token = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": pin_obj["pin"]}),
            content_type="application/json",
        ).get_json()["sandbox_token"]
        headers = {"X-Sandbox-Token": token, "Content-Type": "application/json"}

        class FakeResponse:
            status_code = 200

            def json(self):
                return {
                    "modelVersion": "gemini-2.5-flash",
                    "responseId": "fp_xyz",
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 60, "totalTokenCount": 110},
                    "candidates": [{"content": {"parts": [{"text": "Resposta 1"}]}}],
                }

        monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-123")
        monkeypatch.setattr("app.services.experiment_sandbox_service.requests.post", lambda *a, **kw: FakeResponse())

        assert client.post("/api/experiment/sandbox/chat", data=json.dumps({"prompt": "Prompt 1"}), headers=headers).status_code == 200
        assert client.post("/api/experiment/sandbox/feedback", data=json.dumps({"turn_number": 1, "rating": "up"}), headers=headers).status_code == 200
        assert client.post(
            "/api/experiment/sandbox/telemetry",
            data=json.dumps({"event_type": "copy_assistant_text", "details": {"turn_number": 1, "char_length": 80}}),
            headers=headers,
        ).status_code == 200

        draft_res = client.post(
            "/api/experiment/sandbox/artifact",
            data=json.dumps({
                "artifact": {"section_1_objectives": "Rascunho inicial"},
                "decision_log": {"accepted": "Cooperação"},
                "submit": False,
            }),
            headers=headers,
        )
        assert draft_res.status_code == 200
        assert draft_res.get_json()["session"]["status"] == "IN_PROGRESS"

        incomplete_submit = client.post(
            "/api/experiment/sandbox/artifact",
            data=json.dumps({"artifact": {"section_1_objectives": "Incompleto"}, "decision_log": {}, "submit": True}),
            headers=headers,
        )
        assert incomplete_submit.status_code == 400

        full_submit = client.post(
            "/api/experiment/sandbox/artifact",
            data=json.dumps({
                "artifact": {
                    "section_1_objectives": "Objetivo BDD para 35 alunos",
                    "section_2_mechanics": "Cooperação e Missões em equipe",
                    "section_3_justification": "Evita ansiedade do ranking individual",
                    "section_4_application": "Ciclos de 25 min em laboratório",
                    "section_5_assessment": "Rubrica INVEST + revisão por pares",
                    "section_6_restrictions": "Sem ranking público individual",
                },
                "decision_log": {
                    "accepted": "Missões colaborativas",
                    "modified": "Divisão de tempo de 100 minutos",
                    "rejected": "Pontuação individual competitiva",
                },
                "submit": True,
            }),
            headers=headers,
        )
        assert full_submit.status_code == 200
        assert full_submit.get_json()["session"]["status"] == "COMPLETED"

        after_submit_chat = client.post(
            "/api/experiment/sandbox/chat",
            data=json.dumps({"prompt": "Mais um turno"}),
            headers=headers,
        )
        assert after_submit_chat.status_code == 400

    def test_admin_inspect_session_and_sanitized_csv_json_export(
        self, client, admin_auth_headers
    ):
        pin_obj = self._create_pin(client, admin_auth_headers)
        token = client.post(
            "/api/experiment/sandbox/auth",
            data=json.dumps({"pin": pin_obj["pin"]}),
            content_type="application/json",
        ).get_json()["sandbox_token"]
        headers = {"X-Sandbox-Token": token, "Content-Type": "application/json"}

        client.post(
            "/api/experiment/sandbox/artifact",
            data=json.dumps({
                "artifact": {"section_1_objectives": "=CMD('calc')"},
                "decision_log": {"accepted": "Teste"},
                "submit": False,
            }),
            headers=headers,
        )

        inspect_res = client.get(f"/api/admin/experiment/pins/{pin_obj['id']}", headers=admin_auth_headers)
        assert inspect_res.status_code == 200
        inspect_data = inspect_res.get_json()
        assert inspect_data["session_data"]["artifact"]["section_1_objectives"] == "=CMD('calc')"

        csv_res = client.get("/api/admin/experiment/export?format=csv", headers=admin_auth_headers)
        assert csv_res.status_code == 200
        csv_text = csv_res.get_data(as_text=True)
        assert "'=CMD('calc')" in csv_text

        json_res = client.get("/api/admin/experiment/export?format=json", headers=admin_auth_headers)
        assert json_res.status_code == 200
        assert len(json_res.get_json()) == 1


class TestConditionAIsolationAndMDCTelemetryBDD:
    def test_condition_a_step6_ai_lock_and_step5_mdc_telemetry(
        self, client, admin_auth_headers, professor_user, professor_auth_headers
    ):
        toggle_res = client.patch(
            f"/api/admin/users/{professor_user.id}/experiment-mode",
            data=json.dumps({"experiment_mode": True}),
            headers=admin_auth_headers,
        )
        assert toggle_res.status_code == 200
        assert toggle_res.get_json()["user"]["onboarding_status"]["experiment_mode"] is True

        orch_res = client.post(
            "/api/content_editor/orchestrate",
            data=json.dumps({
                "context": {"title": "Engenharia de Requisitos"},
                "structure": [{"id": "s1", "type": "narrative"}],
                "config": {"teachingFocus": "Histórias de Usuário"},
            }),
            headers=professor_auth_headers,
        )
        assert orch_res.status_code == 403
        assert "Modo Experimento" in orch_res.get_json().get("message", "")

        rec_res = client.post(
            "/api/activities/recommendations",
            data=json.dumps({
                "areaKnowledge": "Computação e Engenharia de Software",
                "subdomain": "Engenharia de Software e Projetos",
                "currentScenario": {"problems": ["Dificuldade de comunicação e trabalho em equipe."]},
                "desiredScenario": {"objectives": []},
                "activityPlanning": {"characteristics": ["Presencial"], "isTeamActivity": True},
                "playerProfile": {"selectedProfiles": ["Social"]},
            }),
            headers=professor_auth_headers,
        )
        assert rec_res.status_code == 200

        log_entry = EventLog.query.filter_by(
            user_id=professor_user.id,
            action="mdc_recommendations_generated",
        ).first()
        assert log_entry is not None
        assert "recommended" in log_entry.details
        assert "forbidden" in log_entry.details
