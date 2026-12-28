import { useId, useRef, useState } from "react";
import type { FontFamily } from "../api";
import { Icon } from "../components/Icon";

const preferred = ["Verdana", "Luciole", "Arial"];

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
  const toggle = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(-1);
  const other = !preferred.includes(value);
  const results = fonts.filter(
    (f) =>
      !preferred.includes(f.family) &&
      f.family.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
  );
  function choose(f: string) {
    if (open && !preferred.includes(f)) toggle.current?.focus();
    onChange(f);
    setQuery("");
    setOpen(false);
    setActive(-1);
  }
  return (
    <div className="font-picker">
      <input type="hidden" name="font" value={value} />
      <fieldset className="choice-widget">
        <legend>Police</legend>
        <div className="choice-tiles">
          {preferred.map((family) => (
            <label key={family}>
              <input
                type="radio"
                name={id}
                value={family}
                checked={value === family}
                onChange={() => choose(family)}
              />
              <span style={{ fontFamily: family }}>
                {family}
                {fonts.find((f) => f.family === family)?.installed ===
                  false && <small>À installer</small>}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <button
        ref={toggle}
        type="button"
        className="secondary-button font-more"
        aria-expanded={open}
        aria-controls={open ? id + "-list" : undefined}
        aria-pressed={other}
        onClick={() => {
          setOpen(!open);
          setQuery("");
          setActive(-1);
        }}
      >
        Autre police… {other && value}
        <Icon name="chevron" size={16} />
      </button>
      {open && (
        <div
          className="font-options"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.preventDefault();
              e.stopPropagation();
              setOpen(false);
              toggle.current?.focus();
            }
          }}
        >
          <div className="font-input-wrap">
            <input
              id={id}
              autoFocus
              aria-label="Rechercher parmi les autres polices"
              placeholder="Rechercher une police"
              role="combobox"
              aria-autocomplete="list"
              aria-expanded={open}
              aria-controls={id + "-list"}
              aria-activedescendant={
                open && active >= 0 ? id + "-" + active : undefined
              }
              value={query}
              maxLength={120}
              autoComplete="off"
              onChange={(e) => {
                setQuery(e.target.value);
                setActive(-1);
              }}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  if (results.length) {
                    const next = Math.max(
                      0,
                      Math.min(
                        results.length - 1,
                        active + (e.key === "ArrowDown" ? 1 : -1),
                      ),
                    );
                    setActive(next);
                    list.current?.children[next]?.scrollIntoView?.({
                      block: "nearest",
                    });
                  }
                }
                if (e.key === "Enter" && open && results[active]) {
                  e.preventDefault();
                  choose(results[active].family);
                }
              }}
            />
          </div>
          <ul
            ref={list}
            id={id + "-list"}
            role="listbox"
            aria-label="Polices disponibles"
          >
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
        </div>
      )}
    </div>
  );
}
