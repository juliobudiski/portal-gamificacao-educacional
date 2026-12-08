---
id: US-27
title: "Gestão Administrativa de PINs Experimentais, Códigos Diretos de Professor e Mapa Resiliente"
epic: "[[EPIC-07-analytics-e-telemetria]]"
type: user-story
status: implemented
priority: high
tags: [requisito, agile, bdd, admin, experimento-doutorado, pin, lgpd, mapa-resiliente]
ports: ["[[IExperimentPinRepository]]", "[[IGeolocationAdapter]]", "[[IEmailDispatchPort]]"]
classes: ["[[ExperimentParticipantPin]]", "[[TeacherAccessCode]]", "[[AdminService]]", "[[ExperimentPinsPage]]", "[[LocationMapPage]]"]
tables: ["[[experiment_participant_pins]]", "[[teacher_access_codes]]", "[[user]]", "[[event_log]]"]
tests: ["[[test_admin_experiment_pins_and_map_bdd.py]]"]
---

# US-27: Gestão Administrativa de PINs Experimentais, Códigos Diretos de Professor e Mapa Resiliente

- **Épico Vinculado:** [[EPIC-07-analytics-e-telemetria]]
- **Requisitos Associados:** `RF-17`, `RNF-01`, `RNF-03`, `RNF-07`, `RNF-08`
- **Decisão Arquitetural:** [[ADR-025-experiment-pin-pseudonymization-and-geo-cache]]
- **Prioridade (MoSCoW):** `HIGH`
- **Status de Homologação:** `implemented`

---

## 1. Descrição e Proposta de Valor

**Como** Administrador / Pesquisador do Portal GamificaEdu,  
**Quero** gerenciar em uma aba dedicada (`/admin/experimento-pins`) a geração direta de PINs experimentais (`XXX-XXX`) vinculados à Matriz 3×3 do piloto de Doutorado e a emissão direta de códigos institucionais de professores (`PROF-XXXX-XXXX`) por Nome e E-mail, além de visualizar o Mapa de Acessos sem falhas ou expulsão de rotas,  
**Para que** o experimento piloto seja operacionalizável de forma auditável, com pseudonimização LGPD e console administrativo confiável.

---

## 2. Critérios de Aceite em BDD (Quádrupla Cobertura Obrigatória)

### 2.1 Caminho Feliz (Happy Path)
- **Cenário 1 — Emissão de PIN `XXX-XXX` com Preset da Matriz 3×3:**
  - **Dado** que o administrador está autenticado e acessa `/admin/experimento-pins`,
  - **Quando** preenche Nome, E-mail válido, ID do participante (`P0`–`P6`), estrato, 1ª condição e cenário LLM (`A` ou `B`) via `POST /api/admin/experiment/pins`,
  - **Então** o sistema gera um PIN único no formato `^\d{3}-\d{3}$` (status `201`), persiste em `experiment_participant_pins`, registra `EventLog` (`experiment_pin_created`) e exibe o registro na tabela do Admin.

### 2.2 Caminho Alternativo
- **Cenário 2 — Emissão Direta de Código de Professor (`PROF-XXXX-XXXX`) sem Solicitação Prévia:**
  - **Dado** que um docente convidado não enviou formulário em `/contact`,
  - **Quando** o administrador informa Nome e E-mail em `POST /api/admin/teacher-codes`,
  - **Então** o sistema cria um `TeacherAccessCode` (`PROF-XXXX-XXXX`) com `name` e `email` salvos, permitindo que o docente conclua o cadastro em `POST /api/auth/register` marcando `is_used = True`.

### 2.3 Caso de Borda e Exceção (LGPD & Validação)
- **Cenário 3 — Pseudonimização e Proteção RBAC:**
  - **Dado** um PIN existente com `name` e `email`,
  - **Quando** o método `to_public_session_dict()` é serializado para a futura Sandbox LLM, **Então** `name` e `email` são omitidos por construção (`LGPD` / CAAE `95975526.9.0000.0104`).
  - **Quando** usuário `aluno` ou `professor` tenta acessar `/api/admin/experiment/pins` ou `/api/admin/teacher-codes`, **Então** recebe `403 Forbidden`. Entradas inválidas recebem `400 Bad Request`.

### 2.4 Caso Destrutivo / Resiliência (Chaos Monkey — Nominatim Indisponível)
- **Cenário 4 — Mapa de Acessos Resiliente a HTTP 403/Timeout do Nominatim:**
  - **Dado** usuários com coordenadas válidas (`last_known_latitude`, `last_known_longitude`), onde um possui cache (`cached_city="Maringá"`) e outro está sem cache enquanto `nominatim.openstreetmap.org` retorna HTTP `403 Forbidden`,
  - **Quando** o administrador solicita `GET /api/admin/analytics/user-locations`,
  - **Então** o usuário em cache é retornado sem chamada HTTP externa e o usuário sem cache **não é descartado**, retornando com coordenadas preservadas e cidade de fallback `"Coordenada registrada"`.
