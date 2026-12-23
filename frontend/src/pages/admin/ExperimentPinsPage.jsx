// frontend/src/pages/admin/ExperimentPinsPage.jsx
import React, { useState, useEffect, useContext, useCallback } from 'react';
import { AuthContext } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import api from '../../services/api';
import ConfirmationModal from '../../components/ConfirmationModal';
import {
  Key,
  UserPlus,
  Copy,
  RefreshCw,
  Ban,
  Trash2,
  FlaskConical,
  Mail,
  CheckCircle2,
  ShieldAlert,
  Loader2,
  Eye,
  Download,
  Link2,
  X,
} from 'lucide-react';

const MATRIX_PRESETS = [
  { label: 'P0 (Pré-Teste)', participant_code: 'P0', stratum: 'pre_teste', first_condition: 'PORTAL', portal_scenario: 'A', llm_scenario: 'B' },
  { label: 'P1 (Inic.)', participant_code: 'P1', stratum: 'iniciante', first_condition: 'PORTAL', portal_scenario: 'A', llm_scenario: 'B' },
  { label: 'P2 (Inic.)', participant_code: 'P2', stratum: 'iniciante', first_condition: 'LLM', portal_scenario: 'B', llm_scenario: 'A' },
  { label: 'P3 (Interm.)', participant_code: 'P3', stratum: 'intermediario', first_condition: 'PORTAL', portal_scenario: 'B', llm_scenario: 'A' },
  { label: 'P4 (Interm.)', participant_code: 'P4', stratum: 'intermediario', first_condition: 'LLM', portal_scenario: 'A', llm_scenario: 'B' },
  { label: 'P5 (Avanç.)', participant_code: 'P5', stratum: 'avancado', first_condition: 'PORTAL', portal_scenario: 'A', llm_scenario: 'B' },
  { label: 'P6 (Avanç.)', participant_code: 'P6', stratum: 'avancado', first_condition: 'LLM', portal_scenario: 'B', llm_scenario: 'A' },
];

const STATUS_STYLES = {
  ACTIVE: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  IN_PROGRESS: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  COMPLETED: 'bg-blue-500/15 text-blue-400 border-blue-500/30',
  REVOKED: 'bg-red-500/15 text-red-400 border-red-500/30',
};

/**
 * ExperimentPinsPage
 *
 * Architectural intent: Unified administrative console for generating and managing
 * PhD Pilot Experiment PINs (XXX-XXX) aligned with the 3x3 experimental matrix, as well as
 * issuing direct teacher access codes (PROF-XXXX-XXXX) by name and email without requiring
 * prior contact form submissions.
 */
function ExperimentPinsPage() {
  const { user } = useContext(AuthContext);
  const { showToast } = useToast();
  const [activeTab, setActiveTab] = useState('pins'); // 'pins' | 'teacher-codes'

  // --- Estado dos PINs do Experimento ---
  const [pins, setPins] = useState([]);
  const [loadingPins, setLoadingPins] = useState(true);
  const [submittingPin, setSubmittingPin] = useState(false);
  const [pinForm, setPinForm] = useState({
    name: '',
    email: '',
    participant_code: 'P1',
    stratum: 'iniciante',
    first_condition: 'PORTAL',
    portal_scenario: 'A',
    llm_scenario: 'B',
    send_email: false,
  });

  // --- Estado dos Códigos Diretos de Professor ---
  const [teacherCodes, setTeacherCodes] = useState([]);
  const [loadingCodes, setLoadingCodes] = useState(true);
  const [submittingCode, setSubmittingCode] = useState(false);
  const [codeForm, setCodeForm] = useState({
    name: '',
    email: '',
    send_email: true,
  });

  const [modalConfig, setModalConfig] = useState({
    isOpen: false,
    action: null,
    itemId: null,
    title: '',
    message: '',
  });
  const [inspectedSession, setInspectedSession] = useState(null);
  const [loadingInspect, setLoadingInspect] = useState(false);
  const [exportingFormat, setExportingFormat] = useState('');

  const fetchPins = useCallback(async () => {
    if (!user?.token) return;
    setLoadingPins(true);
    try {
      const res = await api.get('/admin/experiment/pins');
      setPins(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      showToast(e.response?.data?.message || 'Erro ao carregar PINs do experimento.', 'error');
    } finally {
      setLoadingPins(false);
    }
  }, [user, showToast]);

  const fetchTeacherCodes = useCallback(async () => {
    if (!user?.token) return;
    setLoadingCodes(true);
    try {
      const res = await api.get('/admin/teacher-codes');
      setTeacherCodes(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      showToast(e.response?.data?.message || 'Erro ao carregar códigos de professores.', 'error');
    } finally {
      setLoadingCodes(false);
    }
  }, [user, showToast]);

  useEffect(() => {
    fetchPins();
    fetchTeacherCodes();
  }, [fetchPins, fetchTeacherCodes]);

  const applyMatrixPreset = (preset) => {
    setPinForm((prev) => ({
      ...prev,
      participant_code: preset.participant_code,
      stratum: preset.stratum,
      first_condition: preset.first_condition,
      portal_scenario: preset.portal_scenario,
      llm_scenario: preset.llm_scenario,
    }));
  };

  const handleLlmScenarioChange = (llmScenario) => {
    setPinForm((prev) => ({
      ...prev,
      llm_scenario: llmScenario,
      portal_scenario: llmScenario === 'A' ? 'B' : 'A',
    }));
  };

  const handleCreatePin = async (e) => {
    e.preventDefault();
    if (submittingPin) return;
    setSubmittingPin(true);
    try {
      const res = await api.post('/admin/experiment/pins', pinForm);
      const created = res.data?.pin;
      if (created) {
        setPins((prev) => [created, ...prev]);
        showToast(`PIN ${created.pin} gerado para ${created.participant_code}.`, 'success');
        setPinForm((prev) => ({ ...prev, name: '', email: '' }));
      }
    } catch (err) {
      showToast(err.response?.data?.message || 'Erro ao gerar PIN experimental.', 'error');
    } finally {
      setSubmittingPin(false);
    }
  };

  const handleCreateTeacherCode = async (e) => {
    e.preventDefault();
    if (submittingCode) return;
    setSubmittingCode(true);
    try {
      const res = await api.post('/admin/teacher-codes', codeForm);
      const created = res.data?.teacher_code;
      if (created) {
        setTeacherCodes((prev) => [created, ...prev.filter((c) => c.id !== created.id)]);
        const emailInfo = res.data?.email_sent ? ' (e-mail enviado)' : ' (código pronto para cópia)';
        showToast(`Código ${created.code} gerado com sucesso${emailInfo}.`, 'success');
        setCodeForm((prev) => ({ ...prev, name: '', email: '' }));
      }
    } catch (err) {
      showToast(err.response?.data?.message || 'Erro ao gerar código de professor.', 'error');
    } finally {
      setSubmittingCode(false);
    }
  };

  const handleCopy = (value, label = 'Código') => {
    navigator.clipboard.writeText(value);
    showToast(`${label} ${value} copiado!`, 'info');
  };

  const handlePinLifecycle = async (action, pinRecord) => {
    try {
      if (action === 'reset') {
        const res = await api.patch(`/admin/experiment/pins/${pinRecord.id}/reset`);
        setPins((prev) => prev.map((p) => (p.id === pinRecord.id ? res.data.pin : p)));
        showToast(`PIN ${pinRecord.pin} reiniciado (0/${pinRecord.max_turns} turnos).`, 'success');
      } else if (action === 'revoke') {
        const res = await api.patch(`/admin/experiment/pins/${pinRecord.id}/revoke`);
        setPins((prev) => prev.map((p) => (p.id === pinRecord.id ? res.data.pin : p)));
        showToast(`PIN ${pinRecord.pin} revogado.`, 'info');
      }
    } catch (err) {
      showToast(err.response?.data?.message || 'Falha ao atualizar status do PIN.', 'error');
    }
  };

  const handleConfirmModalAction = async () => {
    const { action, itemId } = modalConfig;
    try {
      if (action === 'delete_pin') {
        await api.delete(`/admin/experiment/pins/${itemId}`);
        setPins((prev) => prev.filter((p) => p.id !== itemId));
        showToast('PIN excluído permanentemente.', 'success');
      } else if (action === 'delete_code') {
        await api.delete(`/admin/teacher-codes/${itemId}`);
        setTeacherCodes((prev) => prev.filter((c) => c.id !== itemId));
        showToast('Código removido com sucesso.', 'success');
      }
    } catch (err) {
      showToast(err.response?.data?.message || 'Erro ao executar exclusão.', 'error');
    } finally {
      setModalConfig({ isOpen: false, action: null, itemId: null, title: '', message: '' });
    }
  };

  const handleInspectPin = async (pinRecord) => {
    if (loadingInspect) return;
    setLoadingInspect(true);
    try {
      const res = await api.get(`/admin/experiment/pins/${pinRecord.id}`);
      setInspectedSession(res.data);
    } catch (err) {
      showToast(err.response?.data?.message || 'Falha ao carregar transcrição da sessão.', 'error');
    } finally {
      setLoadingInspect(false);
    }
  };

  const handleExportExperiment = async (format) => {
    if (exportingFormat) return;
    setExportingFormat(format);
    try {
      const isCsv = format === 'csv';
      const res = await api.get('/admin/experiment/export', {
        params: { format },
        responseType: isCsv ? 'blob' : 'json',
      });
      const blob = isCsv
        ? new Blob([res.data], { type: 'text/csv;charset=utf-8;' })
        : new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `experimento_piloto_${new Date().toISOString().split('T')[0]}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast(`Exportação ${format.toUpperCase()} concluída.`, 'success');
    } catch (err) {
      showToast(err.response?.data?.message || 'Erro ao exportar dados do experimento.', 'error');
    } finally {
      setExportingFormat('');
    }
  };

  return (
    <div className="animate-fade-in space-y-6 text-primary-text">
      {/* Cabeçalho */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-3">
            <span className="p-2.5 rounded-xl bg-accent-teal/15 text-accent-teal">
              <Key size={26} />
            </span>
            Experimento & PINs de Acesso
          </h1>
          <p className="text-secondary-text text-sm mt-1">
            Emissão pseudonimizada de PINs da Sandbox LLM (XXX-XXX) e criação direta de códigos de professor por Nome e E-mail.
          </p>
        </div>

        {/* Alternador de Abas */}
        <div className="flex bg-secondary-bg border border-border-color p-1 rounded-xl">
          <button
            onClick={() => setActiveTab('pins')}
            className={`px-4 py-2 text-sm font-semibold rounded-lg flex items-center gap-2 transition-all ${
              activeTab === 'pins'
                ? 'bg-gradient-to-r from-accent-teal to-accent-purple text-white shadow'
                : 'text-secondary-text hover:text-primary-text'
            }`}
          >
            <FlaskConical size={16} />
            PINs Experimento ({pins.length})
          </button>
          <button
            onClick={() => setActiveTab('teacher-codes')}
            className={`px-4 py-2 text-sm font-semibold rounded-lg flex items-center gap-2 transition-all ${
              activeTab === 'teacher-codes'
                ? 'bg-gradient-to-r from-accent-teal to-accent-purple text-white shadow'
                : 'text-secondary-text hover:text-primary-text'
            }`}
          >
            <UserPlus size={16} />
            Códigos de Professor ({teacherCodes.length})
          </button>
        </div>
      </div>

      {/* ABA 1: PINS DO EXPERIMENTO */}
      {activeTab === 'pins' && (
        <div className="space-y-6">
          <div className="bg-secondary-bg border border-border-color rounded-2xl p-6 shadow-md space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <h2 className="text-lg font-bold">Gerar PIN Experimental (Matriz 3×3)</h2>
              <span className="text-xs text-secondary-text">
                LGPD (CAAE 95975526.9.0000.0104): Nome e e-mail ficam restritos ao Admin.
              </span>
            </div>

            {/* Presets da Matriz 3x3 */}
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-secondary-text mb-2">
                Presets Rápidos do Protocolo (P0–P6)
              </p>
              <div className="flex flex-wrap gap-2">
                {MATRIX_PRESETS.map((preset) => (
                  <button
                    key={preset.participant_code}
                    type="button"
                    onClick={() => applyMatrixPreset(preset)}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-lg border transition-all ${
                      pinForm.participant_code === preset.participant_code
                        ? 'bg-accent-teal/20 border-accent-teal text-accent-teal'
                        : 'bg-primary-bg border-border-color text-secondary-text hover:text-primary-text'
                    }`}
                  >
                    {preset.label} • 1ª {preset.first_condition} • LLM {preset.llm_scenario}
                  </button>
                ))}
              </div>
            </div>

            <form onSubmit={handleCreatePin} className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">Nome do Docente *</label>
                <input
                  type="text"
                  required
                  value={pinForm.name}
                  onChange={(e) => setPinForm((p) => ({ ...p, name: e.target.value }))}
                  placeholder="Ex: Profa. Ana Costa"
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">E-mail *</label>
                <input
                  type="email"
                  required
                  value={pinForm.email}
                  onChange={(e) => setPinForm((p) => ({ ...p, email: e.target.value }))}
                  placeholder="docente@universidade.edu.br"
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-secondary-text mb-1">ID Participante *</label>
                  <input
                    type="text"
                    required
                    value={pinForm.participant_code}
                    onChange={(e) => setPinForm((p) => ({ ...p, participant_code: e.target.value }))}
                    placeholder="P1"
                    className="w-full bg-primary-bg border border-border-color rounded-xl px-3 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-secondary-text mb-1">Estrato</label>
                  <select
                    value={pinForm.stratum}
                    onChange={(e) => setPinForm((p) => ({ ...p, stratum: e.target.value }))}
                    className="w-full bg-primary-bg border border-border-color rounded-xl px-3 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                  >
                    <option value="pre_teste">Pré-Teste (P0)</option>
                    <option value="iniciante">Iniciante</option>
                    <option value="intermediario">Intermediário</option>
                    <option value="avancado">Avançado</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">1ª Condição (Bloco 1)</label>
                <select
                  value={pinForm.first_condition}
                  onChange={(e) => setPinForm((p) => ({ ...p, first_condition: e.target.value }))}
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                >
                  <option value="PORTAL">Inicia no Portal GamificaEdu</option>
                  <option value="LLM">Inicia na Sandbox LLM (Gemini)</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">Cenário na Sandbox LLM</label>
                <select
                  value={pinForm.llm_scenario}
                  onChange={(e) => handleLlmScenarioChange(e.target.value)}
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                >
                  <option value="A">Cenário A — Engenharia de Requisitos (Portal = B)</option>
                  <option value="B">Cenário B — Testes de Software (Portal = A)</option>
                </select>
              </div>

              <div className="flex items-end justify-between gap-3">
                <label className="flex items-center gap-2 text-xs text-secondary-text cursor-pointer select-none pb-2">
                  <input
                    type="checkbox"
                    checked={pinForm.send_email}
                    onChange={(e) => setPinForm((p) => ({ ...p, send_email: e.target.checked }))}
                    className="rounded border-border-color text-accent-teal focus:ring-accent-teal"
                  />
                  Enviar PIN por e-mail
                </label>

                <button
                  type="submit"
                  disabled={submittingPin}
                  className="px-5 py-2.5 bg-gradient-to-r from-accent-teal to-accent-purple text-white font-bold text-sm rounded-xl shadow hover:opacity-90 disabled:opacity-60 flex items-center gap-2"
                >
                  {submittingPin ? <Loader2 size={16} className="animate-spin" /> : <Key size={16} />}
                  Gerar PIN (XXX-XXX)
                </button>
              </div>
            </form>
          </div>

          {/* Tabela de PINs */}
          <div className="bg-secondary-bg border border-border-color rounded-2xl shadow-md overflow-hidden">
            <div className="p-4 border-b border-border-color flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-bold text-lg">PINs Emitidos</h3>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleCopy(`${window.location.origin}/experimento/sandbox`, 'Link da Sandbox LLM')}
                  className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-accent-teal/50 bg-accent-teal/10 text-accent-teal hover:bg-accent-teal/20 flex items-center gap-1.5"
                >
                  <Link2 size={13} /> Copiar Link da Sandbox LLM
                </button>
                <button
                  onClick={() => handleExportExperiment('json')}
                  disabled={Boolean(exportingFormat)}
                  className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-border-color hover:border-accent-teal flex items-center gap-1.5"
                >
                  <Download size={13} /> Exportar JSON
                </button>
                <button
                  onClick={() => handleExportExperiment('csv')}
                  disabled={Boolean(exportingFormat)}
                  className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-border-color hover:border-accent-teal flex items-center gap-1.5"
                >
                  <Download size={13} /> Exportar CSV
                </button>
                <button onClick={fetchPins} className="text-xs text-accent-teal hover:underline flex items-center gap-1 ml-2">
                  <RefreshCw size={13} /> Atualizar
                </button>
              </div>
            </div>
            {loadingPins ? (
              <div className="p-10 text-center text-secondary-text">Carregando PINs...</div>
            ) : pins.length === 0 ? (
              <div className="p-10 text-center text-secondary-text">
                Nenhum PIN gerado ainda. Utilize um preset acima para iniciar o piloto.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-border-color text-sm">
                  <thead className="bg-primary-bg/60 text-xs uppercase text-secondary-text">
                    <tr>
                      <th className="px-4 py-3 text-left">PIN</th>
                      <th className="px-4 py-3 text-left">ID / Estrato</th>
                      <th className="px-4 py-3 text-left">Participante (Admin)</th>
                      <th className="px-4 py-3 text-left">Matriz 3×3</th>
                      <th className="px-4 py-3 text-left">Turnos / Status</th>
                      <th className="px-4 py-3 text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-color">
                    {pins.map((p) => (
                      <tr key={p.id} className="hover:bg-hover-bg-color transition-colors">
                        <td className="px-4 py-3 font-mono font-bold text-accent-teal whitespace-nowrap">
                          <div className="flex items-center gap-2">
                            <span>{p.pin}</span>
                            <button
                              onClick={() => handleCopy(p.pin, 'PIN')}
                              title="Copiar PIN"
                              className="p-1 rounded hover:bg-primary-bg text-secondary-text hover:text-primary-text"
                            >
                              <Copy size={14} />
                            </button>
                            <button
                              onClick={() => handleCopy(`${window.location.origin}/experimento/sandbox?pin=${p.pin}`, 'Link Sandbox')}
                              title="Copiar Link Direto da Sandbox"
                              className="p-1 rounded hover:bg-primary-bg text-secondary-text hover:text-accent-teal"
                            >
                              <Link2 size={14} />
                            </button>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <span className="font-bold">{p.participant_code}</span>
                          {p.stratum && (
                            <span className="block text-xs text-secondary-text">{p.stratum}</span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-medium">{p.name}</div>
                          <div className="text-xs text-secondary-text">{p.email}</div>
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <span className="font-semibold">1º: {p.first_condition}</span>
                          <span className="block text-secondary-text">
                            Portal: Cen. {p.portal_scenario} | LLM: Cen. {p.llm_scenario}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <span className={`px-2 py-0.5 text-xs font-semibold rounded-full border ${STATUS_STYLES[p.status] || ''}`}>
                              {p.status}
                            </span>
                            <span className="text-xs text-secondary-text">
                              {p.turns_used}/{p.max_turns} turnos
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <button
                              onClick={() => handleInspectPin(p)}
                              title="Ver Sessão, Transcrição e Plano"
                              className="p-1.5 rounded-lg text-accent-teal hover:bg-accent-teal/10"
                            >
                              <Eye size={15} />
                            </button>
                            <button
                              onClick={() => handlePinLifecycle('reset', p)}
                              title="Resetar sessões e turnos"
                              className="p-1.5 rounded-lg text-blue-400 hover:bg-blue-500/10"
                            >
                              <RefreshCw size={15} />
                            </button>
                            {p.status !== 'REVOKED' && (
                              <button
                                onClick={() => handlePinLifecycle('revoke', p)}
                                title="Revogar PIN"
                                className="p-1.5 rounded-lg text-amber-400 hover:bg-amber-500/10"
                              >
                                <Ban size={15} />
                              </button>
                            )}
                            <button
                              onClick={() =>
                                setModalConfig({
                                  isOpen: true,
                                  action: 'delete_pin',
                                  itemId: p.id,
                                  title: `Excluir PIN ${p.pin}`,
                                  message: `Deseja excluir permanentemente o PIN de ${p.participant_code} (${p.name})?`,
                                })
                              }
                              title="Excluir PIN"
                              className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/10"
                            >
                              <Trash2 size={15} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ABA 2: CÓDIGOS DIRETOS DE PROFESSOR */}
      {activeTab === 'teacher-codes' && (
        <div className="space-y-6">
          <div className="bg-secondary-bg border border-border-color rounded-2xl p-6 shadow-md space-y-4">
            <div>
              <h2 className="text-lg font-bold">Criar Código Institucional de Professor (PROF-XXXX-XXXX)</h2>
              <p className="text-xs text-secondary-text mt-1">
                Permite gerar uma chave vinculada diretamente a Nome e E-mail para cadastro imediato do docente em /register, sem precisar de solicitação prévia no Fale Conosco.
              </p>
            </div>

            <form onSubmit={handleCreateTeacherCode} className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">Nome do Professor *</label>
                <input
                  type="text"
                  required
                  value={codeForm.name}
                  onChange={(e) => setCodeForm((p) => ({ ...p, name: e.target.value }))}
                  placeholder="Ex: Prof. Carlos Mendes"
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-secondary-text mb-1">E-mail Institucional *</label>
                <input
                  type="email"
                  required
                  value={codeForm.email}
                  onChange={(e) => setCodeForm((p) => ({ ...p, email: e.target.value }))}
                  placeholder="professor@instituicao.edu.br"
                  className="w-full bg-primary-bg border border-border-color rounded-xl px-3.5 py-2.5 text-sm text-primary-text focus:ring-2 focus:ring-accent-teal outline-none"
                />
              </div>

              <div className="flex items-center justify-between gap-3">
                <label className="flex items-center gap-2 text-xs text-secondary-text cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={codeForm.send_email}
                    onChange={(e) => setCodeForm((p) => ({ ...p, send_email: e.target.checked }))}
                    className="rounded border-border-color text-accent-teal focus:ring-accent-teal"
                  />
                  <Mail size={14} /> Enviar e-mail
                </label>

                <button
                  type="submit"
                  disabled={submittingCode}
                  className="px-5 py-2.5 bg-gradient-to-r from-accent-teal to-accent-purple text-white font-bold text-sm rounded-xl shadow hover:opacity-90 disabled:opacity-60 flex items-center gap-2"
                >
                  {submittingCode ? <Loader2 size={16} className="animate-spin" /> : <UserPlus size={16} />}
                  Gerar Código
                </button>
              </div>
            </form>
          </div>

          <div className="bg-secondary-bg border border-border-color rounded-2xl shadow-md overflow-hidden">
            <div className="p-4 border-b border-border-color flex items-center justify-between">
              <h3 className="font-bold text-lg">Códigos Institucionais Gerados</h3>
              <button onClick={fetchTeacherCodes} className="text-xs text-accent-teal hover:underline flex items-center gap-1">
                <RefreshCw size={13} /> Atualizar
              </button>
            </div>

            {loadingCodes ? (
              <div className="p-10 text-center text-secondary-text">Carregando códigos...</div>
            ) : teacherCodes.length === 0 ? (
              <div className="p-10 text-center text-secondary-text">Nenhum código de professor emitido até o momento.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-border-color text-sm">
                  <thead className="bg-primary-bg/60 text-xs uppercase text-secondary-text">
                    <tr>
                      <th className="px-4 py-3 text-left">Código</th>
                      <th className="px-4 py-3 text-left">Professor</th>
                      <th className="px-4 py-3 text-left">E-mail</th>
                      <th className="px-4 py-3 text-left">Status</th>
                      <th className="px-4 py-3 text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-color">
                    {teacherCodes.map((c) => (
                      <tr key={c.id} className="hover:bg-hover-bg-color transition-colors">
                        <td className="px-4 py-3 font-mono font-bold text-accent-teal whitespace-nowrap">
                          <div className="flex items-center gap-2">
                            <span>{c.code}</span>
                            <button
                              onClick={() => handleCopy(c.code, 'Código')}
                              title="Copiar código"
                              className="p-1 rounded hover:bg-primary-bg text-secondary-text hover:text-primary-text"
                            >
                              <Copy size={14} />
                            </button>
                          </div>
                        </td>
                        <td className="px-4 py-3 font-medium">{c.name || '—'}</td>
                        <td className="px-4 py-3 text-secondary-text">{c.email}</td>
                        <td className="px-4 py-3">
                          {c.is_used ? (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 text-xs font-semibold rounded-full bg-blue-500/15 text-blue-400 border border-blue-500/30">
                              <CheckCircle2 size={12} /> Utilizado
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 text-xs font-semibold rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                              <ShieldAlert size={12} /> Disponível
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {!c.is_used && (
                            <button
                              onClick={() =>
                                setModalConfig({
                                  isOpen: true,
                                  action: 'delete_code',
                                  itemId: c.id,
                                  title: `Excluir Código ${c.code}`,
                                  message: `Deseja remover o código não utilizado de ${c.email}?`,
                                })
                              }
                              title="Remover código não utilizado"
                              className="p-1.5 rounded-lg text-red-400 hover:bg-red-500/10"
                            >
                              <Trash2 size={15} />
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* MODAL DE INSPEÇÃO DE SESSÃO SANDBOX */}
      {inspectedSession && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-secondary-bg border border-border-color rounded-2xl shadow-2xl max-w-4xl w-full max-h-[88vh] flex flex-col overflow-hidden">
            <div className="px-6 py-4 border-b border-border-color flex items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-primary-text">
                  Sessão {inspectedSession.participant_code} • PIN {inspectedSession.pin}
                </h3>
                <p className="text-xs text-secondary-text">
                  {inspectedSession.name} ({inspectedSession.email}) • Cenário LLM {inspectedSession.llm_scenario} • Status: {inspectedSession.status}
                </p>
              </div>
              <button
                onClick={() => setInspectedSession(null)}
                className="p-2 rounded-lg text-secondary-text hover:text-primary-text hover:bg-primary-bg"
              >
                <X size={18} />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-6 text-sm custom-scrollbar">
              {/* Turnos GPT-4o */}
              <div className="space-y-3">
                <h4 className="font-bold text-accent-teal uppercase text-xs tracking-wider">
                  Transcrição Gemini ({(inspectedSession.session_data?.turns || []).length} turnos)
                </h4>
                {(inspectedSession.session_data?.turns || []).length === 0 ? (
                  <p className="text-secondary-text text-xs">Nenhum turno enviado até o momento.</p>
                ) : (
                  (inspectedSession.session_data?.turns || []).map((t) => (
                    <div key={t.turn_number} className="bg-primary-bg border border-border-color rounded-xl p-4 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-secondary-text border-b border-border-color pb-2">
                        <span className="font-bold text-primary-text">Turno {t.turn_number}</span>
                        <span>
                          {t.model} • {t.system_fingerprint || 'sem fingerprint'} • {t.total_tokens} tok • {t.latency_ms}ms • thinking: {t.thinking_time_ms}ms • voto: {t.rating || 'N/A'}
                        </span>
                      </div>
                      <div>
                        <span className="text-[11px] font-bold text-accent-teal">Docente:</span>
                        <p className="whitespace-pre-wrap text-xs mt-0.5">{t.user_prompt}</p>
                      </div>
                      <div>
                        <span className="text-[11px] font-bold text-accent-purple">Gemini:</span>
                        <p className="whitespace-pre-wrap text-xs mt-0.5 text-secondary-text">{t.assistant_response}</p>
                      </div>
                    </div>
                  ))
                )}
              </div>

              {/* Artefato Apêndice E */}
              <div className="space-y-2">
                <h4 className="font-bold text-accent-teal uppercase text-xs tracking-wider">
                  Artefato Padronizado (Apêndice E) {inspectedSession.artifact_submitted ? '— Submetido' : '— Rascunho'}
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                  {Object.entries(inspectedSession.session_data?.artifact || {}).map(([k, val]) => (
                    <div key={k} className="bg-primary-bg border border-border-color rounded-xl p-3">
                      <span className="font-bold text-secondary-text block mb-1">{k}</span>
                      <p className="whitespace-pre-wrap">{val || '—'}</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Decision Log */}
              <div className="space-y-2">
                <h4 className="font-bold text-accent-teal uppercase text-xs tracking-wider">Decision Log</h4>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                  {Object.entries(inspectedSession.session_data?.decision_log || {}).map(([k, val]) => (
                    <div key={k} className="bg-primary-bg border border-border-color rounded-xl p-3">
                      <span className="font-bold text-secondary-text uppercase block mb-1">{k}</span>
                      <p className="whitespace-pre-wrap">{val || '—'}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      <ConfirmationModal
        isOpen={modalConfig.isOpen}
        onClose={() => setModalConfig((p) => ({ ...p, isOpen: false }))}
        onConfirm={handleConfirmModalAction}
        title={modalConfig.title}
        message={modalConfig.message}
      />
    </div>
  );
}

export default ExperimentPinsPage;
