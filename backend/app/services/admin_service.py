"""
Serviço de Administração (AdminService)
Encapsula lógicas pesadas consumidas pelo painel do administrador,
como processamento em lote de CSVs e integração com APIs externas de geolocalização.
"""

import requests
import csv
import math
import re
import secrets
from io import StringIO
from datetime import datetime, timedelta
from sqlalchemy import func, cast, Numeric
from flask import current_app

from ..models import db, User, EventLog, Activity, ActivityProgress, Purchase, TeacherAccessCode, ExperimentParticipantPin
from ..utils.text_sanitizer import clean_text
from ..utils.email_sender import send_teacher_code_email, send_experiment_pin_email

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AdminService:
    @staticmethod
    def get_user_locations_data():
        """
        Retorna todos os usuários com coordenadas válidas priorizando o cache
        persistido no banco (User.cached_*).
        - Realiza no máximo 3 chamadas externas ao Nominatim por requisição (timeout 3s)
          e persiste o resultado no banco.
        - Nunca descarta coordenadas válidas se o serviço externo falhar (HTTP 403/timeout).
        """
        users_with_location = User.query.filter(
            User.last_known_latitude.isnot(None),
            User.last_known_longitude.isnot(None)
        ).all()

        locations_data = []
        geo_cache = {}
        external_calls = 0
        max_external_calls = 3
        db_dirty = False

        for user in users_with_location:
            try:
                lat = float(user.last_known_latitude)
                lon = float(user.last_known_longitude)
            except (TypeError, ValueError):
                continue

            if not (math.isfinite(lat) and math.isfinite(lon)):
                continue
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                continue

            if user.cached_city:
                address = {
                    'city': user.cached_city,
                    'state': user.cached_state or 'N/A',
                    'country': user.cached_country or 'N/A',
                    'suburb': user.cached_suburb or 'N/A',
                }
            else:
                cache_key = f"{lat:.4f},{lon:.4f}"
                if cache_key in geo_cache:
                    address = geo_cache[cache_key]
                elif external_calls < max_external_calls:
                    external_calls += 1
                    try:
                        geo_url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}"
                        headers = {'User-Agent': 'GamificaEdu-PhD-Research/2.1 (contato@gamificaedu.com.br)'}
                        geo_res = requests.get(geo_url, headers=headers, timeout=3)
                        geo_res.raise_for_status()
                        geo_data = geo_res.json().get('address', {})

                        resolved_city = geo_data.get('city') or geo_data.get('town') or geo_data.get('village') or 'Coordenada registrada'
                        resolved_state = geo_data.get('state') or 'N/A'
                        resolved_country = geo_data.get('country') or 'N/A'
                        resolved_suburb = geo_data.get('suburb') or 'N/A'

                        address = {
                            'city': resolved_city,
                            'state': resolved_state,
                            'country': resolved_country,
                            'suburb': resolved_suburb,
                        }
                        geo_cache[cache_key] = address

                        user.cached_city = resolved_city
                        user.cached_state = resolved_state
                        user.cached_country = resolved_country
                        user.cached_suburb = resolved_suburb
                        db_dirty = True
                    except requests.exceptions.RequestException as e:
                        current_app.logger.warning(f"Fallback de geocodificação para user {user.id}: {e}")
                        address = {
                            'city': 'Coordenada registrada',
                            'state': 'N/A',
                            'country': 'N/A',
                            'suburb': 'N/A',
                        }
                else:
                    address = {
                        'city': 'Coordenada registrada',
                        'state': 'N/A',
                        'country': 'N/A',
                        'suburb': 'N/A',
                    }

            locations_data.append({
                "user_id": user.id,
                "user_name": user.name,
                "latitude": lat,
                "longitude": lon,
                "city": address.get('city') or 'Coordenada registrada',
                "state": address.get('state') or 'N/A',
                "country": address.get('country') or 'N/A',
                "suburb": address.get('suburb') or 'N/A',
                "last_update": user.last_location_update.isoformat() if user.last_location_update else None
            })

        if db_dirty:
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                current_app.logger.warning(f"Erro ao persistir cache de localização: {e}")

        return locations_data

    @staticmethod
    def create_direct_teacher_code(name, email, send_email=True, admin_user_id=None):
        clean_name = clean_text((name or '').strip(), context='chat')
        clean_email = (email or '').strip().lower()

        if not clean_name or len(clean_name) < 2:
            return None, {"message": "Informe um nome válido para o professor."}, 400
        if not clean_email or not EMAIL_REGEX.match(clean_email):
            return None, {"message": "Informe um e-mail válido."}, 400

        unique_suffix = secrets.token_hex(4).upper()
        access_code = f"PROF-{unique_suffix[:4]}-{unique_suffix[4:]}"

        teacher_code = TeacherAccessCode.query.filter_by(email=clean_email, is_used=False).first()
        if not teacher_code:
            teacher_code = TeacherAccessCode(
                name=clean_name,
                email=clean_email,
                code=access_code,
                is_used=False
            )
            db.session.add(teacher_code)
        else:
            teacher_code.name = clean_name
            teacher_code.code = access_code

        db.session.flush()

        if admin_user_id:
            db.session.add(EventLog(
                user_id=admin_user_id,
                action='teacher_code_direct_created',
                section='admin',
                details={'teacher_code_id': teacher_code.id}
            ))

        db.session.commit()

        email_sent = False
        if send_email:
            try:
                email_sent = bool(send_teacher_code_email(clean_email, access_code, clean_name))
            except Exception as e:
                current_app.logger.warning(f"[EMAIL FALLBACK] Falha ao enviar código docente: {e}")

        return {
            "success": True,
            "teacher_code": teacher_code.to_dict(),
            "email_sent": email_sent,
            "message": f"Código institucional {access_code} gerado com sucesso."
        }, None, 201

    @staticmethod
    def _generate_unique_experiment_pin():
        for _ in range(30):
            candidate = f"{secrets.randbelow(1000):03d}-{secrets.randbelow(1000):03d}"
            if not ExperimentParticipantPin.query.filter_by(pin=candidate).first():
                return candidate
        raise RuntimeError("Não foi possível gerar um PIN experimental único.")

    @staticmethod
    def create_experiment_pin(data, admin_user_id=None):
        data = data or {}
        clean_name = clean_text((data.get('name') or '').strip(), context='chat')
        clean_email = (data.get('email') or '').strip().lower()
        participant_code = (data.get('participant_code') or '').strip()[:30]
        stratum = (data.get('stratum') or '').strip()[:40] or None
        llm_scenario = str(data.get('llm_scenario') or 'A').strip().upper()
        portal_scenario = str(data.get('portal_scenario') or ('B' if llm_scenario == 'A' else 'A')).strip().upper()
        first_condition = str(data.get('first_condition') or 'PORTAL').strip().upper()
        send_email = bool(data.get('send_email', True))

        try:
            max_turns = int(data.get('max_turns', 4))
        except (TypeError, ValueError):
            return None, {"message": "max_turns inválido."}, 400

        if not clean_name or len(clean_name) < 2:
            return None, {"message": "Informe o nome do participante."}, 400
        if not clean_email or not EMAIL_REGEX.match(clean_email):
            return None, {"message": "Informe um e-mail válido."}, 400
        if not participant_code:
            return None, {"message": "Informe o identificador do participante (ex: P0, P1..P6)."}, 400
        if llm_scenario not in ('A', 'B') or portal_scenario not in ('A', 'B'):
            return None, {"message": "Cenário deve ser 'A' ou 'B'."}, 400
        if first_condition not in ('PORTAL', 'LLM'):
            return None, {"message": "first_condition deve ser 'PORTAL' ou 'LLM'."}, 400
        if not (1 <= max_turns <= 10):
            return None, {"message": "max_turns deve estar entre 1 e 10."}, 400

        pin_value = AdminService._generate_unique_experiment_pin()
        pin_record = ExperimentParticipantPin(
            pin=pin_value,
            participant_code=participant_code,
            stratum=stratum,
            name=clean_name,
            email=clean_email,
            llm_scenario=llm_scenario,
            portal_scenario=portal_scenario,
            first_condition=first_condition,
            max_turns=max_turns,
            turns_used=0,
            status='ACTIVE',
            email_sent=False,
            session_data={}
        )
        db.session.add(pin_record)
        db.session.flush()

        if send_email:
            try:
                pin_record.email_sent = bool(
                    send_experiment_pin_email(clean_email, pin_value, clean_name, participant_code, llm_scenario)
                )
            except Exception as e:
                current_app.logger.warning(f"[EMAIL FALLBACK] Falha ao enviar PIN experimental: {e}")

        if admin_user_id:
            db.session.add(EventLog(
                user_id=admin_user_id,
                action='experiment_pin_created',
                section='admin',
                details={
                    'pin_id': pin_record.id,
                    'participant_code': participant_code,
                    'llm_scenario': llm_scenario,
                    'first_condition': first_condition
                }
            ))

        db.session.commit()
        return {
            "success": True,
            "pin": pin_record.to_admin_dict(),
            "message": f"PIN {pin_value} gerado para {participant_code}."
        }, None, 201

    @staticmethod
    def reset_experiment_pin(pin_id):
        pin_record = ExperimentParticipantPin.query.get(pin_id)
        if not pin_record:
            return None, {"message": "PIN não encontrado."}, 404
        pin_record.turns_used = 0
        pin_record.status = 'ACTIVE'
        pin_record.first_accessed_at = None
        pin_record.completed_at = None
        pin_record.session_data = {}
        db.session.commit()
        return {"success": True, "pin": pin_record.to_admin_dict()}, None, 200

    @staticmethod
    def revoke_experiment_pin(pin_id):
        pin_record = ExperimentParticipantPin.query.get(pin_id)
        if not pin_record:
            return None, {"message": "PIN não encontrado."}, 404
        pin_record.status = 'REVOKED'
        db.session.commit()
        return {"success": True, "pin": pin_record.to_admin_dict()}, None, 200

    @staticmethod
    def generate_csv_logs(search_user=None, filter_action=None, start_date_str=None, end_date_str=None):
        """
        Constrói e exporta um arquivo CSV contendo os logs do sistema (EventLog).
        - Utiliza Yield e StringIO para gerar as linhas sob demanda (streaming),
          evitando sobrecarregar a memória RAM do servidor com arrays imensos.
        - Aplica filtros opcionais por usuário, ação e período de tempo.
        """
        query = db.session.query(
            EventLog, User.name, User.email, User.role
        ).join(User, User.id == EventLog.user_id)

        if search_user: 
            query = query.filter(User.name.ilike(f'%{search_user}%'))
        if filter_action: 
            query = query.filter(EventLog.action == filter_action)
        
        if start_date_str:
            try:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
                query = query.filter(EventLog.created_at >= start_date)
            except ValueError: 
                pass
                
        if end_date_str:
            try:
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d') + timedelta(days=1)
                query = query.filter(EventLog.created_at < end_date)
            except ValueError: 
                pass
        
        query = query.order_by(EventLog.created_at.desc())
        logs = query.all()

        def _sanitize_csv_cell(val):
            """Evita CSV / Formula Injection (VULN-22) prefixando com apóstrofo se iniciar com caracteres de fórmula."""
            if val is None:
                return ''
            str_val = str(val)
            if str_val and str_val[0] in ('=', '+', '-', '@', '\t', '\r'):
                return f"'{str_val}"
            return str_val

        def generate():
            data = StringIO()
            writer = csv.writer(data, delimiter=';')
            writer.writerow(['ID_Log', 'Data_Hora', 'Usuario', 'Email', 'Role', 'Secao', 'Acao', 'Detalhes_JSON', 'IP'])
            yield data.getvalue()
            data.seek(0)
            data.truncate(0)

            for log, user_name, user_email, user_role in logs:
                writer.writerow([
                    _sanitize_csv_cell(log.id),
                    _sanitize_csv_cell(log.created_at.strftime('%Y-%m-%d %H:%M:%S')),
                    _sanitize_csv_cell(user_name),
                    _sanitize_csv_cell(user_email),
                    _sanitize_csv_cell(user_role),
                    _sanitize_csv_cell(log.section),
                    _sanitize_csv_cell(log.action),
                    _sanitize_csv_cell(log.details),
                    _sanitize_csv_cell(log.ip_address)
                ])
                yield data.getvalue()
                data.seek(0)
                data.truncate(0)

        return generate()
