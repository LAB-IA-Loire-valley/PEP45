import { useState, type MouseEvent } from "react";

import type { Profile } from "./api";

const number = new Intl.NumberFormat("fr-FR");
const searchable = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLocaleLowerCase("fr");

export function ProfilesView({
  profiles,
  loading,
  error,
  onRetry,
  onEdit,
  onUse,
}: {
  profiles: Profile[];
  loading: boolean;
  error: string;
  onRetry: () => void;
  onEdit: (profile: Profile) => void;
  onUse: (profile: Profile, event: MouseEvent<HTMLAnchorElement>) => void;
}) {
  const [query, setQuery] = useState("");
  const filter = searchable(query.trim());
  const visible = profiles.filter((profile) =>
    searchable(profile.name + " " + (profile.author ?? "")).includes(filter),
  );

  if (loading)
    return (
      <p className="panel" role="status">
        Chargement des profils…
      </p>
    );
  if (error)
    return (
      <div className="panel" role="alert">
        <p className="form-error">{error}</p>
        <button className="secondary-button" type="button" onClick={onRetry}>
          Réessayer
        </button>
      </div>
    );
  if (!profiles.length)
    return <p className="panel">Aucun profil disponible.</p>;

  return (
    <>
      <div className="profile-search field">
        <label htmlFor="find-profile">Rechercher un profil</label>
        <input
          id="find-profile"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>
      {visible.length ? (
        <ul className="profiles-list">
          {visible.map((profile) => (
            <li className="panel profile-card" key={profile.id}>
              <h2>{profile.name}</h2>
              {profile.author && <p className="field-hint">{profile.author}</p>}
              <p className="profile-spec">
                {profile.font} · {profile.font_size} pt · Interligne{" "}
                {number.format(profile.line_spacing)}
                {profile.bold && " · Gras"}
              </p>
              <div className="profile-actions">
                <a
                  className="primary-button"
                  href="#adapter"
                  onClick={(event) => onUse(profile, event)}
                >
                  Utiliser ce profil
                </a>
                <button
                  className="secondary-button"
                  type="button"
                  onClick={() => onEdit(profile)}
                >
                  Modifier
                </button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="panel">Aucun profil ne correspond à la recherche.</p>
      )}
    </>
  );
}
