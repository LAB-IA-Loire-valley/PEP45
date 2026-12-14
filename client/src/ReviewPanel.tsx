import { useRef, useState } from "react";
import {
  getReview,
  saveReview,
  reviewPath,
  getResultUrl,
  type AdaptationJob,
  type ReviewPage,
} from "./api";
import { messageFrom } from "./useJobTracking";

const labels: Record<string, string> = {
  title: "Titre",
  instruction: "Consigne",
  section: "Rubrique",
  caption: "Légende",
  answer: "Réponse",
  body: "Texte",
  figure: "Illustration",
  table: "Tableau",
  formula: "Formule",
};

export function ReviewPanel({
  job,
  onUpdate,
}: {
  job: AdaptationJob;
  onUpdate: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [page, setPage] = useState<ReviewPage | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [output, setOutput] = useState(1);
  const [tab, setTab] = useState<"edit" | "preview">("edit");
  const changed = useRef(false);
  const dirty = Object.keys(edits).length > 0;
  const number = page?.number ?? job.selected_pages?.[0] ?? 1;
  const path = "/api" + reviewPath(job.id, number);
  const valid = page?.validated.includes(number);

  async function load(n: number) {
    setSaving(true);
    setError("");
    try {
      const next = await getReview(job.id, n);
      setPage(next);
      setOutput(next.output_pages?.[0] ?? 1);
      setEdits({});
    } catch (e) {
      setError(messageFrom(e));
    } finally {
      setSaving(false);
    }
  }
  async function save(validate: boolean) {
    if (!page) return;
    setSaving(true);
    setError("");
    try {
      const updated = await saveReview(job.id, page, edits, validate);
      setPage(updated);
      setEdits({});
      setOutput(updated.output_pages?.[0] ?? 1);
      changed.current = true;
    } catch (e) {
      setError(messageFrom(e));
    } finally {
      setSaving(false);
    }
  }
  function close() {
    if (
      saving ||
      (dirty &&
        !window.confirm(
          "Fermer et abandonner vos corrections sur cette page ?",
        ))
    )
      return;
    dialog.current?.close();
    if (changed.current) onUpdate();
    changed.current = false;
  }
  return (
    <>
      <button
        className="secondary-button"
        type="button"
        onClick={() => {
          dialog.current?.showModal();
          setTab("edit");
          void load(job.review_pages?.[0] ?? job.selected_pages?.[0] ?? 1);
        }}
      >
        {job.validated ? "Revoir" : "Relire"}
      </button>
      <dialog
        aria-label="Relecture du manuel"
        ref={dialog}
        className="review-dialog"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
      >
        <header className="review-bar">
          <h2>Relecture</h2>
          {page && (
            <>
              <select
                aria-label="Page du PDF"
                disabled={saving || dirty}
                value={number}
                onChange={(e) => void load(Number(e.target.value))}
              >
                {page.pages.map((n) => (
                  <option key={n} value={n}>
                    Page {n}
                    {page.validated.includes(n)
                      ? " ✓"
                      : job.review_pages?.includes(n)
                        ? " · à vérifier"
                        : ""}
                  </option>
                ))}
              </select>
              <span role="status">
                {page.pages.length === page.validated.length
                  ? "Adaptation validée"
                  : page.validated.length +
                    " / " +
                    page.pages.length +
                    " pages validées"}
              </span>
            </>
          )}
          <button
            type="button"
            className="secondary-button"
            onClick={close}
            disabled={saving}
          >
            Fermer
          </button>
        </header>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        {page && (
          <div className="review-grid">
            <section key={"source" + number}>
              <h3>Original {page.label && "· p. " + page.label}</h3>
              <a
                href={path + "/source"}
                target="_blank"
                rel="noreferrer"
                aria-label="Agrandir l’original"
              >
                <img alt={"Original, page " + number} src={path + "/source"} />
              </a>
            </section>
            <section key={"result" + number}>
              <div className="review-switch">
                <button
                  type="button"
                  aria-pressed={tab === "edit"}
                  onClick={() => setTab("edit")}
                >
                  Corriger
                </button>
                {page.preview > 0 && (
                  <button
                    type="button"
                    aria-pressed={tab === "preview"}
                    onClick={() => setTab("preview")}
                  >
                    Aperçu du Word
                  </button>
                )}
              </div>
              {page.warning && <p className="review-warning">{page.warning}</p>}
              {dirty && (
                <p className="review-warning">
                  Enregistrez pour actualiser l’aperçu et changer de page.
                </p>
              )}
              {!!page.alerts.length && (
                <details className="review-alerts" open={!valid}>
                  <summary>{page.alerts.length} point(s) à vérifier</summary>
                  <ul>
                    {page.alerts.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </details>
              )}
              {tab === "preview" && page.preview > 0 ? (
                <>
                  <label>
                    Page adaptée{" "}
                    <select
                      value={output}
                      onChange={(e) => setOutput(Number(e.target.value))}
                    >
                      {Array.from({ length: page.preview }, (_, i) => (
                        <option key={i} value={i + 1}>
                          {i + 1} / {page.preview}
                        </option>
                      ))}
                    </select>
                  </label>
                  <img
                    alt={"Adaptation, page " + output}
                    src={
                      path + "/preview/" + output + "?revision=" + page.revision
                    }
                  />
                </>
              ) : (
                page.blocks.map((b) =>
                  b.text === undefined ? (
                    <p key={b.index} className="review-figure">
                      {labels[b.role] ?? "Illustration"} · modifiable dans Word
                    </p>
                  ) : (
                    <label key={b.index} className="review-field">
                      {labels[b.role] ?? "Texte"}
                      <textarea
                        disabled={saving}
                        rows={Math.min(
                          10,
                          Math.max(2, Math.ceil(b.text.length / 44)),
                        )}
                        value={edits[b.index] ?? b.text}
                        onChange={(e) => {
                          const next = { ...edits };
                          if (e.target.value === b.text) delete next[b.index];
                          else next[b.index] = e.target.value;
                          setEdits(next);
                        }}
                      />
                    </label>
                  ),
                )
              )}
            </section>
          </div>
        )}
        <footer className="review-bar">
          {saving && <span role="status">Traitement en cours…</span>}
          {page && (
            <>
              <a href={getResultUrl(job.id)} className="review-download">
                Word enregistré
              </a>
              <button
                type="button"
                disabled={!dirty || saving}
                className="secondary-button"
                onClick={() => void save(false)}
              >
                Enregistrer
              </button>
              <button
                type="button"
                disabled={saving}
                className="primary-button"
                onClick={() => void save(!valid || dirty)}
              >
                {valid && !dirty ? "Rouvrir cette page" : "Valider cette page"}
              </button>
            </>
          )}
        </footer>
      </dialog>
    </>
  );
}
