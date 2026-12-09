import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  createProfile,
  updateProfile,
  type Profile,
  type ProfileSettings,
} from "./api";
import { messageFrom } from "./useJobTracking";

interface Props {
  profile: Profile | null;
  onSaved: (profile: Profile) => void;
  onDismiss: () => void;
}

export function ProfileEditor({ profile, onSaved, onDismiss }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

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
    const settings: ProfileSettings = {
      name: String(form.get("name") ?? "").trim(),
      author: String(form.get("author") ?? "").trim() || null,
      font: String(form.get("font")),
      font_size: Number(form.get("font_size")),
      line_spacing: Number(form.get("line_spacing")),
      bold: form.has("bold"),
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
      onSaved(saved);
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
          {profile ? "Modifier le profil" : "Créer un profil"}
        </h2>
        <fieldset disabled={saving}>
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
          <div className="profile-typography">
            <div className="field">
              <label htmlFor="edit-profile-font">Police</label>
              <select
                id="edit-profile-font"
                name="font"
                defaultValue={profile?.font ?? "Arial"}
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
                defaultValue={profile?.font_size ?? 18}
              />
            </div>
            <div className="field">
              <label htmlFor="edit-profile-spacing">Interligne</label>
              <select
                id="edit-profile-spacing"
                name="line_spacing"
                defaultValue={profile?.line_spacing ?? 1.5}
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
              defaultChecked={profile?.bold ?? false}
            />
            Mettre en gras
          </label>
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
            {saving ? "Enregistrement…" : "Enregistrer le profil"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
