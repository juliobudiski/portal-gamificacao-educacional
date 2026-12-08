# ADR-026: Arquitetura da Sandbox LLM Controlada (`GPT-4o` por PIN) e Isolamento Experimental da Condição A

- **Status:** Aceito
- **Data:** 2026-12-07
- **Categoria:** Arquitetura Backend/Frontend, Telemetria Científica e Rigor Experimental
- **Decisores:** Squad de Arquitetura e Engenharia do Portal GamificaEdu
- **Requisitos Vinculados:** `RF-18`, `RF-04`, `RNF-01`, `RNF-06`, `RNF-07`, `US-28`

---

## 1. Contexto e Forças

O protocolo experimental de Doutorado (CAAE nº 95975526.9.0000.0104) exige duas garantias tecnológicas complementares para viabilizar a comparação assíncrona entre **Condição A (Portal GamificaEdu / MDC)** e **Condição B (LLM Padronizada)**:
1. **Na Condição B:** Participantes devem acessar uma Sandbox web dedicada apenas informando um PIN de 6 dígitos (`XXX-XXX`), sem criar conta ou vazar dados pessoais, interagindo em *split-screen* com o modelo fixo `gpt-4o` (`temperature=0.7`), Prompt Inicial literal do Apêndice B pré-carregado no Turno 1, limite rígido de 4 turnos, avaliação discreta por resposta (`👍/👎`), telemetria server-side automática e formulário do Apêndice E + *Decision Log*.
2. **Na Condição A:** Para evitar contaminação interna com IA generativa durante o uso do MDC no Portal, o Assistente de IA do Passo 6 deve ser bloqueado quando a conta/sessão operar em modo experimental, e o Passo 5 deve registrar em `EventLog` o snapshot das recomendações e conflitos gerados pelo motor determinístico.

---

## 2. Decisão

1. **Autenticação Desacoplada por Token Stateless `X-Sandbox-Token`:**
   - Emitido por `itsdangerous.URLSafeTimedSerializer` assinado com `SECRET_KEY` (TTL 48 horas), carregando exclusivamente `pin_id` e `pin` (sem `name` ou `email` no payload público, conforme `ADR-025`).
2. **Adaptador REST Dedicado (`OpenAIChatAdapter`) em `experiment_sandbox_service.py`:**
   - Consome `https://api.openai.com/v1/chat/completions` via `requests` com `model="gpt-4o"`, `temperature=0.7` e `timeout=60s`, usando `OPENAI_API_KEY` do ambiente (ou fallback de chave admin cadastrada).
   - Registra atomicamente por turno: `prompt_tokens`, `completion_tokens`, `total_tokens`, `latency_ms`, `thinking_time_ms`, `model_version` e `system_fingerprint`.
   - Em falha externa (`502`), não incrementa `turns_used`.
3. **Isolamento Duplo (Backend + UI) na Condição A:**
   - Flag `user.onboarding_status.experiment_mode` gerenciada pelo Admin (`PATCH /api/admin/users/<id>/experiment-mode`) ou query `?modo=experimento`.
   - O endpoint `POST /api/content_editor/orchestrate` recusa requisições com `HTTP 403` quando `experiment_mode` estiver ativo; no frontend, `GameBoardEditor.jsx` e `Step6_Activity.jsx` ocultam o botão do Assistente de IA e exibem aviso de foco nas Etapas 1–5.
   - `POST /api/activities/recommendations` persiste `mdc_recommendations_generated` e `Step5_Activity.jsx` registra aceites/rejeições de conflito em `EventLog`.

---

## 3. Consequências

- **Positivas:** Controle hermético de modelo/temperatura/turnos na Condição B, zero necessidade de contas OpenAI pessoais pelos docentes participantes, exportação sanitizada (`CSV`/`JSON`) pronta para análise pareada, e eliminação da ameaça de contaminação na Condição A.
- **Negativas / Trade-offs:** Exige que `OPENAI_API_KEY` válida esteja configurada nas variáveis de ambiente do servidor antes da abertura da coleta com `P0`–`P6`.
