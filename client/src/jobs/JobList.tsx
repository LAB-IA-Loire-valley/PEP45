import { useState } from "react";
import { Icon } from "../components/Icon";
import { ProcessingAnimation } from "./ProcessingAnimation";
import { ReviewPanel } from "../review/ReviewPanel";
import { getResultUrl, validatePdf, type AdaptationJob } from "../api";
import { messageFrom, type TrackedJob } from "./useJobTracking";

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
      {jobs.map(({ id, documentName, profileName, job, error, createdAt }) => {
        const status = job?.status;
        const pages = job?.selected_pages;
        return (
          <li className="panel job-card animated-card" key={id}>
            {status === "running" && (
              <ProcessingAnimation
                progress={job?.progress}
                jobId={job?.source_format === "pdf" ? id : undefined}
              />
            )}
            <span className="file-mark" aria-hidden="true">
              {job?.source_format ?? "DOC"}
            </span>
            <div className="job-main">
              <h2>{documentName}</h2>
              {(profileName || job) && (
                <p className="job-details">
                  {[
                    profileName,
                    createdAt
                      ? new Date(createdAt * 1000).toLocaleString("fr-FR", {
                          dateStyle: "short",
                          timeStyle: "short",
                        })
                      : null,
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
                  Mise en page à vérifier.{" "}
                  {job.source_format === "pdf"
                    ? "Pages du fichier source"
                    : "Pages du document adapté"}
                  &nbsp;
                  {job.review_pages.join(", ")}.
                </p>
              )}
              {status === "succeeded" &&
                job?.review_alerts?.map((message) => (
                  <p className="field-hint" key={message}>
                    {message}
                  </p>
                ))}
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
              {status === "succeeded" && job?.result_url && (
                <FinalPdfAction job={job} onUpdate={() => onRetry(id)} />
              )}
              {status === "succeeded" && job?.pdf_available && (
                <a className="secondary-button" href={getResultUrl(id, "pdf")}>
                  <Icon name="download" size={18} />
                  <span>Télécharger le PDF</span>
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
                  <Icon name="download" size={18} />
                  <span>Télécharger le Word</span>
                </a>
              ) : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function FinalPdfAction({
  job,
  onUpdate,
}: {
  job: AdaptationJob;
  onUpdate: () => void;
}) {
  const [ready, setReady] = useState(false);
  const [validating, setValidating] = useState(false);
  const [error, setError] = useState("");
  if (ready || job.final_pdf_available) {
    return (
      <a className="primary-button" href={getResultUrl(job.id, "final-pdf")}>
        <Icon name="download" size={18} />
        <span>Télécharger le PDF final</span>
      </a>
    );
  }
  if (job.review_available && !job.validated) return null;
  async function approve() {
    setValidating(true);
    setError("");
    try {
      await validatePdf(job.id);
      setReady(true);
      onUpdate();
    } catch (failure) {
      setError(messageFrom(failure));
    } finally {
      setValidating(false);
    }
  }
  return (
    <>
      <button
        type="button"
        className="secondary-button"
        disabled={validating}
        onClick={() => void approve()}
      >
        <Icon name="check" size={18} />
        <span>Valider le PDF</span>
      </button>
      {error && <small role="alert">{error}</small>}
    </>
  );
}
