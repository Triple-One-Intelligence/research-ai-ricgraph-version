// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode } from "react";
import { IconChevronRight } from "../../assets/icons";
import "./SlidingPanel.css";

interface SlidingPanelProps {
  isOpen: boolean;
  onToggle: () => void;
  children: ReactNode;
}

/**
 * Responsive right-side panel with both inline toggle and collapsed edge tab.
 * Below the mobile breakpoint the open panel becomes a fixed overlay sheet with
 * a backdrop; the backdrop is rendered unconditionally and CSS-gates its visibility.
 */
const SlidingPanel = ({ isOpen, onToggle, children }: SlidingPanelProps) => {
  return (
    <div className="sliding-panel-root">
      <div
        className={`sliding-panel-backdrop ${isOpen ? "sliding-panel-backdrop--visible" : ""}`}
        onClick={onToggle}
        aria-hidden="true"
      />
      <aside
        className={`sliding-panel ${isOpen ? "sliding-panel--open" : "sliding-panel--closed"}`}
        aria-hidden={!isOpen}
      >
        <div id="sliding-panel-content" className="sliding-panel-content">
          {children}
        </div>
      </aside>

      <button
        type="button"
        className={`btn btn--icon sliding-panel-handle ${isOpen ? "sliding-panel-handle--open" : "sliding-panel-handle--closed"}`}
        onClick={onToggle}
        aria-expanded={isOpen}
        aria-controls="sliding-panel-content"
        aria-label={isOpen ? "Close panel" : "Open panel"}
      >
        <IconChevronRight className="sliding-panel-handle__icon" aria-hidden />
      </button>
    </div>
  );
};

export default SlidingPanel;
