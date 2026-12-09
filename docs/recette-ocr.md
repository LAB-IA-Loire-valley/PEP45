# Recette locale de l’OCR PDF

## 1. Démarrer l’API

Depuis la racine du dépôt, dans un premier terminal WSL :

```sh
cd server
uv sync --locked --python 3.12
uv run --locked alembic upgrade head
uv run --locked uvicorn src.api.main:app --host 127.0.0.1
```

Cette recette utilise la base SQLite locale par défaut. Si tu as déjà configuré `PEP45_DATABASE_URL` ou `PEP45_STORAGE_DIR`, donne les mêmes valeurs à l’API et au worker.

## 2. Démarrer le worker avec le français

Dans un deuxième terminal, depuis la racine du dépôt, utilise le lanceur préparé dans ce workspace :

```sh
cd server
export PEP45_TESSERACT_BIN="$PWD/../storage/ocr-runtime/tesseract-local"
"$PEP45_TESSERACT_BIN" --list-langs
uv run --locked python -m src.worker.main
```

La liste doit contenir `fra`. Sur une autre machine Ubuntu ou Debian, installe `tesseract-ocr` et `tesseract-ocr-fra` avec apt, puis lance la même commande uv sans définir `PEP45_TESSERACT_BIN`. Pour régénérer le fichier de recette synthétique depuis `server/`, installe aussi `fonts-dejavu-core` et exécute :

```sh
PYTHONPATH=tests uv run --locked python -c 'from pathlib import Path; from ocr_samples import build_scan; p = Path("../storage/recette-ocr"); p.mkdir(parents=True, exist_ok=True); (p / "exercice-hybride.pdf").write_bytes(build_scan(hybrid=True))'
```

Le moteur et les données de langue sont locaux. Les PDF et exports de recette restent dans le stockage local ignoré par Git.

## 3. Tester dans Swagger

Ouvre `http://127.0.0.1:8000/docs`. Sélectionne **Try it out** pour chaque route utilisée.

1. **POST /profiles** : crée un profil de recette et copie son `id`.

   ```json
   {"name":"Recette OCR","font":"Arial","font_size":24,"bold":true,"line_spacing":1.5}
   ```

2. **POST /adaptations/jobs/pdf-preview** : envoie `storage/recette-ocr/exercice-hybride.pdf`, page `1`. L’aperçu indique que la page nécessite un OCR local. Il ne lance pas de tâche.
3. **POST /adaptations/jobs** : choisis le même fichier, renseigne `profile_id` et `pages` à `1`. La réponse est `202`. Copie son `id`.
4. **GET /adaptations/jobs/{job_id}** : consulte l’état jusqu’à `succeeded`. Ouvre l’adresse `result_url` dans le navigateur ou utilise **GET /adaptations/jobs/{job_id}/result**.
5. Ouvre le DOCX. Vérifie que « Exercice de lecture » apparaît une seule fois, suivi de « Complète la phrase. » et « Le chat dort. ». Vérifie aussi Arial 24, gras, interligne 1,5 et la note indiquant qu’il s’agit d’un résultat OCR.

## 4. Tester le cas de Michel

Répète la procédure avec `Les nouveaux outils pour le français CM2 P114 Brut.pdf`, dans le dossier du profil Michel sous `data/profiles/`. Sélectionne la page physique `1` du PDF. Le Word doit contenir du texte au-delà de l’en-tête. Les mots dont le moteur donne une confiance inférieure à 75 sont surlignés en jaune.

Compare le résultat au PDF d’origine. Vérifie notamment l’ordre des consignes, les accents et les liens avec les visuels. Un mot sans surlignage peut rester erroné. Ce lot extrait le texte imprimé et signale les incertitudes. Les figures, tableaux, formules et relations spatiales restent à reconstituer ou à contrôler. La limite est de huit pages OCR par demande.
