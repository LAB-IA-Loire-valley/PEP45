import { useEffect, useState } from "react";
import {
  createConversion,
  fetchConversion,
  type Conversion,
  type Format,
} from "../api";
import { DocumentPicker } from "../components/DocumentPicker";
import { FormatIcon, formats } from "../components/DownloadMenu";
import { Icon } from "../components/Icon";
import { messageFrom } from "../jobs/useJobTracking";

const storageKey = "pep45-conversion";
const descriptions = {
  docx: "Texte, images et tableaux modifiables dans Word.",
  pdf: "Mise en page fixe pour la lecture et l’impression.",
  xml: "DTBook 2005-3. Les images sont jointes dans un ZIP.",
  pptx: "Une diapositive par exercice. Les débordements sont signalés.",
};
const stages: Record<string, string> = {
  extraction: "Lecture du document",
  ocr: "Reconnaissance du texte avec Surya",
  vision: "Analyse de la structure avec Qwen Vision",
  composition: "Mise en page du fichier",
  preview: "Rendu du PDF",
};

export function ConversionView() {
  const [file, setFile] = useState<File | null>(null);
  const [target, setTarget] = useState<Format>("pdf");
  const [id, setId] = useState(() => sessionStorage.getItem(storageKey));
  const [job, setJob] = useState<Conversion | null>(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const active =
    !!id &&
    !error &&
    (!job || job.status === "queued" || job.status === "running");
  const locked = submitting || active;
  const format = formats.find((item) => item.id === (job?.target ?? target))!;

  useEffect(() => {
    if (!active || !id) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const next = await fetchConversion(id!, controller.signal);
        if (controller.signal.aborted) return;
        setJob(next);
        setTarget(next.target);
        if (next.status === "queued" || next.status === "running")
          timer = setTimeout(refresh, 1200);
      } catch (failure) {
        if (!controller.signal.aborted) setError(messageFrom(failure));
      }
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [active, id]);

  function resetResult() {
    setId(null);
    setJob(null);
    setError("");
    sessionStorage.removeItem(storageKey);
  }

  async function submit() {
    if (!file || locked) return;
    resetResult();
    setSubmitting(true);
    try {
      const next = await createConversion(file, target);
      setJob(next);
      setId(next.id);
      sessionStorage.setItem(storageKey, next.id);
    } catch (failure) {
      setError(messageFrom(failure));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      className="panel conversion-panel"
      aria-label="Conversion de format"
    >
      <div className="conversion-fields">
        <div>
          <h2>Document source</h2>
          <DocumentPicker
            file={file}
            locked={locked}
            onRename={(next) => {
              resetResult();
              setFile(next);
            }}
            onSelect={(next) => {
              resetResult();
              if (!/\.(pdf|docx|xml|zip)$/i.test(next.name)) {
                setFile(null);
                setError(
                  "Choisissez un PDF, un Word ou un DTBook (XML ou ZIP).",
                );
                return;
              }
              setFile(next);
              setTarget(/\.pdf$/i.test(next.name) ? "docx" : "pdf");
            }}
          />
          {file && /\.pdf$/i.test(file.name) && target !== "pdf" && (
            <p className="field-hint">
              Surya et Qwen Vision analysent les pages scannées.
            </p>
          )}
        </div>
        <fieldset className="choice-widget" disabled={locked}>
          <legend>Format de sortie</legend>
          <div className="choice-tiles conversion-formats">
            {formats.map((item) => (
              <label key={item.id}>
                <input
                  type="radio"
                  name="target"
                  value={item.id}
                  checked={target === item.id}
                  onChange={() => {
                    resetResult();
                    setTarget(item.id);
                  }}
                />
                <span>
                  <FormatIcon format={item} /> {item.label}
                </span>
              </label>
            ))}
          </div>
          <p className="field-hint">{descriptions[target]}</p>
        </fieldset>
      </div>
      <div className="conversion-footer">
        <div>
          {locked && (
            <p role="status">
              {job?.progress
                ? stages[job.progress.stage]
                : "Conversion en attente"}
              {job?.progress?.page && ` · Page ${job.progress.page}`}
            </p>
          )}
          {job?.status === "succeeded" && (
            <p role="status">Conversion terminée</p>
          )}
          {(error || job?.error) && (
            <p role="alert" className="form-error">
              {error || job?.error}
            </p>
          )}
          {job?.alerts.map((alert) => (
            <p role="alert" key={alert} className="download-notice">
              {alert}
            </p>
          ))}
        </div>
        {job?.result_url ? (
          <a className="primary-button" href={"/api" + job.result_url}>
            <Icon name="download" size={18} /> Télécharger {format.label}
          </a>
        ) : error && id ? (
          <button
            type="button"
            className="secondary-button"
            onClick={() => setError("")}
          >
            Réessayer le suivi
          </button>
        ) : (
          <button
            type="button"
            disabled={!file || locked}
            className="primary-button"
            onClick={() => void submit()}
          >
            <Icon name="convert" size={18} /> Convertir
          </button>
        )}
      </div>
    </section>
  );
}
