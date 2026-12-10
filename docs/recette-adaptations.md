# Recette des adaptations PEP45

L’objectif est un manuel utilisable par le bénéficiaire après une relecture du transcripteur. La recette vérifie que chaque exercice reste réalisable avec sa consigne, ses données, ses figures et ses zones de réponse. Le rendu adapté de référence sert de cible pour l’ordre, la lisibilité et la pagination.

## Tester une branche

1. Démarrer l’API, le worker et le client depuis la branche à tester. Appliquer `alembic upgrade head` depuis `server/` et utiliser la même base et le même stockage pour l’API et le worker. Tester chaque branche sur une base SQLite locale dédiée. Les commandes ci-dessous réutilisent l’environnement déjà installé.
2. Créer un profil en indiquant son nom, son auteur et les réglages cités dans le scénario. Lancer l’adaptation, puis ouvrir le document généré à côté de la source et de la référence quand elle existe.
3. Noter la page physique du fichier, le numéro imprimé dans le manuel, l’écart observé et la correction manuelle nécessaire. Vérifier également l’application des réglages ponctuels sur la tâche, puis retrouver les valeurs du profil enregistré.
4. Après validation, relire la demande de fusion vers `dev` et vérifier la CI. Intégrer les branches une par une. Relancer la recette des lots précédents si une fusion touche le moteur Word, l’éditeur de profil ou la chaîne Alembic.

### Commandes WSL

Ouvrir trois terminaux. Dans chacun, saisir ces deux lignes pour tester les lots réunis dans `dev` :

```sh
pep_repo="$HOME/projects/pep"
pep_lot="$pep_repo"
```

Dans le premier terminal, démarrer l’API :

```sh
cd "$pep_lot/server"
export PEP45_DATABASE_URL=sqlite:///./pep.sqlite3
"$pep_repo/server/.venv/bin/python" -m alembic upgrade head &&
  "$pep_repo/server/.venv/bin/python" -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

Dans le deuxième terminal, démarrer le worker :

```sh
cd "$pep_lot/server"
export PEP45_DATABASE_URL=sqlite:///./pep.sqlite3
export PEP45_TESSERACT_BIN="$pep_repo/storage/ocr-runtime/tesseract-local"
"$pep_repo/server/.venv/bin/python" -m src.worker.main
```

Dans le troisième terminal, démarrer l’interface et ouvrir `http://127.0.0.1:5173` :

```sh
cd "$pep_lot/client"
npm run dev
```

Pour tester un lot sur une branche de travail isolée, pointer `pep_lot` vers son dossier sous `$pep_repo/.worktrees/`. Arrêter les trois processus avec **Ctrl+C** avant de relancer une autre branche sur les mêmes ports.

Le dossier local `.worktrees/recette-typo-ocr`, lorsqu’il est préparé, réunit la typographie avancée et l’OCR du manuel entier pour les essayer ensemble. Il utilise sa propre base de recette. Depuis cet atelier, saisir `1-400` pour adapter les 400 premières pages d’un PDF ou laisser le champ vide pour traiter tout le fichier. Le document synthétique est `storage/recette-ocr/manuel-400-pages.pdf`.

## Recettes à vérifier

| Lot | Fichier de recette | Résultat attendu |
| --- | --- | --- |
| OCR du manuel entier | `storage/recette-ocr/manuel-40-pages.pdf` | Laisser les pages vides. Une seule tâche produit un Word qui va jusqu’à la page source 40 et signale la page blanche 20. |
| Typographie avancée #19 | `storage/recette-web/typographie-avancee.docx` | Activer capitales, texte gris, +2 pt et préservation du script. Contrôler les capitales, le gris, l’espacement et la police Cursive standard dans le Word. |
| Première mise en évidence #24 et #27 | `storage/recette-web/encadrement-pedagogique.docx` | Activer le gras global et l’encadrement du gras d’origine. Seuls « chat » et « chien » sont encadrés. La consigne les désigne comme « mots encadrés ». |
| Structure et figure isolée #16 et #26 | `storage/recette-web/figure-source.pdf` | Le triangle bleu s’affiche dans le Word entre « Observe le dessin. » et « Combien de sommets ? ». La question est éditable. |
| Éditeur de profil par sections #12 | Atelier, **Créer un profil** | Renseigner un nom et un auteur. Changer la police et la taille dans Lisibilité et vérifier l’aperçu. Enregistrer et rouvrir le profil. Modifier ensuite le gras dans les réglages ponctuels et vérifier le retour aux valeurs enregistrées. |

Les fichiers du corpus et les exports restent dans le stockage local. Les tests de CI utilisent des exemples synthétiques.

## Critères d’acceptation par fonctionnalité

Les critères ci-dessous définissent le résultat à vérifier lorsque le lot correspondant est livré.

| Fonctionnalité | Scénario de validation | Résultat attendu |
| --- | --- | --- |
| Création et édition du profil #12 | Créer « Lecture confort », définir la police et l’espacement, puis ajuster le profil pour un seul document. | Le formulaire regroupe les réglages, l’exemple se met à jour, les champs sont compréhensibles et les changements ponctuels restent associés à la tâche. |
| Structure et ordre #16 et #30 | *Le monde de Cléo*, page imprimée 20, page physique 9 du PDF brut. | Le bloc **Féminin** précède **Masculin**, chacun avec ses exemples et son avertissement. |
| Mise en page #28 et Word #34 | *Le monde de Cléo*, page imprimée 15, page physique 4 du PDF brut. | Les repères `15-1` et `15-2` reprennent la double pagination. Les titres utilisent des styles Word et les groupes d’exercices restent lisibles. Vérifier aussi A4 portrait, paysage, double A5 et un cas A3. |
| Figures #26 | *Maths en CE2*, pages imprimées 14 à 16, profil Éric. | Sur la page 15, le quadrillage, le point de départ et la figure restent ensemble. Les pièces, billets, valeurs et légendes gardent leur association. Vérifier la lisibilité après redimensionnement ou passage en gris. |
| Tableaux #25 | *Le monde de Cléo*, pages imprimées 15 et 31. | Les cellules des tableaux et les associations sujet–verbe sont correctes. Dans un tableau découpé, les en-têtes restent visibles avec les données. |
| Exercices #31 | *Lecture Piano* et un exercice d’association de *Maths en CE2*. | Les blancs, cases et zones de tracé restent utilisables. Les éléments à relier ou à remettre en ordre restent disponibles avec leur consigne. |
| Repérage des lignes #17 | Paragraphe long avec deux tailles de police et deux largeurs, puis motif une ligne sur deux ou trois. | Le motif suit les lignes visibles dans chaque rendu et les couleurs choisies dans le profil. |
| Aides à la lecture #22 et #23 | Courte leçon annotée avec syllabes, lettres muettes et le son /f/ écrit `f` et `ph`. | Les arcs, les couleurs et les repères couvrent les segments attendus. Le texte et les marques d’origine sélectionnées sont conservés. |
| Mise en évidence et consignes #24 et #27 | La même consigne avec gras source, soulignement et un passage ambigu. | Le repère choisi par le profil est visible. La consigne conserve l’action et les éléments attendus et les ambiguïtés sont signalées. |
| Relecture, note et export #32, #35 et #36 | Corriger une erreur OCR et saisir une note de transcripteur. Revenir sur l’adaptation et produire un Word et un PDF. | La correction et la note sont retrouvées. L’export reprend la version validée, avec ses figures et ses repères de page. |

Pour le cas Baptiste, relever l’écart entre le tableau de profil, qui indique 22 pt, et le document de référence, qui utilise couramment 22 pt pour les titres et 18 pt pour le corps. Faire valider le réglage avant d’en faire une valeur de référence.
