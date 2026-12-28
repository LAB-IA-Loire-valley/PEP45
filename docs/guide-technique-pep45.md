# PEP45 — Guide de lecture du code

Ce guide suit une adaptation depuis le bouton **Lancer l’adaptation** jusqu’au PDF validé. Il s’appuie sur le code local du 23 décembre 2026. Les priorités 1 à 4 sont sur `dev`. Les ajouts du lot XML décrits ici sont en recette sur `feature/recette-xml`. Les extraits courts proviennent du dépôt. Les extraits abrégés et les schémas omettent les détails sans rapport avec le passage expliqué. [État du projet](context.md)

## 1. L’architecture en une minute

Quand un transcripteur importe un manuel, **React** prépare la demande, **FastAPI** la contrôle et l’enregistre, puis **le worker Python** traite le fichier. Le navigateur peut alors suivre la progression sans attendre la fin d’une seule requête. Le worker extrait le contenu, appelle les modèles utiles, compose un Word et produit un aperçu PDF. Le transcripteur relit et valide le résultat.

```mermaid
flowchart LR
    B["Navigateur<br/>React et TypeScript"]
    A["API HTTP<br/>FastAPI et Pydantic"]
    D[("Base SQL<br/>Profils et tâches")]
    F[("Fichiers locaux<br/>Sources, Word, PDF et révisions")]
    W["Worker Python<br/>Traitement en arrière-plan"]
    S["Surya 2.5<br/>Lire l'image et ses blocs"]
    Q["Qwen via Ollama<br/>Vision ou texte"]
    L["LibreOffice<br/>Paginer et rendre le PDF"]
    B <-->|"Dépôt, suivi, relecture"| A
    A <-->|"Écrire et consulter les tâches"| D
    A <-->|"Déposer et télécharger les fichiers"| F
    W <-->|"Réserver et terminer une tâche"| D
    W <-->|"Lire la source et enregistrer le résultat"| F
    W -->|"Raster si nécessaire"| S
    W -->|"Appel ciblé"| Q
    W -->|"Word"| L
    A -.->|"Nouveau rendu lors d’une correction PDF"| L
```

**Une tâche** est la demande enregistrée. **Une tentative** est l’exécution de cette tâche par un worker. **Une révision** est une version de l’adaptation que le transcripteur relit. Modifier une police dans un profil enregistré ne change pas le réglage déjà copié dans une tâche existante.

### Qui fait quoi dans le dépôt

| Emplacement | Responsabilité | Première lecture |
| --- | --- | --- |
| `client/src/` | Écrans, formulaires, navigation et appels HTTP | [Workspace.tsx](../client/src/Workspace.tsx#L141), [api.ts](../client/src/api.ts#L133) |
| `server/src/api/` | Routes HTTP, validation des entrées, accès aux résultats | [main.py](../server/src/api/main.py), [jobs.py](../server/src/api/jobs.py#L81) |
| `server/src/domain/` | Types et règles métier, notamment profils, états de tâches et structure OCR | [profiles.py](../server/src/domain/profiles.py), [ocr.py](../server/src/domain/ocr.py) |
| `server/src/worker/` | Choix du parcours par format, ordre des traitements et progression | [main.py](../server/src/worker/main.py#L61) |
| `server/src/adapters/` | Accès à la base et aux fichiers, lecture des sources, appels aux modèles, Word et PDF | [ocr.py](../server/src/adapters/pdf/ocr.py#L293), [formatter.py](../server/src/adapters/word/formatter.py#L98), [document.py](../server/src/adapters/review/document.py#L231) |
| `server/migrations/` | Historique versionné des changements de la base | [Migrations Alembic](../server/migrations/versions/) |
| `server/reading-engine/` | Analyse des syllabes et des phonèmes, appelée par Python | [analyze.mjs](../server/reading-engine/analyze.mjs) |

Un **adaptateur** traduit entre le format interne du projet et celui d’un outil. Par exemple, `SuryaPageReader` transforme la réponse de Surya en `OcrPage`. Le reste du pipeline travaille alors sur les mêmes types Python, quelle que soit la provenance du texte.

## 2. Le navigateur et l’API

### React, TypeScript et Vite

React est une bibliothèque d’interface. Un **composant** est une fonction qui décrit ce qu’il faut afficher à partir de ses données. Les **props** sont les données reçues du parent. L’**état** contient les données qui évoluent dans le composant, par exemple le fichier sélectionné, le profil choisi ou le statut d’une adaptation. Quand l’état change, React réévalue l’affichage concerné. Dans `main.tsx`, React installe le composant racine `Workspace` dans l’élément HTML `root`. [React et l’état](https://react.dev/learn/state-a-components-memory) · [Point d’entrée React](../client/src/main.tsx#L9)

```tsx
const [profileId, setProfileId] = useState("");
const [file, setFile] = useState<File | null>(null);
```

Ces deux lignes sont extraites de `Workspace`. `setFile` met à jour le fichier choisi et React affiche le nouvel état du formulaire. TypeScript vérifie que le code manipule bien un `File` ou `null`. La validation des données envoyées par le navigateur se fait côté serveur. Les écrans utilisent le fragment de l’adresse, par exemple `#adapter`, `#suivi` ou `#editeur/<id>`. [État et navigation de Workspace](../client/src/Workspace.tsx#L141)

Les fonctions `useState` et `useEffect` sont des **hooks** React. `useState` mémorise une valeur liée à l’affichage. `useEffect` relie le composant à une activité externe. Dans `useJobPolling`, l’effet lance la lecture du statut pour un identifiant donné. Sa fonction de nettoyage annule la requête et le minuteur quand l’identifiant change ou que le composant disparaît. [Suivi et nettoyage des requêtes](../client/src/jobs/useJobTracking.ts#L117)

Vite lance le serveur de développement et fabrique les fichiers statiques du client. Dans l’atelier local, son proxy transfère `/api/adaptations/jobs` à FastAPI sous le chemin `/adaptations/jobs`. Le navigateur appelle ainsi la même origine que celle qui lui sert l’interface. [Présentation de Vite](https://vite.dev/guide/) · [Proxy de PEP45](../client/vite.config.ts#L5)

### FastAPI, Pydantic et Uvicorn

**Uvicorn** reçoit les requêtes HTTP et les transmet à l’application **FastAPI**. Une **route** associe un verbe HTTP et une adresse à une fonction Python. Un `POST` dépose une demande, un `GET` lit son état et un `PUT` enregistre une modification. La fonction `create_app` assemble les routes et rend accessibles le stockage, le dépôt de profils et la file de tâches. FastAPI expose également le contrat HTTP dans OpenAPI, consultable dans `/docs` sur l’API. [Principes de FastAPI](https://fastapi.tiangolo.com/tutorial/first-steps/) · [Assemblage des routes](../server/src/api/main.py)

**Pydantic** contrôle la forme et les valeurs des données Python. `ProfileSettings` impose par exemple un corps de 14 à 36 points. `ProfileOverrides` décrit les valeurs que le transcripteur peut surcharger pour un document. `JobView` décrit les champs que l’API retourne. SQLAlchemy construit les requêtes vers SQLite ou PostgreSQL. Alembic fait évoluer la structure des tables avec des migrations versionnées. [Modèles Pydantic](https://pydantic.dev/docs/validation/latest/concepts/models/) · [Moteur SQLAlchemy](https://docs.sqlalchemy.org/en/20/core/engines.html) · [Migrations Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html)

### Du clic à la tâche enregistrée

1. `Workspace.submit` appelle `createJob` avec le fichier, le profil et les options. `createJob` construit un `FormData` pour envoyer le fichier et les champs dans la même requête.
2. `create_adaptation_job` valide le format, la taille et la sélection de pages. Si la demande comporte des réglages ponctuels, elle les applique à une copie du profil. L’API sauvegarde la source sur disque et enregistre la tâche et le `profile_snapshot` en SQL.
3. FastAPI retourne **HTTP 202** et un identifiant. Ce code signifie que la demande a été acceptée pour traitement. Le navigateur interroge ensuite `GET /adaptations/jobs/{id}` toutes les 1,5 s tant que l’état est `queued` ou `running`. Il affiche le résultat ou l’erreur lorsque la tâche se termine.

```ts
const body = new FormData();
body.append("profile_id", input.profileId);
body.append("document", input.file);
// Les champs facultatifs sont ajoutés ici dans le code complet.
return request("/adaptations/jobs", { method: "POST", body });
```

Le PDF brut et les exports sont des fichiers séparés de la base. La base conserve surtout le profil effectif, le statut, l’identifiant de tentative et les références. Les fichiers d’une tâche sont rangés sous son identifiant et les résultats de tentatives différentes ont des noms distincts. [Envoi du formulaire](../client/src/api.ts#L183) · [Création de la tâche](../server/src/api/jobs.py#L81) · [Copie du profil en base](../server/src/adapters/storage/jobs.py#L74) · [Suivi React](../client/src/jobs/useJobTracking.ts#L117) · [Stockage](../server/src/adapters/storage/job_files.py#L12)

## 3. Comment le worker décide quoi traiter

Le worker est un processus Python démarré à part. Il réserve la plus ancienne tâche disponible, lui attribue un `claim_id` et renouvelle sa réservation pendant le travail. Si le processus s’interrompt avant la fin, une réservation expirée peut être reprise. La publication du résultat vérifie l’identifiant de la tentative, ce qui empêche un ancien worker d’écraser le résultat d’une nouvelle tentative. Cette reprise concerne la tâche entière. [Réservation SQL](../server/src/adapters/storage/jobs.py#L149) · [Renouvellement dans le worker](../server/src/worker/main.py#L39)

| Source | Chemin dans le code | Données transmises à la composition |
| --- | --- | --- |
| **PDF** | `iter_pdf_pages` choisit la lecture directe ou l’analyse avec positions, page par page | Du texte, des blocs ordonnés, des tableaux et figures dans des `OcrPage` |
| **DOCX** | `WordFormatter.format` ouvre le Word et applique le profil au document existant | Des paragraphes, styles, tableaux et images déjà structurés en Word |
| **DTBook XML ou ZIP** | `read_dtbook` convertit les balises utiles et les images du ZIP. `adapt_dtbook` cible certaines figures et consignes | Un document Word déjà structuré, auquel `format_document` applique le profil |

Trois fichiers permettent de suivre ce choix. [Branchement dans le worker](../server/src/worker/main.py#L162) · [Itération PDF](../server/src/adapters/pdf/pdf_text.py#L145) · [Lecteur DTBook](../server/src/adapters/dtbook/reader.py#L300)

### Pourquoi un PDF demande parfois de reconstruire la page

Dans un PDF natif, le texte est déjà présent sous forme d’objets. `pypdf` peut le lire directement si la page s’y prête. Un scan est une image, donc il faut reconnaître ses caractères à partir des pixels. Un PDF hybride contient les deux. Sur les pages complexes ou quand un réglage demande des positions, **PDFium** rend la page en image et récupère également les objets natifs disponibles. Avec ces deux sources, PEP45 peut connaître à la fois le texte et sa place sur la page.

Le type `OcrPage` sert de format commun. `OcrWord` porte une chaîne de texte, sa boîte et des indications d’incertitude ou de style. `OcrParagraph` distingue par exemple titre, corps et consigne. `OcrTable` porte ses cellules et `SourceFigure` porte une image. Un `Exercise` désigne une plage de blocs et sa zone dans la page. Ces informations permettent d’attacher une figure à la bonne consigne et de garder un tableau éditable. [Choix de la lecture PDF](../server/src/adapters/pdf/pdf_text.py#L168) · [Représentation des blocs](../server/src/domain/ocr.py#L41) · [Fusion des objets natifs et des zones](../server/src/adapters/exercises/structure.py#L434)

## 4. Quand Surya, Qwen Vision et Qwen Texte interviennent

**Le worker coordonne trois rôles.** Dans la recette actuelle, Surya 2.5 est un moteur et le même modèle Ollama local `qwen4:35b-a3b-q4_K_M` remplit deux rôles, avec deux requêtes distinctes. Une requête Vision contient une image. Une requête Texte contient des consignes. Le worker décide quels appels faire et transmet le résultat utile d’une étape à la suivante. [Configuration du worker](../server/src/worker/main.py#L267) · [Configuration de recette](recette-exercices.md#configuration-de-recette)

| Rôle | Quand il intervient | Entrée | Sortie utilisée par PEP45 |
| --- | --- | --- | --- |
| **Surya 2.5** | Page scannée, mise en page complexe pour laquelle on demande des zones, ou zone raster d’un PDF hybride. Dans le lot XML, visuel à analyser lié à un exercice. | Image d’une page, d’un recadrage ou d’une figure | Blocs, rectangles et texte reconnu |
| **Qwen Vision** | PDF passé par l’analyse avec positions, si le contrôle visuel est configuré. Dans le lot XML, figure liée à une consigne dont la légende ou la description manque. | Image et contexte des blocs ou de la consigne | Comptage de cases, blancs et dessins, détection de coupures, propositions de rôles ou d’associations selon le parcours, ou confirmation d’un visuel DTBook |
| **Qwen Texte** | Option **Rendre les consignes plus directes** activée et consigne admissible trouvée. Pour un PDF, le worker exige également que l’adaptateur de structure visuelle soit configuré. | Texte des consignes sélectionnées, chacune avec son identifiant de bloc | Propositions de reformulation que Python contrôle avant de les appliquer |

Sur le chemin DOCX ordinaire, le worker applique directement le profil. Le texte d’un DTBook vient du XML. Une image XML est ignorée par cette passe si PEP45 ne lui trouve pas de consigne, ou si elle possède déjà à la fois un texte alternatif et une légende de groupe. Sur un PDF natif simple, la lecture directe peut suffire. [Branches du worker](../server/src/worker/main.py#L136) · [Sélection des figures et consignes XML](../server/src/adapters/dtbook/dtbook_adaptation.py#L116)

### Dans le code, le PDF passe de l’OCR à la vision puis au texte

Dans `recognize_pdf_page`, `_read_positioned_page` produit d’abord la structure. Puis, si `review_layout` est fourni, la fonction lui passe l’image de la page et la structure. Dans la recette, cette fonction de contrôle vient de `OllamaPageReviewer.classify_layout`.

```python
if review_layout is not None:
    page = review_layout(
        rendered.image, replace(page, width_points=rendered.width_points)
    )
```

`replace` crée une copie de la page structurée en y indiquant sa largeur. De retour dans le worker, `track_pages` peut transmettre cette page à `adapt_pdf_text` avant de l’enregistrer et de la composer. Les appels s’enchaînent pour une même page. Les services de calcul peuvent rester disponibles entre les tâches. [Appel du contrôle visuel](../server/src/adapters/pdf/ocr.py#L337) · [Passage de la page à Qwen Texte](../server/src/worker/main.py#L144)

### Comment l’image arrive au modèle

**Surya** tourne dans son environnement dédié. Python lance `surya_runner.py` via l’exécutable configuré dans `PEP45_SURYA_PYTHON`. Il lui passe l’image sur l’entrée standard. Le runner utilise le SDK Surya pour interroger llama.cpp sur la boucle locale et renvoie le JSON sur la sortie standard. `parse_surya_page` traduit les rectangles et les blocs en objets PEP45 et remet les coordonnées à l’échelle de l’image source. Sur un PDF avec du texte natif, le code peut utiliser les rectangles de Surya pour réordonner les objets PDFium, tout en conservant les caractères natifs correspondants. [Appel Surya](../server/src/adapters/ai/surya_reader.py#L31) · [Runner](../server/src/adapters/ai/surya_runner.py#L11) · [Fusion sur PDF](../server/src/adapters/pdf/ocr.py#L355)

**Qwen** est servi par **Ollama**. Le code envoie une requête HTTP à `/api/generate` sur `127.0.0.1`, avec le tag du modèle, la demande et le schéma JSON attendu. En Vision, `images` contient des octets d’image encodés en texte Base64. En mode texte, le programme envoie les consignes sélectionnées sans image. Le JSON donne des champs que Python peut identifier et vérifier. Dans le code de lancement, `PEP45_QWEN_MODEL` règle la vision et `PEP45_TEXT_MODEL` règle le texte. Le second reprend le premier par défaut. [API Ollama](https://docs.ollama.com/api/generate) · [Client HTTP local](../server/src/adapters/ai/ollama_vision.py#L94) · [Payload de contrôle d’exercice](../server/src/adapters/exercises/exercise_review.py#L45) · [Payload de reformulation](../server/src/adapters/ai/ollama_text.py#L129)

### Exemple suivi de bout en bout

Le ZIP synthétique de recette contient la consigne **« Tu dois entourer 12 cm. »** et une image qui présente **12 cm, 9 cm, 15 cm**. L’image est liée à l’exercice et peu décrite.

1. `read_dtbook` lit la consigne dans les balises et intègre l’image originale dans le Word.
2. `adapt_dtbook` repère le visuel à analyser. Surya lit les trois libellés sur une copie de l’image. Pour une image transparente, cette copie reçoit un fond blanc.
3. Qwen Vision reçoit la consigne, l’image et les libellés OCR. Il renvoie une confirmation ou un doute. En cas de doute, PEP45 garde l’image et ajoute une alerte dans **Suivi**.
4. Si le profil autorise les consignes directes, Qwen Texte reçoit la consigne sous forme de texte. Il peut proposer **« Entoure 12 cm. »**. Python accepte cette formulation et rejette **« Entoure 15 cm. »**.
5. Le profil impose ensuite la police, le corps et le format du document. La recette a produit un Word éditable et un PDF double A5, avec l’image originale conservée.

Extrait abrégé de la partie visuelle dans `_review_picture`. Les vrais appels sont entourés de contrôles et de reprises sur erreur.

```python
recognized = read_surya(image, 1, picture.width_points)
labels = tuple(" ".join(word.text for word in line) for line in recognized.lines)
confirmed = review_figure(image, instruction, labels)
```

Le contrôle de la reformulation ne repose pas sur une appréciation du modèle. `_signature` reconnaît les tournures initiales et la famille du premier verbe, puis conserve le texte qui suit. `_is_equivalent` compare les signatures. Les nombres, unités, signes et blancs qui suivent l’action doivent rester identiques dans cette branche. Une réponse invalide garde le texte source et déclenche une relecture. Le passage de **« 12 mWh »** à **« 12 MWh »** est explicitement testé. [Parcours DTBook et image](../server/src/adapters/dtbook/dtbook_adaptation.py#L75) · [Comparateur de consignes](../server/src/adapters/ai/ollama_text.py#L67) · [Tests de conservation du texte](../server/tests/test_ollama_text.py) · [Résultat réel de recette](recette-export-final-dtbook.md#vérifications-effectuées)

Dans le parcours PDF, Qwen Vision peut comparer le nombre de cases ou de blancs visibles dans une découpe à ceux de la structure reconstruite. Un écart crée une alerte. Si Surya échoue, certaines branches PDF peuvent essayer Tesseract ou continuer avec les données natives disponibles. La recette de référence désactive le secours Tesseract. Dans le parcours DTBook, l’analyse des images fonctionne avec les données disponibles, garde les illustrations et signale les incertitudes. [Contrôle des exercices](../server/src/adapters/exercises/exercise_review.py#L26) · [Reprises PDF](../server/src/adapters/pdf/ocr.py#L355) · [Configuration de la recette PDF](recette-exercices.md#configuration-de-recette)

## 5. Comment le profil devient un Word et un PDF

**python-docx** assemble ou modifie les objets du Word. `format_text_pages` reconstruit un document quand la source est un PDF. `format_document` applique le profil à un document déjà structuré, provenant d’un DOCX ou du lecteur DTBook. Un **style** Word regroupe des propriétés réutilisables, par exemple le corps d’un énoncé. Un **run** est un fragment de texte d’un paragraphe pouvant porter une mise en forme propre.

```python
self._apply_typography(document, settings)
if settings.fit_tables or settings.table_border_width is not None:
    adapt_native_tables(document, settings)
```

Cet ordre, extrait du parcours du Word déjà structuré, permet de calculer la largeur d’une cellule **après** application du corps et de la police. Une grille reconnue devient un tableau Word. Certains tableaux larges sont fractionnés en gardant leurs en-têtes et libellés. Pour les exercices PDF reconnus, le code ajoute des liens de pagination entre les éléments qui doivent rester ensemble et vérifie leur emplacement après rendu. Une coupure entre deux questions est possible si l’exercice entier ne tient pas au corps demandé. [Composition du Word](../server/src/adapters/word/formatter.py#L102) · [Calcul des tableaux](../server/src/adapters/word/word_tables.py#L48) · [Pagination des exercices](../server/src/adapters/word/word_exercises.py#L165)

Les aides à la lecture par caractère suivent aussi le profil. L’analyse française peut passer par un petit programme **Node.js et WebAssembly** qui propose des coupures syllabiques et des graphèmes. Python applique les règles de couleur, ajoute les styles et marque les syllabes du Word avec des signets. Le moteur de lecture est distinct des modèles Surya et Qwen. [Appel du moteur de lecture](../server/src/adapters/reading/reading_aids.py#L94) · [Application des aides](../server/src/adapters/reading/reading_aids.py#L435)

**LibreOffice** ouvre le Word en arrière-plan, fait les retours à la ligne et produit le PDF paginé. PEP45 lit alors les positions réelles des caractères et des signets. Il peut tracer un arc sous les bons caractères et surligner une ligne visible sur deux, y compris dans les colonnes d’un double A5. Le Word éditable porte les marques par caractère et les signets. Les arcs visibles et le repérage des lignes de cette version sont ajoutés au PDF. Les signets servent également à rattacher une page du manuel aux feuilles adaptées qu’elle a produites. [Conversion LibreOffice](../server/src/adapters/review/document.py#L70) · [Signets source](../server/src/adapters/word/word_pagination.py) · [Arcs dans le PDF](../server/src/adapters/pdf/pdf_reading_arcs.py#L31) · [Repérage des lignes](../server/src/adapters/pdf/pdf_line_marking.py#L155)

## 6. Relecture, correction et validation

Pour une adaptation PDF, `ReviewEditor` affiche la page source et les feuilles adaptées. Il envoie au serveur les indices de blocs corrigés, leur texte et le numéro de révision. FastAPI vérifie cette révision. Si une autre version a déjà été enregistrée, il renvoie **HTTP 409**. Ce contrôle évite de perdre une correction enregistrée depuis une autre fenêtre. [Sauvegarde dans React](../client/src/review/ReviewEditor.tsx#L154) · [Contrôle de la révision](../server/src/api/jobs.py#L415)

Une correction de texte ou un changement de corps reconstruit le document à partir des pages structurées et des corrections enregistrées. Cela réutilise le travail d’extraction et de vérification des modèles. LibreOffice recalcule la pagination et PEP45 redessine les repères du PDF. Le dernier export validé reste disponible pendant la relecture du nouveau brouillon. Pour un Word ou un DTBook, la validation actuelle est globale dans **Suivi**. [Recomposition et publication de la révision](../server/src/adapters/review/document.py#L642) · [Validation du PDF](../server/src/api/jobs.py#L324)

## 7. Retrouver la bonne partie du code

| Je veux comprendre… | Je commence par… |
| --- | --- |
| Pourquoi un fichier est refusé avant traitement | `Workspace.selectFile`, puis `validate_upload` et `create_adaptation_job` |
| Pourquoi une adaptation reste en attente | `useJobPolling`, puis `JobQueue.claim` et les journaux du worker |
| Pourquoi des mots ou des blocs se retrouvent dans le mauvais ordre | `iter_pdf_pages`, `parse_surya_page`, `fuse_native` et `group_exercises` |
| Pourquoi une consigne est reformulée ou conservée | `track_pages` ou `adapt_dtbook`, puis `OllamaInstructionAdapter` et `_is_equivalent` |
| Pourquoi un tableau déborde ou une figure se retrouve seule | `word_tables.py`, `word_exercises.py` et `render_document` |
| Pourquoi l’aperçu change mais le PDF final reste identique | `Review.update`, puis `Review.final_pdf` et la route de téléchargement |

Les tests constituent aussi des exemples courts de lecture du code. `test_dtbook_routes_only_eligible_content_to_models` dépose un ZIP par HTTP, injecte des réponses contrôlées pour les modèles et vérifie les appels déclenchés, le Word et la disponibilité du PDF après validation. Les recettes locales documentent les essais avec les modèles réellement installés. La CI lance les tests Python avec **pytest**, les tests React avec **Vitest** et les contrôles de style et de compilation. [Test d’intégration DTBook](../server/tests/test_job_api.py#L1079) · [CI backend](../.github/workflows/backend.yml) · [CI client](../.github/workflows/client.yml)

### À vérifier pour s’approprier le parcours

1. **Si je désactive les consignes directes sur le DTBook de recette, que reste-t-il ?** La lecture XML et l’application du profil, ainsi que l’analyse visuelle des figures éligibles. La consigne d’origine reste dans le Word.
2. **Si je passe un brouillon PDF en double A5 après une correction, que faut-il refaire ?** La composition du Word, la pagination et les repères visibles. Les blocs extraits restent disponibles et les modèles ne sont pas rappelés pour ce changement de rendu.
3. **Si je modifie le profil après avoir lancé deux tâches, que se passe-t-il ?** Les deux tâches gardent leur copie des réglages. Une demande lancée ensuite prend les valeurs enregistrées au moment de ce nouveau dépôt.

Pour passer de la lecture du code à un essai local, le démarrage de l’API, du worker et du client est documenté séparément. [Démarrage et scénarios de recette](recette-adaptations.md)
