import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
} from "react";

import {
  createJob,
  listProfiles,
  previewPdf,
  type PdfPreview,
  type Profile,
  type ProfileOverrides,
  type AdaptationSettings,
} from "./api";
import { JobList } from "./JobList";
import { ProfilesView } from "./ProfilesView";
import { ProfileEditor } from "./ProfileEditor";
import {
  isActive,
  messageFrom,
  useJobPolling,
  useJobTracking,
} from "./useJobTracking";

type Profiles = { items: Profile[]; loading: boolean; error: string };
const number = new Intl.NumberFormat("fr-FR");
const fileSize = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const allowedDocxSize = 10 * 1024 * 1024;

const views = {
  adapter: {
    label: "Adapter",
    title: "Adapter un document",
    description:
      "Importez un PDF ou un Word et choisissez le profil à appliquer.",
  },
  profils: {
    label: "Profils",
    title: "Profils d’adaptation",
    description:
      "Retrouvez les réglages de lecture et réutilisez-les pour vos documents.",
  },
  suivi: {
    label: "Suivi",
    title: "Suivi des adaptations",
    description:
      "Consultez les traitements lancés dans cet onglet et téléchargez les Word prêts.",
  },
} as const;

type View = keyof typeof views;
const viewEntries = Object.entries(views) as [View, (typeof views)[View]][];

function readView(): View {
  const view = window.location.hash.slice(1);
  return view === "profils" || view === "suivi" ? view : "adapter";
}

function JobMonitor({
  id,
  refresh,
  report,
}: {
  id: string;
  refresh: number;
  report: ReturnType<typeof useJobTracking>["report"];
}) {
  useJobPolling(id, refresh, report);
  return null;
}

export function Workspace() {
  const [view, setView] = useState(readView);
  const [submitted, setSubmitted] = useState(false);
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
  const locked = submitting;
  const activeProfile = profiles.items.find(
    (profile) => profile.id === profileId,
  );
  const typography = activeProfile ? { ...activeProfile, ...overrides } : null;
  const activeJobs = tracker.items.filter(isActive).length;

  useEffect(() => {
    const onHashChange = () => {
      if (window.location.hash !== "#view-title") setView(readView());
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  function navigate(target: View, event?: MouseEvent<HTMLAnchorElement>) {
    if (
      event &&
      (event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey)
    ) {
      return false;
    }
    event?.preventDefault();
    if (window.location.hash !== "#" + target)
      window.history.pushState(null, "", "#" + target);
    setView(target);
    requestAnimationFrame(() => document.getElementById("view-title")?.focus());
    return true;
  }

  function retryProfiles() {
    setProfiles({ items: [], loading: true, error: "" });
    setProfileRefresh((value) => value + 1);
  }

  function selectProfile(id: string) {
    setProfileId(id);
    setOverrides(null);
    setProfileNotice("");
  }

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
    if (view === "adapter") selectProfile(saved.id);
    setProfileNotice("Profil enregistré.");
    setProfileEditor(null);
  }

  function applyTemporarySettings(settings: AdaptationSettings) {
    if (!activeProfile) return;
    const fields = Object.keys(settings) as (keyof AdaptationSettings)[];
    const changes = fields
      .filter((field) =>
        field === "reading_aids"
          ? JSON.stringify(settings[field] ?? null) !==
            JSON.stringify(activeProfile[field] ?? null)
          : (settings[field] ?? null) !== (activeProfile[field] ?? null),
      )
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
    setSubmitted(false);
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
      tracker.track(next, file.name, activeProfile.name);
      setSubmitted(true);
    } catch (error) {
      setFormError(messageFrom(error));
    } finally {
      setSubmitting(false);
    }
  }

  function reset() {
    setSubmitted(false);
    setOverrides(null);
    clearPreview();
    setFile(null);
    setPages("");
    setIsbnEan("");
    setFormError("");
    navigate("adapter");
  }

  return (
    <>
      {tracker.items.map(({ id, refresh }) => (
        <JobMonitor
          key={id}
          id={id}
          refresh={refresh}
          report={tracker.report}
        />
      ))}
      <a
        className="skip-link"
        href="#view-title"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("view-title")?.focus();
        }}
      >
        Aller au contenu
      </a>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="wordmark">
            <a
              className="brand-link"
              href="https://www.peploiret.fr/"
              target="_blank"
              rel="noopener noreferrer"
            >
              <img
                src="/pep45-logo.png"
                alt="Les PEP 45"
                width="72"
                height="72"
              />
            </a>
            <span className="brand-divider" aria-hidden="true" />
            <span className="brand-label">Atelier d’adaptation</span>
          </div>
          <nav className="work-nav" aria-label="Navigation de l’atelier">
            {viewEntries.map(([key, item]) => (
              <a
                key={key}
                href={"#" + key}
                aria-current={key === view ? "page" : undefined}
                onClick={(event) => navigate(key, event)}
              >
                {item.label}
                {key === "suivi" && activeJobs > 0 && (
                  <span className="nav-count" aria-hidden="true">
                    {activeJobs}
                  </span>
                )}
              </a>
            ))}
          </nav>
          <a
            className="service-link"
            href="https://www.peploiret.fr/esms/plateforme-adaptation-numerique-transition/"
            target="_blank"
            rel="noopener noreferrer"
          >
            Service Pla’net <span aria-hidden="true">↗</span>
          </a>
        </div>
      </header>

      <main className="workspace">
        <div className="page-intro">
          <div className="intro-body">
            <h1 id="view-title" tabIndex={-1}>
              {views[view].title}
            </h1>
            <p>{views[view].description}</p>
          </div>
          {view === "profils" && (
            <button
              type="button"
              className="intro-action"
              disabled={profiles.loading}
              onClick={() => {
                setProfileNotice("");
                setProfileEditor("new");
              }}
            >
              Créer un profil
            </button>
          )}
          {view === "suivi" && (
            <button className="intro-action" type="button" onClick={reset}>
              Nouvelle adaptation
            </button>
          )}
        </div>
        {view === "adapter" && (
          <form onSubmit={submit} className="adapt-form">
            <fieldset disabled={locked} className="workspace-grid">
              <section
                className="panel document-panel"
                aria-labelledby="document-title"
              >
                <h2 id="document-title">Document source</h2>
                <div className="field">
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
                          ? `${fileSize.format(file.size / 1024)} Kio · Cliquer pour remplacer`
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
              </section>
              <section
                className="panel profile-panel"
                aria-labelledby="profile-title"
              >
                <h2 id="profile-title">Réglages de lecture</h2>
                <div className="field">
                  <label htmlFor="profile">Profil d’adaptation</label>
                  <select
                    id="profile"
                    value={profileId}
                    disabled={!profiles.items.length}
                    aria-describedby={
                      activeProfile ? "profile-summary" : undefined
                    }
                    onChange={(event) => selectProfile(event.target.value)}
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
                        onClick={retryProfiles}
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
              </section>
            </fieldset>
            <div className="panel action-panel">
              <div>
                {formError ? (
                  <p className="form-error" role="alert">
                    {formError}
                  </p>
                ) : submitted ? (
                  <p className="submission-notice" role="status">
                    Adaptation ajoutée à la file.{" "}
                    <a
                      href="#suivi"
                      onClick={(event) => navigate("suivi", event)}
                    >
                      Voir le suivi
                    </a>
                  </p>
                ) : (
                  <p className="field-hint">Sortie en Word éditable</p>
                )}
              </div>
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
        )}
        {view === "profils" && (
          <>
            {profileNotice && (
              <p className="profile-notice" role="status">
                {profileNotice}
              </p>
            )}
            <ProfilesView
              profiles={profiles.items}
              loading={profiles.loading}
              error={profiles.error}
              onRetry={retryProfiles}
              onEdit={(profile) => {
                setProfileNotice("");
                setProfileEditor(profile);
              }}
              onUse={(profile, event) => {
                if (navigate("adapter", event)) selectProfile(profile.id);
              }}
            />
          </>
        )}
        {view === "suivi" && (
          <JobList jobs={tracker.items} onRetry={tracker.retry} />
        )}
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
