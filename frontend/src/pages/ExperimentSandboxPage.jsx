import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import api from '../services/api';
import { useToast } from '../context/ToastContext';
import {
  Key,
  Send,
  ThumbsUp,
  ThumbsDown,
  Save,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  LogOut,
  FileText,
  Download,
  Copy,
  ShieldCheck,
  Sparkles,
  AlertTriangle,
} from 'lucide-react';

const SANDBOX_TOKEN_KEY = 'gamificaedu_sandbox_token';

const ARTIFACT_FIELDS = [
  {
    key: 'section_1_objectives',
    label: '1. Objetivo de Aprendizagem e Características da Turma',
    hint: 'Sintetize o objetivo técnico da aula de 100 min e os aspectos motivacionais/comportamentais relevantes da turma.',
    rows: 3,
  },
  {
    key: 'section_2_mechanics',
    label: '2. Mecânicas de Gamificação Selecionadas',
    hint: 'Liste os elementos e mecânicas de gamificação que você decidiu adotar na aula.',
    rows: 3,
  },
  {
    key: 'section_3_justification',
    label: '3. Justificativa das Escolhas',
    hint: 'Fundamente por que essas mecânicas são adequadas ao cenário e registre o que manteve, adaptou ou rejeitou das sugestões da LLM.',
    rows: 3,
  },
  {
    key: 'section_4_application',
    label: '4. Aplicação das Mecânicas nas Atividades de Engenharia de Software',
    hint: 'Descreva como a aula de 100 min funcionará na prática e como as mecânicas se conectam às tarefas técnicas.',
    rows: 4,
  },
  {
    key: 'section_5_assessment',
    label: '5. Estratégias de Avaliação da Aprendizagem',
    hint: 'Explicite como o domínio técnico dos estudantes será avaliado, articulando feedback lúdico e avaliação acadêmica.',
    rows: 3,
  },
  {
    key: 'section_6_restrictions',
    label: '6. Restrições Pedagógicas Consideradas e Medidas para Mitigar Riscos',
    hint: 'Indique quais práticas foram deliberadamente evitadas e quais salvaguardas previnem ansiedade, competição danosa ou atalhos superficiais.',
    rows: 3,
  },
];

const DECISION_FIELDS = [
  {
    key: 'accepted',
    label: 'Aceites (Sugestões mantidas diretamente e motivo)',
  },
  {
    key: 'modified',
    label: 'Modificações / Complementos (O que você editou ou detalhou por conta própria)',
  },
  {
    key: 'rejected',
    label: 'Rejeições / Discordâncias (Sugestões descartadas e justificativa pedagógica)',
  },
];

function formatPinInput(raw) {
  const digits = raw.replace(/\D/g, '').slice(0, 6);
  if (digits.length > 3) {
    return `${digits.slice(0, 3)}-${digits.slice(3)}`;
  }
  return digits;
}

function ExperimentSandboxPage() {
  const [searchParams] = useSearchParams();
  const { showToast } = useToast();

  const [pinInput, setPinInput] = useState(() => formatPinInput(searchParams.get('pin') || ''));
  const [sandboxToken, setSandboxToken] = useState(() => sessionStorage.getItem(SANDBOX_TOKEN_KEY) || '');
  const [sessionState, setSessionState] = useState(null);
  const [loadingAuth, setLoadingAuth] = useState(false);
  const [loadingRestore, setLoadingRestore] = useState(Boolean(sessionStorage.getItem(SANDBOX_TOKEN_KEY)));
  const [authError, setAuthError] = useState('');

  const [promptInput, setPromptInput] = useState('');
  const [sendingTurn, setSendingTurn] = useState(false);
  const [savingArtifact, setSavingArtifact] = useState(false);
  const [showScenarioPanel, setShowScenarioPanel] = useState(false);

  const [artifactForm, setArtifactForm] = useState({
    section_1_objectives: '',
    section_2_mechanics: '',
    section_3_justification: '',
    section_4_application: '',
    section_5_assessment: '',
    section_6_restrictions: '',
  });
  const [decisionLogForm, setDecisionLogForm] = useState({
    accepted: '',
    modified: '',
    rejected: '',
  });

  const lastResponseAtRef = useRef(Date.now());
  const chatEndRef = useRef(null);

  const applyServerPayload = useCallback((payload) => {
    setSessionState(payload);
    if (payload.artifact) {
      setArtifactForm((prev) => ({ ...prev, ...payload.artifact }));
    }
    if (payload.decision_log) {
      setDecisionLogForm((prev) => ({ ...prev, ...payload.decision_log }));
    }
    setPromptInput('');
    lastResponseAtRef.current = Date.now();
  }, []);

  const authenticateWithPin = useCallback(async (rawPin) => {
    const formatted = formatPinInput(rawPin);
    if (formatted.replace(/\D/g, '').length !== 6) {
      setAuthError('Informe os 6 dígitos do PIN experimental (XXX-XXX).');
      return;
    }
    setLoadingAuth(true);
    setAuthError('');
    try {
      const res = await api.post('/experiment/sandbox/auth', { pin: formatted });
      const data = res.data;
      sessionStorage.setItem(SANDBOX_TOKEN_KEY, data.sandbox_token);
      setSandboxToken(data.sandbox_token);
      applyServerPayload(data);
      showToast(`Sandbox iniciada (${data.session?.participant_code}).`, 'success');
    } catch (err) {
      const msg = err.response?.data?.message || 'Não foi possível validar este PIN.';
      setAuthError(msg);
      showToast(msg, 'error');
    } finally {
      setLoadingAuth(false);
      setLoadingRestore(false);
    }
  }, [applyServerPayload, showToast]);

  useEffect(() => {
    const existingToken = sessionStorage.getItem(SANDBOX_TOKEN_KEY);
    const queryPin = searchParams.get('pin');

    if (existingToken) {
      api
        .get('/experiment/sandbox/session', {
          headers: { 'X-Sandbox-Token': existingToken },
        })
        .then((res) => {
          applyServerPayload(res.data);
          setSandboxToken(existingToken);
        })
        .catch(() => {
          sessionStorage.removeItem(SANDBOX_TOKEN_KEY);
          setSandboxToken('');
        })
        .finally(() => setLoadingRestore(false));
    } else if (queryPin && queryPin.replace(/\D/g, '').length === 6) {
      setLoadingRestore(false);
    } else {
      setLoadingRestore(false);
    }
  }, [applyServerPayload, searchParams]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [sessionState?.turns?.length]);

  const totalWordCount = useMemo(() => {
    const allText = Object.values(artifactForm).join(' ').trim();
    if (!allText) return 0;
    return allText.split(/\s+/).filter(Boolean).length;
  }, [artifactForm]);

  const sendTelemetry = useCallback(
    async (eventType, details = {}) => {
      if (!sandboxToken) return;
      try {
        await api.post(
          '/experiment/sandbox/telemetry',
          { event_type: eventType, details },
          { headers: { 'X-Sandbox-Token': sandboxToken } }
        );
      } catch {
        // Telemetria fail-open
      }
    },
    [sandboxToken]
  );

  const handleSendTurn = async (e) => {
    e.preventDefault();
    if (!sessionState || sendingTurn) return;

    const textToSend = promptInput.trim();
    if (!textToSend) {
      showToast('Digite seu prompt antes de enviar.', 'info');
      return;
    }

    const clientThinkingMs = Math.max(0, Date.now() - lastResponseAtRef.current);
    setSendingTurn(true);
    try {
      const res = await api.post(
        '/experiment/sandbox/chat',
        { prompt: textToSend, client_thinking_time_ms: clientThinkingMs },
        { headers: { 'X-Sandbox-Token': sandboxToken } }
      );
      applyServerPayload(res.data);
    } catch (err) {
      showToast(err.response?.data?.message || 'Erro ao enviar turno ao Gemini.', 'error');
    } finally {
      setSendingTurn(false);
    }
  };

  const handleVoteTurn = async (turnNumber, rating) => {
    try {
      await api.post(
        '/experiment/sandbox/feedback',
        { turn_number: turnNumber, rating },
        { headers: { 'X-Sandbox-Token': sandboxToken } }
      );
      setSessionState((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          turns: prev.turns.map((t) =>
            t.turn_number === turnNumber ? { ...t, rating } : t
          ),
        };
      });
      showToast('Avaliação registrada.', 'info');
    } catch {
      showToast('Erro ao registrar avaliação da resposta.', 'error');
    }
  };

  const handleSaveOrSubmit = async (submit = false) => {
    if (savingArtifact) return;
    setSavingArtifact(true);
    try {
      const res = await api.post(
        '/experiment/sandbox/artifact',
        {
          artifact: artifactForm,
          decision_log: decisionLogForm,
          submit,
        },
        { headers: { 'X-Sandbox-Token': sandboxToken } }
      );
      applyServerPayload(res.data);
      showToast(
        submit
          ? 'Plano instrucional e Decision Log submetidos definitivamente!'
          : 'Rascunho salvo com segurança no servidor.',
        'success'
      );
    } catch (err) {
      showToast(
        err.response?.data?.message || 'Erro ao salvar artefato.',
        'error'
      );
    } finally {
      setSavingArtifact(false);
    }
  };

  const handlePasteArtifact = (fieldKey, e) => {
    const pasted = e.clipboardData?.getData('text') || '';
    if (pasted.length > 0) {
      sendTelemetry('paste_into_artifact', { field: fieldKey, char_length: pasted.length });
      if (pasted.length > 350) {
        showToast(
          'Lembrete do protocolo: utilize sua própria autoria e síntese docente em vez de colar blocos longos brutos.',
          'info'
        );
      }
    }
  };

  const buildMarkdownExport = () => {
    const code = sessionState?.session?.participant_code || 'Participante';
    const scenario = sessionState?.scenario_meta?.title || '';
    return [
      `# Plano Instrucional Gamificado — ${code} (${scenario})`,
      '',
      ...ARTIFACT_FIELDS.flatMap((f) => [`## ${f.label}`, artifactForm[f.key] || '', '']),
      '## Decision Log',
      ...DECISION_FIELDS.flatMap((d) => [`### ${d.label}`, decisionLogForm[d.key] || '', '']),
    ].join('\n');
  };

  const handleDownloadPlan = () => {
    const md = buildMarkdownExport();
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8;' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `plano_${sessionState?.session?.participant_code || 'sandbox'}.md`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  };

  const handleLogoutSandbox = () => {
    sessionStorage.removeItem(SANDBOX_TOKEN_KEY);
    setSandboxToken('');
    setSessionState(null);
    setAuthError('');
  };

  if (loadingRestore) {
    return (
      <div className="min-h-screen bg-primary-bg text-primary-text flex flex-col items-center justify-center gap-3">
        <Loader2 className="w-10 h-10 animate-spin text-accent-teal" />
        <p className="text-secondary-text">Restaurando sessão da Sandbox LLM...</p>
      </div>
    );
  }

  // --- TELA DE AUTENTICAÇÃO POR PIN ---
  if (!sessionState) {
    return (
      <div className="min-h-screen bg-primary-bg text-primary-text flex items-center justify-center p-4">
        <div className="max-w-lg w-full bg-secondary-bg border border-border-color rounded-3xl p-8 shadow-2xl space-y-6">
          <div className="flex items-center gap-3">
            <div className="p-3 rounded-2xl bg-gradient-to-br from-accent-teal to-accent-purple text-white shadow-md">
              <Sparkles size={26} />
            </div>
            <div>
              <h1 className="text-2xl font-extrabold">Sandbox LLM Experimental</h1>
              <p className="text-xs text-secondary-text">
                Condição B (Gemini) • Protocolo Piloto CAAE nº 95975526.9.0000.0104
              </p>
            </div>
          </div>

          <div className="bg-primary-bg/70 border border-border-color rounded-2xl p-4 text-sm text-secondary-text space-y-2">
            <p>
              <strong className="text-primary-text">Como funciona:</strong> informe seu PIN individual de 6 dígitos (formato <code className="text-accent-teal font-mono">XXX-XXX</code>).
            </p>
            <p className="text-xs">
              Você elaborará seu próprio prompt no Turno 1 a partir das diretrizes do cenário, com limite de até <strong>4 turnos</strong> de diálogo e salvamento automático server-side.
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              authenticateWithPin(pinInput);
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-secondary-text mb-2">
                PIN Experimental (XXX-XXX)
              </label>
              <div className="relative">
                <Key className="absolute left-4 top-1/2 -translate-y-1/2 text-accent-teal" size={18} />
                <input
                  type="text"
                  value={pinInput}
                  onChange={(e) => setPinInput(formatPinInput(e.target.value))}
                  placeholder="000-000"
                  maxLength={7}
                  className="w-full bg-primary-bg border border-border-color rounded-xl pl-12 pr-4 py-3.5 text-center font-mono text-2xl tracking-[0.25em] font-bold text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                />
              </div>
            </div>

            {authError && (
              <div className="flex items-center gap-2 text-sm text-red-400 bg-red-500/10 border border-red-500/30 rounded-xl p-3">
                <AlertTriangle size={16} className="flex-shrink-0" />
                <span>{authError}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={loadingAuth}
              className="w-full py-3.5 rounded-xl bg-gradient-to-r from-accent-teal to-accent-purple text-white font-bold shadow-lg hover:opacity-95 disabled:opacity-60 flex items-center justify-center gap-2"
            >
              {loadingAuth ? <Loader2 size={18} className="animate-spin" /> : <ShieldCheck size={18} />}
              Entrar na Sandbox Controlada
            </button>
          </form>
        </div>
      </div>
    );
  }

  const { session, scenario_meta: scenarioMeta, turns = [], artifact_submitted: isSubmitted } = sessionState;
  const turnsUsed = session?.turns_used || 0;
  const maxTurns = session?.max_turns || 4;
  const isFirstTurn = turnsUsed === 0;
  const isChatLocked = isSubmitted || turnsUsed >= maxTurns;

  return (
    <div className="min-h-screen lg:h-screen bg-primary-bg text-primary-text flex flex-col overflow-hidden">
      {/* Topbar Compacta */}
      <header className="bg-secondary-bg border-b border-border-color px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 flex-shrink-0">
        <div className="flex items-center gap-3">
          <span className="px-3 py-1 rounded-lg bg-accent-teal/15 text-accent-teal font-mono font-bold text-sm border border-accent-teal/30">
            {session?.participant_code}
          </span>
          <div>
            <h1 className="font-bold text-sm sm:text-base leading-tight">
              {scenarioMeta?.title} — Sandbox Gemini
            </h1>
            <p className="text-xs text-secondary-text">
              PIN {session?.pin} • Modelo fixo <code className="text-accent-teal">Gemini</code> (temp 0.7)
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowScenarioPanel((p) => !p)}
            className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-border-color bg-primary-bg hover:border-accent-teal flex items-center gap-1.5"
          >
            <FileText size={14} />
            Ver Cenário Completo
            {showScenarioPanel ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>

          <span className="px-3 py-1.5 rounded-lg text-xs font-bold bg-accent-purple/15 text-accent-purple border border-accent-purple/30">
            Turnos: {turnsUsed}/{maxTurns}
          </span>

          {isSubmitted ? (
            <span className="px-3 py-1.5 rounded-lg text-xs font-bold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 flex items-center gap-1">
              <CheckCircle2 size={14} /> Submetido
            </span>
          ) : (
            <span className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30">
              Em Andamento
            </span>
          )}

          <button
            type="button"
            onClick={handleLogoutSandbox}
            className="px-3 py-1.5 text-xs font-semibold rounded-lg text-red-400 hover:bg-red-500/10 flex items-center gap-1"
            title="Sair / Trocar PIN"
          >
            <LogOut size={14} /> Trocar PIN
          </button>
        </div>
      </header>

      {/* Painel Colapsável do Cenário */}
      {showScenarioPanel && scenarioMeta && (
        <div className="bg-secondary-bg/95 border-b border-border-color px-6 py-4 text-xs sm:text-sm space-y-1.5 flex-shrink-0">
          <p><strong>Disciplina:</strong> {scenarioMeta.discipline}</p>
          <p><strong>Turma e Duração:</strong> {scenarioMeta.audience}</p>
          <p><strong>Perfis Motivacionais:</strong> {scenarioMeta.profiles}</p>
          <p className="text-amber-400 font-semibold">{scenarioMeta.restriction}</p>
        </div>
      )}

      {/* Split-Screen */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 min-h-0 overflow-y-auto lg:overflow-hidden">
        {/* COLUNA ESQUERDA: CHAT GPT-4o */}
        <section className="lg:col-span-6 flex flex-col border-b lg:border-b-0 lg:border-r border-border-color min-h-[500px] lg:min-h-0">
          <div className="px-4 py-2.5 bg-secondary-bg/60 border-b border-border-color text-xs font-bold uppercase tracking-wider text-secondary-text flex justify-between">
            <span>Diálogo com Assistente Generativo (Máx. 4 Turnos)</span>
            <span>Avalie cada resposta (👍/👎)</span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar">
            {turns.length === 0 && (
              <div className="bg-secondary-bg border border-dashed border-accent-teal/40 rounded-2xl p-5 text-sm text-secondary-text space-y-2.5">
                <p className="font-bold text-primary-text">Dicas para elaborar seu Prompt Inicial (Turno 1)</p>
                <p className="text-xs">
                  Elabore seu próprio prompt com base no cenário recebido (clique em <strong className="text-primary-text">Ver Cenário Completo</strong> no topo se precisar consultar os detalhes). Para obter uma resposta mais útil, considere mencionar:
                </p>
                <ul className="list-disc pl-5 space-y-1 text-xs">
                  <li>O contexto da turma (disciplina, tamanho, perfil motivacional e duração da aula);</li>
                  <li>O objetivo de aprendizagem principal;</li>
                  <li>A infraestrutura e os recursos disponíveis;</li>
                  <li>As restrições pedagógicas ou riscos que você deseja evitar.</li>
                </ul>
              </div>
            )}

            {turns.map((turn) => (
              <div key={turn.turn_number} className="space-y-3">
                {/* Mensagem Docente */}
                <div className="flex justify-end">
                  <div className="max-w-[88%] bg-accent-teal/15 border border-accent-teal/30 rounded-2xl rounded-tr-sm px-4 py-3 text-sm whitespace-pre-wrap">
                    <div className="text-[11px] font-bold text-accent-teal mb-1">
                      Você • Turno {turn.turn_number}/{maxTurns}
                    </div>
                    {turn.user_prompt}
                  </div>
                </div>

                {/* Resposta GPT-4o */}
                <div
                  className="flex justify-start"
                  onCopy={() => {
                    const sel = window.getSelection()?.toString() || '';
                    sendTelemetry('copy_assistant_text', {
                      turn_number: turn.turn_number,
                      char_length: sel.length,
                    });
                  }}
                >
                  <div className="max-w-[94%] bg-secondary-bg border border-border-color rounded-2xl rounded-tl-sm px-4 py-3 text-sm space-y-3 shadow-sm">
                    <div className="flex items-center justify-between gap-2 text-[11px] text-secondary-text border-b border-border-color pb-1.5">
                      <span className="font-bold text-accent-purple">Gemini ({turn.model})</span>
                      <span>{(turn.latency_ms / 1000).toFixed(1)}s • {turn.total_tokens} tokens</span>
                    </div>

                    <div className="prose prose-sm dark:prose-invert max-w-none leading-relaxed">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {turn.assistant_response}
                      </ReactMarkdown>
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-border-color">
                      <span className="text-[11px] text-secondary-text">Esta resposta foi útil?</span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleVoteTurn(turn.turn_number, 'up')}
                          className={`px-2.5 py-1 rounded-lg text-xs font-semibold flex items-center gap-1 border transition-all ${
                            turn.rating === 'up'
                              ? 'bg-emerald-500/20 border-emerald-500 text-emerald-400'
                              : 'border-border-color text-secondary-text hover:text-primary-text'
                          }`}
                        >
                          <ThumbsUp size={13} /> Útil
                        </button>
                        <button
                          type="button"
                          onClick={() => handleVoteTurn(turn.turn_number, 'down')}
                          className={`px-2.5 py-1 rounded-lg text-xs font-semibold flex items-center gap-1 border transition-all ${
                            turn.rating === 'down'
                              ? 'bg-red-500/20 border-red-500 text-red-400'
                              : 'border-border-color text-secondary-text hover:text-primary-text'
                          }`}
                        >
                          <ThumbsDown size={13} /> Pouco útil
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            ))}
            <div ref={chatEndRef} />
          </div>

          {/* Área de Envio */}
          <form onSubmit={handleSendTurn} className="p-4 bg-secondary-bg border-t border-border-color space-y-2.5 flex-shrink-0">
            {isChatLocked ? (
              <div className="p-3 rounded-xl bg-primary-bg border border-border-color text-xs text-secondary-text text-center">
                {isSubmitted
                  ? 'Plano final já submetido. Consulta encerrada.'
                  : `Limite de ${maxTurns} turnos atingido. Conclua a redação do seu plano ao lado e clique em Submeter.`}
              </div>
            ) : (
              <>
                <textarea
                  value={promptInput}
                  onChange={(e) => setPromptInput(e.target.value)}
                  rows={isFirstTurn ? 5 : 3}
                  placeholder={
                    isFirstTurn
                      ? 'Escreva aqui seu prompt inicial descrevendo o contexto da turma, objetivo e restrições (Turno 1 de 4)...'
                      : `Escreva seu refinamento livre (Turno ${turnsUsed + 1} de ${maxTurns})...`
                  }
                  className="w-full bg-primary-bg border border-border-color rounded-xl p-3 text-sm text-primary-text outline-none focus:ring-2 focus:ring-accent-teal custom-scrollbar"
                />
                <div className="flex items-center justify-between gap-3">
                  <span className="text-[11px] text-secondary-text">
                    {isFirstTurn
                      ? 'Elabore seu prompt inicial (Turno 1) e depois faça até 3 refinamentos.'
                      : `Restam ${maxTurns - turnsUsed} turno(s) de refinamento.`}
                  </span>
                  <button
                    type="submit"
                    disabled={sendingTurn}
                    className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-accent-teal to-accent-purple text-white text-xs sm:text-sm font-bold shadow hover:opacity-90 disabled:opacity-60 flex items-center gap-2"
                  >
                    {sendingTurn ? <Loader2 size={16} className="animate-spin" /> : <Send size={15} />}
                    {isFirstTurn
                      ? `Enviar Prompt Inicial (Turno 1/${maxTurns})`
                      : `Enviar Refinamento (Turno ${turnsUsed + 1}/${maxTurns})`}
                  </button>
                </div>
              </>
            )}
          </form>
        </section>

        {/* COLUNA DIREITA: ARTEFATO APÊNDICE E + DECISION LOG */}
        <section className="lg:col-span-6 flex flex-col min-h-0 bg-primary-bg/40">
          <div className="px-4 py-2.5 bg-secondary-bg/60 border-b border-border-color flex items-center justify-between text-xs">
            <span className="font-bold uppercase tracking-wider text-secondary-text">
              Artefato Final Padronizado (Apêndice E) & Decision Log
            </span>
            <span
              className={`font-semibold ${
                totalWordCount >= 300 && totalWordCount <= 600 ? 'text-emerald-400' : 'text-secondary-text'
              }`}
            >
              {totalWordCount} palavras (sugestão: 300–600)
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 custom-scrollbar">
            <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-3 text-xs text-amber-300">
              Redija o plano com suas próprias palavras e escolhas pedagógicas. É vedado colar respostas brutas sem autoria/síntese docente.
            </div>

            {ARTIFACT_FIELDS.map((field) => (
              <div key={field.key} className="space-y-1">
                <label className="block text-xs font-bold text-primary-text">{field.label}</label>
                <p className="text-[11px] text-secondary-text">{field.hint}</p>
                <textarea
                  rows={field.rows}
                  disabled={isSubmitted}
                  value={artifactForm[field.key] || ''}
                  onChange={(e) => setArtifactForm((p) => ({ ...p, [field.key]: e.target.value }))}
                  onPaste={(e) => handlePasteArtifact(field.key, e)}
                  className="w-full bg-secondary-bg border border-border-color rounded-xl p-3 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none disabled:opacity-75"
                />
              </div>
            ))}

            <div className="pt-3 border-t border-border-color space-y-3">
              <h3 className="text-sm font-bold text-accent-teal">Registro Estruturado de Decisões (Decision Log)</h3>
              {DECISION_FIELDS.map((field) => (
                <div key={field.key} className="space-y-1">
                  <label className="block text-xs font-bold text-primary-text">{field.label}</label>
                  <textarea
                    rows={2}
                    disabled={isSubmitted}
                    value={decisionLogForm[field.key] || ''}
                    onChange={(e) => setDecisionLogForm((p) => ({ ...p, [field.key]: e.target.value }))}
                    className="w-full bg-secondary-bg border border-border-color rounded-xl p-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none disabled:opacity-75"
                  />
                </div>
              ))}
            </div>
          </div>

          <div className="p-4 bg-secondary-bg border-t border-border-color flex flex-wrap items-center justify-between gap-3 flex-shrink-0">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleDownloadPlan}
                className="px-3 py-2 text-xs font-semibold rounded-xl border border-border-color hover:border-accent-teal flex items-center gap-1.5"
              >
                <Download size={14} /> Baixar .md
              </button>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard.writeText(buildMarkdownExport());
                  showToast('Plano copiado para a área de transferência!', 'info');
                }}
                className="px-3 py-2 text-xs font-semibold rounded-xl border border-border-color hover:border-accent-teal flex items-center gap-1.5"
              >
                <Copy size={14} /> Copiar Texto
              </button>
            </div>

            {!isSubmitted && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={savingArtifact}
                  onClick={() => handleSaveOrSubmit(false)}
                  className="px-4 py-2 text-xs sm:text-sm font-semibold rounded-xl border border-accent-teal text-accent-teal hover:bg-accent-teal/10 disabled:opacity-60 flex items-center gap-1.5"
                >
                  <Save size={15} /> Salvar Rascunho
                </button>
                <button
                  type="button"
                  disabled={savingArtifact}
                  onClick={() => handleSaveOrSubmit(true)}
                  className="px-4 py-2 text-xs sm:text-sm font-bold rounded-xl bg-gradient-to-r from-accent-teal to-accent-purple text-white shadow hover:opacity-90 disabled:opacity-60 flex items-center gap-1.5"
                >
                  {savingArtifact ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={15} />}
                  Finalizar e Submeter Plano
                </button>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

export default ExperimentSandboxPage;
