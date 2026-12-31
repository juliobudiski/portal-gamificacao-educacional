"""
Serviço de Atividades (ActivityService)
Responsável por encapsular toda a lógica de negócio referente ao ciclo de vida
das atividades gamificadas: criação oficial, gerenciamento de rascunhos (autosave),
cópias, deleção em massa e atribuição a turmas.
"""
from .. import db
from ..models import Activity, ActivityRevision, Tag, EventLog, ActivityProgress, Conversation, ChatMessage, ActivityRating 
from flask import jsonify
import logging
from flask_jwt_extended import jwt_required, current_user, get_jwt_identity
from ..models import StoreItem, Title, UserUnlockedTitle, UserUnlockedMedal, db, Activity, Tag, activity_tag, ActivityRevision, User, Class, Enrollment, Purchase, StoreItem, SlotWin, RouletteWin, StudentResponse, QuizContent, NarrativeContent, LearningContent
from sqlalchemy.orm import noload
from copy import deepcopy
from sqlalchemy import or_
import json
logger = logging.getLogger(__name__)
from ..utils.logging import _log_system_event
from datetime import datetime, timedelta, time

DEFAULT_COSMETICS = [
    {
        "name": "Nome Dourado (Neon)",
        "description": "Destaque seu nome no ranking com um brilho dourado.",
        "price": 750, "icon": "🌟", "item_type": "cosmetic",
        "effect_id": json.dumps({ "type": "color", "color": "#FBBF24", "effect": "neon" }) # Usamos json.dumps
    },
    {
        "name": "Nome Prateado (Neon)",
        "description": "Um visual elegante e prateado para o seu nome no ranking.",
        "price": 500, "icon": "✨", "item_type": "cosmetic",
        "effect_id": json.dumps({ "type": "color", "color": "#D1D5DB", "effect": "neon" })
    }
]

DEFAULT_AVATARS = [
    {
        "name": "Gato Mago",
        "description": "Um companheiro místico para suas aventuras.",
        "price": 300, "icon": "😺", "item_type": "avatar",
        "effect_id": json.dumps({ "url": "/avatars/wizard_cat.webp", "name": "Gato Mago", "promotable": True })
    },
    {
        "name": "Robô Futurista",
        "description": "Tecnologia de ponta para o aluno moderno.",
        "price": 300, "icon": "🤖", "item_type": "avatar",
        "effect_id": json.dumps({ "url": "/avatars/robot.webp", "name": "Robô Futurista", "promotable": False })
    }
]

DEFAULT_TITLES = [
    {
        "name": "O Grande Comprador",
        "description": "Um título para aqueles que investem em seu sucesso na loja.",
        "price": 1200, "icon": "👑", "item_type": "title",
        "effect_id": "TITLE_GRANDE_COMPRADOR"
    }
]

def sync_progression_path_contents(activity_id, progression_path, purge_orphans=False):
    """
    Sincroniza os conteúdos dos passos da trilha (Quiz, Narrativa, Conteúdo Estático)
    com as tabelas filhas relacionais correspondentes (QuizContent, NarrativeContent, LearningContent).
    Garante idempotência e integridade referencial sem duplicação de registros.
    Quando purge_orphans=True, remove registros órfãos que foram excluídos da trilha.
    """
    if not progression_path or not isinstance(progression_path, list):
        return

    active_step_ids = set()

    for step in progression_path:
        content = step.get('content')
        step_id = step.get('id')

        if not content or not step_id:
            continue

        content_type = content.get('type')
        step_id_str = str(step_id)
        active_step_ids.add(step_id_str)

        if content_type == 'quiz':
            quiz = QuizContent.query.filter_by(activity_id=activity_id, step_id=step_id_str).first()
            if not quiz:
                quiz = QuizContent(activity_id=activity_id, step_id=step_id_str)
                db.session.add(quiz)
            quiz.questions = content.get('questions', [])

        elif content_type == 'narrative':
            narrative = NarrativeContent.query.filter_by(activity_id=activity_id, step_id=step_id_str).first()
            if not narrative:
                narrative = NarrativeContent(activity_id=activity_id, step_id=step_id_str)
                db.session.add(narrative)
            narrative.scenario = content.get('scenario', '')
            narrative.characters = content.get('characters', [])
            narrative.dialogue = content.get('dialogue', [])

        elif content_type in ['content', 'learning_material']:
            learning = LearningContent.query.filter_by(activity_id=activity_id, step_id=step_id_str).first()
            if not learning:
                learning = LearningContent(activity_id=activity_id, step_id=step_id_str)
                db.session.add(learning)
            learning.video_url = content.get('video_url', '')
            learning.text_content = content.get('text_content', '')
            learning.material_link = content.get('material_link', '')

    if purge_orphans and active_step_ids:
        QuizContent.query.filter(
            QuizContent.activity_id == activity_id,
            ~QuizContent.step_id.in_(active_step_ids)
        ).delete(synchronize_session=False)

        NarrativeContent.query.filter(
            NarrativeContent.activity_id == activity_id,
            ~NarrativeContent.step_id.in_(active_step_ids)
        ).delete(synchronize_session=False)

        LearningContent.query.filter(
            LearningContent.activity_id == activity_id,
            ~LearningContent.step_id.in_(active_step_ids)
        ).delete(synchronize_session=False)


def create_activity(user, data):
    """
    Cria ou promove um rascunho a uma atividade oficial (is_draft = False).
    Processa o gamificationDesign para instanciar tabelas de Quiz/Narrativa separadamente,
    garantindo a modularidade do conteúdo criado.
    """
    logger.info(f"Usuário ID {user.id} tentando criar uma nova atividade (Batch Creation).")

    if user.role != 'professor':
        return {"message": "Acesso negado"}, 403
    
    activity_planning_data = data.get('activityPlanning', {})
    
    # --- CORREÇÃO: VERIFICA SE JÁ É UM RASCUNHO EXISTENTE ---
    existing_id = data.get('id')
    activity = None
    
    if existing_id:
        activity = db.session.get(Activity, existing_id)
        # Verifica se existe e se pertence ao professor
        if activity and activity.professor_id == user.id:
            logger.info(f"Atualizando rascunho existente ID {activity.id} para oficial.")
            
            # Limpa conteúdos antigos para recriar (Evita duplicação de Quiz/Narrativa)
            QuizContent.query.filter_by(activity_id=activity.id).delete()
            NarrativeContent.query.filter_by(activity_id=activity.id).delete()
            LearningContent.query.filter_by(activity_id=activity.id).delete()
            
            # Se a loja estava vazia (bug antigo), popula agora.
            if not activity.store_items:
                 _populate_default_store(activity.id)
    # --------------------------------------------------------

    try:
        # SE NÃO EXISTE (Novo) -> Instancia
        if not activity:
            activity = Activity(
                professor_id=user.id,
                title=data.get('title') or 'Atividade Sem Título',
                description=data.get('description', ''),
                area_knowledge=data.get('areaKnowledge'),
                is_public=data.get('isPublic', False),
                is_team_activity=activity_planning_data.get('isTeamActivity', False),
                is_draft=False
            )
            db.session.add(activity)
            db.session.flush() # Gera o ID
            _populate_default_store(activity.id) # Popula loja apenas se for novo

        # ATUALIZA CAMPOS (Seja novo ou existente)
        activity.title = data.get('title') or activity.title
        activity.description = data.get('description', '')
        activity.current_scenario = data.get('currentScenario', {})
        activity.desired_scenario = data.get('desiredScenario', {})
        activity.activity_planning = activity_planning_data
        activity.player_profile = data.get('playerProfile', {})
        activity.game_elements = data.get('gameElements', {})
        activity.rewards_offered = data.get('rewardsOffered', {})
        activity.rewarded_actions = data.get('rewardedActions', {})
        activity.gamification_rules = data.get('gamificationRules', {})
        activity.gamification_design = data.get('gamificationDesign', {})
        activity.area_knowledge = data.get('areaKnowledge')
        activity.is_public = data.get('isPublic', False)
        activity.is_team_activity = activity_planning_data.get('isTeamActivity', False)
        
        # O PULO DO GATO: Remove a marcação de rascunho
        activity.is_draft = False 

        # Tratamento de Tags
        if 'tags' in data:
            activity.tags = [] # Limpa tags anteriores
            for tag_name in data['tags']:
                tag = Tag.query.filter_by(name=tag_name).first()
                if not tag:
                    tag = Tag(name=tag_name)
                    db.session.add(tag)
                activity.tags.append(tag)
        
        # 3. PROCESSAMENTO DE CONTEÚDO (Extração e Sincronização com Tabelas)
        gamification_design = data.get('gamificationDesign', {})
        progression_path = gamification_design.get('progression_path', [])
        sync_progression_path_contents(activity.id, progression_path)

        db.session.commit()
        
        _log_system_event(
            user_id=user.id,
            action='activity_created_official',
            activity_id=activity.id,
            details={'title': activity.title}
        )
        
        return {"message": "Atividade salva com sucesso!", "activity": activity.to_dict()}, 201
    
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erro ao salvar atividade (Service): {str(e)}")
        return {"message": f"Erro ao salvar atividade: {str(e)}"}, 500

def update_activity_structure(user, activity_id, data):
    """
    Atualiza especificamente o gamificationDesign de uma atividade.
    Útil para requisições parciais onde apenas a estrutura do tabuleiro muda.
    """
    activity = Activity.query.get(activity_id)

    if not activity:
        return {"message": "Atividade não encontrada"}, 404
    
    if activity.professor_id != user.id:
        return {"message": "Acesso negado."}, 403

    try:
        if 'gamificationDesign' in data:
            activity.gamification_design = data['gamificationDesign']
            progression_path = data['gamificationDesign'].get('progression_path', [])
            sync_progression_path_contents(activity.id, progression_path, purge_orphans=True)
            db.session.commit()
            logger.info(f"Estrutura da atividade ID {activity_id} atualizada.")
            return {"message": "Estrutura salva com sucesso!"}, 200
        else:
            return {"message": "Nenhum dado de estrutura fornecido."}, 400
            
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erro ao atualizar estrutura da atividade ID {activity_id}: {str(e)}")
        return {"message": "Erro interno ao salvar estrutura."}, 500

def update_activity(user, activity_id, data):
    """Atualiza uma atividade existente."""
    activity = db.session.get(Activity, activity_id)

    if not activity:
        return {"message": "Atividade não encontrada"}, 404
    
    if activity.professor_id != user.id:
        return {"message": "Acesso negado. Você não é o dono desta atividade."}, 403

    try:
        # Atualiza todos os campos vindos do frontend
        activity.title = data.get('title', activity.title)
        activity.description = data.get('description', activity.description)
        activity.area_knowledge = data.get('areaKnowledge', activity.area_knowledge)
        activity.is_public = data.get('isPublic', activity.is_public)
        
        # Se o frontend enviar isDraft: false, o backend acata e publica a atividade.
        if 'isDraft' in data:
            activity.is_draft = data['isDraft']
        elif 'is_draft' in data:
            activity.is_draft = data['is_draft']
        
        activity.current_scenario = data.get('currentScenario', activity.current_scenario)
        activity.desired_scenario = data.get('desiredScenario', activity.desired_scenario)
        activity.activity_planning = data.get('activityPlanning', activity.activity_planning)
        activity.player_profile = data.get('playerProfile', activity.player_profile)
        activity.game_elements = data.get('gameElements', activity.game_elements)
        activity.rewards_offered = data.get('rewardsOffered', activity.rewards_offered)
        activity.rewarded_actions = data.get('rewardedActions', activity.rewarded_actions)
        activity.gamification_rules = data.get('gamificationRules', activity.gamification_rules)
        
        # 1. Nossa correção para salvar o tabuleiro de gamificação
        if 'gamificationDesign' in data:
            activity.gamification_design = data['gamificationDesign']
            progression_path = data['gamificationDesign'].get('progression_path', [])
            sync_progression_path_contents(activity.id, progression_path, purge_orphans=True)
        
        # 2. O log de eventos importante da segunda versão
        _log_system_event(
            user_id=user.id,
            action='activity_edited',
            activity_id=activity.id
        )
        
        db.session.commit()
        logger.info(f"Atividade ID {activity_id} atualizada com sucesso pelo usuário ID {user.id}")
        return {"message": "Atividade atualizada com sucesso", "activity": activity.to_dict()}, 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erro ao atualizar atividade ID {activity_id}: {str(e)}")
        return {"message": str(e)}, 500

        
def search_activities(search_term, tags):
    query = Activity.query.filter(Activity.is_public == True)
    
    if search_term:
        query = query.filter(
            (Activity.title.ilike(f'%{search_term}%')) |
            (Activity.description.ilike(f'%{search_term}%'))
        )
    
    if tags:
        query = query.join(Activity.tags).filter(Tag.name.in_(tags))
    
    results = query.all()
    return jsonify([a.to_dict() for a in results])

def create_revision(user, activity_id, data):
    activity = Activity.query.get(activity_id)
    if not activity or activity.professor_id != user.id:
        return {"message": "Acesso negado"}, 403
    
    try:
        revision = ActivityRevision(
            activity_id=activity_id,
            revision_data=activity.to_dict(),  # Salva snapshot atual
            revision_notes=data.get('notes'),
            revised_by_id=user.id
        )
        
        # Atualizar atividade principal
        for field in data.get('updates', {}):
            setattr(activity, field, data['updates'][field])
        
        db.session.add(revision)
        db.session.commit()
        
        return {"message": "Revisão criada"}, 201
    
    except Exception as e:
        db.session.rollback()
        return {"message": str(e)}, 500



def get_activity(user, activity_id):
    current_user_id = get_jwt_identity()
    user = User.query.get(current_user_id)
    activity = Activity.query.get(activity_id)

    if not user:
        return jsonify({"message": "Usuário não encontrado."}), 404

    if not activity:
        return jsonify({"message": "Atividade não encontrada."}), 404

    # Lógica de autorização: quem pode ver a atividade?
    is_owner = activity.professor_id == user.id
    is_public = activity.is_public
    is_enrolled_student = user.role == 'aluno' and activity.class_id and Enrollment.query.filter_by(student_id=user.id, class_id=activity.class_id).first()

    # Permite o acesso se o usuário for o dono, a atividade for pública, ou se for um aluno matriculado
    if not (is_owner or is_public or is_enrolled_student):
        return jsonify({"message": "Acesso negado."}), 403
    
    # 1. Converte a atividade principal para um dicionário
    activity_dict = activity.to_dict()

    # 2. Busca todos os conteúdos de quiz e narrativa associados a esta atividade
    quiz_contents = QuizContent.query.filter_by(activity_id=activity_id).all()
    narrative_contents = NarrativeContent.query.filter_by(activity_id=activity_id).all()
    learning_contents = LearningContent.query.filter_by(activity_id=activity_id).all()
    
    # 3. Cria um mapa (dicionário) para acesso rápido ao conteúdo pelo step_id
    content_map = {}
    for qc in quiz_contents:
        content_map[qc.step_id] = {
            'type': 'quiz',
            'questions': qc.questions
        }
    for nc in narrative_contents:
        content_map[nc.step_id] = {
            'type': 'narrative',
            'scenario': nc.scenario,
            'characters': nc.characters,
            'dialogue': nc.dialogue
        }
    
    for lc in learning_contents:
        content_map[lc.step_id] = {
            'type': 'content', # Identificador que usaremos no Frontend
            'video_url': lc.video_url,
            'text_content': lc.text_content,
            'material_link': lc.material_link
        }

    # 4. Anexa o conteúdo (O código existente já resolve isso pq usamos o content_map genérico)
    if activity_dict.get('gamificationDesign') and 'progression_path' in activity_dict['gamificationDesign']:
        for step in activity_dict['gamificationDesign']['progression_path']:
            step_id = step.get('id')
            if step_id in content_map:
                step['content'] = content_map[step_id]
                # Força o tipo do passo a ser o tipo do conteúdo para garantir consistência
                step['type'] = content_map[step_id]['type']
    

    # 5. Retorna o dicionário da atividade agora "enriquecido" com o conteúdo
    return jsonify(activity_dict), 200


def _apply_search_filter(query, search_term):
    """Encapsula a lógica repetitiva de junção e filtragem de busca."""
    if search_term:
        query = query.outerjoin(Class, Activity.class_id == Class.id)
        query = query.filter(
            or_(
                Activity.title.ilike(f'%{search_term}%'),
                Activity.description.ilike(f'%{search_term}%'),
                Class.name.ilike(f'%{search_term}%')
            )
        )
    return query

def get_activities_by_professor(professor_id, search_term=None):
    """Busca todas as atividades OFICIAIS (não rascunhos) criadas por um professor."""
    logger.info(f"Buscando atividades oficiais para o professor ID {professor_id}")
    
    query = Activity.query.filter(
        Activity.professor_id == professor_id,
        Activity.is_draft.isnot(True) # Garante que rascunhos fiquem de fora
    )

    query = _apply_search_filter(query, search_term)
    
    activities = query.all()
    return [a.to_dict() for a in activities]

def get_public_activities(current_user_id, search_term=None):
    """Busca todas as atividades públicas, com filtro opcional."""
    logger.info(f"Buscando atividades públicas para o usuário ID {current_user_id} com termo de busca: '{search_term}'")
    query = Activity.query.filter(Activity.is_public == True, Activity.professor_id != current_user_id)
    
    query = _apply_search_filter(query, search_term)

    activities = query.all()
    return [a.to_dict() for a in activities]



def copy_activity(user, activity_id):
    """
    Cria uma cópia exata de uma atividade pública ou do próprio professor.
    Faz deepcopy de dicionários JSON para evitar referência cruzada e copia
    individualmente os itens da loja para a nova instância.
    """
    original_activity = Activity.query.get(activity_id)

    if not original_activity:
        return {"message": "Atividade original não encontrada"}, 404
    
    # --- LÓGICA DE PERMISSÃO REATORADA PARA MAIOR CLAREZA ---
    is_owner = original_activity.professor_id == user.id
    is_public = original_activity.is_public

    if not is_owner and not is_public:
        return {"message": "Você não tem permissão para copiar esta atividade."}, 403

    try:
        # --- INÍCIO DA CORREÇÃO ---
        
        # 1. Cria a nova atividade com todos os campos, incluindo o gamification_design
        copied_activity = Activity(
            professor_id=user.id,
            title=f"Cópia de: {original_activity.title}",
            description=original_activity.description,
            # É crucial usar deepcopy para JSONs para evitar que as alterações na cópia afetem o original
            current_scenario=deepcopy(original_activity.current_scenario),
            desired_scenario=deepcopy(original_activity.desired_scenario),
            activity_planning=deepcopy(original_activity.activity_planning),
            player_profile=deepcopy(original_activity.player_profile),
            game_elements=deepcopy(original_activity.game_elements),
            rewards_offered=deepcopy(original_activity.rewards_offered),
            rewarded_actions=deepcopy(original_activity.rewarded_actions),
            gamification_rules=deepcopy(original_activity.gamification_rules),
            gamification_design=deepcopy(original_activity.gamification_design), # <-- CAMPO QUE FALTAVA
            area_knowledge=original_activity.area_knowledge,
            is_public=False,
            class_id=None
        )

        # Atualiza o contador de cópias da atividade original
        original_activity.copy_count += 1
        
        db.session.add(original_activity)
        db.session.add(copied_activity)

        # USA-SE O FLUSH PARA OBTER O ID DA NOVA ATIVIDADE ANTES DO COMMIT
        # Isto é necessário para que possamos associar os novos itens da loja a ela.
        db.session.flush()

        # 2. COPIA OS ITENS DA LOJA ASSOCIADOS À ATIVIDADE ORIGINAL
        original_items = StoreItem.query.filter_by(activity_id=original_activity.id).all()
        for item in original_items:
            # Cria uma nova instância de StoreItem para a atividade copiada
            new_item = StoreItem(
                activity_id=copied_activity.id, # Associa ao ID da nova atividade
                name=item.name,
                description=item.description,
                price=item.price,
                icon=item.icon,
                item_type=item.item_type,
                effect_id=deepcopy(item.effect_id)
            )
            db.session.add(new_item)

        # --- FIM DA CORREÇÃO ---

        db.session.commit() # Salva tudo (nova atividade e novos itens da loja) na base de dados

        _log_system_event(
            user_id=user.id,
            action='activity_copied',
            activity_id=copied_activity.id,
            details={'original_activity_id': original_activity.id}
        )
        logger.info(f"Atividade ID {activity_id} copiada para o usuário ID {user.id}. Nova atividade ID: {copied_activity.id}")
        return {"message": "Atividade copiada com sucesso!", "activity": copied_activity.to_dict()}, 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erro ao copiar atividade ID {activity_id} para usuário ID {user.id}: {str(e)}")
        return {"message": str(e)}, 500

def bulk_delete_activities(user, activity_ids):
    """
    Exclui um lote de atividades e limpa todas as suas dependências 
    (Conversas, Avaliações, Loja, Respostas, Logs).
    Garante que não haverá lixo no banco caso o banco não suporte ON DELETE CASCADE.
    """
    if not isinstance(activity_ids, list) or not all(isinstance(i, int) for i in activity_ids):
        return {"message": "Entrada inválida. Esperava-se uma lista de IDs numéricos."}, 400

    activities_to_delete = Activity.query.filter(
        Activity.id.in_(activity_ids),
        Activity.professor_id == user.id
    ).all()

    if not activities_to_delete:
        return {"message": "Nenhuma atividade válida para exclusão foi encontrada ou você não tem permissão."}, 404

    deleted_count = len(activities_to_delete)
    ids_to_delete = [act.id for act in activities_to_delete]

    try:
        # 1. Limpeza de Itens da Loja (Cosméticos equipados)
        item_ids_to_delete = [item.id for item in StoreItem.query.filter(StoreItem.activity_id.in_(ids_to_delete)).all()]
        
        if item_ids_to_delete:
            ActivityProgress.query.filter(
                ActivityProgress.equipped_name_cosmetic_id.in_(item_ids_to_delete)
            ).update({'equipped_name_cosmetic_id': None}, synchronize_session=False)

            ActivityProgress.query.filter(
                ActivityProgress.equipped_title_cosmetic_id.in_(item_ids_to_delete)
            ).update({'equipped_title_cosmetic_id': None}, synchronize_session=False)
        
        # 2. Limpeza de CHAT (Conversas e Mensagens) - CORREÇÃO DO ERRO
        conversations = Conversation.query.filter(Conversation.activity_id.in_(ids_to_delete)).all()
        conv_ids = [c.id for c in conversations]
        if conv_ids:
            ChatMessage.query.filter(ChatMessage.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
            Conversation.query.filter(Conversation.id.in_(conv_ids)).delete(synchronize_session=False)

        # 3. Limpeza de AVALIAÇÕES (Ratings) - NOVA FUNCIONALIDADE
        ActivityRating.query.filter(ActivityRating.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)

        # 4. Deleta os demais registros filhos
        Purchase.query.filter(Purchase.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        StoreItem.query.filter(StoreItem.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        SlotWin.query.filter(SlotWin.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        RouletteWin.query.filter(RouletteWin.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        StudentResponse.query.filter(StudentResponse.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        
        QuizContent.query.filter(QuizContent.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        NarrativeContent.query.filter(NarrativeContent.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        UserUnlockedTitle.query.filter(UserUnlockedTitle.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        ActivityProgress.query.filter(ActivityProgress.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        EventLog.query.filter(EventLog.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        ActivityRevision.query.filter(ActivityRevision.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        UserUnlockedMedal.query.filter(UserUnlockedMedal.activity_id.in_(ids_to_delete)).delete(synchronize_session=False)
        
        # 5. Apaga as atividades
        for activity in activities_to_delete:
            db.session.delete(activity)

        db.session.commit()

        _log_system_event(
            user_id=user.id,
            action='activity_bulk_deleted',
            details={'deleted_count': deleted_count, 'deleted_ids': ids_to_delete}
        )

        return {"message": f"{deleted_count} atividades foram deletadas com sucesso!"}, 200

    except Exception as e:
        db.session.rollback()
        return {"message": f"Erro interno ao deletar atividades: {str(e)}"}, 500
    
    
    
def save_autosave(user, data):
    """
    Lida com os ciclos de Auto-Save em background do frontend.
    Opera como UPSERT: Cria um rascunho se for a primeira vez (sem ID), 
    ou atualiza continuamente o rascunho existente sem publicá-lo para os alunos.
    """
    activity_id = data.get('id')
    
    # Prepara os dados comuns (extração segura com fallback)
    # NOTA: O Frontend envia camelCase (ex: gamificationDesign), 
    # então usamos .get('gamificationDesign')
    update_data = {
        'title': data.get('title') or "Rascunho sem nome",
        'description': data.get('description', ''),
        'area_knowledge': data.get('areaKnowledge', ''),
        # Mapeamento camelCase -> snake_case do Banco
        'current_scenario': data.get('currentScenario', {}),
        'desired_scenario': data.get('desiredScenario', {}),
        'activity_planning': data.get('activityPlanning', {}),
        'player_profile': data.get('playerProfile', {}),
        'game_elements': data.get('gameElements', {}),
        'rewards_offered': data.get('rewardsOffered', {}),
        'rewarded_actions': data.get('rewardedActions', {}),
        'gamification_rules': data.get('gamificationRules', {}),
        # CORREÇÃO CRÍTICA DA TRILHA DO TABULEIRO:
        # Tenta pegar 'gamificationDesign' (frontend) ou 'gamification_design' (fallback)
        'gamification_design': data.get('gamificationDesign', data.get('gamification_design', {}))
    }

    # --- CASO 1: ATUALIZAÇÃO (Já existe ID) ---
    if activity_id:
        activity = Activity.query.get(activity_id)
        if not activity:
            return {"message": "Rascunho não encontrado (pode ter expirado)."}, 404
        if activity.professor_id != user.id:
            return {"message": "Acesso negado."}, 403
        
        # Atualiza campos
        for key, value in update_data.items():
            setattr(activity, key, value)
        
        # Sincroniza conteúdos preenchidos da trilha nas tabelas filhas
        progression_path = update_data['gamification_design'].get('progression_path', [])
        sync_progression_path_contents(activity.id, progression_path)
        
        activity.updated_at = datetime.utcnow()
        
        try:
            db.session.commit()
            return {"id": activity.id, "status": "updated", "updated_at": activity.updated_at.isoformat()}, 200
        except Exception as e:
            db.session.rollback()
            return {"message": str(e)}, 500

    # --- CASO 2: CRIAÇÃO (Primeiro Autosave) ---
    else:
        try:
            # Cria rascunho
            new_draft = Activity(
                professor_id=user.id,
                is_draft=True,  # Flag importante
                **update_data   # Desempacota o dicionário criado acima
            )
            
            db.session.add(new_draft)
            db.session.flush() # Gera ID
            
            # Sincroniza conteúdos preenchidos da trilha nas tabelas filhas
            progression_path = update_data['gamification_design'].get('progression_path', [])
            sync_progression_path_contents(new_draft.id, progression_path)
            
            # Popula loja no rascunho também!
            _populate_default_store(new_draft.id)
            
            db.session.commit()
            return {"id": new_draft.id, "status": "created", "updated_at": new_draft.created_at.isoformat()}, 201
            
        except Exception as e:
            db.session.rollback()
            return {"message": f"Erro ao criar rascunho: {str(e)}"}, 500
        
def _populate_default_store(activity_id):
    """
    Helper interno para popular a loja.
    CORREÇÃO: Usar 'activity_id' (parâmetro) em vez de 'new_activity.id'.
    """
    try:
        # Adiciona Cosméticos Padrão
        for item_data in DEFAULT_COSMETICS:
            
            
            db.session.add(StoreItem(activity_id=activity_id, **item_data))
            
        # Adiciona Avatares Padrão
        for item_data in DEFAULT_AVATARS:
            db.session.add(StoreItem(activity_id=activity_id, **item_data))
        
        # Adiciona Títulos Padrão
        for item_data in DEFAULT_TITLES:
            title_effect_id = item_data["effect_id"]
            existing_title = Title.query.filter_by(effect_id=title_effect_id).first()
            if not existing_title:
                db.session.add(Title(
                    effect_id=title_effect_id,
                    display_text=item_data["name"],
                    description=item_data["description"]
                ))
            
            db.session.add(StoreItem(
                activity_id=activity_id,
                name=item_data["name"],
                description=item_data["description"],
                price=item_data["price"],
                icon=item_data["icon"],
                item_type=item_data["item_type"],
                effect_id=title_effect_id
            ))
            
    except Exception as e:
        logger.error(f"Erro ao popular loja padrão: {str(e)}")
        # Não damos raise para não travar o autosave por causa de loja

def get_user_drafts(user_id):
    """Retorna rascunhos recentes do usuário."""
    # Filtro de segurança visual (embora o job apague depois)
    limit_date = datetime.utcnow() - timedelta(days=7)
    
    drafts = Activity.query.filter(
        Activity.professor_id == user_id,
        Activity.is_draft == True,
        Activity.updated_at >= limit_date
    ).order_by(Activity.updated_at.desc()).all()
    
    return [d.to_dict() for d in drafts]

def publish_draft(user, activity_id, data):
    """Finaliza o rascunho transformando-o em atividade oficial."""
    activity = db.session.get(Activity, activity_id)
    if not activity or activity.professor_id != user.id:
        return {"message": "Rascunho não encontrado."}, 404
        
    # Atualiza com os dados finais do formulário
    update_response = update_activity(user, activity_id, data)
    
    if update_response[1] != 200:
        return update_response # Retorna erro se o update falhar
        
    # Vira oficial
    activity.is_draft = False
    activity.is_public = data.get('isPublic', False) # Respeita a escolha final
    db.session.commit()
    
    return {"message": "Atividade publicada com sucesso!", "activity": activity.to_dict()}, 200


def assign_activity_to_class_service(user, original_activity, class_id, data):
    available_from_date_str = data.get('available_from_date')
    available_from_time_str = data.get('available_from_time')
    expires_at_date_str = data.get('expires_at_date')
    expires_at_time_str = data.get('expires_at_time')

    available_from = None
    expires_at = None

    if expires_at_date_str:
        expires_date = datetime.strptime(expires_at_date_str, '%Y-%m-%d').date()
        if not expires_at_time_str:
            expires_time = time(23, 59, 59)
        else:
            expires_time = datetime.strptime(expires_at_time_str, '%H:%M').time()
        expires_at = datetime.combine(expires_date, expires_time)

    if available_from_date_str:
        available_date = datetime.strptime(available_from_date_str, '%Y-%m-%d').date()
        if not available_from_time_str:
            available_time = datetime.utcnow().time()
        else:
            available_time = datetime.strptime(available_from_time_str, '%H:%M').time()
        available_from = datetime.combine(available_date, available_time)

    if original_activity.class_id is None:
        logger.info(f"Atividade ID {original_activity.id} é um modelo. Atribuindo diretamente à turma ID {class_id}.")
        _log_system_event(
            user_id=user.id,
            action='activity_assigned',
            activity_id=original_activity.id,
            details={'class_id': class_id, 'method': 'direct_assignment'}
        )
        original_activity.class_id = class_id
        original_activity.assignment_count += 1 
        original_activity.available_from = available_from
        original_activity.expires_at = expires_at
        
        db.session.add(original_activity)
        db.session.commit()
        return {"message": "Atividade atribuída à turma com sucesso!", "activity": original_activity.to_dict()}, 200

    else:
        logger.info(f"Atividade ID {original_activity.id} já está em uso. Criando uma cópia para a turma ID {class_id}.")
        new_activity = Activity(
            professor_id=user.id,
            title=original_activity.title,
            description=original_activity.description,
            current_scenario=deepcopy(original_activity.current_scenario),
            desired_scenario=deepcopy(original_activity.desired_scenario),
            activity_planning=deepcopy(original_activity.activity_planning),
            player_profile=deepcopy(original_activity.player_profile),
            game_elements=deepcopy(original_activity.game_elements),
            rewards_offered=deepcopy(original_activity.rewards_offered),
            rewarded_actions=deepcopy(original_activity.rewarded_actions),
            gamification_rules=deepcopy(original_activity.gamification_rules),
            area_knowledge=original_activity.area_knowledge,
            is_public=False,
            class_id=class_id, 
            available_from=available_from,
            expires_at=expires_at
        )

        original_activity.assignment_count += 1

        db.session.add(original_activity)
        db.session.add(new_activity)
        db.session.commit()
        
        _log_system_event(
            user_id=user.id,
            action='activity_assigned',
            activity_id=new_activity.id, 
            details={
                'class_id': class_id, 
                'method': 'copy_assignment',
                'original_activity_id': original_activity.id
            }
        )
        return {"message": "Atividade copiada e atribuída à turma com sucesso!", "activity": new_activity.to_dict()}, 200

def delete_expired_drafts(days_old=7):
    """
    Remove rascunhos não modificados há mais de `days_old` dias.
    Limpa itens da loja vinculados e desvincula medalhas antes da exclusão
    para evitar ForeignKeyViolation (store_item_activity_id_fkey).
    """
    from ..models import StoreItem, UserUnlockedMedal

    expiration_date = datetime.utcnow() - timedelta(days=days_old)

    expired_drafts = Activity.query.filter(
        Activity.is_draft == True,
        Activity.updated_at < expiration_date
    ).all()

    if not expired_drafts:
        return 0

    draft_ids = [d.id for d in expired_drafts]
    StoreItem.query.filter(StoreItem.activity_id.in_(draft_ids)).delete(synchronize_session=False)
    UserUnlockedMedal.query.filter(UserUnlockedMedal.activity_id.in_(draft_ids)).update(
        {UserUnlockedMedal.activity_id: None}, synchronize_session=False
    )

    for draft in expired_drafts:
        db.session.delete(draft)

    db.session.commit()
    return len(expired_drafts)

def log_activity_event_service(user_id, activity_id, event_type, details=None):
    """
    Registra um evento de atividade e aciona o motor de medalhas correspondente.
    """
    from flask import jsonify
    from .medal_service import MedalService

    try:
        activity = db.session.get(Activity, activity_id)
        if not activity:
            return jsonify({"message": "Atividade não encontrada."}), 404

        _log_system_event(
            user_id=user_id,
            action=event_type,
            activity_id=activity_id,
            details=details or {}
        )

        new_medals = []
        try:
            new_medals = MedalService.check_and_award_medals(
                user_id=user_id,
                activity_id=activity_id,
                event_type=event_type
            )
        except Exception as e:
            logger.warning(f"Falha ao avaliar medalhas para evento {event_type}: {str(e)}")

        return jsonify({
            "message": "Evento registrado com sucesso.",
            "new_medals": new_medals or []
        }), 200
    except Exception as e:
        logger.error(f"Erro ao registrar evento de atividade: {str(e)}", exc_info=True)
        return jsonify({"message": f"Erro interno ao registrar evento: {str(e)}"}), 500