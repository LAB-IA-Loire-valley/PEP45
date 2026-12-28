import { useId, useState } from "react";
import type { FontFamily } from "../api";

export function FontPicker({
  value,
  fonts,
  onChange,
}: {
  value: string;
  fonts: FontFamily[];
  onChange: (value: string) => void;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState<string | null>(null);
  const [active, setActive] = useState(-1);
  const results = fonts.filter((f) =>
    f.family.toLocaleLowerCase().includes((query ?? value).toLocaleLowerCase()),
  );
  function choose(f: string) {
    onChange(f);
    setQuery(null);
    setOpen(false);
    setActive(-1);
  }
  return (
    <div className="font-picker">
      <label htmlFor={id}>Police</label>
      <div className="font-input-wrap">
        <input
          id={id}
          name="font"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={id + "-list"}
          aria-activedescendant={
            open && active >= 0 ? id + "-" + active : undefined
          }
          value={value}
          required
          maxLength={120}
          autoComplete="off"
          onFocus={() => {
            setOpen(true);
            setQuery("");
          }}
          onBlur={() => setOpen(false)}
          onChange={(e) => {
            onChange(e.target.value);
            setQuery(e.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              setOpen(true);
              setActive((a) =>
                Math.max(
                  0,
                  Math.min(
                    results.length - 1,
                    a + (e.key === "ArrowDown" ? 1 : -1),
                  ),
                ),
              );
            }
            if (e.key === "Enter" && open && results[active]) {
              e.preventDefault();
              choose(results[active].family);
            }
            if (e.key === "Escape" && open) {
              e.preventDefault();
              e.stopPropagation();
              setOpen(false);
            }
          }}
        />
        <button
          type="button"
          aria-label="Afficher toutes les polices"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            document.getElementById(id)?.focus();
            setQuery("");
            setOpen(true);
          }}
        >
          ⌄
        </button>
      </div>
      {open && (
        <ul id={id + "-list"} role="listbox" aria-label="Polices disponibles">
          {results.map((f, i) => (
            <li
              id={id + "-" + i}
              key={f.family}
              role="option"
              aria-selected={value === f.family}
              className={i === active ? "active" : ""}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(f.family)}
              style={{ fontFamily: JSON.stringify(f.family) }}
            >
              {f.family}
              {!f.installed && <small>À installer sur le serveur</small>}
            </li>
          ))}
          {!results.length && (
            <li role="presentation">
              Aucune police correspondante. Vérifiez son installation.
            </li>
          )}
        </ul>
      )}
      <p className="field-hint">
        {fonts.length} familles · Tapez pour rechercher
      </p>
    </div>
  );
}
