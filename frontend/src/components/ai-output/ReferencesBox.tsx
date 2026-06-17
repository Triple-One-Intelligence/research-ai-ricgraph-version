// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import type { SourceRef } from "./citations";
import PublicationDetailModal from "../publicationPopUp/PublicationDetailModal";

interface ReferencesBoxProps {
  sources: SourceRef[];
  citedNumbers: number[];
  turnId: string;
  /** When true, list every backend source, not only rows cited inline in the prose. */
  showAllSources?: boolean;
}

/**
 * Compact list of documents backing the answer.
 *
 * Narrative synthesis passes `showAllSources` so every retrieved publication
 * appears even when the prose cites sparsely. Other pipelines list cited rows
 * by default; when uncited sources remain, a toggle reveals the full context.
 */
const ReferencesBox: React.FC<ReferencesBoxProps> = ({
  sources,
  citedNumbers,
  turnId,
  showAllSources = false,
}) => {
  const { t } = useTranslation();
  const [showAll, setShowAll] = useState(false);
  const [openDoi, setOpenDoi] = useState<string | null>(null);

  if (sources.length === 0) return null;

  const citedSet = new Set(citedNumbers);

  // De-duplicate by number, keep first occurrence; sort ascending.
  const seen = new Set<number>();
  const unique = sources.filter((s) => {
    if (seen.has(s.n)) return false;
    seen.add(s.n);
    return true;
  });
  unique.sort((a, b) => a.n - b.n);

  const citedSources = unique.filter((s) => citedSet.has(s.n));
  const uncitedSources = unique.filter((s) => !citedSet.has(s.n));
  const hasUncited = uncitedSources.length > 0;
  const listedSources = showAllSources || showAll ? unique : citedSources;

  if (listedSources.length === 0) return null;

  return (
    <aside className="references-box" aria-label={t("outputbox.referencesHeading")}>
      <div className="references-box__header">
        <h4 className="references-box__heading">{t("outputbox.referencesHeading")}</h4>
        {!showAllSources && hasUncited && (
          <button
            type="button"
            className="btn btn--xs"
            onClick={() => setShowAll(!showAll)}
          >
            {showAll
              ? t("outputbox.hideUnusedSources", { count: uncitedSources.length })
              : t("outputbox.showAllSources", { count: unique.length })}
          </button>
        )}
      </div>
      <ol className="references-box__list">
        {listedSources.map((s) => (
          <li
            key={s.n}
            id={`${turnId}-ref-${s.n}`}
            className={`references-box__item ${!citedSet.has(s.n) ? "references-box__item--unused" : ""}`}
            value={s.n}
          >
            {s.doi ? (
              <button
                type="button"
                className="references-box__link"
                onClick={() => setOpenDoi(s.doi!)}
                title={t("outputbox.openSourceTitle")}
              >
                {s.title}
              </button>
            ) : s.url ? (
              <a
                className="references-box__link"
                href={s.url}
                target="_blank"
                rel="noopener noreferrer"
                title={t("outputbox.openSourceTitle")}
              >
                {s.title}
              </a>
            ) : (
              <span className="references-box__title">{s.title}</span>
            )}
            {!citedSet.has(s.n) && (
              <span
                className="references-box__unused-tag"
                title={t("outputbox.unusedSourceTooltip")}
              >
                {t("outputbox.unusedSourceTag")}
              </span>
            )}
          </li>
        ))}
      </ol>
      {openDoi && (
        <PublicationDetailModal doi={openDoi} onClose={() => setOpenDoi(null)} />
      )}
    </aside>
  );
};

export default ReferencesBox;
