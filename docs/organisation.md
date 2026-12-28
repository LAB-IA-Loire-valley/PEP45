# Organisation du dépôt

| Dossier | Rôle |
| --- | --- |
| `client/src/` | Interface des transcripteurs. |
| `client/tests/` | Tests du client. |
| `server/src/api/` | Entrées du serveur et échanges avec le client. |
| `server/src/domain/` | Règles métier et paramètres d’adaptation. |
| `server/src/adapters/` | Lecture des documents, intégrations avec les modèles, stockage, rendu et exports. |
| `server/src/worker/` | Point d’entrée des traitements en arrière-plan. |
| `server/tests/` | Tests du serveur. |
| `tests/e2e/` | Tests des parcours du transcripteur à travers le client et le serveur. |
| `infra/` | Configuration de déploiement sur le PC ou serveur dédié. |

## Où modifier l’interface

Dans [client/src](../client/src/), [main.tsx](../client/src/main.tsx) démarre React et charge les styles. [Workspace.tsx](../client/src/Workspace.tsx) gère la navigation et l’écran Adapter. [api.ts](../client/src/api.ts) regroupe les types et les appels HTTP.

| Dossier | Contenu |
| --- | --- |
| [profiles](../client/src/profiles/) | Bibliothèque, éditeur de profil, polices et aides à la lecture. |
| [jobs](../client/src/jobs/) | Historique, suivi des tâches et animation de progression. |
| [review](../client/src/review/) | Comparaison des pages et correction de l’adaptation. |
| [conversion](../client/src/conversion/) | Choix du document et du format cible, suivi de la conversion. |
| [components](../client/src/components/) | Sélecteur de fichier, téléchargement, icônes et choix réutilisables. |
| [hooks](../client/src/hooks/) | Recherche paginée commune aux bibliothèques. |
| [styles](../client/src/styles/) | Styles généraux, éditeur et bibliothèques, chargés dans cet ordre. |

## Où modifier le traitement des documents

Le [worker](../server/src/worker/main.py) choisit le traitement et appelle les modules de [server/src/adapters](../server/src/adapters/).

| Dossier | Contenu |
| --- | --- |
| [pdf](../server/src/adapters/pdf/) | Extraction du texte, reconnaissance des scans, figures, tableaux et repères du PDF. |
| [ai](../server/src/adapters/ai/) | Appels Surya et Qwen. Le lecteur Surya charge son script depuis ce même dossier. |
| [exercises](../server/src/adapters/exercises/) | Regroupement des consignes et supports, contrôle des exercices. |
| [word](../server/src/adapters/word/) | Composition du Word, styles, tableaux, images et pagination. |
| [reading](../server/src/adapters/reading/) | Polices, aides à la lecture et appel au moteur de syllabation. |
| [dtbook](../server/src/adapters/dtbook/) | Import, adaptation et export DTBook en XML ou en ZIP illustré. |
| [exports](../server/src/adapters/exports/) | Conversion de format et génération PowerPoint. |
| [review](../server/src/adapters/review/) | Révisions, rendu LibreOffice et PDF validé. |
| [storage](../server/src/adapters/storage/) | Base de données, profils, file de tâches et fichiers de chaque tentative. |

Pour suivre une consigne scannée, partir de [pdf/ocr.py](../server/src/adapters/pdf/ocr.py), puis lire [ai/surya_reader.py](../server/src/adapters/ai/surya_reader.py), [ai/ollama_vision.py](../server/src/adapters/ai/ollama_vision.py) et [ai/ollama_text.py](../server/src/adapters/ai/ollama_text.py). Le [formateur Word](../server/src/adapters/word/formatter.py) applique les réglages du profil.

## Sources de travail conservées localement

- `docs/CDC/` contient le cahier des charges de référence. `docs/etudes/` contient l’étude de faisabilité.
- `data/profiles/` contient les classeurs de paramétrage, les documents sources et les adaptations des transcripteurs, regroupés par provenance.
- `data/exemples-braille/` contient l’archive des exemples PDF et ODT et les consignes de test.
- `archives/` contient le prototype historique, sous forme d’archive et d’extraction, ainsi que les copies du cahier des charges.

Ces sources restent hors de Git. Pour les tests versionnés, utiliser des données synthétiques ou des exemples explicitement autorisés.
