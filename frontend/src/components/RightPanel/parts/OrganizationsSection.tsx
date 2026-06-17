// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import React, { type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { PAGE_SIZE } from "../constants";
import type {
  EntitySuggestion,
  NameSort,
  OrganizationRef,
  SectionCount,
  SectionState,
} from "../../../types/types";
import { IconOrganization } from "../../../assets/icons";
import ExpandableTruncatedText from "../../common/ExpandableTruncatedText";
import { SelectControl } from "../../common/SelectControl";
import CollapsibleCard from "../CollapsibleCard";
import { ConnectionListLoadMoreSkeleton } from "./ConnectionListSkeleton";

interface OrganizationsSectionProps {
  organizations: OrganizationRef[];
  pagination: SectionState;
  totalCountAuthoritative?: SectionCount | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  organizationsNameSort: NameSort;
  onOrganizationsNameSortChange: (sort: NameSort) => void;
  nameFilter: string;
  onNameFilterChange: (value: string) => void;
  filterPending?: boolean;
  onLoadMore: () => Promise<void>;
  onSelectEntity: (e: React.MouseEvent, entity: EntitySuggestion) => void;
  loadMoreRowRef: RefObject<HTMLDivElement | null>;
}

function OrganizationsSection({
  organizations,
  pagination,
  totalCountAuthoritative,
  open,
  onOpenChange,
  organizationsNameSort,
  onOrganizationsNameSortChange,
  nameFilter,
  onNameFilterChange,
  filterPending,
  onLoadMore,
  onSelectEntity,
  loadMoreRowRef,
}: OrganizationsSectionProps) {
  const { t } = useTranslation();

  const organizationsLeading = (
    <div className="right-panel-section-toolbar">
      <div
        className="right-panel-section-field"
        role="group"
        aria-label={t("rightPanel.sortOrganizations")}
      >
        <span>{t("rightPanel.sortOrganizations")}</span>
        <SelectControl
          detached
          value={organizationsNameSort}
          onChange={(e) =>
            onOrganizationsNameSortChange(e.target.value as NameSort)
          }
        >
          <option value="name_asc">{t("rightPanel.nameAsc")}</option>
          <option value="name_desc">{t("rightPanel.nameDesc")}</option>
        </SelectControl>
      </div>
      <label className="right-panel-section-field">
        <input
          type="search"
          className="right-panel-toolbar-input right-panel-toolbar-input--grow"
          placeholder={t("rightPanel.searchByName")}
          value={nameFilter}
          onChange={(e) => onNameFilterChange(e.target.value)}
          aria-label={t("rightPanel.searchByName")}
        />
      </label>
    </div>
  );

  return (
    <CollapsibleCard
      title={t("rightPanel.organizations")}
      icon={<IconOrganization className="collapsible-card-icon-svg" />}
      totalCount={organizations.length}
      filteredCount={organizations.length}
      hasMore={pagination.hasMore}
      totalCountAuthoritative={totalCountAuthoritative}
      loading={pagination.loading}
      filterPending={filterPending}
      open={open}
      onOpenChange={onOpenChange}
      emptyMessage={t("rightPanel.emptyOrganizations")}
      noMatchMessage={t("rightPanel.noFilterMatches")}
      hasActiveFilter={!!nameFilter}
      skeletonVariant="organization"
      leadingContent={organizationsLeading}
    >
      <ul className="connection-list">
        {organizations.map((org) => (
          <li key={org.organization_id}>
            <Link
              className="connection-item organization clickable"
              to={`/organization/${org.organization_id}`}
              onClick={(e) =>
                onSelectEntity(e, {
                  id: org.organization_id,
                  type: "organization",
                  label: org.name,
                })
              }
            >
              <span className="entity-type-badge organization" aria-hidden>
                <IconOrganization />
              </span>
              <ExpandableTruncatedText
                text={org.name}
                lines={2}
                expandLabel={t("rightPanel.showFullName")}
                collapseLabel={t("rightPanel.hideFullName")}
              />
            </Link>
          </li>
        ))}
      </ul>
      <ConnectionListLoadMoreSkeleton
        variant="organization"
        loading={pagination.loading}
        hasLoadedItems={organizations.length > 0}
      />
      {pagination.hasMore && organizations.length >= PAGE_SIZE && (
        <div className="load-more-row" ref={loadMoreRowRef}>
          <button
            type="button"
            className="btn btn--md btn--block"
            onClick={onLoadMore}
            disabled={pagination.loading}
          >
            {pagination.loading
              ? t("rightPanel.loadingMore")
              : t("rightPanel.loadMore")}
          </button>
        </div>
      )}
    </CollapsibleCard>
  );
}

export default OrganizationsSection;
