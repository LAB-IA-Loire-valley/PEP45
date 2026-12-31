import type { Conversion, Format } from "../api";
import { FormatIcon, formats } from "../components/DownloadMenu";
import { Icon } from "../components/Icon";
import { duration, TaskProgress } from "../jobs/TaskProgress";

const stages: Record<string, string> = {
  extraction: "Lecture du document",
  ocr: "Reconnaissance du texte avec Surya",
  vision: "Analyse des illustrations avec Qwen Vision",
  composition: "Mise en page du fichier",
  preview: "Rendu du PDF",
};

function stageLabel(job: Conversion | null, uploading: boolean) {
  if (job?.status === "succeeded") return "Conversion terminée";
  if (job?.status === "failed") return "Conversion impossible";
  if (job?.status === "queued") return "En attente dans la file";
  if (!job) return uploading ? "Envoi du document" : "Récupération du suivi";
  const stage = job.progress?.stage;
  return (stage && stages[stage]) || "Conversion en cours";
}

export function ConversionCard({
  job,
  file,
  target,
  error,
  onRetry,
  onReset,
}: {
  job: Conversion | null;
  file: File | null;
  target: Format;
  error: string;
  onRetry: () => void;
  onReset: () => void;
}) {
  const sourceName = job?.document_name ?? file?.name;
  const extension = sourceName?.split(".").pop()?.toLowerCase();
  const source =
    formats.find((item) => item.id === (job?.source_format ?? extension)) ??
    formats[2];
  const output = formats.find((item) => item.id === (job?.target ?? target))!;
  const ready = job?.status === "succeeded";
  const failed = job?.status === "failed";
  const running = job?.status === "running" && !error;
  const message = error || job?.error;
  return (
    <section
      className="panel conversion-card"
      aria-label="Suivi de la conversion"
      data-state={error ? "error" : (job?.status ?? "loading")}
    >
      {sourceName && (
        <div className="conversion-route">
          <div className="conversion-format">
            <FormatIcon format={source} />
            <span>{source.label}</span>
          </div>
          <div className="conversion-track" aria-hidden="true">
            {ready ? (
              <span className="conversion-check">
                <Icon name="check" size={23} />
              </span>
            ) : running ? (
              <span className="conversion-sheet">
                <Icon name="document" size={22} />
              </span>
            ) : (
              <Icon name="arrow" />
            )}
          </div>
          <div className="conversion-format">
            <FormatIcon format={output} />
            <span>{output.label}</span>
          </div>
        </div>
      )}
      <h2 role="status">
        {error ? "Suivi interrompu" : stageLabel(job, !!file)}
      </h2>
      {sourceName && (
        <p className="conversion-name">
          {ready ? (job?.result_name ?? sourceName) : sourceName}
        </p>
      )}
      {running && (
        <div className="conversion-progress">
          {job.progress?.page && <span>Page source {job.progress.page}</span>}
          <TaskProgress progress={job.progress} />
        </div>
      )}
      {job?.duration_seconds != null && (
        <div className="conversion-duration">
          <Icon name="history" size={17} /> Durée{" "}
          <strong>{duration(job.duration_seconds)}</strong>
        </div>
      )}
      {message && (
        <p className="form-error" role="alert">
          {message}
        </p>
      )}
      {job?.alerts.length === 1 && (
        <p role="alert" className="download-notice">
          {job.alerts[0]}
        </p>
      )}
      {(ready || failed || error) && (
        <div className="conversion-actions">
          {job?.result_url && (
            <a className="primary-button" href={"/api" + job.result_url}>
              <Icon name="download" size={18} /> Télécharger {output.label}
            </a>
          )}
          {error && (
            <button type="button" className="primary-button" onClick={onRetry}>
              <Icon name="refresh" size={18} /> Réessayer le suivi
            </button>
          )}
          <button type="button" className="secondary-button" onClick={onReset}>
            <Icon name="plus" size={18} /> Nouvelle conversion
          </button>
        </div>
      )}
      {job && job.alerts.length > 1 && (
        <details className="conversion-alerts">
          <summary>{job.alerts.length} alertes à vérifier</summary>
          <ul>
            {job.alerts.map((alert) => (
              <li key={alert}>{alert}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
