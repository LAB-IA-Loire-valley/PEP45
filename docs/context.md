# PEP45 — État du progiciel

Mis à jour le 17 décembre 2026. La priorité 1, **Repères pédagogiques et consignes**, est intégrée à `dev` après la recette. Le prochain lot porte sur les tableaux, les figures et les zones de réponse.

## Objectif et périmètre

PEP45 est un **progiciel métier d’aide à la transcription et à l’adaptation de documents** pour PLANET, aux PEP du Loiret. Il est accessible depuis un navigateur, avec les documents, la base et les modèles hébergés localement. Le transcripteur importe le brut, applique un profil, relit la première version, la corrige si nécessaire et valide le résultat avant de le remettre à l’élève.

L’adaptation doit préserver le sens et l’usage des exercices. Consignes, nombres, figures, légendes, tableaux et zones de réponse doivent rester associés et utilisables avec les réglages du profil. Les adaptations humaines du corpus servent de référence pour la recette. Le transcripteur garde la validation finale, et l’objectif est de réduire son temps de retouche.

Le prototype vise une petite équipe, de l’ordre d’une dizaine de personnes. La capacité simultanée reste à mesurer. La gestion des comptes et droits, le braille et l’audio ont été écartés du périmètre actuel. PowerPoint est une demande distincte du CDC. Les modalités d’exploitation et le périmètre HDS éventuel restent à clarifier avant le déploiement pérenne.

## Fonctionnalités disponibles

| Domaine | État actuel |
| --- | --- |
| Navigation et suivi | Barre latérale **Accueil**, **Adapter**, **Profils**, **Suivi** et **Paramètres**. Les raccourcis sont dans les paramètres de l’atelier. L’utilisateur peut préparer une nouvelle adaptation pendant un traitement. Historique en base, recherche au fil de la saisie et chargement progressif des listes. |
| Profils | Création, modification, suppression et recherche des profils nommés, avec auteur facultatif. Réglages par sections, aperçu et autocomplétion des polices locales. Chaque adaptation garde une copie des réglages et peut recevoir des ajustements propres au document. |
| Imports | PDF natif, scanné ou hybride, DOCX et DTBook 2005-3 en XML ou en ZIP illustré. Référence ISBN/EAN facultative. Pour un PDF, choix des pages ou traitement du document entier. L’import DTBook a été vérifié sur un exemple synthétique. |
| Typographie et mise en page | Police, corps de 14 à 36 points, gras, capitales, interligne, interlettrage et texte en gris. Préservation du script dans les DOCX reconnus. A4 portrait et paysage, double A5, A3 manuel et plafond de 2 à 6 exercices identifiés par feuille. |
| Aides à la lecture | Colorisation des mots ou des syllabes, lettres muettes et phonèmes. L’aperçu et le PDF ajoutent les arcs syllabiques et les couleurs ou surlignages calculés sur les lignes réellement affichées, y compris en double A5. |
| Exercices et repères | Reconstruction de blocs d’exercice et rattachement des figures, tableaux et zones de réponse que le moteur reconnaît. Deux réglages indépendants remplacent le gras et le soulignement d’origine par un encadrement, un soulignement ou un surlignage noir. Le moteur ajuste la référence dans les consignes reconnues et signale les cas incertains. |
| Relecture et exports | Éditeur de comparaison pour les PDF avec volets, zoom, navigation par page source et regroupement des feuilles adaptées. Corrections textuelles, validation par page et régénération des réglages. Note facultative du transcripteur dans le document adapté. Word éditable et PDF validé téléchargeables. Le dernier PDF validé reste disponible pendant la relecture d’une nouvelle version. |

Les figures et tableaux restent modifiables dans Word. Les alertes techniques servent à la relecture dans l’atelier. La note du transcripteur peut expliquer à l’élève une convention de lecture de l’adaptation, par exemple le remplacement du gras pédagogique par un encadrement.

## Architecture actuelle

- **Client** dans `client/`, avec React, TypeScript et Vite. Il envoie le document et les réglages à FastAPI, suit le traitement et présente la comparaison et les exports.
- **Serveur** dans `server/`, avec FastAPI, SQLAlchemy et Alembic. SQLite convient à la recette locale, et la CI vérifie aussi PostgreSQL. L’API sauvegarde le brut et la copie du profil, puis remet une tâche à la file persistante. Le worker traite la tâche en arrière-plan.
- **Extraction et structure** par PDFium pour les objets natifs. Surya fournit des blocs de mise en page et reconnaît le texte des scans quand il est configuré. Tesseract avec le français sert de secours. La structure conserve les repères source et regroupe les éléments par exercice.
- **Interprétation locale** via les adaptateurs de vision et de texte Qwen. La vision aide à qualifier des blocs et à vérifier des associations ambiguës. La passe texte traite les changements de consigne autorisés. La recette A6000 a utilisé Surya 2.5 et le tag local quantifié `qwen4:35b-a3b-q4_K_M`. Le modèle dépend de la configuration du worker. [Étude A6000](etude-qualite-a6000.md)
- **Composition et rendu** avec des règles de profil, un analyseur de lecture local sur CPU et un Word reconstruit avec python-docx. Le PDF paginé sert au calcul des arcs et des repères de lignes. La régénération des réglages de rendu réutilise la structure et les corrections déjà enregistrées.

## Reste à faire pour le prototype

| Priorité à valider | Travail et critère de vérification |
| --- | --- |
| 2. Tableaux, figures et exercices | Ajouter la recomposition des tableaux selon le profil et l’épaisseur des contours. Améliorer le placement et l’ajustement des figures ainsi que les zones de réponse. Vérifier les associations, les légendes, les mesures et la possibilité de réaliser chaque exercice après adaptation. Issues #25, #26 et #31. |
| 3. Pagination et styles | Fiabiliser la double pagination selon la source, le maintien d’un exercice entier avec ses figures et les styles Word des titres, énoncés et exercices. Vérifier le plafond d’exercices sur des pages dont la structure est difficile à reconnaître. Issue #28. |
| 4. Aides à la lecture et polices | Valider le flux de correction et de livraison Word lorsque les arcs et repères sont calculés dans le PDF paginé. Vérifier le script et les codes couleur d’origine depuis le PDF, ainsi que les prononciations ambiguës. Tester avec Arial, Verdana et Luciole réellement installées. |
| 5. Recette XML | Tester un DTBook réel de PLANET, avec illustrations et formules si possible. Examiner les besoins des XML d’éditeur lorsque des exemples sont disponibles. Issue #15. |

Le CDC demande aussi **quatre retours terrain**, une **comparaison du PC et du serveur dédiés** sur la qualité et le temps de traitement, puis des **préconisations matérielles détaillées**. Mesurer le temps de retouche, les erreurs bloquantes et la qualité sur plusieurs profils et manuels. La sélection de 400 pages a été testée sur un document synthétique. Le traitement intégral d’un manuel réel de cette taille avec les modèles et plusieurs utilisateurs reste à mesurer. Le responsable tranche le périmètre et l’ordre des lots. [CDC PLANET](CDC/2026%2006%20PLANET%20-%20CDC%20IA%20TA.pdf)

## Recette et reprise

- La navigation a été vérifiée dans Chromium de 390 à 1 440 pixels lors de la recette de l’atelier.
- Le lot repères a passé les **204 tests backend** avec Tesseract français et le moteur de lecture, ainsi que les **28 tests client**, le lint, les contrôles de format et le build client. La migration SQLite a été vérifiée sur un profil historique avec encadrement du gras. Un scan synthétique a été adapté, validé et téléchargé en PDF final par l’API. Les PDF rendus par LibreOffice ont permis de vérifier les trois repères sur les seuls mots ciblés, avec le gras global. Les consignes de la page Michel désignent des passages par leur couleur. Le codage couleur source en PDF relève de la priorité 4.
- La généralisation de la détection et de l’association des repères reste à mesurer sur des scans réels de qualité variable et des supports qui s’étendent sur plusieurs blocs. [Recette des repères](recette-encadrement-pedagogique.md)
- Démarrer depuis `dev`, appliquer `alembic upgrade head` depuis `server/`, puis utiliser la même base et le même stockage pour l’API et le worker. Installer les dépendances du moteur de lecture avec `npm ci --prefix server/reading-engine --ignore-scripts` depuis la racine. [Démarrage local](recette-adaptations.md) · [Recette de l’éditeur](editeur-comparaison.md) · [Export et DTBook](recette-export-final-dtbook.md)
- Pour une recette représentative, vérifier les tableaux et rubriques de Baptiste dans *Le monde de Cléo*, les figures et problèmes de Florence et Éric dans *Maths en CE2*, et les blancs et repères colorés dans *Lecture Piano*. Ajouter des pages inédites pour vérifier la généralisation. [Recette des exercices](recette-exercices.md) · [Mise en page](recette-mise-en-page.md) · [Aides à la lecture](recette-aides-lecture.md)
- Les sources et références métier restent dans `data/profiles/` et les résultats de recette dans le stockage local. Les données réelles restent hors Git. Les tests versionnés utilisent des exemples synthétiques ou autorisés.
- Lire [AGENTS.md](../AGENTS.md) pour le TDD, les branches issues de `dev`, la validation et les commits par étape. Maintenir ici l’état livré, les limites, les travaux restants et les références de recette à chaque changement du progiciel.
