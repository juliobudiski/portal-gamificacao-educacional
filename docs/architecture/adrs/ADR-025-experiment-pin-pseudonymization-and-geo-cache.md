# ADR-025: Pseudonimização de PINs Experimentais (LGPD) e Cache-First no Mapa de Acessos Administrativo

- **Status:** Aceito
- **Data:** 2026-12-07
- **Categoria:** Arquitetura Backend, Segurança/LGPD e Observabilidade Admin
- **Decisores:** Squad de Arquitetura e Engenharia do Portal GamificaEdu
- **Requisitos Vinculados:** `RF-17`, `RNF-01`, `RNF-03`, `RNF-07`, `RNF-08`, `US-27`

---

## 1. Contexto e Forças

1. **Operacionalização do Experimento Piloto de Doutorado (CAAE nº 95975526.9.0000.0104):**
   O protocolo experimental requer geração controlada de PINs individuais de 6 dígitos (`XXX-XXX`) vinculados aos estratos e combinações da Matriz 3×3 (`P0`–`P6`, Cenário A/B), além de emissão direta de códigos institucionais de professores (`PROF-XXXX-XXXX`) por Nome e E-mail sem depender do fluxo passivo de mensagens em `/contact`. A exposição de PII (`name`/`email`) na camada da futura Sandbox LLM violaria a pseudonimização exigida pelo CEP/LGPD.
2. **Falhas no Console Administrativo e Mapa de Acessos:**
   - `AdminService.get_user_locations_data()` ignorava os campos de cache já persistidos (`User.cached_city`, `cached_state`, `cached_country`, `cached_suburb`), consultando o Nominatim síncrona e repetidamente por request e **descartando usuários do mapa** sempre que a API externa retornava HTTP 403/timeout.
   - Cinco páginas do Admin usavam `fetch()` manual com `VITE_API_URL` sem interceptores Axios, enquanto `api.js` redirecionava o usuário para `/404` em qualquer resposta `404`/`500` de rotas administrativas.

---

## 2. Decisão

1. **Segregação Estrita de Visões no Modelo `ExperimentParticipantPin`:**
   - Persistir `name` e `email` apenas para gestão e disparo opcional de convites na tabela `experiment_participant_pins`.
   - Separar explicitamente `to_admin_dict()` (exclusivo para rotas autenticadas `role === 'admin'`) de `to_public_session_dict()` (que omite `name` e `email` na camada pública/Sandbox, expondo apenas `pin`, `participant_code`, `llm_scenario`, `turns_used`, `max_turns`, `status`).
   - Padronizar `TeacherAccessCode` com coluna opcional `name` para emissão direta (`POST /api/admin/teacher-codes`) e registro imediato no fluxo existente de `/api/auth/register`.
2. **Estratégia Cache-First + Fallback Não-Destrutivo no Mapa (`AdminService.get_user_locations_data()`):**
   - Ler prioritariamente `User.cached_*` sem chamadas HTTP externas.
   - Limitar geocodificação reversa on-demand a no máximo 3 usuários sem cache por request (com `User-Agent` identificável e `timeout=3s`), persistindo o endereço resolvido no banco.
   - Em falha externa ou limite atingido, retornar sempre o ponto geográfico com fallback `"Coordenada registrada"` para preservar 100% da visibilidade no Leaflet.
3. **Padronização do Cliente Axios e Isenção de Redirect no Admin (`frontend/src/services/api.js`):**
   - Incluir `/admin` e `/experiment` na lista `isExemptRoute` do interceptor para tratar erros localmente via Toast/Banner sem expulsar o administrador para `/404`.
   - Substituir `fetch()` manuais nas páginas do Admin por `api` e carregar marcadores Leaflet localmente (sem dependência de `unpkg.com`).

---

## 3. Consequências

- **Positivas:** Eliminação do desaparecimento silencioso de marcadores no mapa, proteção de PII em artefatos do experimento, operação autônoma do pesquisador no Admin para emitir PINs e códigos docentes em segundos.
- **Negativas / Trade-offs:** Em ambiente com muitos usuários inéditos sem `cached_city`, o enriquecimento textual completo de cidade ocorre progressivamente em lotes de até 3 consultas por abertura do mapa, mantendo as coordenadas plotadas imediatamente desde o primeiro acesso.
