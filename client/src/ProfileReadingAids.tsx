import { useEffect, useState } from "react";
import {
  previewReading,
  type ReadingAids,
  type ReadingPhoneme,
  type ReadingPreview,
} from "./api";
import { IconButton } from "./Icon";
import { ChoiceTiles } from "./ChoiceTiles";

const sounds = [
  "a",
  "ɑ",
  "e",
  "ɛ",
  "ə",
  "i",
  "o",
  "ɔ",
  "u",
  "y",
  "ø",
  "œ",
  "ɑ̃",
  "ɛ̃",
  "ɔ̃",
  "œ̃",
  "p",
  "b",
  "t",
  "d",
  "k",
  "g",
  "f",
  "v",
  "s",
  "z",
  "ʃ",
  "ʒ",
  "m",
  "n",
  "ɲ",
  "ŋ",
  "l",
  "ʁ",
  "j",
  "w",
  "ɥ",
  "ks",
  "gz",
];
const defaults: ReadingAids = {
  color_mode: "off",
  palette: ["AA2030", "24558D"],
  cadence: 1,
  arcs: false,
  arc_color: "24558D",
  silent_color: null,
  preserve_source: false,
  phonemes: [],
};

function ColorInput({
  color,
  label,
  onChange,
}: {
  color: string;
  label: string;
  onChange: (value: string) => void;
}) {
  return (
    <input
      type="color"
      aria-label={label}
      title={label}
      value={"#" + color}
      onChange={(e) => onChange(e.target.value.slice(1).toUpperCase())}
    />
  );
}

export function ProfileReadingAids({
  initial,
  grayscale,
}: {
  initial?: ReadingAids | null;
  grayscale: boolean;
}) {
  const [aids, setAids] = useState(initial ?? defaults);
  const enabled =
    aids.color_mode !== "off" ||
    aids.arcs ||
    aids.silent_color ||
    aids.preserve_source ||
    aids.phonemes.length > 0;
  const available = sounds.filter(
    (sound) => !aids.phonemes.some((entry) => entry.sound === sound),
  );
  function updateRule(index: number, patch: Partial<ReadingPhoneme>) {
    setAids({
      ...aids,
      phonemes: aids.phonemes.map((rule, i) =>
        i === index ? { ...rule, ...patch } : rule,
      ),
    });
  }

  return (
    <fieldset
      id="profile-reading-aids"
      className="profile-section reading-options"
    >
      <legend>Aides à la lecture</legend>
      <input
        type="hidden"
        name="reading_aids"
        value={enabled ? JSON.stringify(aids) : ""}
      />
      <ChoiceTiles
        label="Alterner les couleurs"
        name="reading_color_mode"
        value={aids.color_mode}
        onChange={(value) =>
          setAids({ ...aids, color_mode: value as ReadingAids["color_mode"] })
        }
        options={[
          { value: "off", label: "Aucune" },
          { value: "words", label: "Par mot" },
          { value: "syllables", label: "Par syllabe" },
        ]}
      />
      {aids.color_mode !== "off" && (
        <>
          <div className="reading-palette" aria-label="Palette d’alternance">
            {aids.palette.map((color, i) => (
              <span className="reading-swatch" key={i}>
                <ColorInput
                  color={color}
                  label={"Couleur " + (i + 1)}
                  onChange={(value) =>
                    setAids({
                      ...aids,
                      palette: aids.palette.map((old, j) =>
                        i === j ? value : old,
                      ),
                    })
                  }
                />
                {aids.palette.length > 1 && (
                  <IconButton
                    icon="close"
                    label={"Retirer la couleur " + (i + 1)}
                    onClick={() =>
                      setAids({
                        ...aids,
                        palette: aids.palette.filter((_, j) => i !== j),
                      })
                    }
                  />
                )}
              </span>
            ))}
            {aids.palette.length < 6 && (
              <IconButton
                icon="plus"
                label="Ajouter une couleur"
                onClick={() =>
                  setAids({ ...aids, palette: [...aids.palette, "516B35"] })
                }
              />
            )}
          </div>
          <ChoiceTiles
            label={
              aids.color_mode === "words"
                ? "Changer de couleur tous les"
                : "Colorer les syllabes un mot sur"
            }
            name="reading_cadence"
            value={String(aids.cadence)}
            onChange={(value) => setAids({ ...aids, cadence: Number(value) })}
            options={[1, 2, 3].map((n) => ({
              value: String(n),
              label:
                aids.color_mode === "words"
                  ? n + (n === 1 ? " mot" : " mots")
                  : String(n),
            }))}
          />
        </>
      )}
      <div className="reading-option-row">
        <label className="profile-checkbox">
          <input
            type="checkbox"
            checked={aids.arcs}
            aria-describedby={aids.arcs ? "reading-arcs-format" : undefined}
            onChange={(e) => setAids({ ...aids, arcs: e.target.checked })}
          />
          Arcs sous les syllabes
        </label>
        {aids.arcs && (
          <ColorInput
            color={aids.arc_color}
            label="Couleur des arcs"
            onChange={(color) => setAids({ ...aids, arc_color: color })}
          />
        )}
      </div>
      {aids.arcs && (
        <small id="reading-arcs-format" className="field-hint">
          Les arcs sont affichés dans l’aperçu et le PDF.
        </small>
      )}
      <div className="reading-option-row">
        <label className="profile-checkbox">
          <input
            type="checkbox"
            checked={!!aids.silent_color}
            onChange={(e) =>
              setAids({
                ...aids,
                silent_color: e.target.checked ? "707070" : null,
              })
            }
          />
          Marquer les lettres muettes
        </label>
        {aids.silent_color && (
          <ColorInput
            color={aids.silent_color}
            label="Couleur des lettres muettes"
            onChange={(color) => setAids({ ...aids, silent_color: color })}
          />
        )}
      </div>
      <label className="profile-checkbox">
        <input
          type="checkbox"
          checked={aids.preserve_source}
          onChange={(e) =>
            setAids({ ...aids, preserve_source: e.target.checked })
          }
        />
        Conserver les couleurs pédagogiques d’origine
      </label>
      <div className="reading-phonemes">
        <div className="reading-option-row">
          <strong>Phonèmes à mettre en évidence</strong>
          <IconButton
            icon="plus"
            label="Ajouter un phonème"
            disabled={!available.length}
            onClick={() => {
              const sound = available.includes("f") ? "f" : available[0];
              setAids({
                ...aids,
                phonemes: [
                  ...aids.phonemes,
                  { sound, color: "166C54", style: null },
                ],
              });
            }}
          />
        </div>
        {aids.phonemes.map((rule, index) => (
          <div key={index} className="reading-phoneme-row">
            <select
              aria-label={"Son " + (index + 1)}
              value={rule.sound}
              onChange={(e) => updateRule(index, { sound: e.target.value })}
            >
              {sounds
                .filter(
                  (sound) => rule.sound === sound || available.includes(sound),
                )
                .map((sound) => (
                  <option key={sound} value={sound}>
                    /{sound}/
                  </option>
                ))}
            </select>
            <select
              aria-label={"Repère du son " + (index + 1)}
              value={rule.style ?? "color"}
              onChange={(e) => {
                const value = e.target.value;
                updateRule(
                  index,
                  value === "color"
                    ? { color: "166C54", style: null }
                    : { color: null, style: value as "bold" | "underline" },
                );
              }}
            >
              <option value="color">Couleur</option>
              <option value="bold">Style Word gras</option>
              <option value="underline">Style Word souligné</option>
            </select>
            {rule.color && (
              <ColorInput
                color={rule.color}
                label={"Couleur du son " + rule.sound}
                onChange={(color) => updateRule(index, { color })}
              />
            )}
            <IconButton
              icon="trash"
              label={"Retirer le son " + rule.sound}
              onClick={() =>
                setAids({
                  ...aids,
                  phonemes: aids.phonemes.filter((_, i) => i !== index),
                })
              }
            />
          </div>
        ))}
      </div>
      {enabled && <ReadingSample aids={aids} grayscale={grayscale} />}
    </fieldset>
  );
}

function ReadingSample({
  aids,
  grayscale,
}: {
  aids: ReadingAids;
  grayscale: boolean;
}) {
  const [sample, setSample] = useState(
    "Le chat regarde une photo. Les enfants parlent.",
  );
  const [preview, setPreview] = useState<ReadingPreview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      previewReading(sample, aids, grayscale, controller.signal)
        .then((result) => {
          if (controller.signal.aborted) return;
          setPreview(result);
          setError("");
        })
        .catch((failure: unknown) => {
          if (controller.signal.aborted) return;
          setPreview(null);
          setError(
            failure instanceof Error ? failure.message : "Aperçu indisponible.",
          );
        });
    }, 220);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [aids, sample, grayscale]);

  return (
    <div className="reading-sample">
      <label>
        Texte d’aperçu
        <input
          value={sample}
          maxLength={180}
          onChange={(event) => setSample(event.target.value)}
        />
      </label>
      <div
        className="reading-sample-output"
        aria-label="Aperçu des aides à la lecture"
      >
        {preview
          ? preview.words.map((group, i) => (
              <span
                key={i}
                className={group.arc ? "reading-syllable" : undefined}
              >
                {group.parts.map((part, j) => (
                  <span
                    key={j}
                    style={{
                      color: part.color ? "#" + part.color : undefined,
                      fontWeight: part.style === "bold" ? 700 : undefined,
                      textDecoration:
                        part.style === "underline" ? "underline" : undefined,
                    }}
                  >
                    {part.text}
                  </span>
                ))}
                {group.arc && (
                  <svg
                    viewBox="0 0 100 8"
                    preserveAspectRatio="none"
                    aria-hidden="true"
                  >
                    <path
                      d="M 1 1 Q 50 12 99 1"
                      fill="none"
                      stroke={"#" + group.arc}
                      vectorEffect="non-scaling-stroke"
                    />
                  </svg>
                )}
              </span>
            ))
          : sample}
      </div>
      {error && <small role="status">{error}</small>}
      {preview?.protected && (
        <small>
          Ce passage est protégé pour laisser l’exercice à résoudre.
        </small>
      )}
      {!!preview?.unresolved.length && (
        <small>
          Prononciation à vérifier · {preview.unresolved.join(", ")}
        </small>
      )}
    </div>
  );
}
