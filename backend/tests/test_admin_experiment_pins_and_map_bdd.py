"""
Testes BDD e Chaos Monkey para Gestão Administrativa de PINs Experimentais (XXX-XXX),
Códigos Diretos de Professores (PROF-XXXX-XXXX) e Mapa de Acessos Resiliente (US-27 / RF-17).
"""

import json
import re
import requests
from app.models import db, User, TeacherAccessCode, ExperimentParticipantPin


class TestAdminExperimentPinsBDD:
    def test_given_admin_when_creating_and_listing_experiment_pin_then_returns_201_and_hides_pii_in_public_dict(
        self, client, admin_auth_headers
    ):
        payload = {
            "name": "Profa. Maria Silva",
            "email": "maria.silva@uem.br",
            "participant_code": "P1",
            "stratum": "iniciante",
            "first_condition": "PORTAL",
            "portal_scenario": "A",
            "llm_scenario": "B",
            "send_email": False,
        }
        res = client.post(
            "/api/admin/experiment/pins",
            data=json.dumps(payload),
            headers=admin_auth_headers,
        )
        assert res.status_code == 201
        data = res.get_json()
        assert data["success"] is True
        pin_obj = data["pin"]
        assert re.match(r"^\d{3}-\d{3}$", pin_obj["pin"])
        assert pin_obj["participant_code"] == "P1"
        assert pin_obj["llm_scenario"] == "B"
        assert pin_obj["portal_scenario"] == "A"
        assert pin_obj["turns_used"] == 0
        assert pin_obj["max_turns"] == 4
        assert pin_obj["status"] == "ACTIVE"
        assert pin_obj["email"] == "maria.silva@uem.br"

        list_res = client.get("/api/admin/experiment/pins", headers=admin_auth_headers)
        assert list_res.status_code == 200
        pins_list = list_res.get_json()
        assert len(pins_list) == 1
        assert pins_list[0]["pin"] == pin_obj["pin"]

        db_pin = ExperimentParticipantPin.query.filter_by(pin=pin_obj["pin"]).first()
        assert db_pin is not None
        public_dict = db_pin.to_public_session_dict()
        assert "name" not in public_dict
        assert "email" not in public_dict
        assert public_dict["pin"] == pin_obj["pin"]
        assert public_dict["llm_scenario"] == "B"

    def test_given_non_admin_or_invalid_payload_when_managing_pins_then_returns_403_or_400(
        self, client, student_auth_headers, professor_auth_headers, admin_auth_headers
    ):
        payload = {
            "name": "Docente Teste",
            "email": "docente@uem.br",
            "participant_code": "P2",
            "llm_scenario": "A",
            "send_email": False,
        }
        res_student = client.post(
            "/api/admin/experiment/pins",
            data=json.dumps(payload),
            headers=student_auth_headers,
        )
        assert res_student.status_code == 403

        res_prof = client.get("/api/admin/experiment/pins", headers=professor_auth_headers)
        assert res_prof.status_code == 403

        invalid_payload = {
            "name": "",
            "email": "email-invalido",
            "participant_code": "P2",
            "llm_scenario": "Z",
        }
        res_invalid = client.post(
            "/api/admin/experiment/pins",
            data=json.dumps(invalid_payload),
            headers=admin_auth_headers,
        )
        assert res_invalid.status_code == 400

    def test_given_existing_pin_when_reset_revoke_and_delete_then_updates_lifecycle(
        self, client, admin_auth_headers
    ):
        res = client.post(
            "/api/admin/experiment/pins",
            data=json.dumps({
                "name": "Prof. Joao",
                "email": "joao@usp.br",
                "participant_code": "P3",
                "stratum": "intermediario",
                "first_condition": "PORTAL",
                "portal_scenario": "B",
                "llm_scenario": "A",
                "send_email": False,
            }),
            headers=admin_auth_headers,
        )
        assert res.status_code == 201
        pin_id = res.get_json()["pin"]["id"]

        db_pin = db.session.get(ExperimentParticipantPin, pin_id)
        db_pin.turns_used = 4
        db_pin.status = "COMPLETED"
        db_pin.session_data = {"turns": [{"role": "user", "content": "oi"}]}
        db.session.commit()

        reset_res = client.patch(
            f"/api/admin/experiment/pins/{pin_id}/reset",
            headers=admin_auth_headers,
        )
        assert reset_res.status_code == 200
        reset_pin = reset_res.get_json()["pin"]
        assert reset_pin["turns_used"] == 0
        assert reset_pin["status"] == "ACTIVE"

        revoke_res = client.patch(
            f"/api/admin/experiment/pins/{pin_id}/revoke",
            headers=admin_auth_headers,
        )
        assert revoke_res.status_code == 200
        assert revoke_res.get_json()["pin"]["status"] == "REVOKED"

        del_res = client.delete(
            f"/api/admin/experiment/pins/{pin_id}",
            headers=admin_auth_headers,
        )
        assert del_res.status_code == 200
        assert db.session.get(ExperimentParticipantPin, pin_id) is None


class TestAdminDirectTeacherCodesBDD:
    def test_given_admin_when_creating_direct_teacher_code_then_teacher_can_register_without_contact_message(
        self, client, admin_auth_headers
    ):
        res = client.post(
            "/api/admin/teacher-codes",
            data=json.dumps({
                "name": "Prof. Carlos Mendes",
                "email": "carlos.mendes@uem.br",
                "send_email": False,
            }),
            headers=admin_auth_headers,
        )
        assert res.status_code == 201
        code_data = res.get_json()["teacher_code"]
        assert code_data["name"] == "Prof. Carlos Mendes"
        assert code_data["email"] == "carlos.mendes@uem.br"
        assert re.match(r"^PROF-[A-F0-9]{4}-[A-F0-9]{4}$", code_data["code"])
        assert code_data["is_used"] is False

        list_res = client.get("/api/admin/teacher-codes", headers=admin_auth_headers)
        assert list_res.status_code == 200
        assert any(c["code"] == code_data["code"] for c in list_res.get_json())

        reg_res = client.post(
            "/api/auth/register",
            data=json.dumps({
                "name": "Carlos Mendes",
                "email": "carlos.mendes@uem.br",
                "password": "Password123!",
                "role": "professor",
                "accessCode": code_data["code"],
            }),
            content_type="application/json",
        )
        assert reg_res.status_code == 201
        used_record = TeacherAccessCode.query.filter_by(code=code_data["code"]).first()
        assert used_record.is_used is True


class TestAdminAccessMapResilienceChaosBDD:
    def test_given_nominatim_403_chaos_when_fetching_user_locations_then_uses_cache_and_never_drops_valid_coords(
        self, client, admin_auth_headers, create_user, monkeypatch
    ):
        u_cached = create_user("Docente Cached", "cached@uem.br", role="professor")
        u_cached.last_known_latitude = -23.4209
        u_cached.last_known_longitude = -51.9331
        u_cached.cached_city = "Maringá"
        u_cached.cached_state = "Paraná"
        u_cached.cached_country = "Brasil"
        u_cached.cached_suburb = "Zona 07"

        u_uncached = create_user("Docente Uncached", "uncached@usp.br", role="professor")
        u_uncached.last_known_latitude = -23.5505
        u_uncached.last_known_longitude = -46.6333
        u_uncached.cached_city = None
        db.session.commit()

        calls = []

        def fake_requests_get(url, *args, **kwargs):
            calls.append(url)
            raise requests.exceptions.HTTPError("403 Forbidden")

        monkeypatch.setattr("app.services.admin_service.requests.get", fake_requests_get)

        res = client.get("/api/admin/analytics/user-locations", headers=admin_auth_headers)
        assert res.status_code == 200
        locations = res.get_json()
        assert len(locations) == 2

        by_id = {loc["user_id"]: loc for loc in locations}
        assert by_id[u_cached.id]["city"] == "Maringá"
        assert by_id[u_cached.id]["state"] == "Paraná"

        assert u_uncached.id in by_id
        assert by_id[u_uncached.id]["latitude"] == -23.5505
        assert by_id[u_uncached.id]["longitude"] == -46.6333
        assert by_id[u_uncached.id]["city"] in ("Coordenada registrada", "Não identificada")
        assert len(calls) == 1
