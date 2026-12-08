---
id: US-28
title: "Sandbox LLM Controlada (GPT-4o via PIN) e Isolamento Experimental da Condição A"
epic: "[[EPIC-07-analytics-e-telemetria]]"
type: user-story
status: implemented
priority: high
tags: [requisito, agile, bdd, sandbox-llm, gpt-4o, experimento-doutorado, lgpd, condicao-a]
ports: ["[[IOpenAIChatAdapter]]", "[[ISandboxTokenSerializer]]", "[[IExperimentLogPort]]"]
classes: ["[[ExperimentSandboxService]]", "[[OpenAIChatAdapter]]", "[[ExperimentSandboxPage]]", "[[ContentEditorService]]"]
tables: ["[[experiment_participant_pins]]", "[[event_log]]", "[[user]]"]
tests: ["[[test_experiment_sandbox_and_condition_a_bdd.py]]"]
---

# US-28: Sandbox LLM Controlada (GPT-4o via PIN) e Isolamento Experimental da Condição A

- **Épico Vinculado:** [[EPIC-07-analytics-e-telemetria]]
- **Requisitos Associados:** `RF-18`, `RF-04`, `RNF-01`, `RNF-06`, `RNF-07`
- **Decisão Arquitetural:** [[ADR-026-controlled-llm-sandbox-and-condition-a-isolation]]
- **Prioridade (MoSCoW):** `HIGH`
- **Status de Homologação:** `implemented`

---

## 1. Descrição e Proposta de Valor

**Como** Docente Participante ou Pesquisador do experimento piloto (CAAE nº 95975526.9.0000.0104),  
**Quero** acessar a Sandbox LLM dedicada via PIN individual (`XXX-XXX`) em interface *split-screen* com `GPT-4o`, prompt inicial pré-carregado, limite de 4 turnos, telemetria automática e formulário padronizado do Apêndice E, além de garantir o isolamento da IA no Passo 6 durante a Condição A no Portal,  
**Para que** o experimento comparativo assíncrono ocorra com rigor metodológico, paridade entre condições e sem contaminação cruzada.

---

## 2. Critérios de Aceite em BDD (Quádrupla Cobertura Obrigatória)

### 2.1 Caminho Feliz (Happy Path)
- **Cenário 1 — Autenticação por PIN, Interação em 4 Turnos com GPT-4o e Submissão do Plano:**
  - **Dado** um PIN válido gerado no Admin (`XXX-XXX`),
  - **Quando** o docente autentica em `POST /api/experiment/sandbox/auth`, envia o Prompt Inicial pré-carregado (Apêndice B) e realiza até 3 refinamentos livres em `POST /api/experiment/sandbox/chat`,
  - **Então** o backend invoca `gpt-4o` (`temperature=0.7`), registra tokens, latência, `thinking_time_ms` e `system_fingerprint`, e permite submeter o Template de 6 Seções + *Decision Log* em `POST /api/experiment/sandbox/artifact` marcando `status = 'COMPLETED'`.

### 2.2 Caminho Alternativo
- **Cenário 2 — Feedback Discreto, Telemetria de Cópia e Salvamento de Rascunho:**
  - **Dado** uma sessão ativa da Sandbox (`IN_PROGRESS`),
  - **Quando** o docente avalia uma resposta (`👍/👎`), copia trechos do chat ou salva rascunho parcial (`submit=false`),
  - **Então** o sistema persiste todos os dados sem encerrar a sessão, permitindo retomada contínua ao recarregar o navegador.

### 2.3 Caso de Borda e Exceção
- **Cenário 3 — Bloqueio do 5º Turno, Pseudonimização e Bloqueio da IA do Passo 6 na Condição A:**
  - **Dado** um PIN com 4 turnos já utilizados, **Quando** envia um 5º turno, **Então** recebe `400 Bad Request` sem chamar a API OpenAI.
  - **Dado** uma conta docente com `onboarding_status.experiment_mode = True`, **Quando** tenta acionar `POST /api/content_editor/orchestrate`, **Então** recebe `403 Forbidden` e a UI oculta o Assistente de IA no Passo 6, enquanto o Passo 5 registra `mdc_recommendations_generated` no `EventLog`.

### 2.4 Caso Destrutivo / Resiliência (Chaos Monkey — Timeout/Erro OpenAI)
- **Cenário 4 — Falha da OpenAI Não Consome Turno Nem Perde Rascunho:**
  - **Dado** uma sessão com rascunho salvo e `turns_used = 0`,
  - **Quando** a chamada à OpenAI sofre `Timeout` ou erro HTTP,
  - **Então** a API retorna `502 Bad Gateway` preservando `turns_used == 0` e os dados já salvos intactos.
