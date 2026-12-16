import { useState } from "react";
import type { AdaptationSettings } from "./api";
import { ChoiceTiles } from "./ChoiceTiles";

export function ProfilePageSettings({
  initial,
}: {
  initial?: AdaptationSettings | null;
}) {
  const [maximum, setMaximum] = useState(
    initial?.max_exercises_per_page?.toString() ?? "",
  );
  const [layout, setLayout] = useState(initial?.page_layout ?? "");
  return (
    <fieldset className="profile-section" id="profile-page">
      <legend>Mise en page</legend>
      <ChoiceTiles
        label="Format de sortie"
        name="page_layout"
        value={layout}
        onChange={(value) => setLayout(value as typeof layout)}
        options={[
          {
            value: "",
            label: "Automatique",
            detail: "Word d’origine ou A4 portrait",
          },
          { value: "portrait", label: "A4 portrait", detail: "210 × 297 mm" },
          { value: "landscape", label: "A4 paysage", detail: "297 × 210 mm" },
          {
            value: "double_a5",
            label: "Double A5",
            detail: "Deux colonnes sur un A4 paysage",
          },
          {
            value: "a3_portrait",
            label: "A3 portrait",
            detail: "297 × 420 mm",
          },
          {
            value: "a3_landscape",
            label: "A3 paysage",
            detail: "420 × 297 mm",
          },
        ]}
      />
      <ChoiceTiles
        label="Exercices par page"
        name="max_exercises_per_page"
        value={maximum}
        onChange={setMaximum}
        options={[
          { value: "", label: "Sans plafond" },
          ...[2, 3, 4, 5, 6].map((n) => ({
            value: String(n),
            label: String(n),
          })),
        ]}
      />
      <p className="field-hint">
        Maximum d’exercices repérés sur une feuille. Vérifiez le découpage dans
        l’éditeur.
      </p>
    </fieldset>
  );
}
