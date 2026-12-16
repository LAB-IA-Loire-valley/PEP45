import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  createProfile,
  updateProfile,
  type Profile,
  type ProfileSettings,
  type AdaptationSettings,
} from "./api";
import { ProfileReadingAids } from "./ProfileReadingAids";
import { messageFrom } from "./useJobTracking";

type Props = { onDismiss: () => void } & (
  | {
      mode?: "profile";
      profile: Profile | null;
      onSaved: (profile: Profile) => void;
    }
  | {
      mode: "temporary";
      typography: AdaptationSettings;
      onApply: (typography: AdaptationSettings) => void;
    }
);

export function ProfileEditor(props: Props) {
  const { onDismiss } = props;
  const temporary = props.mode === "temporary";
  const profile = temporary ? null : props.profile;
  const typography = temporary ? props.typography : profile;
  const dialog = useRef<HTMLDialogElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const fontInput = useRef<HTMLSelectElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [sample, setSample] = useState({
    font: typography?.font ?? "Arial",
    size: String(typography?.font_size ?? 18),
    spacing: Number(typography?.line_spacing ?? 1.5),
    bold: typography?.bold ?? false,
    grayscale: typography?.grayscale ?? false,
  });
  const sampleSize = Math.min(36, Math.max(14, Number(sample.size) || 18));

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    (nameInput.current ?? fontInput.current)?.focus();
    return () => element.close();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const form = new FormData(event.currentTarget);
    const letterSpacing = form.get("letter_spacing");
    const headingSize = form.get("heading_font_size");
    const readingAids = form.get("reading_aids");
    const formatting: AdaptationSettings = {
      font: String(form.get("font")),
      font_size: Number(form.get("font_size")),
      line_spacing: Number(form.get("line_spacing")),
      bold: form.has("bold"),
      uppercase: form.has("uppercase"),
      letter_spacing: letterSpacing ? Number(letterSpacing) : null,
      grayscale: form.has("grayscale"),
      ...(readingAids || typography?.reading_aids
        ? { reading_aids: readingAids ? JSON.parse(String(readingAids)) : null }
        : {}),
      preserve_script: form.has("preserve_script"),
      box_source_bold: form.has("box_source_bold"),
      page_layout: (form.get("page_layout") ||
        null) as AdaptationSettings["page_layout"],
      max_exercises_per_page:
        Number(form.get("max_exercises_per_page")) || null,
      heading_font_size: headingSize ? Number(headingSize) : null,
      black_title_banner: form.has("black_title_banner"),
      simplify_instructions: form.has("simplify_instructions"),
    };
    if (props.mode === "temporary") {
      props.onApply(formatting);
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
      <form onSubmit={submit}>
        <h2 id="profile-editor-title">
          {temporary
            ? "Ajuster pour ce document"
            : profile
              ? "Modifier le profil"
              : "Créer un profil"}
        </h2>
        {temporary && (
          <p className="field-hint">
            Ces réglages s’appliquent à cette adaptation. Le profil enregistré
            est conservé.
          </p>
        )}
        <fieldset disabled={saving}>
          {!temporary && (
            <fieldset className="profile-section">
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
          <fieldset className="profile-section">
            <legend>Lisibilité</legend>
            <div className="profile-typography">
              <div className="field">
                <label htmlFor="edit-profile-font">Police</label>
                <select
                  id="edit-profile-font"
                  name="font"
                  ref={fontInput}
                  value={sample.font}
                  onChange={(event) =>
                    setSample({ ...sample, font: event.target.value })
                  }
                >
                  <option>Arial</option>
                  <option>Luciole</option>
                  <option>Verdana</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="edit-profile-size">Taille de police (pt)</label>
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
              </div>
              <div className="field">
                <label htmlFor="edit-profile-spacing">Interligne</label>
                <select
                  id="edit-profile-spacing"
                  name="line_spacing"
                  value={sample.spacing}
                  onChange={(event) =>
                    setSample({
                      ...sample,
                      spacing: Number(event.target.value),
                    })
                  }
                >
                  <option value="1">1</option>
                  <option value="1.5">1,5</option>
                  <option value="2">2</option>
                </select>
              </div>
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
            <section
              className="profile-preview"
              aria-labelledby="profile-preview-label"
            >
              <h3 id="profile-preview-label">Aperçu de lisibilité</h3>
              <p
                style={{
                  fontFamily: `"${sample.font}", sans-serif`,
                  fontSize: `${sampleSize}pt`,
                  lineHeight: sample.spacing,
                  fontWeight: sample.bold ? 700 : 400,
                }}
              >
                Lis la consigne puis complète la phrase.
              </p>
              <p className="field-hint">
                L’aperçu utilise les polices installées sur ce poste.
              </p>
            </section>
            <details className="advanced-typography">
              <summary>Typographie avancée</summary>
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
                  aria-describedby="profile-heading-size-hint"
                />
                <p className="field-hint" id="profile-heading-size-hint">
                  S’applique aux titres reconstruits depuis un PDF. Vide,
                  reprend la taille du texte.
                </p>
              </div>
              <label className="profile-checkbox">
                <input
                  type="checkbox"
                  name="black_title_banner"
                  defaultChecked={typography?.black_title_banner ?? false}
                />
                Titres de leçon en capitales sur un bandeau noir centré
              </label>
              <div className="field">
                <label htmlFor="edit-profile-letter-spacing">
                  Interlettrage
                </label>
                <select
                  id="edit-profile-letter-spacing"
                  name="letter_spacing"
                  defaultValue={typography?.letter_spacing ?? ""}
                >
                  <option value="">Conserver l’espacement d’origine</option>
                  <option value="0">0 pt — Espacement standard</option>
                  {[1, 2, 3, 4, 5].map((points) => (
                    <option key={points} value={points}>
                      +{points} pt
                    </option>
                  ))}
                </select>
              </div>
              <label className="profile-checkbox">
                <input
                  type="checkbox"
                  name="uppercase"
                  defaultChecked={typography?.uppercase ?? false}
                />
                Afficher en capitales
              </label>
              <label className="profile-checkbox">
                <input
                  type="checkbox"
                  name="grayscale"
                  checked={sample.grayscale}
                  onChange={(event) =>
                    setSample({ ...sample, grayscale: event.target.checked })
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
            </details>
          </fieldset>
          <ProfileReadingAids
            initial={typography?.reading_aids}
            grayscale={sample.grayscale}
          />
          <fieldset className="profile-section">
            <legend>Mise en page et exercices</legend>
            <div className="field">
              <label htmlFor="edit-page-layout">Format de sortie</label>
              <select
                id="edit-page-layout"
                name="page_layout"
                defaultValue={typography?.page_layout ?? ""}
              >
                <option value="">Automatique</option>
                <option value="portrait">A4 portrait</option>
                <option value="landscape">A4 paysage</option>
                <option value="double_a5">Double A5</option>
                <option value="a3_portrait">A3 portrait</option>
                <option value="a3_landscape">A3 paysage</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="edit-exercise-limit">
                Exercices repérés par feuille
              </label>
              <select
                id="edit-exercise-limit"
                name="max_exercises_per_page"
                defaultValue={typography?.max_exercises_per_page ?? ""}
              >
                <option value="">Sans plafond</option>
                {[2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </div>
            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="box_source_bold"
                aria-describedby="profile-source-bold-hint"
                defaultChecked={typography?.box_source_bold ?? false}
              />
              Encadrer les mots en gras d’origine
            </label>
            <p className="field-hint" id="profile-source-bold-hint">
              Dans un DOCX, adapte aussi la consigne qui désigne ces mots.
            </p>
            <label className="profile-checkbox">
              <input
                type="checkbox"
                name="simplify_instructions"
                aria-describedby="profile-simplify-instructions-hint"
                defaultChecked={typography?.simplify_instructions ?? false}
              />
              Rendre les consignes plus directes
            </label>
            <p className="field-hint" id="profile-simplify-instructions-hint">
              Pour les PDF, passe à l’impératif quand la consigne le permet.
            </p>
          </fieldset>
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
            {temporary
              ? "Appliquer à ce document"
              : saving
                ? "Enregistrement…"
                : "Enregistrer le profil"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
