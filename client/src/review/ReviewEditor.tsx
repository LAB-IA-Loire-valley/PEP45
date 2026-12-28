import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Icon, IconButton } from "../components/Icon";
import { ProfileEditor } from "../profiles/ProfileEditor";
import { ReviewPages } from "./ReviewPages";
import {
  applyReviewSettings,
  fetchJob,
  getReview,
  saveReview,
  reviewPath,
  getResultUrl,
  type AdaptationJob,
  type AdaptationSettings,
  type ReviewPage,
} from "../api";
import { messageFrom } from "../jobs/useJobTracking";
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

export function DocumentEditor({
  jobId,
  onClose,
}: {
  jobId: string;
  onClose: () => void;
}) {
  const [job, setJob] = useState<AdaptationJob | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    fetchJob(jobId, abort.signal)
      .then(setJob)
      .catch((e) => {
        if (!abort.signal.aborted) setError(messageFrom(e));
      });
    return () => abort.abort();
  }, [jobId]);
  if (!job)
    return (
      <main className="editor-loading">
        <button type="button" className="secondary-button" onClick={onClose}>
          Retour au suivi
        </button>
        <p role={error ? "alert" : "status"}>
          {error || "Ouverture de l’éditeur…"}
        </p>
      </main>
    );
  if (!job.review_available)
    return (
      <main className="editor-loading">
        <button type="button" className="secondary-button" onClick={onClose}>
          Retour au suivi
        </button>
        <p>La relecture sera disponible après la génération du document.</p>
      </main>
    );
  return (
    <ReviewEditor
      key={job.id}
      job={job}
      onUpdate={() => {}}
      onClose={onClose}
    />
  );
}

export function ReviewEditor({
  job,
  onUpdate,
  onClose,
}: {
  job: AdaptationJob;
  onUpdate: () => void;
  onClose: () => void;
}) {
  const [page, setPage] = useState<ReviewPage | null>(null),
    [edits, setEdits] = useState<Record<number, string>>({});
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [pagesOpen, setPagesOpen] = useState(true);
  const [saving, setSaving] = useState(false),
    [error, setError] = useState("");
  const [output, setOutput] = useState(1),
    [zoom, setZoom] = useState(100),
    [split, setSplit] = useState(45);
  const [original, setOriginal] = useState(true),
    [adapted, setAdapted] = useState(true),
    [correcting, setCorrecting] = useState(false);
  const surface = useRef<HTMLDivElement>(null);
  const navigationAllowed = useRef(false);
  const dirty = Object.keys(edits).length > 0,
    number = page?.number ?? job.selected_pages?.[0] ?? 1;
  const path = "/api" + reviewPath(job.id, number),
    valid = !!page?.validated.includes(number);
  const initial = job.review_pages?.[0] ?? job.selected_pages?.[0] ?? 1;
  useEffect(() => {
    let alive = true;
    setSaving(true);
    getReview(job.id, initial)
      .then((next) => {
        if (alive) {
          setPage(next);
          setOutput(next.output_pages?.[0] ?? 1);
        }
      })
      .catch((e) => {
        if (alive) setError(messageFrom(e));
      })
      .finally(() => {
        if (alive) setSaving(false);
      });
    return () => {
      alive = false;
    };
  }, [job.id, initial]);
  useEffect(() => {
    if (!dirty) return;
    const prevent = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    const route = window.location.hash;
    function navigate(event: HashChangeEvent) {
      if (navigationAllowed.current) return;
      if (
        !window.confirm(
          "Quitter et abandonner les corrections non enregistrées ?",
        )
      ) {
        window.history.replaceState(
          null,
          "",
          route || "#editeur/" + encodeURIComponent(job.id),
        );
        event.stopImmediatePropagation();
      }
    }
    window.addEventListener("hashchange", navigate, true);
    window.addEventListener("beforeunload", prevent);
    return () => {
      window.removeEventListener("beforeunload", prevent);
      window.removeEventListener("hashchange", navigate, true);
    };
  }, [dirty, job.id]);
  async function save(validate: boolean) {
    if (!page) return false;
    setSaving(true);
    setError("");
    try {
      const updated = await saveReview(job.id, page, edits, validate);
      setPage(updated);
      setEdits({});
      setOutput(updated.output_pages?.[0] ?? 1);
      onUpdate();
      return true;
    } catch (e) {
      setError(messageFrom(e));
      return false;
    } finally {
      setSaving(false);
    }
  }
  async function changePage(n: number, alreadySaved = false, sheet?: number) {
    if (saving) return;
    if (page?.number === n) {
      if (sheet !== undefined && sheet <= page.preview) setOutput(sheet);
      return;
    }
    if (dirty && !alreadySaved && !(await save(false))) return;
    setSaving(true);
    setError("");
    try {
      const next = await getReview(job.id, n);
      setPage(next);
      setOutput(
        sheet !== undefined && next.output_pages?.includes(sheet)
          ? sheet
          : (next.output_pages?.[0] ?? 1),
      );
      setEdits({});
    } catch (e) {
      setError(messageFrom(e));
    } finally {
      setSaving(false);
    }
  }
  async function openSettings() {
    if (saving || !page?.settings || (dirty && !(await save(false)))) return;
    setSettingsOpen(true);
  }
  async function regenerate(settings: AdaptationSettings) {
    if (!page) return;
    setSaving(true);
    setError("");
    try {
      const updated = await applyReviewSettings(job.id, page, settings);
      setPage(updated);
      setOutput(
        updated.output_pages.includes(output)
          ? output
          : (updated.output_pages[0] ?? 1),
      );
      setSettingsOpen(false);
      onUpdate();
    } finally {
      setSaving(false);
    }
  }
  function close() {
    if (saving) return;
    if (
      dirty &&
      !window.confirm(
        "Quitter et abandonner les corrections non enregistrées ?",
      )
    )
      return;
    navigationAllowed.current = true;
    onClose();
  }
  async function validateNext() {
    if (!page) return;
    const next = page.pages[page.pages.indexOf(number) + 1];
    if ((await save(true)) && next) await changePage(next, true);
  }
  useEffect(() => {
    const keyboard = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.repeat ||
        settingsOpen ||
        document.querySelector("dialog[open]")
      )
        return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (dirty && !saving) void save(false);
      }
      if (
        event.altKey &&
        (event.key === "ArrowLeft" || event.key === "ArrowRight")
      ) {
        event.preventDefault();
        if (!page || saving) return;
        const index =
          page.pages.indexOf(number) + (event.key === "ArrowLeft" ? -1 : 1);
        if (page.pages[index] !== undefined) void changePage(page.pages[index]);
      }
    };
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  });
  return (
    <main className="document-editor" aria-label="Éditeur d’adaptation">
      <header className="editor-header">
        <button
          type="button"
          className="secondary-button"
          onClick={close}
          disabled={saving}
        >
          ← Retour au suivi
        </button>
        <div className="editor-heading">
          <span>ATELIER DE RELECTURE</span>
          <h1 id="view-title" tabIndex={-1}>
            Éditeur d’adaptation
          </h1>
        </div>
        <span className="editor-save-status" role="status">
          {saving
            ? "Enregistrement et rendu…"
            : dirty
              ? "Modifications à enregistrer"
              : page && page.validated.length === page.pages.length
                ? "Adaptation validée"
                : "Word enregistré"}
        </span>
        {(page?.final_pdf_available ?? job.final_pdf_available) && (
          <a
            className="primary-button"
            href={getResultUrl(job.id, "final-pdf")}
          >
            <Icon name="download" size={18} />
            <span>Télécharger le PDF final</span>
          </a>
        )}
        {job.pdf_available && (
          <a className="secondary-button" href={getResultUrl(job.id, "pdf")}>
            <Icon name="download" size={18} />
            <span>Télécharger le PDF</span>
          </a>
        )}
        <a className="primary-button" href={getResultUrl(job.id)}>
          <Icon name="download" size={18} />
          <span>Télécharger le Word</span>
        </a>
      </header>
      <div className="editor-toolbar">
        <nav className="editor-views" aria-label="Vues de l’adaptation">
          <button
            type="button"
            aria-pressed={!settingsOpen}
            disabled={saving}
            onClick={() => setSettingsOpen(false)}
          >
            Relecture
          </button>
          <button
            type="button"
            aria-pressed={settingsOpen}
            disabled={saving || !page?.settings}
            onClick={() => void openSettings()}
          >
            Paramètres
          </button>
        </nav>
        {!settingsOpen && (
          <>
            <div className="editor-pane-tools">
              <button
                type="button"
                aria-pressed={original}
                disabled={original && !adapted}
                onClick={() => setOriginal(!original)}
              >
                {original ? "Masquer" : "Afficher"} l’original
              </button>
              <button
                type="button"
                aria-pressed={adapted}
                disabled={adapted && !original}
                onClick={() => setAdapted(!adapted)}
              >
                {adapted ? "Masquer" : "Afficher"} l’adaptation
              </button>
              <button
                type="button"
                aria-pressed={correcting}
                onClick={() => setCorrecting(!correcting)}
              >
                <Icon name="edit" size={17} />
                <span>Corriger</span>
              </button>
            </div>
            <label className="editor-zoom">
              Zoom{" "}
              <input
                type="range"
                aria-label="Zoom"
                min={50}
                max={180}
                step={10}
                value={zoom}
                onChange={(e) => setZoom(Number(e.target.value))}
              />
              <output>{zoom} %</output>
            </label>
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="form-error editor-notice">
          {error}
        </p>
      )}
      {settingsOpen && page?.settings ? (
        <ProfileEditor
          mode="temporary"
          presentation="page"
          typography={page.settings}
          profileName={page.profile_name}
          onApply={regenerate}
          onDismiss={() => setSettingsOpen(false)}
        />
      ) : (
        <>
          {page?.warning && <p className="editor-notice">{page.warning}</p>}
          <div className="editor-workspace">
            {page &&
              (pagesOpen ? (
                <ReviewPages
                  jobId={job.id}
                  page={page}
                  output={output}
                  busy={saving}
                  onClose={() => setPagesOpen(false)}
                  onPage={(selected) => void changePage(selected)}
                  onSheet={(selected, sheet) =>
                    void changePage(selected, false, sheet)
                  }
                />
              ) : (
                <div className="editor-pages-rail">
                  <IconButton
                    icon="document"
                    label="Afficher les pages"
                    onClick={() => setPagesOpen(true)}
                  />
                </div>
              ))}
            <div
              className="editor-surface"
              ref={surface}
              style={{ "--original-width": split + "%" } as CSSProperties}
            >
              {original && (
                <section
                  className={
                    "editor-pane original-pane" + (!adapted ? " full-pane" : "")
                  }
                  aria-label="Document original"
                >
                  <div className="editor-pane-title">
                    <span className="pane-dot" />
                    <h2>Original</h2>
                  </div>
                  <div className="editor-sheet-scroll">
                    <img
                      className="editor-sheet"
                      style={{ width: zoom + "%" }}
                      alt={"Original, page " + number}
                      src={path + "/source"}
                    />
                  </div>
                </section>
              )}
              {original && adapted && (
                <div
                  role="separator"
                  aria-label="Largeur du volet original"
                  aria-orientation="vertical"
                  aria-valuemin={20}
                  aria-valuemax={75}
                  aria-valuenow={split}
                  tabIndex={0}
                  className="editor-divider"
                  onKeyDown={(e) => {
                    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                      e.preventDefault();
                      setSplit((s) =>
                        Math.max(
                          20,
                          Math.min(75, s + (e.key === "ArrowLeft" ? -3 : 3)),
                        ),
                      );
                    }
                  }}
                  onPointerDown={(e) => {
                    e.currentTarget.setPointerCapture(e.pointerId);
                  }}
                  onPointerMove={(e) => {
                    if (
                      e.currentTarget.hasPointerCapture(e.pointerId) &&
                      surface.current
                    ) {
                      const bounds = surface.current.getBoundingClientRect();
                      setSplit(
                        Math.max(
                          20,
                          Math.min(
                            75,
                            (100 * (e.clientX - bounds.left)) / bounds.width,
                          ),
                        ),
                      );
                    }
                  }}
                >
                  <i />
                </div>
              )}
              {adapted && (
                <section
                  className="editor-pane adapted-pane"
                  aria-label="Document adapté"
                >
                  <div className="editor-pane-title">
                    <span className="pane-dot adapted-dot" />
                    <h2>Adaptation</h2>
                  </div>
                  <div className="editor-sheet-scroll">
                    {page && page.preview > 0 ? (
                      <img
                        className="editor-sheet"
                        style={{ width: zoom + "%" }}
                        alt={"Adaptation, page " + output}
                        src={
                          path +
                          "/preview/" +
                          output +
                          "?revision=" +
                          page.revision
                        }
                      />
                    ) : (
                      <div className="editor-text-fallback">
                        <p>
                          Aperçu indisponible. Le contenu reste accessible dans
                          les corrections et dans Word.
                        </p>
                        {page?.blocks.map(
                          (b) =>
                            b.text && (
                              <p key={b.index}>{edits[b.index] ?? b.text}</p>
                            ),
                        )}
                      </div>
                    )}
                  </div>
                </section>
              )}
              {correcting && (
                <aside
                  className="editor-corrections"
                  aria-label="Corrections de la page"
                >
                  <div className="editor-pane-title">
                    <h2>Corrections</h2>
                    <button
                      type="button"
                      aria-label="Fermer les corrections"
                      onClick={() => setCorrecting(false)}
                    >
                      ×
                    </button>
                  </div>
                  <div className="editor-correction-fields">
                    <p className="field-hint">
                      Modifiez un texte puis enregistrez pour actualiser le
                      rendu.
                    </p>
                    {page?.blocks.map((b) =>
                      b.text === undefined ? (
                        <p className="review-figure" key={b.index}>
                          {labels[b.role] ?? "Illustration"} · modifiable dans
                          Word
                        </p>
                      ) : (
                        <label className="review-field" key={b.index}>
                          {labels[b.role] ?? "Texte"}
                          <textarea
                            rows={Math.min(
                              10,
                              Math.max(2, Math.ceil(b.text.length / 35)),
                            )}
                            disabled={saving}
                            value={edits[b.index] ?? b.text}
                            onChange={(e) => {
                              const next = { ...edits };
                              if (e.target.value === b.text)
                                delete next[b.index];
                              else next[b.index] = e.target.value;
                              setEdits(next);
                            }}
                          />
                        </label>
                      ),
                    )}
                  </div>
                </aside>
              )}
            </div>
          </div>
          <footer className="editor-footer">
            <div>
              {page && (
                <span>
                  {page.validated.length} / {page.pages.length} pages validées
                </span>
              )}
              {!!page?.alerts.length && (
                <details className="editor-alerts">
                  <summary>{page.alerts.length} point(s) à vérifier</summary>
                  <ul>
                    {page.alerts.map((a) => (
                      <li key={a}>{a}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
            <div>
              <button
                className="secondary-button"
                type="button"
                disabled={!dirty || saving}
                onClick={() => void save(false)}
              >
                Enregistrer
              </button>
              <button
                className="primary-button"
                type="button"
                disabled={!page || saving}
                onClick={() => void save(!valid || dirty)}
              >
                {valid && !dirty ? "Rouvrir cette page" : "Valider cette page"}
              </button>
              {!!page && page.pages.indexOf(number) < page.pages.length - 1 && (
                <button
                  className="secondary-button"
                  type="button"
                  disabled={saving}
                  onClick={() => void validateNext()}
                >
                  Valider et continuer →
                </button>
              )}
            </div>
          </footer>
        </>
      )}
    </main>
  );
}
