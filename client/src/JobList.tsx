import { ReviewPanel } from "./ReviewPanel";
import { getResultUrl } from "./api";
import type { TrackedJob } from "./useJobTracking";

const statusLabels = {
  queued: "En attente",
  running: "En cours",
  succeeded: "Word disponible",
  failed: "Adaptation impossible",
};

export function JobList({
  jobs,
  onRetry,
}: {
  jobs: TrackedJob[];
  onRetry: (id: string) => void;
}) {
  if (!jobs.length) {
    return (
      <section className="panel empty-panel">
        <h2>Aucune adaptation lancée</h2>
        <a className="secondary-button" href="#adapter">
          Adapter un document
        </a>
      </section>
    );
  }

  return (
    <ul className="job-list" aria-label="Adaptations de cet onglet">
      {jobs.map(({ id, documentName, profileName, job, error }) => {
        const status = job?.status;
        const pages = job?.selected_pages;
        return (
          <li className="panel job-card" key={id}>
            <span className="file-mark" aria-hidden="true">
              {job?.source_format ?? "DOC"}
            </span>
            <div className="job-main">
              <h2>{documentName}</h2>
              {(profileName || job) && (
                <p className="job-details">
                  {[
                    profileName,
                    job?.source_format === "pdf" &&
                      (pages?.length === 1
                        ? "Page " + pages[0]
                        : pages?.length
                          ? pages.length + " pages sélectionnées"
                          : "Toutes les pages"),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              )}
              {error && (
                <p className="form-error" role="alert">
                  {error}
                </p>
              )}
              {status === "failed" && (
                <p className="form-error" role="alert">
                  {job?.error ??
                    "Vérifiez le document et lancez une nouvelle adaptation."}
                </p>
              )}
              {status === "succeeded" && !!job?.review_pages?.length && (
                <p className="field-hint">
                  Mise en page à vérifier. Pages du fichier source&nbsp;
                  {job.review_pages.join(", ")}.
                </p>
              )}
            </div>
            <div className="job-actions">
              <span
                className={
                  "job-status " + (error ? "failed" : (status ?? "loading"))
                }
                role="status"
              >
                <i aria-hidden="true" />
                {error
                  ? "Suivi interrompu"
                  : status
                    ? statusLabels[status]
                    : "Récupération du statut"}
              </span>
              {job?.review_available && (
                <ReviewPanel job={job} onUpdate={() => onRetry(id)} />
              )}
              {status === "succeeded" && job?.pdf_available && (
                <a className="secondary-button" href={getResultUrl(id, "pdf")}>
                  Télécharger le PDF
                </a>
              )}
              {error ? (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => onRetry(id)}
                >
                  Réessayer le suivi
                </button>
              ) : status === "succeeded" && job?.result_url ? (
                <a className="primary-button" href={getResultUrl(id)}>
                  Télécharger le Word
                </a>
              ) : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
