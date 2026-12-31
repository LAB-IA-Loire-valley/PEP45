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
import { ConversionCard } from "./ConversionCard";

const storageKey = "pep45-conversion";
const descriptions = {
  docx: "Texte, images et tableaux modifiables dans Word.",
  pdf: "Mise en page fixe pour la lecture et l’impression.",
  xml: "DTBook 2005-3. Les images sont jointes dans un ZIP.",
  pptx: "Une diapositive par exercice. Les débordements sont signalés.",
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

  function newConversion() {
    resetResult();
    setFile(null);
    setTarget("pdf");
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

  if (id || submitting) {
    return (
      <ConversionCard
        job={job}
        file={file}
        target={target}
        error={error}
        onRetry={() => setError("")}
        onReset={newConversion}
      />
    );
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
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <button
          type="button"
          disabled={!file || locked}
          className="primary-button"
          onClick={() => void submit()}
        >
          <Icon name="convert" size={18} /> Convertir
        </button>
      </div>
    </section>
  );
}
