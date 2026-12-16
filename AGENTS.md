# PEP45 — Consignes de développement

## Contexte

- PEP45 est un logiciel qui aide les transcripteurs de PLANET à adapter des manuels et d’autres supports aux besoins de chaque bénéficiaire.
- Le transcripteur importe un document, choisit ou crée un profil d’adaptation, puis relit, corrige et valide le résultat avant de l’exporter.
- Un profil enregistre des paramètres réutilisables dans une base de données. Le logiciel permet de créer, consulter, modifier et supprimer ces profils.
- Le prototype doit démontrer un éventail large de fonctionnalités sur des cas réels. Les retours des transcripteurs orientent les évolutions après la démonstration.
- L’interface doit être simple, fluide et ergonomique. Rendre visibles la progression, les erreurs et les passages qui demandent une relecture.
- PLANET achètera un PC ou un serveur dédié. Prévoir un déploiement local et un usage simultané par une petite équipe, de l’ordre d’une dizaine de personnes. La capacité exacte reste à valider.

## Qui décide

- Le responsable du projet tranche. L’agent analyse, propose et implémente les choix validés.
- Avant d’engager un choix de périmètre, d’UX, de structure des données, d’architecture, d’outils, de modèle IA ou de déploiement, présenter la recommandation et les compromis utiles, puis attendre la décision du responsable.
- Les détails d’exécution suivent les conventions et décisions déjà validées. Remonter tout écart qui changerait le résultat attendu ou un choix approuvé.

## Architecture et qualité du code

- Séparer l’interface, la logique métier, la persistance, le traitement des documents et les exports. Isoler les intégrations IA derrière des interfaces claires.
- Appliquer les règles explicites des profils par code. Réserver l’IA aux tâches qui demandent d’interpréter un document et rendre ses propositions relisibles et corrigibles.
- Préférer des outils modernes et maintenus, compatibles avec un déploiement local et faciles à tester. Justifier les dépendances structurantes et soumettre leur choix au responsable.
- Exécuter les traitements longs en arrière-plan pour garder l’interface réactive. Isoler les fichiers, tâches et résultats de chaque utilisateur.
- Garder les documents et données des bénéficiaires sous le contrôle de PLANET. Utiliser des exemples synthétiques ou autorisés dans Git et la CI.

## TDD et CI/CD

- Pour chaque fonctionnalité ou correction, écrire d’abord un test qui échoue pour la raison attendue, implémenter le minimum pour le faire passer, puis améliorer le code en gardant les tests au vert.
- Tester les règles métier en isolation, les intégrations aux frontières et les parcours critiques de bout en bout.
- En CI, vérifier les branches et les demandes de fusion avec des commandes reproductibles : formatage, lint, analyse statique selon la stack, tests et build.
- En CD, automatiser la fabrication de livrables versionnés et leur déploiement selon la procédure validée. Un déploiement chez PLANET requiert la validation du responsable.

## Git et validation

- `main` contient les versions stables. `dev` est la branche d’intégration. Créer les branches de travail depuis `dev` : `feature/<nom>`, `fix/<nom>`, `chore/<nom>` ou `docs/<nom>`.
- Ouvrir les demandes de fusion des branches de travail vers `dev`. Intégrer `dev` dans `main` pour une version validée, après réussite de la CI.
- Écrire des commits ciblés au format Conventional Commits : `feat: ...`, `fix: ...`, `chore: ...`, `docs: ...`, `test: ...` ou `ci: ...`.
- Découper chaque issue en étapes vérifiables. Regrouper le code et les tests d’une seule étape par commit, citer l’issue et l’étape dans le message et signaler l’avancement dans l’issue.
- Avant tout commit ou push, présenter un compte rendu court : ce qui a changé, les vérifications et leurs résultats, et les limites éventuelles. Attendre la validation explicite du responsable sur ces changements.
- Après validation, l’agent effectue lui-même le commit et le push des changements approuvés sur la branche prévue. Toute fusion requiert l’accord du responsable.

## Documentation

- Lire [docs/context.md](docs/context.md) au début de chaque intervention sur le progiciel. Il indique l’état livré, les limites et les travaux restants.
- Mettre à jour `docs/context.md` à chaque changement du progiciel dans le même lot que le code. Y consigner les fonctionnalités touchées, les décisions validées, les vérifications, les limites et la suite qui a changé. Indiquer si le changement est en recette ou déjà intégré à `dev`.

- Placer toute documentation supplémentaire dans `docs/`. Y consigner les décisions validées et les procédures qui doivent rester consultables.
- Utiliser `docs/CDC/` comme source du besoin métier et `data/profiles/` comme corpus d’exemples local. Soumettre les écarts entre les deux au responsable.
