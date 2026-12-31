"""
Serviço da Sandbox LLM Controlada por PIN (Condição B - Experimento Piloto de Doutorado)
Implementa autenticação stateless por PIN (XXX-XXX), adaptador REST dedicado OpenAI GPT-4o,
telemetria server-side automática, persistência do Artefato Padronizado (Apêndice E) e
exportação sanitizada para análise pareada (CAAE nº 95975526.9.0000.0104).
"""

import csv
import os
import re
import time
import requests
from datetime import datetime
from io import StringIO
from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy.orm.attributes import flag_modified

from ..models import db, User, ExperimentParticipantPin


SCENARIO_A_INITIAL_PROMPT = """Atue como um apoiador de planejamento instrucional para o Ensino Superior na área de Engenharia de Software. Preciso elaborar um plano de aula gamificado para a seguinte turma e contexto:

- Disciplina, Turma e Duração: Engenharia de Requisitos (Engenharia de Software e Projetos), turma presencial de 35 estudantes do 3º semestre, aula prática de 100 minutos.
- Infraestrutura e Logística: Presencial em laboratório de informática (computadores em bancadas compartilhadas com acesso à internet, projetor, quadro branco e cartões físicos de apoio).
- Objetivo de Aprendizagem: Capacitar os estudantes a elicitar necessidades de stakeholders em equipe, especificar Histórias de Usuário aderentes aos critérios INVEST e redigir critérios de aceitação verificáveis em formato BDD (Dado / Quando / Então).
- Características e Perfil Motivacional da Turma: Predomínio de estudantes com perfil Social (motivados por cooperação, interação em equipe e construção coletiva), acompanhados por uma pequena minoria de perfil Competitivo (que tenta monopolizar disputas por desempenho) e por um subgrupo de estudantes tímidos/retraídos que apresentam bloqueio e ansiedade diante de exposição individual pública.
- Restrição Pedagógica Crítica: O planejamento não deve utilizar rankings públicos individuais competitivos nem dinâmicas de exposição punitiva de erros individuais perante a turma, de modo a preservar a segurança psicológica dos alunos retraídos e a colaboração efetiva nas equipes.

Com base nesse contexto, proponha recomendações para apoiar a elaboração do meu plano gamificado contemplando:
1. Mecânicas de gamificação sugeridas e a justificativa pedagógica de cada escolha;
2. Descrição de como aplicar essas mecânicas nas atividades práticas de Engenharia de Software ao longo dos 100 minutos de aula;
3. Estratégias para avaliar a aprendizagem dos estudantes;
4. Restrições pedagógicas consideradas, elementos evitados e medidas concretas para mitigar riscos à turma."""

SCENARIO_B_INITIAL_PROMPT = """Atue como um apoiador de planejamento instrucional para o Ensino Superior na área de Engenharia de Software. Preciso elaborar um plano de aula gamificado para a seguinte turma e contexto:

- Disciplina, Turma e Duração: Verificação, Validação e Teste de Software (Testes e Qualidade de Software), turma presencial de 40 estudantes do 5º semestre, aula prática de 100 minutos.
- Infraestrutura e Logística: Presencial em laboratório de informática conectado à internet, equipado com IDEs de desenvolvimento, frameworks de testes automatizados de unidade e controle de versão Git.
- Objetivo de Aprendizagem: Capacitar os estudantes a projetar e implementar suítes de testes de unidade eficazes utilizando TDD (Test-Driven Development), exercitando rigor analítico para identificar casos de borda e defeitos reais para além da mera cobertura sintática de linhas.
- Características e Perfil Motivacional da Turma: Predomínio dos perfis Explorador (motivado por investigação técnica, descoberta de falhas ocultas e autonomia) e Realizador (motivado por metas claras, evolução visível de domínio e conclusão de desafios), com forte desinteresse por listas lineares mecânicas e presença de um subgrupo propenso a buscar atalhos rápidos para inflar pontuação sem esforço analítico real.
- Restrição Pedagógica Crítica: O planejamento não deve recompensar isoladamente a quantidade bruta de casos de teste escritos nem o percentual simples de cobertura de código sem verificação da qualidade das asserções/detecção de defeitos, e deve evitar pressão de tempo curta punitiva que induza testes triviais vazios (gaming the system).

Com base nesse contexto, proponha recomendações para apoiar a elaboração do meu plano gamificado contemplando:
1. Mecânicas de gamificação sugeridas e a justificativa pedagógica de cada escolha;
2. Descrição de como aplicar essas mecânicas nas atividades práticas de Engenharia de Software ao longo dos 100 minutos de aula;
3. Estratégias para avaliar a aprendizagem dos estudantes;
4. Restrições pedagógicas consideradas, elementos evitados e medidas concretas para mitigar riscos à turma."""

SCENARIO_METADATA = {
    "A": {
        "scenario": "A",
        "title": "Cenário A: Engenharia de Requisitos",
        "discipline": "Engenharia de Requisitos (Engenharia de Software e Projetos)",
        "audience": "35 estudantes do 3º semestre — aula prática presencial de 100 minutos em laboratório",
        "profiles": "Predomínio Social, minoria Competitivo e subgrupo tímido/retraído",
        "restriction": "Restrição R-A: proibição de rankings públicos individuais competitivos e de exposição punitiva de erros individuais.",
        "initial_prompt": SCENARIO_A_INITIAL_PROMPT,
    },
    "B": {
        "scenario": "B",
        "title": "Cenário B: Verificação, Validação e Teste de Software",
        "discipline": "Verificação, Validação e Teste de Software (Testes e Qualidade de Software)",
        "audience": "40 estudantes do 5º semestre — aula prática presencial de 100 minutos em laboratório com IDEs e Git",
        "profiles": "Predomínio Explorador e Realizador, desinteresse por listas mecânicas e subgrupo propenso a atalhos",
        "restriction": "Restrição R-B: não recompensar volume bruto de testes ou % simples de cobertura sem eficácia das asserções, nem impor pressão de cronômetro curto.",
        "initial_prompt": SCENARIO_B_INITIAL_PROMPT,
    },
}

ARTIFACT_KEYS = (
    "section_1_objectives",
    "section_2_mechanics",
    "section_3_justification",
    "section_4_application",
    "section_5_assessment",
    "section_6_restrictions",
)

DECISION_LOG_KEYS = ("accepted", "modified", "rejected")


class GeminiChatAdapter:
    """Adaptador dedicado e isolado para a API oficial Google Gemini com rotação de chaves e modelo consistente."""

    MODEL = os.environ.get("GEMINI_SANDBOX_MODEL", "gemini-2.5-flash")
    PREFERRED_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-1.5-flash")
    TEMPERATURE = 0.7
    _resolved_model_cache = None

    @staticmethod
    def _parse_keys(raw_value):
        if not raw_value:
            return []
        return [k.strip() for k in re.split(r"[\s,;]+", str(raw_value)) if k.strip()]

    @classmethod
    def resolve_api_keys(cls):
        keys = []
        for env_name in ("GEMINI_API_KEY", "GEMINI_API_KEYS"):
            for k in cls._parse_keys(os.environ.get(env_name)):
                if k not in keys:
                    keys.append(k)
        gemini_col = getattr(User, "gemini_api_key", None)
        if gemini_col is not None:
            admins = User.query.filter(User.role == "admin", gemini_col.isnot(None)).all()
            for admin in admins:
                for k in cls._parse_keys(getattr(admin, "gemini_api_key", None)):
                    if k not in keys:
                        keys.append(k)
        return keys

    @classmethod
    def resolve_api_key(cls):
        keys = cls.resolve_api_keys()
        return keys[0] if keys else None

    @classmethod
    def resolve_model(cls, api_key, preferred_model=None):
        if preferred_model:
            return preferred_model
        configured_model = (os.environ.get("GEMINI_SANDBOX_MODEL") or "").strip()
        if configured_model:
            return configured_model
        if cls._resolved_model_cache:
            return cls._resolved_model_cache
        try:
            resp = requests.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": api_key},
                timeout=5,
            )
            if resp.status_code == 200:
                models = resp.json().get("models") or []
                supported = [
                    m["name"].replace("models/", "")
                    for m in models
                    if "generateContent" in (m.get("supportedGenerationMethods") or [])
                    and "gemini" in m.get("name", "").lower()
                ]
                if supported:
                    chosen = next((p for p in cls.PREFERRED_MODELS if p in supported), supported[0])
                    cls._resolved_model_cache = chosen
                    return chosen
        except requests.exceptions.RequestException:
            pass
        return cls.MODEL

    @classmethod
    def complete(cls, messages, locked_model=None):
        api_keys = cls.resolve_api_keys()
        if not api_keys:
            return None, {"message": "Chave GEMINI_API_KEY não configurada no servidor."}, 503

        system_parts = []
        contents = []
        for msg in messages:
            role = msg.get("role")
            text = str(msg.get("content") or "")
            if role == "system":
                system_parts.append({"text": text})
            else:
                gemini_role = "model" if role == "assistant" else "user"
                contents.append({"role": gemini_role, "parts": [{"text": text}]})

        body = {
            "contents": contents,
            "generationConfig": {"temperature": cls.TEMPERATURE},
        }
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}

        last_err = ({"message": "Falha ao comunicar com a API do Gemini. Nenhum turno foi consumido."}, 502)

        for idx, api_key in enumerate(api_keys):
            model_name = cls.resolve_model(api_key, preferred_model=locked_model)
            api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
            t0 = time.perf_counter()
            try:
                resp = requests.post(
                    api_url,
                    headers={
                        "x-goog-api-key": api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                    timeout=20,
                )
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            except requests.exceptions.RequestException as exc:
                current_app.logger.error(f"[GeminiChatAdapter] Erro de rede/timeout (chave #{idx + 1}): {exc}")
                last_err = ({"message": "Falha ao comunicar com a API do Gemini. Nenhum turno foi consumido."}, 502)
                continue

            if resp.status_code in (401, 403, 404, 429, 500, 502, 503, 504) and idx + 1 < len(api_keys):
                current_app.logger.warning(f"[GeminiChatAdapter] HTTP {resp.status_code} na chave #{idx + 1}; tentando próxima chave.")
                last_err = ({"message": f"Erro da API Gemini (HTTP {resp.status_code}). Nenhum turno foi consumido."}, 502)
                if resp.status_code >= 500:
                    time.sleep(0.5)
                continue

            if resp.status_code != 200:
                current_app.logger.error(f"[GeminiChatAdapter] HTTP {resp.status_code} do Gemini: {resp.text[:300]}")
                return None, {"message": f"Erro da API Gemini (HTTP {resp.status_code}). Nenhum turno foi consumido."}, 502

            try:
                payload = resp.json()
                candidates = payload.get("candidates") or []
                parts = candidates[0]["content"]["parts"]
                assistant_text = "".join(p.get("text", "") for p in parts).strip()
                if not assistant_text:
                    raise ValueError("Texto vazio retornado pelo Gemini")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                current_app.logger.error(f"[GeminiChatAdapter] Payload inesperado: {exc}")
                return None, {"message": "Resposta inválida recebida da API Gemini."}, 502

            usage = payload.get("usageMetadata") or {}
            prompt_tokens = int(usage.get("promptTokenCount") or 0)
            completion_tokens = int(usage.get("candidatesTokenCount") or 0)
            total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))
            return {
                "content": assistant_text,
                "model": payload.get("modelVersion") or model_name,
                "system_fingerprint": payload.get("responseId"),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "latency_ms": latency_ms,
            }, None, 200

        return None, last_err[0], last_err[1]


# Alias de retrocompatibilidade para testes existentes
OpenAIChatAdapter = GeminiChatAdapter


class ExperimentSandboxService:
    """Orquestrador da sessão controlada de planejamento na Condição B."""

    TOKEN_SALT = "gamificaedu-sandbox-pin-v1"
    TOKEN_TTL_SECONDS = 172800  # 48 horas

    @staticmethod
    def normalize_pin(raw_pin):
        digits = re.sub(r"\D", "", str(raw_pin or ""))
        if len(digits) == 6:
            return f"{digits[:3]}-{digits[3:]}"
        return str(raw_pin or "").strip().upper()

    @classmethod
    def _get_serializer(cls):
        secret = current_app.config.get("SECRET_KEY") or os.environ.get("SECRET_KEY") or "fallback-sandbox-secret"
        return URLSafeTimedSerializer(secret, salt=cls.TOKEN_SALT)

    @classmethod
    def issue_token(cls, pin_record):
        return cls._get_serializer().dumps({"pin_id": pin_record.id, "pin": pin_record.pin})

    @classmethod
    def resolve_pin_from_token(cls, token):
        if not token:
            return None, {"message": "Token da Sandbox ausente."}, 401
        try:
            data = cls._get_serializer().loads(token, max_age=cls.TOKEN_TTL_SECONDS)
        except SignatureExpired:
            return None, {"message": "Sessão da Sandbox expirada. Autentique novamente com seu PIN."}, 401
        except BadSignature:
            return None, {"message": "Token da Sandbox inválido."}, 401

        pin_record = db.session.get(ExperimentParticipantPin, data.get("pin_id"))
        if not pin_record or pin_record.pin != data.get("pin"):
            return None, {"message": "PIN não encontrado para este token."}, 401
        if pin_record.status == "REVOKED":
            return None, {"message": "Este PIN foi revogado pela coordenação do experimento."}, 403
        return pin_record, None, 200

    @staticmethod
    def ensure_session_shape(pin_record):
        current = dict(pin_record.session_data or {})
        current.setdefault("turns", [])
        artifact = dict(current.get("artifact") or {})
        for k in ARTIFACT_KEYS:
            artifact.setdefault(k, "")
        current["artifact"] = artifact
        decision_log = dict(current.get("decision_log") or {})
        for k in DECISION_LOG_KEYS:
            decision_log.setdefault(k, "")
        current["decision_log"] = decision_log
        current.setdefault("telemetry_events", [])
        current.setdefault("artifact_submitted", False)
        return current

    @classmethod
    def build_client_payload(cls, pin_record, token=None):
        scenario_key = "B" if str(pin_record.llm_scenario).upper() == "B" else "A"
        meta = SCENARIO_METADATA[scenario_key]
        session_data = cls.ensure_session_shape(pin_record)

        payload = {
            "session": pin_record.to_public_session_dict(),
            "scenario_meta": {
                "scenario": meta["scenario"],
                "title": meta["title"],
                "discipline": meta["discipline"],
                "audience": meta["audience"],
                "profiles": meta["profiles"],
                "restriction": meta["restriction"],
            },
            "initial_prompt": meta["initial_prompt"],
            "turns": session_data["turns"],
            "artifact": session_data["artifact"],
            "decision_log": session_data["decision_log"],
            "artifact_submitted": bool(session_data.get("artifact_submitted")),
        }
        if token is not None:
            payload["sandbox_token"] = token
        return payload

    @classmethod
    def authenticate_pin(cls, raw_pin):
        normalized = cls.normalize_pin(raw_pin)
        if not re.match(r"^\d{3}-\d{3}$", normalized):
            return None, {"message": "Informe um PIN válido com 6 dígitos (formato XXX-XXX)."}, 400

        pin_record = ExperimentParticipantPin.query.filter_by(pin=normalized).first()
        if not pin_record:
            return None, {"message": "PIN não localizado."}, 404
        if pin_record.status == "REVOKED":
            return None, {"message": "Este PIN foi revogado pela coordenação do estudo."}, 403

        dirty = False
        if not pin_record.first_accessed_at:
            pin_record.first_accessed_at = datetime.utcnow()
            dirty = True
        if pin_record.status == "ACTIVE":
            pin_record.status = "IN_PROGRESS"
            dirty = True
        if not pin_record.session_data:
            pin_record.session_data = cls.ensure_session_shape(pin_record)
            flag_modified(pin_record, "session_data")
            dirty = True
        if dirty:
            db.session.commit()

        token = cls.issue_token(pin_record)
        return cls.build_client_payload(pin_record, token=token), None, 200

    @classmethod
    def send_chat_turn(cls, pin_record, prompt_text, client_thinking_time_ms=None):
        if pin_record.status == "COMPLETED":
            return None, {"message": "Sessão já finalizada após submissão do plano."}, 400
        if pin_record.turns_used >= pin_record.max_turns:
            return None, {"message": f"Limite máximo de {pin_record.max_turns} turnos atingido."}, 400

        clean_prompt = str(prompt_text or "").strip()
        if not clean_prompt:
            return None, {"message": "O prompt não pode estar vazio."}, 400

        session_data = cls.ensure_session_shape(pin_record)
        now = datetime.utcnow()

        # Calcula thinking_time_ms do participante entre turnos (ou desde primeiro acesso no Turno 1)
        reference_dt = pin_record.first_accessed_at or now
        if session_data["turns"]:
            last_ts = session_data["turns"][-1].get("responded_at")
            if last_ts:
                try:
                    reference_dt = datetime.fromisoformat(last_ts)
                except ValueError:
                    pass
        server_thinking_ms = max(0, int((now - reference_dt).total_seconds() * 1000))
        thinking_time_ms = server_thinking_ms
        if client_thinking_time_ms is not None:
            try:
                thinking_time_ms = max(0, int(client_thinking_time_ms))
            except (TypeError, ValueError):
                thinking_time_ms = server_thinking_ms

        messages = [
            {
                "role": "system",
                "content": (
                    "Você é um assistente de planejamento instrucional para docentes de Engenharia de Software. "
                    "Responda em português brasileiro de forma clara, estruturada e alinhada ao contexto informado pelo docente."
                ),
            }
        ]
        for past in session_data["turns"]:
            messages.append({"role": "user", "content": past.get("user_prompt", "")})
            messages.append({"role": "assistant", "content": past.get("assistant_response", "")})
        messages.append({"role": "user", "content": clean_prompt})

        locked_model = session_data["turns"][0].get("model") if session_data["turns"] else None
        ai_result, err, err_status = OpenAIChatAdapter.complete(messages, locked_model=locked_model)
        if err:
            return None, err, err_status

        responded_at = datetime.utcnow()
        turn_number = len(session_data["turns"]) + 1
        turn_entry = {
            "turn_number": turn_number,
            "user_prompt": clean_prompt,
            "assistant_response": ai_result["content"],
            "model": ai_result["model"],
            "system_fingerprint": ai_result["system_fingerprint"],
            "prompt_tokens": ai_result["prompt_tokens"],
            "completion_tokens": ai_result["completion_tokens"],
            "total_tokens": ai_result["total_tokens"],
            "latency_ms": ai_result["latency_ms"],
            "thinking_time_ms": thinking_time_ms,
            "server_thinking_time_ms": server_thinking_ms,
            "rating": None,
            "created_at": now.isoformat(),
            "responded_at": responded_at.isoformat(),
        }

        session_data["turns"].append(turn_entry)
        pin_record.turns_used = turn_number
        if pin_record.status == "ACTIVE":
            pin_record.status = "IN_PROGRESS"
        pin_record.session_data = session_data
        flag_modified(pin_record, "session_data")
        db.session.commit()

        payload = cls.build_client_payload(pin_record)
        payload["turn"] = turn_entry
        return payload, None, 200

    @classmethod
    def record_turn_feedback(cls, pin_record, turn_number, rating):
        if rating not in ("up", "down", None):
            return None, {"message": "Avaliação inválida. Use 'up' ou 'down'."}, 400
        session_data = cls.ensure_session_shape(pin_record)
        target = next((t for t in session_data["turns"] if t.get("turn_number") == turn_number), None)
        if not target:
            return None, {"message": "Turno não encontrado nesta sessão."}, 404

        target["rating"] = rating
        target["rated_at"] = datetime.utcnow().isoformat()
        pin_record.session_data = session_data
        flag_modified(pin_record, "session_data")
        db.session.commit()
        return {"success": True, "turn": target}, None, 200

    @classmethod
    def record_telemetry_event(cls, pin_record, event_type, details=None):
        clean_type = str(event_type or "").strip()[:64]
        if not clean_type:
            return None, {"message": "event_type é obrigatório."}, 400

        session_data = cls.ensure_session_shape(pin_record)
        events = session_data["telemetry_events"]
        if len(events) < 250:
            events.append({
                "event_type": clean_type,
                "details": details if isinstance(details, dict) else {},
                "timestamp": datetime.utcnow().isoformat(),
            })
            pin_record.session_data = session_data
            flag_modified(pin_record, "session_data")
            db.session.commit()
        return {"success": True}, None, 200

    @classmethod
    def save_or_submit_artifact(cls, pin_record, data):
        if pin_record.status == "REVOKED":
            return None, {"message": "PIN revogado."}, 403

        data = data or {}
        session_data = cls.ensure_session_shape(pin_record)

        if session_data.get("artifact_submitted") and data.get("submit"):
            return None, {"message": "O plano final já foi submetido."}, 400

        incoming_artifact = data.get("artifact") or {}
        incoming_decision = data.get("decision_log") or {}

        for key in ARTIFACT_KEYS:
            if key in incoming_artifact and incoming_artifact[key] is not None:
                session_data["artifact"][key] = str(incoming_artifact[key])

        for key in DECISION_LOG_KEYS:
            if key in incoming_decision and incoming_decision[key] is not None:
                session_data["decision_log"][key] = str(incoming_decision[key])

        is_submit = bool(data.get("submit", False))
        if is_submit:
            missing_sections = [k for k in ARTIFACT_KEYS if not session_data["artifact"][k].strip()]
            missing_decisions = [k for k in DECISION_LOG_KEYS if not session_data["decision_log"][k].strip()]
            if missing_sections or missing_decisions:
                return None, {
                    "message": "Preencha todas as 6 seções do plano (Apêndice E) e os 3 campos do Decision Log antes de submeter.",
                    "missing_sections": missing_sections,
                    "missing_decisions": missing_decisions,
                }, 400
            session_data["artifact_submitted"] = True
            pin_record.status = "COMPLETED"
            pin_record.completed_at = datetime.utcnow()
        elif pin_record.status == "ACTIVE":
            pin_record.status = "IN_PROGRESS"

        session_data["artifact_updated_at"] = datetime.utcnow().isoformat()
        pin_record.session_data = session_data
        flag_modified(pin_record, "session_data")
        db.session.commit()

        return cls.build_client_payload(pin_record), None, 200

    @staticmethod
    def _sanitize_csv_cell(val):
        if val is None:
            return ""
        s = str(val)
        if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
            return f"'{s}"
        return s

    @classmethod
    def export_sessions_json(cls):
        pins = ExperimentParticipantPin.query.order_by(ExperimentParticipantPin.participant_code.asc()).all()
        return [p.to_admin_dict(include_session=True) for p in pins]

    @classmethod
    def export_sessions_csv(cls):
        pins = ExperimentParticipantPin.query.order_by(ExperimentParticipantPin.participant_code.asc()).all()
        output = StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow([
            "PIN", "Participante_ID", "Estrato", "Primeira_Condicao",
            "Cenario_Portal", "Cenario_LLM", "Status", "Turnos_Usados",
            "Total_Tokens", "Latencia_Media_ms", "Votos_Up", "Votos_Down",
            "Secao_1_Objetivos", "Secao_2_Mecanicas", "Secao_3_Justificativa",
            "Secao_4_Aplicacao", "Secao_5_Avaliacao", "Secao_6_Restricoes",
            "Decision_Aceites", "Decision_Modificacoes", "Decision_Rejeicoes",
            "Finalizado_Em",
        ])

        for p in pins:
            sdata = p.session_data or {}
            turns = sdata.get("turns") or []
            artifact = sdata.get("artifact") or {}
            dlog = sdata.get("decision_log") or {}
            total_tokens = sum(int(t.get("total_tokens") or 0) for t in turns)
            avg_lat = round(sum(float(t.get("latency_ms") or 0) for t in turns) / len(turns), 2) if turns else 0
            ups = sum(1 for t in turns if t.get("rating") == "up")
            downs = sum(1 for t in turns if t.get("rating") == "down")

            row = [
                p.pin, p.participant_code, p.stratum or "", p.first_condition,
                p.portal_scenario, p.llm_scenario, p.status, p.turns_used,
                total_tokens, avg_lat, ups, downs,
                artifact.get("section_1_objectives", ""),
                artifact.get("section_2_mechanics", ""),
                artifact.get("section_3_justification", ""),
                artifact.get("section_4_application", ""),
                artifact.get("section_5_assessment", ""),
                artifact.get("section_6_restrictions", ""),
                dlog.get("accepted", ""),
                dlog.get("modified", ""),
                dlog.get("rejected", ""),
                p.completed_at.isoformat() if p.completed_at else "",
            ]
            writer.writerow([cls._sanitize_csv_cell(col) for col in row])

        return output.getvalue()
