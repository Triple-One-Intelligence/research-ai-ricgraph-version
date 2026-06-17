import { useTranslation } from "react-i18next";
import type { PersonInfo } from "../../types/types";

type PersonInfoCardProps = {
  info: PersonInfo | null;
};

/**
 * Compact entity-info card shown above the connection sections for a selected person.
 * Renders department(s) for UU staff, with `organization` as the non-UU fallback.
 *
 * Returns null when there is nothing meaningful to show, so the panel collapses cleanly.
 */
const PersonInfoCard = ({ info }: PersonInfoCardProps) => {
  const { t } = useTranslation();
  if (!info) return null;

  const hasDepartment = info.departments.length > 0;
  const showOrganization = info.is_uu || Boolean(info.organization);

  if (!hasDepartment && !showOrganization && !info.orcid) {
    return null;
  }

  return (
    <dl className="person-info-card">
      {showOrganization && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.organization")}</dt>
          <dd className="person-info-value">
            {info.is_uu ? t("personInfo.uu_name") : info.organization}
          </dd>
        </div>
      )}
      {hasDepartment && (
        <div className="person-info-row">
          <dt className="person-info-label">
            {info.departments.length > 1
              ? t("personInfo.departments")
              : t("personInfo.department")}
          </dt>
          <dd className="person-info-value">{info.departments.join(", ")}</dd>
        </div>
      )}
      {info.orcid && (
        <div className="person-info-row">
          <dt className="person-info-label">{t("personInfo.orcid")}</dt>
          <dd className="person-info-value">
            <a
              className="person-info-link"
              href={`https://orcid.org/${info.orcid}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {info.orcid}
            </a>
          </dd>
        </div>
      )}
    </dl>
  );
};

export default PersonInfoCard;
