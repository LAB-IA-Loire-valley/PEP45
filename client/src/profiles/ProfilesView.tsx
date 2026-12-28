import { useEffect, useRef, useState, type MouseEvent } from "react";
import { deleteProfile, searchProfiles, type Profile } from "../api";
import { usePagedSearch, LoadMore } from "../hooks/usePagedSearch";
import { Icon, IconButton } from "../components/Icon";
import { messageFrom } from "../jobs/useJobTracking";
export function ProfilesView({
  version = 0,
  onEdit,
  onUse,
  onDeleted,
}: {
  version?: number;
  onEdit: (profile: Profile) => void;
  onUse: (profile: Profile, event: MouseEvent<HTMLAnchorElement>) => void;
  onDeleted: (id: string) => void;
}) {
  const [query, setQuery] = useState(""),
    [target, setTarget] = useState<Profile | null>(null),
    [deleting, setDeleting] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const data = usePagedSearch(searchProfiles, query, version),
    dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (target) dialog.current?.showModal();
    else dialog.current?.close();
  }, [target]);
  async function remove() {
    if (!target) return;
    setDeleting(true);
    setError("");
    try {
      await deleteProfile(target.id);
      const card = document.getElementById("profile-" + target.id);
      if (
        card?.animate &&
        !window.matchMedia("(prefers-reduced-motion: reduce)").matches
      )
        await card
          .animate(
            [
              { opacity: 1, transform: "scale(1)" },
              { opacity: 0, transform: "scale(.96)" },
            ],
            { duration: 180, fill: "forwards" },
          )
          .finished.catch(() => {});
      data.remove(target.id);
      onDeleted(target.id);
      setNotice("Profil supprimé.");
      setTarget(null);
    } catch (e) {
      setError(messageFrom(e));
    } finally {
      setDeleting(false);
    }
  }
  return (
    <>
      <div className="library-search">
        <Icon name="search" />
        <input
          type="search"
          aria-label="Rechercher un profil"
          placeholder="Un nom, un auteur…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <IconButton
            icon="close"
            label="Effacer la recherche"
            onClick={() => setQuery("")}
          />
        )}
      </div>
      {notice && (
        <p role="status" className="profile-notice">
          {notice}
        </p>
      )}
      <ul className="profiles-list">
        {data.items.map((profile) => (
          <li
            id={"profile-" + profile.id}
            className="panel profile-card animated-card"
            key={profile.id}
          >
            <div className="profile-card-head">
              <span className="profile-avatar" aria-hidden="true">
                {profile.name.slice(0, 2).toLocaleUpperCase()}
              </span>
              <div>
                <h2>{profile.name}</h2>
                <p className="field-hint">
                  {profile.author ?? "Auteur non renseigné"}
                </p>
              </div>
              <div className="card-icon-actions">
                <IconButton
                  icon="edit"
                  label="Modifier"
                  onClick={() => onEdit(profile)}
                />
                <IconButton
                  icon="trash"
                  label={"Supprimer le profil " + profile.name}
                  className="danger-action"
                  onClick={() => {
                    setTarget(profile);
                    setError("");
                  }}
                />
              </div>
            </div>
            <div className="profile-metrics">
              <span>
                <b>Aa</b>
                {profile.font}
              </span>
              <span>
                {profile.font_size}
                <small>pt</small>
              </span>
              <span>
                ↕ {new Intl.NumberFormat("fr").format(profile.line_spacing)}
              </span>
              {profile.bold && (
                <span>
                  <b>G</b>
                </span>
              )}
            </div>
            <div className="profile-actions">
              <a
                className="primary-button"
                href="#adapter"
                aria-label="Utiliser ce profil"
                onClick={(e) => onUse(profile, e)}
              >
                <Icon name="check" size={17} />
                Utiliser
              </a>
            </div>
          </li>
        ))}
      </ul>
      {!data.loading && !data.error && !data.items.length && (
        <p className="panel">
          {query
            ? "Aucun profil ne correspond à la recherche."
            : "Aucun profil disponible."}
        </p>
      )}
      <LoadMore {...data} onMore={data.more} />
      <dialog
        className="confirmation-dialog"
        ref={dialog}
        onCancel={(e) => {
          e.preventDefault();
          if (!deleting) setTarget(null);
        }}
        aria-labelledby="delete-profile-title"
      >
        <div className="delete-emblem">
          <Icon name="trash" size={26} />
        </div>
        <h2 id="delete-profile-title">Supprimer ce profil ?</h2>
        <p>
          <strong>{target?.name}</strong> sera retiré de la bibliothèque. Les
          adaptations déjà produites sont conservées.
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button
            type="button"
            className="secondary-button"
            disabled={deleting}
            onClick={() => setTarget(null)}
          >
            Annuler
          </button>
          <button
            type="button"
            className="danger-button"
            disabled={deleting}
            onClick={() => void remove()}
          >
            {deleting ? "Suppression…" : "Supprimer ce profil"}
          </button>
        </div>
      </dialog>
    </>
  );
}
