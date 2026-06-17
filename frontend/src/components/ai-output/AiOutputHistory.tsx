// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useEffect, useRef } from 'react';
import { AiOutputBox } from './AiOutputBox';
import DebugPanel from '../debug/DebugPanel';
import type { Turn } from '../../hooks/useStreamingResponse';
import type { EntityRef } from '../../types/types';
import './AiOutputHistory.css';

/** Merges globally resolved highlights with per-turn pipeline mentions (deduped by id). */
function mergeEntityRefsForTurn(globalList: EntityRef[], extra: EntityRef[] | null | undefined): EntityRef[] {
  if (!extra?.length) return globalList;
  const seen = new Set(globalList.map((e) => `${e.type}:${e.id}`));
  const out = [...globalList];
  for (const e of extra) {
    const k = `${e.type}:${e.id}`;
    if (seen.has(k)) continue;
    seen.add(k);
    out.push(e);
  }
  return out;
}

/** When true, RAG debug blocks render under each turn that carries `debug` metadata. */
const DEBUG_UI = Boolean(import.meta.env.VITE_DEBUG);

interface AiOutputHistoryProps {
  turns: Turn[];
  mentionedEntities: EntityRef[];
  onEntityClick: (e: React.MouseEvent, entity: EntityRef) => void;
  onDeleteTurn: (turnId: string) => void;
  onStop?: () => void;
  mobileStopInHeader?: boolean;
}

/**
 * Renders conversation turns (newest first), merges global highlights with per-turn
 * pipeline mentions, and optionally surfaces stop in the header on mobile while streaming.
 */
export const AiOutputHistory: React.FC<AiOutputHistoryProps> = ({
  turns,
  mentionedEntities,
  onEntityClick,
  onDeleteTurn,
  onStop,
  mobileStopInHeader = false,
}) => {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lastTurnId = turns[turns.length - 1]?.id;

  useEffect(() => {
    if (!lastTurnId) return;
    scrollRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
  }, [lastTurnId]);

  return (
    <div ref={scrollRef} className="ai-output-history">
      {[...turns].reverse().map((turn) => (
        <div key={turn.id} className="ai-output-turn">
          <AiOutputBox
            summaryText={turn.summaryText}
            turnId={turn.id}
            text={turn.text}
            phase={turn.phase}
            isGenerating={turn.isStreaming}
            promptType={turn.promptType}
            promptLabel={turn.promptLabel}
            topic={turn.topic}
            errored={turn.errored}
            mentionedEntities={mergeEntityRefsForTurn(mentionedEntities, turn.entityMentions)}
            backendSources={turn.sources ?? null}
            onEntityClick={onEntityClick}
            onDelete={onDeleteTurn}
            onStop={turn.isStreaming && mobileStopInHeader ? onStop : undefined}
          />
          {DEBUG_UI && turn.debug && <DebugPanel info={turn.debug} />}
        </div>
      ))}
    </div>
  );
};
