import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  createJob,
  getResultUrl,
  listProfiles,
  previewPdf,
  type PdfPreview,
  type Profile,
  type ProfileOverrides,
  type AdaptationSettings,
} from "./api";
import { ProfileEditor } from "./ProfileEditor";
import { messageFrom, useJobTracking } from "./useJobTracking";

type Profiles = { items: Profile[]; loading: boolean; error: string };
const number = new Intl.NumberFormat("fr-FR");
const allowedDocxSize = 10 * 1024 * 1024;

const labels = {
  queued: ["En attente", "Le document est dans la file de traitement."],
  running: [
    "Adaptation en cours",
    "Un manuel scanné peut demander plusieurs minutes.",
  ],
  succeeded: [
    "Word prêt à télécharger",
    "Relisez le document adapté avant de l’utiliser.",
  ],
  failed: [
    "Adaptation impossible",
    "Vérifiez le document et relancez une adaptation.",
  ],
} as const;

export function Workspace() {
  const [profiles, setProfiles] = useState<Profiles>({
    items: [],
    loading: true,
    error: "",
  });
  const [profileRefresh, setProfileRefresh] = useState(0);
  const [profileId, setProfileId] = useState("");
  const [profileEditor, setProfileEditor] = useState<
    "new" | "temporary" | Profile | null
  >(null);
  const [profileNotice, setProfileNotice] = useState("");
  const [overrides, setOverrides] = useState<ProfileOverrides | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [pages, setPages] = useState("");
  const [isbnEan, setIsbnEan] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [preview, setPreview] = useState<PdfPreview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const previewRequest = useRef<AbortController | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const tracker = useJobTracking();
  const pdf = file !== null && /\.pdf$/i.test(file.name);
  const locked = Boolean(tracker.id) || submitting;
  const activeProfile = profiles.items.find(
    (profile) => profile.id === profileId,
  );
  const typography = activeProfile ? { ...activeProfile, ...overrides } : null;
  const state = tracker.job?.status;
  const currentStep = state === "succeeded" ? 2 : tracker.id ? 1 : 0;
  const [statusTitle, statusDescription] = state
    ? labels[state]
    : tracker.id
      ? [
          "Récupération du suivi",
          "Le statut du document est en cours de chargement.",
        ]
      : [
          "Aucun traitement en cours",
          "Le suivi apparaîtra ici après le lancement.",
        ];
  const canReset = Boolean(
    tracker.id &&
    (tracker.error || state === "succeeded" || state === "failed"),
  );

  useEffect(() => {
    const controller = new AbortController();
    void listProfiles(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted)
          setProfiles({ items, loading: false, error: "" });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setProfiles({ items: [], loading: false, error: messageFrom(error) });
        }
      });
    return () => controller.abort();
  }, [profileRefresh]);

  useEffect(() => () => previewRequest.current?.abort(), []);

  function applySavedProfile(saved: Profile) {
    setProfiles((previous) => ({
      ...previous,
      items: [
        ...previous.items.filter((item) => item.id !== saved.id),
        saved,
      ].sort((left, right) => left.name.localeCompare(right.name, "fr")),
    }));
    setProfileId(saved.id);
    setOverrides(null);
    setProfileNotice("Profil enregistré.");
    setProfileEditor(null);
  }

  function applyTemporarySettings(settings: AdaptationSettings) {
    if (!activeProfile) return;
    const fields = Object.keys(settings) as (keyof AdaptationSettings)[];
    const changes = fields
      .filter((field) => settings[field] !== activeProfile[field])
      .map((field) => [field, settings[field]]);
    setOverrides(changes.length ? Object.fromEntries(changes) : null);
    setProfileEditor(null);
  }

  function clearPreview() {
    previewRequest.current?.abort();
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(false);
  }

  function selectFile(next: File) {
    if (file) setOverrides(null);
    clearPreview();
    setPages("");
    if (!/\.(pdf|docx)$/i.test(next.name)) {
      setFile(null);
      setFormError("Choisissez un fichier PDF ou DOCX.");
    } else if (/\.docx$/i.test(next.name) && next.size > allowedDocxSize) {
      setFile(null);
      setFormError("Le fichier dépasse la limite de 10 Mio.");
    } else {
      setFile(next);
      setFormError("");
    }
    if (fileInput.current) fileInput.current.value = "";
  }

  async function showPreview() {
    if (!file || previewLoading) return;
    previewRequest.current?.abort();
    const controller = new AbortController();
    previewRequest.current = controller;
    setPreviewLoading(true);
    setPreviewError("");
    try {
      const result = await previewPdf(file, controller.signal);
      if (!controller.signal.aborted) setPreview(result);
    } catch (error) {
      if (!controller.signal.aborted) setPreviewError(messageFrom(error));
    } finally {
      if (!controller.signal.aborted) setPreviewLoading(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !activeProfile || locked) return;
    setFormError("");
    setSubmitting(true);
    try {
      const next = await createJob({
        profileId,
        file,
        pages: pdf ? pages : "",
        isbnEan,
        ...(overrides ? { overrides } : {}),
      });
      tracker.track(next);
    } catch (error) {
      setFormError(messageFrom(error));
    } finally {
      setSubmitting(false);
    }
  }

  function reset() {
    tracker.reset();
    setOverrides(null);
    clearPreview();
    setFile(null);
    setPages("");
    setIsbnEan("");
    setFormError("");
    requestAnimationFrame(() => document.getElementById("profile")?.focus());
  }

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="wordmark">
            <span className="brand-icon" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <strong>PEP45</strong>
            <span className="brand-divider" aria-hidden="true" />
            <span className="brand-label">Atelier d’adaptation</span>
          </div>
          <span className="local-label">
            <i aria-hidden="true" /> Espace local
          </span>
        </div>
      </header>

      <main className="workspace">
        <div className="page-intro">
          <h1>Adapter un document</h1>
          <p>
            Choisissez un profil et un document. Téléchargez ensuite le Word
            adapté.
          </p>
        </div>
        <ol className="steps" aria-label="Étapes de l’adaptation">
          {["Préparer", "Suivre", "Télécharger"].map((label, index) => (
            <li
              key={label}
              aria-current={index === currentStep ? "step" : undefined}
              className={index <= currentStep ? "step-active" : ""}
            >
              <span className="step-number" aria-hidden="true">
                {index < currentStep ? "✓" : index + 1}
              </span>
              {label}
            </li>
          ))}
        </ol>

        <div
          className={tracker.id ? "workspace-grid has-job" : "workspace-grid"}
        >
          <section
            className="panel preparation"
            aria-labelledby="preparation-title"
          >
            <form onSubmit={submit}>
              <h2 id="preparation-title">Préparer l’adaptation</h2>
              <fieldset disabled={locked}>
                <div className="field">
                  <label htmlFor="profile">Profil d’adaptation</label>
                  <select
                    id="profile"
                    value={profileId}
                    disabled={!profiles.items.length}
                    aria-describedby={
                      activeProfile ? "profile-summary" : undefined
                    }
                    onChange={(event) => {
                      setProfileId(event.target.value);
                      setOverrides(null);
                      setProfileNotice("");
                    }}
                  >
                    <option value="">
                      {profiles.loading
                        ? "Chargement des profils…"
                        : "Choisir un profil"}
                    </option>
                    {profiles.items.map((profile) => (
                      <option key={profile.id} value={profile.id}>
                        {profile.name}
                        {profile.author ? ` — ${profile.author}` : ""}
                      </option>
                    ))}
                  </select>
                  {activeProfile && typography && (
                    <div className="profile-summary" id="profile-summary">
                      <p>
                        <strong>{activeProfile.name}</strong>
                        <span>
                          {activeProfile.author
                            ? `Auteur : ${activeProfile.author}`
                            : "Auteur non renseigné"}
                        </span>
                      </p>
                      <p className="profile-format">
                        {typography.font} · {typography.font_size} pt ·
                        Interligne {number.format(typography.line_spacing)}
                        {typography.bold ? " · Gras" : ""}
                        {typography.uppercase ? " · Capitales" : ""}
                        {typography.letter_spacing !== null
                          ? ` · Interlettrage ${typography.letter_spacing} pt`
                          : ""}
                        {typography.grayscale ? " · Texte en gris" : ""}
                        {typography.preserve_script ? " · Script conservé" : ""}
                        {typography.box_source_bold
                          ? " · Encadrement du gras d’origine"
                          : ""}
                      </p>
                    </div>
                  )}
                  {profiles.error && (
                    <div className="field-message" role="alert">
                      <p>{profiles.error}</p>
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => {
                          setProfiles({ items: [], loading: true, error: "" });
                          setProfileRefresh((value) => value + 1);
                        }}
                      >
                        Réessayer
                      </button>
                    </div>
                  )}
                  {!profiles.loading &&
                    !profiles.error &&
                    profiles.items.length === 0 && (
                      <p className="field-hint">Aucun profil disponible.</p>
                    )}
                  <div className="profile-actions">
                    <button
                      className="secondary-button"
                      type="button"
                      disabled={profiles.loading}
                      onClick={() => {
                        setProfileNotice("");
                        setProfileEditor("new");
                      }}
                    >
                      Créer un profil
                    </button>
                    {activeProfile && (
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => {
                          setProfileNotice("");
                          setProfileEditor(activeProfile);
                        }}
                      >
                        Modifier le profil
                      </button>
                    )}
                    {activeProfile && (
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => setProfileEditor("temporary")}
                      >
                        Ajuster pour ce document
                      </button>
                    )}
                  </div>
                  {overrides && (
                    <div className="temporary-settings">
                      <p role="status">
                        Réglages ponctuels appliqués à ce document.
                      </p>
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => setOverrides(null)}
                      >
                        Revenir au profil enregistré
                      </button>
                    </div>
                  )}
                  {profileNotice && (
                    <p className="profile-notice" role="status">
                      {profileNotice}
                    </p>
                  )}
                </div>

                <div className="field">
                  <span className="field-label">Document source</span>
                  <label
                    className={`dropzone${dragging ? " dragging" : ""}${locked ? " locked" : ""}`}
                    onDragOver={(event) => {
                      event.preventDefault();
                      if (!locked) setDragging(true);
                    }}
                    onDragLeave={() => setDragging(false)}
                    onDrop={(event) => {
                      event.preventDefault();
                      setDragging(false);
                      if (!locked && event.dataTransfer.files[0])
                        selectFile(event.dataTransfer.files[0]);
                    }}
                  >
                    <input
                      type="file"
                      className="visually-hidden"
                      ref={fileInput}
                      accept=".pdf,.docx"
                      aria-label={
                        file ? "Changer le fichier" : "Choisir un fichier"
                      }
                      onChange={(event) => {
                        const next = event.target.files?.[0];
                        if (next) selectFile(next);
                      }}
                    />
                    <span className="upload-icon" aria-hidden="true">
                      {file ? "✓" : "↑"}
                    </span>
                    <span className="drop-copy">
                      <strong>{file ? file.name : "Choisir un fichier"}</strong>
                      <span>
                        {file
                          ? `${number.format(file.size / 1024)} Kio · Cliquer pour remplacer`
                          : "ou le glisser ici · PDF ou DOCX"}
                      </span>
                    </span>
                  </label>
                </div>

                {pdf && (
                  <div className="field pdf-fields">
                    <label htmlFor="pages">
                      Pages à adapter{" "}
                      <span className="optional">Facultatif</span>
                    </label>
                    <div className="page-controls">
                      <input
                        id="pages"
                        value={pages}
                        onChange={(event) => setPages(event.target.value)}
                        placeholder="Ex. 2, 5-7"
                        aria-describedby="pages-hint"
                        maxLength={200}
                      />
                      <button
                        className="secondary-button"
                        type="button"
                        onClick={() => void showPreview()}
                        disabled={previewLoading}
                      >
                        {previewLoading ? "Chargement…" : "Aperçu du PDF"}
                      </button>
                    </div>
                    <p id="pages-hint" className="field-hint">
                      Laissez vide pour traiter toutes les pages du PDF.
                    </p>
                    {previewError && (
                      <p className="form-error" role="alert">
                        {previewError}
                      </p>
                    )}
                    {preview && (
                      <div className="preview" aria-live="polite">
                        <strong>
                          {preview.page_count}{" "}
                          {preview.page_count === 1 ? "page" : "pages"} · Aperçu
                          de la page {preview.page}
                        </strong>
                        <p>{preview.limitation || preview.text}</p>
                      </div>
                    )}
                  </div>
                )}

                <details className="reference">
                  <summary>Ajouter une référence ISBN/EAN</summary>
                  <div className="field">
                    <label htmlFor="isbn-ean">
                      ISBN ou EAN <span className="optional">Facultatif</span>
                    </label>
                    <input
                      id="isbn-ean"
                      maxLength={32}
                      value={isbnEan}
                      onChange={(event) => setIsbnEan(event.target.value)}
                    />
                  </div>
                </details>
              </fieldset>
              {formError && (
                <p className="form-error" role="alert">
                  {formError}
                </p>
              )}
              <div className="form-actions">
                <button
                  className="primary-button"
                  type="submit"
                  disabled={!activeProfile || !file || locked}
                >
                  {submitting ? "Envoi du document…" : "Lancer l’adaptation"}
                  <span aria-hidden="true">→</span>
                </button>
              </div>
            </form>
          </section>

          <section className="panel result" aria-labelledby="result-title">
            <div className="result-header">
              <h2 id="result-title">Suivi de l’adaptation</h2>
              <span className="output-label">Word</span>
            </div>
            <div
              className={`result-visual ${state ?? "idle"}`}
              aria-hidden="true"
            >
              <div className="paper paper-back" />
              <div className="paper paper-front">
                <i />
                <i />
                <i />
                <i />
                <b>W</b>
              </div>
            </div>
            <div className="result-status" role="status" aria-live="polite">
              <span
                className={`status-dot ${state ?? "idle"}`}
                aria-hidden="true"
              />
              <div>
                <h3>{statusTitle}</h3>
                <p>
                  {state === "failed" && tracker.job?.error
                    ? tracker.job.error
                    : statusDescription}
                </p>
              </div>
            </div>
            {tracker.error && (
              <div className="field-message" role="alert">
                <p>{tracker.error}</p>
                <button
                  className="secondary-button"
                  type="button"
                  onClick={tracker.retry}
                >
                  Réessayer le suivi
                </button>
              </div>
            )}
            {tracker.job?.status === "succeeded" && tracker.job.result_url && (
              <a
                className="primary-button download"
                href={getResultUrl(tracker.job.id)}
              >
                Télécharger le Word <span aria-hidden="true">↓</span>
              </a>
            )}
            {canReset && (
              <button
                className="text-button reset"
                type="button"
                onClick={reset}
              >
                Nouvelle adaptation
              </button>
            )}
            {state === "queued" || state === "running" ? (
              <div className="progress" aria-hidden="true">
                <span />
              </div>
            ) : null}
          </section>
        </div>
      </main>
      {profileEditor === "temporary" && typography && (
        <ProfileEditor
          mode="temporary"
          typography={typography}
          onApply={applyTemporarySettings}
          onDismiss={() => setProfileEditor(null)}
        />
      )}
      {profileEditor && profileEditor !== "temporary" && (
        <ProfileEditor
          profile={profileEditor === "new" ? null : profileEditor}
          onSaved={applySavedProfile}
          onDismiss={() => setProfileEditor(null)}
        />
      )}
    </>
  );
}
