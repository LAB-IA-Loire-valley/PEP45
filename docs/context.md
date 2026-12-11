# Contexte du projet PEP45

État de reprise au 11 décembre 2026.

## Objectif

PEP45 est un atelier local qui aide les transcripteurs de Pla’net, aux PEP du Loiret, à adapter des manuels et d’autres supports pédagogiques aux besoins d’un bénéficiaire. Le transcripteur importe le document brut, choisit un profil, lance l’adaptation, puis peut relire et corriger le résultat avant de le remettre à l’élève.

La cible est de générer automatiquement une adaptation fidèle à celle d’un transcripteur, avec le moins de retouches possible. L’élève doit pouvoir faire chaque exercice avec sa consigne, ses données, ses figures et ses zones de réponse. Les visuels utiles doivent retrouver leur rôle et leur place dans le document adapté. Les PDF et Word adaptés du corpus servent à comparer les résultats générés à partir du brut et du profil.

Le prototype prépare un usage local sur un PC ou un serveur dédié. L’équipe visée est de l’ordre d’une dizaine de personnes. La capacité, le matériel et les conditions du déploiement restent à valider. La gestion des comptes, le braille et l’audio ont été écartés du périmètre actuel du prototype. Les exigences d’hébergement et l’éventuel besoin HDS restent à clarifier avant le déploiement.

## Décisions métier et UX

- Un profil est un ensemble de paramètres réutilisables enregistré en base. Il a un nom et peut avoir un auteur. Les documents du corpus illustrent le résultat attendu. Le prototype demande de saisir les réglages pris en charge dans l’interface.
- Les trois vues validées sont **Adapter**, **Profils** et **Suivi**. Le transcripteur peut préparer et envoyer un autre document pendant qu’une adaptation est en cours. **Profils** permet de rechercher par nom ou auteur, d’éditer les réglages et d’appliquer un profil au document en préparation. **Suivi** conserve les tâches de l’onglet après rechargement.
- L’atelier utilise le logo officiel des PEP Loiret et propose des liens vers l’association et le service Pla’net. [Parcours web et provenance du logo](parcours-web.md)
- Le Word destiné à l’élève se compose du contenu adapté et des figures isolées ou reconstruites qui peuvent être replacées. Les messages techniques se trouvent dans le suivi ou les journaux. Le PDF brut reste consultable séparément.

## Architecture et traitement

| Composant | Rôle actuel |
| --- | --- |
| `client/` | React, TypeScript et Vite. Profil, import, réglages ponctuels, état des tâches et téléchargement. |
| `server/src/api/` | API FastAPI. Valide les fichiers et les réglages, gère les profils, met les tâches en file et sert les résultats. |
| `server/src/domain/` | Paramètres d’adaptation, états des tâches et structures du document reconnu. |
| `server/src/adapters/` | SQLAlchemy, stockage local, extraction PDF, OCR, Ollama et génération du Word. |
| `server/src/worker/` | Prend les tâches de la file en arrière-plan et écrit le résultat. |
| `server/migrations/` | Migrations Alembic. SQLite par défaut en local et PostgreSQL pris en charge. |

1. L’interface envoie le PDF ou le DOCX, le profil et les options de traitement à `POST /api/adaptations/jobs`. L’API sauvegarde le brut et une copie des réglages, puis renvoie `202` avec un identifiant. Les routes de l’API sont accessibles sans le préfixe `/api` lorsqu’on appelle FastAPI directement.
2. Le worker traite directement les DOCX et les pages PDF en texte simple. Pour une page PDF qui nécessite l’OCR, le moteur rend la page avec PDFium, extrait les figures détectables et lit le texte et ses positions avec Tesseract et le français.
3. Le worker appelle `POST http://127.0.0.1:11434/api/generate` pour faire relire les pages OCR avec du texte par **Qwen3‑VL 4B**. Le modèle reçoit l’image locale et des lignes à vérifier. Il retourne des corrections JSON. Le moteur contrôle les corrections et préserve les positions, les valeurs et les repères d’exercice. Ollama doit être démarré pour ce parcours.
4. Le moteur réutilise les positions pour reconstruire les éléments qu’il sait détecter et applique les règles du profil au Word. L’interface suit l’état via `GET /api/adaptations/jobs/{id}` et télécharge le résultat via `GET /api/adaptations/jobs/{id}/result`.

## Ce que le prototype sait faire

- Gérer les profils côté API. Régler la police, la taille, le gras, l’interligne, les capitales, l’interlettrage et le texte en gris. La préservation de l’écriture script s’appuie sur les styles d’un DOCX.
- Dans un DOCX, encadrer le gras pédagogique d’origine et ajuster les consignes qui désignent les mots concernés lorsque la règle les reconnaît.
- Traiter une sélection de pages ou l’ensemble d’un PDF en une tâche et produire un Word éditable. Le test synthétique de sélection couvre 400 pages. Le temps de traitement de 400 pages avec Qwen reste à mesurer.
- Détecter certains titres, colonnes et tableaux, récupérer des dessins vectoriels délimités et les replacer dans le Word. Les titres reconstruits peuvent avoir leur propre taille. Les exports excluent le bandeau OCR et les reproductions de pages brutes.

## Principales limites à vérifier

| Sujet | État et cible |
| --- | --- |
| Fidélité visuelle et pédagogique | Les figures déjà isolées peuvent être replacées. La reconstruction des schémas complexes, des légendes, des tableaux et des zones de réponse varie selon le PDF. Chaque exercice doit être vérifié comme un ensemble. |
| Mise en page | Les styles Word et certaines structures existent. Les formats du profil, le découpage des exercices et la double pagination restent à reproduire sur les cas réels. |
| Aides à la lecture | Le repérage des lignes réellement affichées, les arcs sous les syllabes et le codage des phonèmes ou lettres muettes restent à implémenter. |
| Relecture et exports | Le Word est téléchargeable et éditable. La correction et la validation dans l’atelier, la note de transcripteur, l’export PDF et l’interopérabilité PPTX restent à traiter. |

## Cas de recette

| Cas | Point de contrôle |
| --- | --- |
| **Baptiste · Le monde de Cléo** | Tester les pages physiques `4,9,20`. Vérifier les deux tableaux de la page imprimée 15, les rubriques Féminin et Masculin de la page 20 et les conjugaisons de la page 31. L’écart entre les 22 pt du profil et les tailles observées dans la référence a conduit à une recette avec 18 pt pour le corps et 22 pt pour les titres. |
| **Florence · Maths en CE2** | Tester les pages physiques `1-2` pour contrôler les arcs, les centres, le segment A–B et leurs consignes. Un Word complet de 12 pages a été généré avec Qwen local. L’exercice des serpents, la mise en page et le tableau de la référence restent incomplets. |
| **Éric · Maths en CE2** | Vérifier les pièces, le billet, le quadrillage et leurs consignes. La récupération de certaines figures a été contrôlée. Le format double A5 du profil reste à produire. |
| **Odéon · Lecture Piano** | Vérifier Luciole 22, le gras, l’interligne et le motif jaune une ligne sur deux. Les réglages typographiques ont été contrôlés. Le motif reste à produire. |

Voir [la recette de reconstruction](recette-reconstruction-manuels.md) et [les vérifications par fonctionnalité](recette-adaptations.md). Le cahier des charges se trouve dans `docs/CDC/` et le corpus dans `data/profiles/` du checkout principal. Les données réelles et les exports de recette restent dans le stockage local, hors de Git. Les tests versionnés utilisent des exemples synthétiques ou autorisés.

## Reprendre le développement

- Le lot reconstruction, Qwen et refonte de l’atelier a été développé sur `feature/reconstruction-manuels`, depuis `dev` au commit `c51fb41`. Le dossier de travail local utilisé pour les recettes est `.worktrees/reconstruction-manuels`.
- Pour lancer cette version, suivre [les commandes WSL](recette-reconstruction-manuels.md#démarrer-la-branche-dans-wsl). Elles démarrent l’API sur le port `8001`, le worker avec la même base et le même stockage, et l’interface sur le port `5181`. Appliquer `alembic upgrade head` depuis `server/` avant de lancer l’API.
- La dernière vérification a compté 101 tests serveur et 14 tests client réussis. Le formatage, le lint et le build client ont été contrôlés. La recette Chromium a vérifié deux envois successifs, la reprise après rechargement et le téléchargement d’un Word généré par le worker.
- Suivre [AGENTS.md](../AGENTS.md) pour le TDD, les branches issues de `dev`, les petits commits par étape d’issue, le compte rendu et la validation. Le responsable tranche les décisions de périmètre, d’UX, d’architecture, d’outils et de déploiement. La CI GitHub Actions contrôle le client et le serveur, avec SQLite et PostgreSQL pour le backend.
