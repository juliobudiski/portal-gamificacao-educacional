import React from 'react';
import GameBoardEditor from '../../activity/GameBoardEditor';
import { useHelpModal } from "../../../context/HelpModalContext";
import { useAuth } from "../../../context/AuthContext";
import StepHelpButton from "../../common/StepHelpButton";
import { FaLightbulb, FaRobot, FaFlask } from 'react-icons/fa';

/**
 * Step6_GameBoard
 * 
 * Architectural intent: Acts as a structural wrapper for the complex GameBoardEditor within the
 * activity creation wizard. It isolates the contextual layout (headers, help buttons, tips) from
 * the heavy business logic of the visual node editor, maintaining high cohesion in presentation.
 */


function Step6_GameBoard({ activityData, setActivityData, onEditContent, onStructureChange }) {
  const { openHelp: _openHelp } = useHelpModal();
  const { user } = useAuth();
  const isExperimentConditionA = Boolean(
    user?.onboarding_status?.experiment_mode ||
    (typeof window !== 'undefined' && sessionStorage.getItem('EXPERIMENT_CONDITION_A') === 'true')
  );

  return (
    <div id="tour-gameboard-intro" className="space-y-10 animate-fade-in relative pb-10">
      {/* CABEÇALHO DO PASSO */}
      <div className="flex items-center justify-between border-b border-border-color pb-6">
        <div>
          <h2 className="text-3xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-accent-teal to-accent-yellow">
            Configuração do Tabuleiro
          </h2>
          <p className="mt-2 text-secondary-text text-lg">
            A trilha de progressão é o coração da sua atividade. Defina a jornada que os alunos farão.
          </p>
        </div>
        <StepHelpButton 
          contentKey="tabuleiro_progressao" 
          title="Trilha & Tabuleiro" 
          subtitle="Narrativa, quizzes & conteúdos" 
        />
      </div>

      {isExperimentConditionA && (
        <div className="bg-amber-500/10 border border-amber-500/40 p-5 rounded-2xl flex items-start gap-3">
          <FaFlask className="text-amber-400 text-2xl mt-0.5 flex-shrink-0" />
          <div className="text-sm text-primary-text space-y-1">
            <p className="font-bold text-amber-300">
              Modo Experimento Ativo (Condição A — Isolamento Estrito do MDC)
            </p>
            <p className="text-secondary-text">
              Conforme o protocolo do experimento piloto, nesta condição o planejamento concentra-se nas{' '}
              <strong>Etapas 1 a 5 (MDC)</strong> e o Assistente de IA generativa do Passo 6 permanece desativado para evitar contaminação entre condições.
            </p>
          </div>
        </div>
      )}

      <div className="bg-info-bg/30 backdrop-blur-sm border border-info/50 p-6 rounded-2xl animate-fade-in shadow-inner">
        <h4 className="flex items-center text-xl font-bold text-info mb-4 uppercase tracking-wider">
          <FaLightbulb className="mr-3 text-2xl" /> Dicas para um bom tabuleiro:
        </h4>
        <ul className="list-disc list-inside text-base text-primary-text space-y-2 leading-relaxed ml-2">
          <li>Alterne entre <strong className="text-accent-teal">Narrativa</strong> (para engajar), <strong className="text-accent-yellow">Conteúdo</strong> (para ensinar) e <strong className="text-accent-purple">Quiz</strong> (para avaliar).</li>
          <li>Evite colocar um <strong className="text-accent-purple">Quiz</strong> como o primeiro passo da trilha; prepare o aluno antes!</li>
          {!isExperimentConditionA && (
            <li>Aproveite o <strong className="text-accent-purple font-extrabold"><FaRobot className="inline mr-2 text-xl" />Assistente de IA</strong> para gerar ideias, mas <strong className="text-info">lembre-se de revisar e validar</strong> cada rascunho gerado.</li>
          )}
        </ul>
      </div>

      <div className="pt-4">
          <GameBoardEditor
            gamificationDesign={activityData.gamificationDesign}
            setActivityData={setActivityData}
            onEditContent={onEditContent}
            onStructureChange={onStructureChange}
            activityId={activityData.id}
            fullActivityData={activityData}
          />
      </div>
    </div>
  );
}

export default Step6_GameBoard;