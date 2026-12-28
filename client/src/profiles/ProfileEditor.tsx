import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
} from "react";

import {
  createProfile,
  updateProfile,
  type Profile,
  type ProfileSettings,
  type AdaptationSettings,
  type EmphasisRendering,
} from "../api";
import { Icon, IconButton } from "../components/Icon";
import { ProfileReadingAids } from "./ProfileReadingAids";
import { ProfilePageSettings } from "./ProfilePageSettings";
import { ChoiceTiles } from "../components/ChoiceTiles";
import { FontPicker } from "./FontPicker";
import { listFonts, type FontFamily } from "../api";
import { messageFrom } from "../jobs/useJobTracking";

type Props = { onDismiss: () => void } & (
  | {
      mode?: "profile";
      profile: Profile | null;
      onSaved: (profile: Profile) => void;
    }
  | {
      mode: "temporary";
      typography: AdaptationSettings;
      onApply: (typography: AdaptationSettings) => void | Promise<void>;
      presentation?: "page";
      profileName?: string | null;
    }
);

const emphasisOptions: Record<EmphasisRendering, string> = {
  preserve: "Conserver",
  box: "Encadrer",
  underline: "Souligner",
  black_highlight: "Surligner en noir",
};

const emphasisExample = {
  box: ["encadrés", { border: "1.5px solid currentColor", padding: "1px 5px" }],
  underline: ["soulignés", { textDecoration: "underline" }],
  black_highlight: [
    "surlignés en noir",
    { color: "white", background: "black" },
  ],
} satisfies Record<
  Exclude<EmphasisRendering, "preserve">,
  [string, CSSProperties]
>;

export function ProfileEditor(props: Props) {
  const { onDismiss } = props;
  const temporary = props.mode === "temporary";
  const inline = temporary && props.presentation === "page";
  const profile = temporary ? null : props.profile;
  const typography = temporary ? props.typography : profile;
  const initialBoldEmphasis =
    typography?.source_bold_emphasis ??
    (typography?.box_source_bold ? "box" : "preserve");
  const initialUnderlineEmphasis =
    typography?.source_underline_emphasis ?? "preserve";
  const dialog = useRef<HTMLDialogElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const [fonts, setFonts] = useState<FontFamily[]>(
    ["Arial", "Luciole", "Verdana"].map((family) => ({
      family,
      installed: false,
    })),
  );
  const [fontError, setFontError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    listFonts(controller.signal)
      .then(setFonts)
      .catch(() => {
        if (!controller.signal.aborted)
          setFontError(
            "Catalogue indisponible. Les trois polices habituelles restent proposées.",
          );
      });
    return () => controller.abort();
  }, []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [sample, setSample] = useState({
    font: typography?.font ?? "Arial",
    size: String(typography?.font_size ?? 18),
    spacing: Number(typography?.line_spacing ?? 1.5),
    bold: typography?.bold ?? false,
    uppercase: typography?.uppercase ?? false,
    letter: typography?.letter_spacing ?? null,
    grayscale: typography?.grayscale ?? false,
    banner: typography?.black_title_banner ?? false,
    heading: typography?.heading_font_size ?? null,
    boldEmphasis: initialBoldEmphasis,
    underlineEmphasis: initialUnderlineEmphasis,
    simplify: typography?.simplify_instructions ?? false,
  });
  const sampleSize = Math.min(36, Math.max(14, Number(sample.size) || 18));

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    nameInput.current?.focus();
    return () => element.close();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const form = new FormData(event.currentTarget);
    const readingAids = form.get("reading_aids");
    const letterSpacing = form.get("letter_spacing");
    const pageLayout = form.get("page_layout");
    const exerciseLimit = form.get("max_exercises_per_page");
    const fitTables = form.has("fit_tables");
    const tableBorderWidth = form.get("table_border_width");
    const headingSize = form.get("heading_font_size");
    const note = String(form.get("transcriber_note") ?? "").trim();
    const formatting: AdaptationSettings = {
      ...(note || typography?.transcriber_note
        ? { transcriber_note: note || null }
        : {}),
      ...(readingAids || typography?.reading_aids
        ? { reading_aids: readingAids ? JSON.parse(String(readingAids)) : null }
        : {}),
      font: String(form.get("font")),
      font_size: Number(form.get("font_size")),
      line_spacing: Number(form.get("line_spacing")),
      bold: form.has("bold"),
      uppercase: form.has("uppercase"),
      letter_spacing: letterSpacing ? Number(letterSpacing) : null,
      grayscale: form.has("grayscale"),
      preserve_script: form.has("preserve_script"),
      box_source_bold: sample.boldEmphasis === "box",
      ...(typography?.source_bold_emphasis != null ||
      sample.boldEmphasis !== initialBoldEmphasis
        ? { source_bold_emphasis: sample.boldEmphasis }
        : {}),
      ...(typography?.source_underline_emphasis !== undefined ||
      sample.underlineEmphasis !== initialUnderlineEmphasis
        ? { source_underline_emphasis: sample.underlineEmphasis }
        : {}),
      page_layout: pageLayout
        ? (pageLayout as AdaptationSettings["page_layout"])
        : null,
      max_exercises_per_page: exerciseLimit ? Number(exerciseLimit) : null,
      ...(fitTables || typography?.fit_tables !== undefined
        ? { fit_tables: fitTables }
        : {}),
      ...(tableBorderWidth || typography?.table_border_width !== undefined
        ? {
            table_border_width: tableBorderWidth
              ? Number(tableBorderWidth)
              : null,
          }
        : {}),
      heading_font_size: headingSize ? Number(headingSize) : null,
      black_title_banner: form.has("black_title_banner"),
      simplify_instructions: inline
        ? sample.simplify
        : form.has("simplify_instructions"),
    };
    if (props.mode === "temporary") {
      if (!inline) {
        props.onApply(formatting);
        return;
      }
      setError("");
      setSaving(true);
      try {
        await props.onApply(formatting);
      } catch (failure) {
        setError(messageFrom(failure));
      } finally {
        setSaving(false);
      }
      return;
    }
    const settings: ProfileSettings = {
      ...formatting,
      name: String(form.get("name") ?? "").trim(),
      author: String(form.get("author") ?? "").trim() || null,
    };
    if (!settings.name) {
      setError("Indiquez un nom de profil.");
      nameInput.current?.focus();
      return;
    }

    setError("");
    setSaving(true);
    try {
      const saved = profile
        ? await updateProfile(profile.id, settings)
        : await createProfile(settings);
      props.onSaved(saved);
    } catch (failure) {
      setError(messageFrom(failure));
      setSaving(false);
    }
  }

  const form = (
    <form
      onSubmit={submit}
      onKeyDown={(event) => {
        if (
          inline &&
          (event.ctrlKey || event.metaKey) &&
          event.key.toLowerCase() === "s"
        ) {
          event.preventDefault();
          if (!saving) event.currentTarget.requestSubmit();
        }
      }}
    >
      {!inline && (
        <IconButton
          icon="close"
          label="Fermer l’éditeur de profil"
          className="profile-close"
          disabled={saving}
          onClick={onDismiss}
        />
      )}
      <h2 id="profile-editor-title">
        {inline
          ? "Paramètres de l’adaptation"
          : temporary
            ? "Ajuster pour ce document"
            : profile
              ? "Modifier le profil"
              : "Créer un profil"}
      </h2>
      {inline && props.profileName && (
        <p className="field-hint">
          Profil utilisé · <strong>{props.profileName}</strong>
        </p>
      )}
      {temporary && !inline && (
        <p className="field-hint">
          Ces réglages s’appliquent à cette adaptation.
        </p>
      )}
      <nav
        className="profile-tools-nav"
        aria-label="Réglages du profil"
        onClick={(e) => {
          const link = (e.target as HTMLElement).closest("a");
          if (link) {
            e.preventDefault();
            document.getElementById(link.hash.slice(1))?.scrollIntoView?.({
              block: "start",
              behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)")
                ?.matches
                ? "instant"
                : "smooth",
            });
          }
        }}
      >
        {!temporary && (
          <a href="#profile-identity">
            01 <span>Identité</span>
          </a>
        )}
        <a href="#profile-readability">
          02 <span>Lisibilité</span>
        </a>
        <a href="#profile-page">Mise en page</a>
        <a href="#profile-reading-aids">Aides à la lecture</a>
        <a href="#profile-pedagogy">
          03 <span>Exercices</span>
        </a>
      </nav>
      <fieldset disabled={saving} className="profile-tools-grid">
        {!temporary && (
          <fieldset className="profile-section" id="profile-identity">
            <legend>Identité du profil</legend>
            <div className="field">
              <label htmlFor="edit-profile-name">Nom du profil</label>
              <input
                id="edit-profile-name"
                name="name"
                ref={nameInput}
                defaultValue={profile?.name}
                required
                maxLength={120}
              />
            </div>
            <div className="field">
              <label htmlFor="edit-profile-author">
                Auteur du profil <span className="optional">Facultatif</span>
              </label>
              <input
                id="edit-profile-author"
                name="author"
                defaultValue={profile?.author ?? ""}
                maxLength={120}
              />
            </div>
          </fieldset>
        )}
        <fieldset className="profile-section" id="profile-readability">
          <legend>Lisibilité</legend>
          <div className="profile-typography">
            <div className="field">
              <FontPicker
                value={sample.font}
                fonts={fonts}
                onChange={(font) => setSample({ ...sample, font })}
              />
              {fontError && <p className="field-hint">{fontError}</p>}
            </div>
            <div className="field">
              <label htmlFor="edit-profile-size">Taille de police (pt)</label>
              <input
                type="range"
                aria-label="Curseur du corps du texte"
                min={14}
                max={36}
                step={1}
                value={sampleSize}
                onChange={(e) => setSample({ ...sample, size: e.target.value })}
              />
              <div className="size-widget">
                <button
                  type="button"
                  aria-label="Réduire le corps du texte"
                  onClick={() =>
                    setSample({
                      ...sample,
                      size: String(Math.max(14, sampleSize - 1)),
                    })
                  }
                >
                  A−
                </button>
                <input
                  id="edit-profile-size"
                  name="font_size"
                  type="number"
                  min={14}
                  max={36}
                  step={1}
                  required
                  value={sample.size}
                  onChange={(event) =>
                    setSample({ ...sample, size: event.target.value })
                  }
                />
                <button
                  type="button"
                  aria-label="Augmenter le corps du texte"
                  onClick={() =>
                    setSample({
                      ...sample,
                      size: String(Math.min(36, sampleSize + 1)),
                    })
                  }
                >
                  A+
                </button>
              </div>
            </div>
            <ChoiceTiles
              label="Interligne"
              name="line_spacing"
              value={String(sample.spacing)}
              onChange={(value) =>
                setSample({ ...sample, spacing: Number(value) })
              }
              options={[
                { value: "1", label: "Simple", detail: "1×" },
                { value: "1.5", label: "Aéré", detail: "1,5×" },
                { value: "2", label: "Double", detail: "2×" },
              ]}
            />
          </div>
          <label className="profile-checkbox">
            <input
              type="checkbox"
              name="bold"
              checked={sample.bold}
              onChange={(event) =>
                setSample({ ...sample, bold: event.target.checked })
              }
            />
            Mettre en gras
          </label>
          <section className="advanced-typography">
            <h3>Affiner la présentation</h3>
            <div className="field">
              <label htmlFor="edit-profile-heading-size">
                Taille des titres de leçon (pt)
              </label>
              <input
                id="edit-profile-heading-size"
                name="heading_font_size"
                type="number"
                min={14}
                max={36}
                step={1}
                defaultValue={typography?.heading_font_size ?? ""}
                onChange={(e) =>
                  setSample({
                    ...sample,
                    heading: e.target.value ? Number(e.target.value) : null,
                  })
                }
                aria-describedby="profile-heading-size-hint"
              />
              <p className="field-hint" id="profile-heading-size-hint">
                S’applique aux titres reconstruits depuis un PDF. Vide, reprend
                la taille du texte.
              </p>
            </div>
            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="black_title_banner"
                checked={sample.banner}
                onChange={(e) =>
                  setSample({ ...sample, banner: e.target.checked })
                }
              />
              Titres de leçon en capitales sur un bandeau noir centré
            </label>
            <ChoiceTiles
              label="Interlettrage"
              name="letter_spacing"
              value={sample.letter === null ? "" : String(sample.letter)}
              onChange={(v) =>
                setSample({ ...sample, letter: v === "" ? null : Number(v) })
              }
              options={[
                { value: "", label: "Original" },
                ...[0, 1, 2, 3, 4, 5].map((v) => ({
                  value: String(v),
                  label: v + " pt",
                })),
              ]}
            />

            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="uppercase"
                checked={sample.uppercase}
                onChange={(e) =>
                  setSample({ ...sample, uppercase: e.target.checked })
                }
              />
              Afficher en capitales
            </label>
            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="grayscale"
                checked={sample.grayscale}
                onChange={(e) =>
                  setSample({ ...sample, grayscale: e.target.checked })
                }
              />
              Texte en nuances de gris
            </label>
            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="preserve_script"
                aria-describedby="profile-script-hint"
                defaultChecked={typography?.preserve_script ?? false}
              />
              Conserver l’écriture script
            </label>
            <p className="field-hint" id="profile-script-hint">
              Pour les polices script reconnues dans le Word d’origine.
            </p>
          </section>
        </fieldset>
        <ProfilePageSettings initial={typography} />
        <ProfileReadingAids
          initial={typography?.reading_aids}
          grayscale={sample.grayscale}
        />
        <fieldset className="profile-section" id="profile-pedagogy">
          <legend>Repères de l’exercice</legend>
          <label className="field transcriber-note-field">
            Note du transcripteur
            <textarea
              name="transcriber_note"
              rows={3}
              maxLength={3000}
              defaultValue={typography?.transcriber_note ?? ""}
            />
            <small className="field-hint">
              Elle apparaît en tête du Word et du PDF adaptés.
            </small>
          </label>
          {(
            [
              ["Gras d’origine", "boldEmphasis"],
              ["Soulignement d’origine", "underlineEmphasis"],
            ] as const
          ).map(([label, key]) => (
            <label className="field" key={key}>
              {label}
              <select
                aria-describedby="profile-emphasis-hint"
                value={sample[key]}
                onChange={(event) =>
                  setSample({
                    ...sample,
                    [key]: event.target.value as EmphasisRendering,
                  })
                }
              >
                {Object.entries(emphasisOptions).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <p className="field-hint" id="profile-emphasis-hint">
            La consigne suit le nouveau repère quand les mots sont identifiés.
          </p>
          <label className="profile-checkbox">
            <input
              type="checkbox"
              name="simplify_instructions"
              aria-describedby="profile-simplify-instructions-hint"
              checked={sample.simplify}
              disabled={inline}
              onChange={(e) =>
                setSample({ ...sample, simplify: e.target.checked })
              }
            />
            Rendre les consignes plus directes
          </label>
          <p className="field-hint" id="profile-simplify-instructions-hint">
            {inline
              ? "La reformulation des consignes se règle à l’import."
              : "Pour les PDF, passe à l’impératif quand la consigne le permet."}
          </p>
        </fieldset>
        <section
          className="profile-preview"
          aria-labelledby="profile-preview-label"
        >
          <h3 id="profile-preview-label">Aperçu de lisibilité</h3>
          <p className="preview-kicker">LE RENDU DE VOS RÉGLAGES</p>
          <h4
            style={{
              fontFamily: JSON.stringify(sample.font),
              fontSize: (sample.heading ?? sampleSize) + "pt",
              background: sample.banner ? "#142c3d" : undefined,
              textTransform:
                sample.banner || sample.uppercase ? "uppercase" : undefined,
              color: sample.banner ? "white" : undefined,
              padding: sample.banner ? 12 : undefined,
            }}
          >
            Une lecture à votre rythme
          </h4>
          <p
            style={{
              fontFamily: `"${sample.font}", sans-serif`,
              fontSize: `${sampleSize}pt`,
              lineHeight: sample.spacing,
              fontWeight: sample.bold ? 700 : 400,
              textTransform: sample.uppercase ? "uppercase" : undefined,
              letterSpacing: `${sample.letter ?? 0}pt`,
              color: sample.grayscale ? "#333" : undefined,
            }}
          >
            Lis la consigne puis complète la phrase.
          </p>
          <div className="preview-exercise">
            <span className="preview-kicker">REPÈRES PÉDAGOGIQUES</span>
            {(
              [
                [sample.boldEmphasis, "chat", ["en gras", { fontWeight: 700 }]],
                [sample.underlineEmphasis, "chien", emphasisExample.underline],
              ] satisfies [EmphasisRendering, string, [string, CSSProperties]][]
            ).map(([rendering, word, original]) => {
              const [reference, style] =
                rendering === "preserve"
                  ? original
                  : emphasisExample[rendering];
              return (
                <div key={word}>
                  <p>
                    {sample.simplify ? "Observe" : "Tu dois observer"} les mots{" "}
                    {reference}.
                  </p>
                  <p style={{ fontWeight: sample.bold ? 700 : 400 }}>
                    Le <span style={style}>{word}</span> dort.
                  </p>
                </div>
              );
            })}
          </div>
          <p className="field-hint">
            L’aperçu dépend des polices de votre poste. Le Word utilise la
            famille choisie sur le serveur.
          </p>
        </section>
      </fieldset>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions profile-dialog-actions">
        <button
          type="button"
          className="secondary-button"
          disabled={saving}
          onClick={onDismiss}
        >
          Annuler
        </button>
        <button type="submit" className="primary-button" disabled={saving}>
          <Icon name={temporary ? "check" : "save"} size={18} />
          {inline
            ? saving
              ? "Régénération…"
              : "Appliquer et régénérer"
            : temporary
              ? "Appliquer à ce document"
              : saving
                ? "Enregistrement…"
                : "Enregistrer le profil"}
        </button>
      </div>
    </form>
  );
  if (inline) {
    return (
      <section
        className="editor-settings"
        aria-labelledby="profile-editor-title"
      >
        <div className="profile-dialog editor-settings-form">{form}</div>
      </section>
    );
  }
  return (
    <dialog
      className="profile-dialog"
      ref={dialog}
      aria-labelledby="profile-editor-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!saving) onDismiss();
      }}
    >
      {form}
    </dialog>
  );
}
