# Implémentation de la reconstruction par exercice

Le périmètre validé est décrit dans [l'étude A6000](etude-qualite-a6000.md). L'application locale conserve le texte natif et la géométrie des zones dans le dossier du traitement. Le worker Python compose le DOCX et l'interface React permet la correction. La [recette sur la RTX](recette-exercices.md) précise les résultats et les limites de cette première version. Les commits nécessitent une validation distincte.

## Vérifications par lot

Pour chaque lot, exécuter le test indiqué avant et après le changement. Les fichiers de recette et les documents restent hors Git.

- [x] 1. Tester deux colonnes dans `server/tests/test_exercises.py`. Dans `adapters/pdf/ocr.py`, interroger Surya pour les pages natives complexes. Conserver la voie rapide et la reprise en cas de panne.
- [x] 2. Tester un ordre inversé et des nombres discordants. Dans `adapters/exercises/structure.py`, affecter chaque fragment PDF à un bloc, regrouper les problèmes numérotés et leurs illustrations.
- [x] 3. Tester la restitution des cases, des légendes et des traits de réponse dans les mêmes tests. Lire les chemins dans `adapters/pdf/pdf_native.py` et les listes dans `adapters/ai/surya_reader.py`.
- [x] 4. Tester une erreur de décompte dans `test_exercises.py`. Vérifier les zones avec Qwen sans écraser les données natives.
- [x] 5. Contrôler le maintien des exercices et la pagination dans le DOCX de `adapters/word/formatter.py`.
- [x] 6. Tester la détection des coupures et la persistance des alertes dans `test_job_api.py`. Contrôler le rendu quand LibreOffice est disponible.
- [x] 7. Tester édition, concurrence et validation dans `test_job_api.py` et `client/tests/workspace.test.tsx`. Brancher la comparaison et la sauvegarde dans Suivi.

## Recette

Exécuter pytest, Ruff, Vitest, ESLint, Prettier et le build client. Vérifier les fichiers via API et worker sur la RTX. Contrôler les consignes, les figures, les unités, les champs de réponse et les écarts de police dans plusieurs manuels.
