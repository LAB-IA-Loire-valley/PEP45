# Recette Baptiste · Le monde de Cléo

Importer `le monde de cleo BRUT.pdf` dans le dossier Baptiste du corpus. Ouvrir `le monde de cleo ADAPTATION.pdf` à côté du Word généré pour comparer le rendu.

## Démarrer la branche dans WSL

Dans chacun des trois terminaux, définir le dossier de la branche et le stockage de recette.

```sh
pep_repo="$HOME/projects/pep"
pep_lot="$pep_repo/.worktrees/reconstruction-manuels"
export PEP45_DATABASE_URL="sqlite:///$pep_repo/storage/recette-web/reconstruction.sqlite3"
export PEP45_STORAGE_DIR="$pep_repo/storage/recette-web/reconstruction"
```

Dans le premier terminal, appliquer la migration et démarrer l’API.

```sh
cd "$pep_lot/server"
.venv/bin/python -m alembic upgrade head &&
  .venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8001
```

Vérifier que `ollama list` affiche `qwen3-vl:4b-instruct`. Si Ollama est arrêté, lancer `ollama serve` dans un terminal séparé. Le worker appelle Ollama sur `127.0.0.1:11434`.

Dans le deuxième terminal, démarrer le worker avec Tesseract et Qwen3‑VL.

```sh
cd "$pep_lot/server"
export PEP45_TESSERACT_BIN="$pep_repo/storage/ocr-runtime/tesseract-local"
export PEP45_QWEN_MODEL=qwen3-vl:4b-instruct
.venv/bin/python -m src.worker.main
```

Dans le troisième, démarrer le client. Ouvrir ensuite `http://127.0.0.1:5181`.

```sh
cd "$pep_lot/client"
PEP45_API_TARGET=http://127.0.0.1:8001 npm run dev -- --port 5181
```

## Réglages et vérifications

1. Créer le profil Baptiste avec un nom et un auteur. Utiliser Verdana, 18 pt, gras et un interligne de 1,5. Dans **Typographie avancée**, régler **Taille des titres de leçon (pt)** sur 22. Ces deux tailles servent à comparer ce cas à la référence fournie.
2. Saisir `4,9,20` dans les pages à traiter pour tester les pages imprimées 15, 20 et 31. Laisser le champ vide pour traiter les 22 pages.
3. Télécharger le résultat et l’ouvrir dans Word. Cliquer dans les cellules et modifier un mot pour vérifier que les tableaux et les blocs sont éditables.

| Page imprimée | Point à vérifier dans le Word |
| --- | --- |
| 15 | Les trois lignes `chanter ?`, `dormir ?` et `café ?` sont dans un tableau à deux colonnes. Un second tableau associe les six sujets à leurs formes de `jouer`. |
| 20 | La rubrique **Féminin** et ses exemples précèdent la rubrique **Masculin** et ses exemples. |
| 31 | **Le verbe avoir au présent** précède **Le verbe être au présent**. Vérifier les exemples « Nous avons peur. » et « Vous êtes en retard. ». |

La recette complète a traité les 22 pages dans une seule tâche locale. Le Word obtenu contient 20 titres numérotés et 2 tableaux éditables. Pour la relecture, ouvrir séparément le PDF brut. Le Word contient le résultat de l’adaptation.

Le découpage `15-1` et `15-2`, les graphismes insérés dans la structure adaptée et la mise en couleur au niveau des lettres restent à compléter. La dernière ligne du premier tableau de la page 15 comporte encore des erreurs sur les pronoms barrés. La page 20 demande une reprise des avertissements et de leurs puces.

## Vérifier l’intervention du modèle

Pour chaque page avec du texte reconnu par OCR, Qwen3‑VL reçoit l’image locale et les lignes à relire. Le moteur applique les corrections de lecture compatibles avec les positions du texte et préserve les nombres, les signes de calcul et les blancs existants. Les figures, les tableaux détectés et les réglages typographiques sont appliqués par le moteur de document. Les PDF en texte simple et les DOCX sont traités directement à partir de leur texte.

Le terminal du worker indique le modèle, le numéro de page et le nombre de lignes corrigées. Si Ollama ou le modèle configuré est indisponible, la tâche affiche une erreur dans l’atelier. Le Word destiné à l’élève présente le contenu adapté sans bandeau OCR.

## Vérifier aussi un manuel de géométrie

Importer le PDF brut de *Maths en CE2*, pages imprimées 122 à 133, dans le dossier Florence. Créer un profil en Verdana 18 pt, gras, interligne 1,5, avec l’option de conservation du script. Saisir `1-2` pour commencer.

- Page physique 1, chaque « Termine de tracer les cercles » est suivie d’une zone blanche avec les arcs et leurs centres. Vérifier que les deux dessins restent distincts et que le texte des consignes est éditable.
- Page physique 2, le segment avec les points A et B suit la consigne qui demande de tracer le cercle.

Le moteur récupère les zones de tracé délimitées lorsqu’il identifie les formes vectorielles. Les dessins complexes, les autres illustrations, la pagination et les styles de la référence restent à vérifier. Sur la première page, l’exercice des serpents est encore incomplet.
