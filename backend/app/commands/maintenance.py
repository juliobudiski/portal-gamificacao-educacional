# backend/app/commands/maintenance.py

import click
from flask.cli import with_appcontext
from app import db
from app.models import Medal, UserUnlockedMedal

@click.command('prune-medals')
@with_appcontext
def prune_medals_command():
    """
    Remove do banco de dados todas as medalhas que não sejam as 4 oficiais.
    Útil para limpar medalhas 'fantasmas' de versões anteriores.
    """
    # A Lista de Ouro - Apenas estas devem sobreviver
    ALLOWED_MEDALS = [
        "Medalha do Explorador",
        "Medalha do Inspetor",
        "Medalha do Velocista",
        "Medalha \"Fênix\""
    ]

    print(f"--- Iniciando limpeza de medalhas ---")
    print(f"Permitidas: {ALLOWED_MEDALS}")

    # Busca todas as medalhas que NÃO estão na lista permitida
    # O uso do notin_ é o jeito SQLalchemy de fazer "WHERE name NOT IN (...)"
    medals_to_delete = Medal.query.filter(Medal.name.notin_(ALLOWED_MEDALS)).all()

    if not medals_to_delete:
        print("Nenhuma medalha obsoleta encontrada. O banco já está limpo.")
        return

    count = 0
    for medal in medals_to_delete:
        print(f"Removendo medalha obsoleta: {medal.name}...")
        
        # 1. Primeiro removemos as associações (quem ganhou essa medalha)
        # para evitar erro de Foreign Key
        unlocks_deleted = UserUnlockedMedal.query.filter_by(medal_id=medal.id).delete()
        if unlocks_deleted > 0:
            print(f"  -> {unlocks_deleted} registros de desbloqueio removidos para esta medalha.")

        # 2. Removemos a medalha em si
        db.session.delete(medal)
        count += 1

    try:
        db.session.commit()
        print(f"\nSUCESSO: {count} medalhas obsoletas foram removidas permanentemente.")
    except Exception as e:
        db.session.rollback()
        print(f"\nERRO: Falha ao limpar banco de dados: {e}")

def auto_upgrade_contact_schema(app):
    """
    Garante que colunas e tabelas críticas adicionadas após o deploy inicial existam no banco.
    Executado de forma segura, idempotente e não destrutiva no startup (PostgreSQL e SQLite).
    """
    with app.app_context():
        try:
            from sqlalchemy import inspect, text
            from app.models import ContactMessage, TeacherAccessCode, ExperimentParticipantPin

            inspector = inspect(db.engine)

            # 1. Tabela contact_messages + colunas status/access_code
            try:
                if not inspector.has_table('contact_messages'):
                    ContactMessage.__table__.create(db.engine, checkfirst=True)
                    print("✅ [DB AUTO-MIGRATE] Tabela contact_messages criada com sucesso.")
                else:
                    columns = [c['name'] for c in inspector.get_columns('contact_messages')]
                    with db.engine.connect() as conn:
                        if 'status' not in columns:
                            print("⚠️ [DB AUTO-MIGRATE] Adicionando coluna 'status' em contact_messages...")
                            conn.execute(text("ALTER TABLE contact_messages ADD COLUMN status VARCHAR(50) DEFAULT 'Pendente' NOT NULL;"))
                            conn.commit()
                            print("✅ [DB AUTO-MIGRATE] Coluna 'status' adicionada com sucesso.")
                        if 'access_code' not in columns:
                            print("⚠️ [DB AUTO-MIGRATE] Adicionando coluna 'access_code' em contact_messages...")
                            conn.execute(text("ALTER TABLE contact_messages ADD COLUMN access_code VARCHAR(100);"))
                            conn.commit()
                            print("✅ [DB AUTO-MIGRATE] Coluna 'access_code' adicionada com sucesso.")
            except Exception as e:
                print(f"⚠️ [DB AUTO-MIGRATE] Aviso em contact_messages: {e}")

            # 2. Coluna 'status' na tabela 'user'
            try:
                if inspector.has_table('user'):
                    user_columns = [c['name'] for c in inspector.get_columns('user')]
                    if 'status' not in user_columns:
                        print("⚠️ [DB AUTO-MIGRATE] Adicionando coluna 'status' em user...")
                        with db.engine.connect() as conn:
                            conn.execute(text("ALTER TABLE \"user\" ADD COLUMN status VARCHAR(20) DEFAULT 'ACTIVE' NOT NULL;"))
                            conn.commit()
                        print("✅ [DB AUTO-MIGRATE] Coluna 'status' adicionada na tabela user com sucesso.")
            except Exception as e:
                print(f"⚠️ [DB AUTO-MIGRATE] Aviso em user: {e}")

            # 3. Tabela teacher_access_codes + coluna 'name'
            try:
                if not inspector.has_table('teacher_access_codes'):
                    TeacherAccessCode.__table__.create(db.engine, checkfirst=True)
                    print("✅ [DB AUTO-MIGRATE] Tabela teacher_access_codes criada com sucesso.")
                else:
                    code_columns = [c['name'] for c in inspector.get_columns('teacher_access_codes')]
                    if 'name' not in code_columns:
                        print("⚠️ [DB AUTO-MIGRATE] Adicionando coluna 'name' em teacher_access_codes...")
                        with db.engine.connect() as conn:
                            conn.execute(text("ALTER TABLE teacher_access_codes ADD COLUMN name VARCHAR(100);"))
                            conn.commit()
                        print("✅ [DB AUTO-MIGRATE] Coluna 'name' adicionada em teacher_access_codes com sucesso.")
            except Exception as e:
                print(f"⚠️ [DB AUTO-MIGRATE] Aviso em teacher_access_codes: {e}")

            # 4. Tabela experiment_participant_pins (Experimento Piloto)
            try:
                if not inspector.has_table('experiment_participant_pins'):
                    ExperimentParticipantPin.__table__.create(db.engine, checkfirst=True)
                    print("✅ [DB AUTO-MIGRATE] Tabela experiment_participant_pins criada com sucesso.")
            except Exception as e:
                print(f"⚠️ [DB AUTO-MIGRATE] Aviso em experiment_participant_pins: {e}")
        except Exception as e:
            print(f"⚠️ [DB AUTO-MIGRATE] Aviso ao sincronizar schema: {e}")

@click.command('sandbox-reset-p0')
@click.option('--pin', default='104-739', show_default=True, help='PIN individual reservado para pré-teste P0.')
@click.option('--create-if-missing', is_flag=True, help='Cria o registro de pré-teste P0 se ainda não existir.')
@with_appcontext
def sandbox_reset_p0_command(pin, create_if_missing):
    """
    Zera com segurança exclusivamente a sessão de pré-teste P0 da Sandbox LLM.
    Nunca altera registros de participantes reais (P1..Pn).
    """
    from app.models import ExperimentParticipantPin
    from app.services.experiment_sandbox_service import ExperimentSandboxService

    norm_pin = ExperimentSandboxService.normalize_pin(pin)
    record = ExperimentParticipantPin.query.filter_by(participant_code='P0').first()
    if not record:
        record = ExperimentParticipantPin.query.filter_by(pin=norm_pin).first()

    if record and record.participant_code != 'P0':
        raise click.ClickException(
            f"Recusado: o PIN informado pertence ao participante '{record.participant_code}', não a 'P0'."
        )

    if not record:
        if not create_if_missing:
            raise click.ClickException(
                f"Sessão P0 não localizada (PIN {norm_pin}). Use --create-if-missing para criar."
            )
        record = ExperimentParticipantPin(
            pin=norm_pin,
            participant_code='P0',
            stratum='pre_teste',
            name='Pre-Teste SBES (P0)',
            email='preteste-p0@gamificaedu.local',
            llm_scenario='A',
            portal_scenario='B',
            first_condition='LLM',
            max_turns=4,
            turns_used=0,
            status='ACTIVE',
            email_sent=False,
            session_data={},
        )
        db.session.add(record)
        db.session.commit()
        click.echo(f"OK: Sessão P0 criada e pronta para pré-teste (PIN={record.pin}, turns_used=0, status=ACTIVE).")
        return

    record.turns_used = 0
    record.status = 'ACTIVE'
    record.first_accessed_at = None
    record.completed_at = None
    record.session_data = {}
    db.session.commit()
    click.echo(f"OK: Sessão P0 resetada com segurança (PIN={record.pin}, turns_used=0, status=ACTIVE).")


def init_app(app):
    app.cli.add_command(prune_medals_command)
    app.cli.add_command(sandbox_reset_p0_command)
    auto_upgrade_contact_schema(app)