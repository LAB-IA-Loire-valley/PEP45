import { useState } from "react";
import type { AdaptationSettings } from "../api";
import { ChoiceTiles } from "../components/ChoiceTiles";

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
      <label className="profile-checkbox">
        <input
          name="fit_tables"
          type="checkbox"
          defaultChecked={initial?.fit_tables ?? false}
          aria-describedby="profile-table-fit-hint"
        />
        Adapter les tableaux à la largeur
      </label>
      <p className="field-hint" id="profile-table-fit-hint">
        Les tableaux larges peuvent être fractionnés avec leurs en-têtes et
        leurs libellés.
      </p>
      <label className="field">
        Contour des tableaux
        <select
          name="table_border_width"
          defaultValue={initial?.table_border_width ?? ""}
        >
          <option value="">Conserver</option>
          <option value="0.5">0,5 pt</option>
          <option value="1">1 pt</option>
          <option value="1.5">1,5 pt</option>
          <option value="2">2 pt</option>
        </select>
      </label>
    </fieldset>
  );
}
