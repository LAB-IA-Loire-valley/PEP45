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
import { DocumentEditor } from "./review/ReviewEditor";
import { JobHistory } from "./jobs/JobHistory";
import { Icon, type IconName } from "./components/Icon";
import { ProfilesView } from "./profiles/ProfilesView";
import { ProfileEditor } from "./profiles/ProfileEditor";
import {
  isActive,
  messageFrom,
  useJobPolling,
  useJobTracking,
} from "./jobs/useJobTracking";

type Profiles = { items: Profile[]; loading: boolean; error: string };
const number = new Intl.NumberFormat("fr-FR");
const fileSize = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const allowedDocxSize = 10 * 1024 * 1024;
const emphasisSummary = {
  box: "Encadrement",
  underline: "Soulignement",
  black_highlight: "Surlignage noir",
};

const views = {
  accueil: {
    label: "Accueil",
    title: "Accueil",
    description: "Atelier d’adaptation",
    icon: "home",
    key: "Home",
  },
  adapter: {
    label: "Adapter",
    title: "Adapter un document",
    description: "Importez un manuel et choisissez le profil à appliquer.",
    icon: "document",
    key: "1",
  },
  profils: {
    label: "Profils",
    title: "Profils d’adaptation",
    description:
      "Retrouvez les réglages de lecture et réutilisez-les pour vos documents.",
    icon: "profiles",
    key: "2",
  },
  suivi: {
    label: "Suivi",
    title: "Suivi des adaptations",
    description:
      "Suivez les traitements, relisez les adaptations et téléchargez les résultats.",
    icon: "history",
    key: "3",
  },
  parametres: {
    label: "Paramètres",
    title: "Paramètres",
    icon: "settings",
    key: "4",
  },
} as const satisfies Record<
  string,
  {
    label: string;
    title: string;
    description?: string;
    icon: IconName;
    key: string;
  }
>;

type WorkspaceView = keyof typeof views;
type View = WorkspaceView | "editeur";
const viewOrder: WorkspaceView[] = [
  "accueil",
  "adapter",
  "profils",
  "suivi",
  "parametres",
];
const homeActions = ["adapter", "profils", "suivi"] as const;

function readView(): View {
  const view = window.location.hash.slice(1);
  if (view.startsWith("editeur/")) return "editeur";
  return viewOrder.find((item) => item === view) ?? "accueil";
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

function readEditorId() {
  const raw = window.location.hash.slice("#editeur/".length);
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

export function Workspace() {
  const [editorId, setEditorId] = useState(readEditorId);
  const [view, setView] = useState(readView);
  const [submitted, setSubmitted] = useState(false);
  const [profiles, setProfiles] = useState<Profiles>({
    items: [],
    loading: true,
    error: "",
  });
  const [profileRefresh, setProfileRefresh] = useState(0);
  const [libraryVersion, setLibraryVersion] = useState(0);
  const [profileId, setProfileId] = useState("");
  const selectedProfileId = useRef("");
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
  const boldEmphasis =
    typography?.source_bold_emphasis ??
    (typography?.box_source_bold ? "box" : "preserve");
  const underlineEmphasis = typography?.source_underline_emphasis ?? "preserve";
  const activeJobs = tracker.items.filter(isActive).length;

  useEffect(() => {
    const onHashChange = () => {
      if (window.location.hash !== "#view-title") {
        setView(readView());
        setEditorId(readEditorId());
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  function navigate(
    target: WorkspaceView,
    event?: MouseEvent<HTMLAnchorElement>,
  ) {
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
    // The editor guards hash navigation when corrections are unsaved.
    if (view === "editeur" && event) return true;
    event?.preventDefault();
    if (window.location.hash !== "#" + target)
      window.history.pushState(null, "", "#" + target);
    setView(target);
    requestAnimationFrame(() => document.getElementById("view-title")?.focus());
    return true;
  }

  useEffect(() => {
    function keyboard(event: KeyboardEvent) {
      if (
        event.defaultPrevented ||
        event.repeat ||
        document.querySelector("dialog[open]")
      )
        return;
      if (event.altKey && !event.ctrlKey && !event.metaKey) {
        const target = viewOrder.find((item) => views[item].key === event.key);
        if (target) {
          event.preventDefault();
          window.location.hash = target;
        }
      }
    }
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  }, []);

  function retryProfiles() {
    setProfiles({ items: [], loading: true, error: "" });
    setProfileRefresh((value) => value + 1);
  }

  function selectProfile(id: string) {
    selectedProfileId.current = id;
    setProfileId(id);
    setOverrides(null);
    setProfileNotice("");
  }

  useEffect(() => {
    const controller = new AbortController();
    void listProfiles(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted)
          setProfiles((prev) => ({
            items: [
              ...items,
              ...prev.items.filter(
                (p) =>
                  p.id === selectedProfileId.current &&
                  !items.some((item) => item.id === p.id),
              ),
            ],
            loading: false,
            error: "",
          }));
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
    setLibraryVersion((value) => value + 1);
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
      .filter(
        (field) =>
          JSON.stringify(settings[field] ?? null) !==
          JSON.stringify(activeProfile[field] ?? null),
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
    if (!/\.(pdf|docx|xml|zip)$/i.test(next.name)) {
      setFile(null);
      setFormError("Choisissez un PDF, un Word ou un DTBook (XML ou ZIP).");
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

  const currentView = view === "editeur" ? null : views[view];
  return (
    <div className="work-shell">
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
      <aside className="work-sidebar">
        <a
          className="brand-link"
          href="https://www.peploiret.fr/"
          target="_blank"
          rel="noopener noreferrer"
        >
          <img src="/pep45-logo.png" alt="Les PEP 45" width="56" height="56" />
          <span className="brand-label" aria-hidden="true">
            Atelier d’adaptation
          </span>
        </a>
        <nav className="work-nav" aria-label="Navigation de l’atelier">
          {viewOrder.map((key) => {
            const item = views[key];
            return (
              <a
                key={key}
                href={"#" + key}
                aria-label={item.label}
                title={item.label}
                aria-current={key === view ? "page" : undefined}
                onClick={(event) => navigate(key, event)}
              >
                <Icon name={item.icon} />
                <span className="work-nav-label">{item.label}</span>
                {key === "suivi" && activeJobs > 0 && (
                  <span className="nav-count" aria-hidden="true">
                    {activeJobs}
                  </span>
                )}
              </a>
            );
          })}
        </nav>
        <a
          className="service-link"
          href="https://www.peploiret.fr/esms/plateforme-adaptation-numerique-transition/"
          target="_blank"
          rel="noopener noreferrer"
          aria-label="Service Pla’net"
          title="Service Pla’net"
        >
          <span className="service-label">Service Pla’net</span>
          <Icon name="external" size={16} />
        </a>
      </aside>

      {view === "editeur" ? (
        <DocumentEditor
          key={editorId}
          jobId={editorId}
          onClose={() => {
            window.location.hash = "suivi";
          }}
        />
      ) : (
        currentView && (
          <main className="workspace" key={view}>
            <div className="page-intro">
              <div className="intro-body">
                <h1 id="view-title" tabIndex={-1}>
                  {currentView.title}
                </h1>
                {"description" in currentView && (
                  <p>{currentView.description}</p>
                )}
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
            {view === "accueil" && (
              <div className="home-actions">
                {homeActions.map((key) => (
                  <a
                    className="panel home-action"
                    key={key}
                    href={"#" + key}
                    onClick={(event) => navigate(key, event)}
                  >
                    <Icon name={views[key].icon} />
                    <span>
                      <strong>{views[key].label}</strong>
                      <span>{views[key].description}</span>
                    </span>
                    <Icon name="arrow" size={18} />
                  </a>
                ))}
              </div>
            )}
            {view === "parametres" && (
              <section
                className="panel shortcut-panel"
                aria-labelledby="shortcuts-title"
              >
                <h2 id="shortcuts-title">
                  <Icon name="keyboard" /> Raccourcis clavier
                </h2>
                <dl className="shortcut-list">
                  {viewOrder.map((key) => (
                    <div key={key}>
                      <dt>{views[key].label}</dt>
                      <dd>
                        <kbd>
                          Alt + {key === "accueil" ? "Accueil" : views[key].key}
                        </kbd>
                      </dd>
                    </div>
                  ))}
                  <div>
                    <dt>Enregistrer dans l’éditeur</dt>
                    <dd>
                      <kbd>Ctrl / ⌘ + S</kbd>
                    </dd>
                  </div>
                  <div>
                    <dt>Changer de page du document</dt>
                    <dd>
                      <kbd>Alt + ← / →</kbd>
                    </dd>
                  </div>
                  <div>
                    <dt>Fermer une fenêtre ou les suggestions</dt>
                    <dd>
                      <kbd>Échap</kbd>
                    </dd>
                  </div>
                </dl>
              </section>
            )}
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
                          accept=".pdf,.docx,.xml,.zip"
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
                          <strong>
                            {file ? file.name : "Choisir un fichier"}
                          </strong>
                          <span>
                            {file
                              ? `${fileSize.format(file.size / 1024)} Kio · Cliquer pour remplacer`
                              : "ou le glisser ici · PDF, Word, DTBook (XML ou ZIP)"}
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
                        <div className="page-shortcuts">
                          <button
                            type="button"
                            aria-pressed={!pages}
                            onClick={() => setPages("")}
                          >
                            Tout le manuel
                          </button>
                          <button
                            type="button"
                            aria-pressed={!!pages}
                            onClick={() => {
                              document.getElementById("pages")?.focus();
                            }}
                          >
                            Choisir des pages
                          </button>
                        </div>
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
                              {preview.page_count === 1 ? "page" : "pages"} ·
                              Aperçu de la page {preview.page}
                            </strong>
                            <p>{preview.limitation || preview.text}</p>
                          </div>
                        )}
                      </div>
                    )}

                    <section
                      className="book-reference"
                      aria-labelledby="reference-title"
                    >
                      <div className="section-symbol" aria-hidden="true">
                        ▥
                      </div>
                      <div>
                        <h3 id="reference-title">
                          Identifier le manuel{" "}
                          <span className="optional">Facultatif</span>
                        </h3>
                        <p>Une référence pour retrouver le bon ouvrage.</p>
                        <label htmlFor="isbn-ean">ISBN ou EAN</label>
                        <input
                          id="isbn-ean"
                          maxLength={32}
                          inputMode="numeric"
                          value={isbnEan}
                          onChange={(event) => setIsbnEan(event.target.value)}
                          placeholder="978…"
                        />
                        <small>
                          10 ou 13 chiffres · Les espaces et tirets sont
                          acceptés.
                        </small>
                      </div>
                    </section>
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
                        <div
                          className="profile-summary"
                          id="profile-summary"
                          key={activeProfile.id}
                        >
                          <span className="profile-author">
                            {activeProfile.author
                              ? `Auteur : ${activeProfile.author}`
                              : "Auteur non renseigné"}
                          </span>
                          <ul className="profile-format">
                            <li>
                              <Icon name="type" size={16} />
                              {typography.font} · {typography.font_size} pt
                            </li>
                            <li>
                              <Icon name="spacing" size={16} />
                              Interligne{" "}
                              {number.format(typography.line_spacing)}
                            </li>
                            {typography.bold && <li>Gras</li>}
                            {typography.uppercase && <li>Capitales</li>}
                            {typography.letter_spacing !== null && (
                              <li>
                                Interlettrage {typography.letter_spacing} pt
                              </li>
                            )}
                            {typography.grayscale && <li>Texte en gris</li>}
                            {typography.preserve_script && (
                              <li>Script conservé</li>
                            )}
                            {typography.fit_tables && (
                              <li>
                                <Icon name="table" size={16} />
                                Tableaux ajustés
                              </li>
                            )}
                            {typography.table_border_width != null && (
                              <li>
                                Contour des tableaux{" "}
                                {number.format(typography.table_border_width)}{" "}
                                pt
                              </li>
                            )}
                            {boldEmphasis !== "preserve" && (
                              <li>
                                {emphasisSummary[boldEmphasis]} du gras
                                d’origine
                              </li>
                            )}
                            {underlineEmphasis !== "preserve" && (
                              <li>
                                {emphasisSummary[underlineEmphasis]} du
                                soulignement d’origine
                              </li>
                            )}
                          </ul>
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
                        <a
                          className="browse-profiles"
                          href="#profils"
                          onClick={(e) => navigate("profils", e)}
                        >
                          <Icon name="search" size={17} />
                          Parcourir tous les profils
                        </a>
                        <button
                          className="secondary-button"
                          type="button"
                          disabled={profiles.loading}
                          onClick={() => {
                            setProfileNotice("");
                            setProfileEditor("new");
                          }}
                        >
                          <Icon name="plus" size={18} />
                          Créer un profil
                        </button>
                        {activeProfile && (
                          <button
                            className="secondary-button"
                            type="button"
                            onClick={() => {
                              setProfileNotice("");
                              setProfileEditor(activeProfile);
                            }}
                          >
                            <Icon name="edit" size={17} />
                            Modifier le profil
                          </button>
                        )}
                        {activeProfile && (
                          <button
                            className="secondary-button"
                            type="button"
                            onClick={() => setProfileEditor("temporary")}
                          >
                            <Icon name="settings" size={18} />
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
                  version={libraryVersion}
                  onDeleted={(id) => {
                    setProfiles((prev) => ({
                      ...prev,
                      items: prev.items.filter((p) => p.id !== id),
                    }));
                    if (profileId === id) {
                      setProfileId("");
                      setOverrides(null);
                    }
                  }}
                  onEdit={(profile) => {
                    setProfileNotice("");
                    setProfileEditor(profile);
                  }}
                  onUse={(profile, event) => {
                    if (navigate("adapter", event)) {
                      setProfiles((prev) => ({
                        ...prev,
                        items: [
                          ...prev.items.filter((p) => p.id !== profile.id),
                          profile,
                        ],
                      }));
                      selectProfile(profile.id);
                    }
                  }}
                />
              </>
            )}
            {view === "suivi" && (
              <JobHistory tracked={tracker.items} onRetry={tracker.retry} />
            )}
          </main>
        )
      )}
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
    </div>
  );
}
