# PEP45

PEP45 aide les transcripteurs de PLANET à adapter un support pédagogique aux besoins d’un élève. Le transcripteur choisit un profil, vérifie que l’élève peut lire et réaliser chaque exercice, puis corrige et valide le document.

Le prototype fonctionne en local. Pour les essais, utiliser des documents synthétiques. L’atelier fonctionne sans comptes utilisateurs et conserve les fichiers sur le poste qui héberge le serveur.

## Essayer une première adaptation

1. Dans **Adapter**, importer un Word (.docx) contenant par exemple « Calcule 4 + 3 = ______ ».
2. Choisir **Créer un profil**. Saisir un nom, sélectionner Arial, un corps de 22 points et un interligne de 1,5. Cliquer sur **Enregistrer le profil**. **Ajuster pour ce document** permet de modifier les réglages de cette adaptation uniquement.
3. Cliquer sur **Lancer l’adaptation**. L’atelier ouvre **Suivi**. Le chronomètre démarre quand le traitement commence.
4. Dans **Télécharger**, choisir **Word**. Vérifier la taille du texte, les nombres et l’espace pour écrire la réponse.

Pour un PDF, **Aperçu du PDF** permet de parcourir les pages avant de choisir celles à traiter. La sélection `2, 5-7` désigne quatre pages physiques du fichier. Dans **Suivi → Relire**, comparer la source et les pages adaptées, corriger le texte et valider chaque page. Les tableaux et les images restent modifiables dans Word.

| Besoin | Entrée | Résultat |
| --- | --- | --- |
| **Adapter** avec un profil | Word, PDF natif ou scanné, DTBook 2005-3 | Word, PDF, DTBook ou PowerPoint |
| **Convertir** en conservant le texte, sans profil ni reformulation | Word, PDF ou DTBook 2005-3 | Un fichier au format choisi |

Le bouton **XML** fournit le DTBook seul ou dans un ZIP avec ses images. Pour les exercices identifiés, PowerPoint produit une diapositive par exercice et signale les débordements à vérifier.

## Démarrer en local

Les commandes ci-dessous utilisent Linux ou WSL, [uv](https://docs.astral.sh/uv/), Python 3.12 et Node.js 22.13 ou plus récent avec npm. Installer LibreOffice et les polices des profils sur le serveur pour le rendu PDF. Le premier essai Word ci-dessus fonctionne sans modèles IA.

Depuis un dossier de travail, récupérer la version stable sur `main` et installer les dépendances verrouillées. La branche `dev` contient les changements en cours d’intégration.

```sh
git clone --branch main https://github.com/LAB-IA-Loire-valley/PEP45.git
cd PEP45
npm ci --prefix server/reading-engine --ignore-scripts
npm ci --prefix client
cd server
uv sync --locked --python 3.12
uv run --locked alembic upgrade head
```

Ouvrir trois terminaux à la racine de `PEP45` et laisser les trois processus actifs.

**1. API FastAPI**

```sh
cd server
uv run --locked uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

**2. Traitement en arrière-plan (worker)**

```sh
cd server
uv run --locked python -m src.worker.main
```

**3. Interface React**

```sh
cd client
npm run dev
```

Ouvrir [l’atelier](http://127.0.0.1:5173). Pour contrôler l’API, consulter [son état](http://127.0.0.1:8000/health) ou [sa documentation interactive](http://127.0.0.1:8000/docs).

Le worker traite les adaptations et les conversions. Si une tâche reste en attente, vérifier qu’il tourne. L’API et le worker doivent partager la même base et le même stockage. Par défaut, ils utilisent `server/pep.sqlite3` et `storage/`. Si ces chemins sont personnalisés, donner les mêmes valeurs à `PEP45_DATABASE_URL` et `PEP45_STORAGE_DIR` dans les deux terminaux.

## Traiter les PDF et les scans

PDFium extrait le texte et les positions des objets du PDF. Surya 2.5 lit les pages scannées et les zones à reconnaître. Qwen Vision examine les images et les blocs pour associer les consignes, les figures et les réponses. Qwen Texte vérifie les espaces ambigus et peut reformuler les consignes si le profil l’autorise. Le moteur applique les réglages dans Word et LibreOffice produit le PDF pour la relecture.

Pour reproduire la recette de référence, démarrer les services locaux avant le worker. Configurer les variables suivantes dans son terminal.

| Variable | Valeur attendue |
| --- | --- |
| `PEP45_SURYA_PYTHON` | Chemin absolu vers l’exécutable Python de l’environnement du SDK Surya |
| `PEP45_SURYA_PORT` | Port du moteur Surya, `11441` par défaut |
| `PEP45_QWEN_PORT` | Port de l’API locale compatible Ollama, `11434` par défaut |
| `PEP45_QWEN_MODEL` | Nom du modèle Vision chargé, par exemple `qwen4:35b-a3b-q4_K_M` sur le serveur de recette |
| `PEP45_TEXT_MODEL` | Nom du modèle Texte, par défaut celui de Vision |
| `PEP45_TESSERACT_BIN` | `/absent/tesseract` pour désactiver le secours OCR pendant la recette de référence |

Voir la [configuration de Surya](docs/recette-surya.md) et le [guide technique](docs/guide-technique-pep45.md).

## Vérifier et contribuer

- **Serveur** depuis `server/` avec `uv run --locked pytest`.
- **Client** depuis `client/` avec `npm test` puis `npm run build`.
- **Recette métier** avec les [scénarios d’adaptation](docs/recette-adaptations.md) et les [contrôles de relecture](docs/editeur-comparaison.md).

Après une CI réussie sur une révision éligible, le serveur de recette traite les dix profils du benchmark. Les documents et les résultats individuels restent sur le serveur. La publication des totaux dépend du jeton dédié. Une fois activée, ouvrir [Actions → Rapport du benchmark](https://github.com/LAB-IA-Loire-valley/PEP45/actions/workflows/benchmark-artifact.yml), choisir la révision et télécharger l’artefact CSV et JSON dans **Artifacts** pendant 30 jours. [Procédure du benchmark](docs/benchmark-serveur.md)

[État du prototype](docs/context.md) · [Préconisation matérielle pour PLANET](docs/materiel/PEP45-dossier-materiel.pdf) · [Couverture du cahier des charges](docs/couverture-cdc-prototype.md) · [Organisation du code](docs/organisation.md) · [Consignes de développement](AGENTS.md)
