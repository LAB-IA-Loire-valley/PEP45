# Premier parcours web

Le premier écran couvre l’issue #33. Il utilise React, TypeScript et Vite et réutilise le backend FastAPI local.

1. Un client typé transmet les demandes au backend via le proxy Vite.
2. Un seul écran permet de choisir un profil, importer un document, choisir les pages d’un PDF et suivre un traitement jusqu’au téléchargement Word.
3. La recette vérifie le parcours et les états d’erreur. La CI contrôle le client.

## Essayer l’interface

1. Démarrer l’API **sur le port 8000** et le worker en suivant la [recette OCR](recette-ocr.md). Le worker est nécessaire aussi pour les DOCX et PDF textuels.
2. Dans un autre terminal, depuis la racine du dépôt, utiliser Node.js 22.13 ou plus récent :

   ```sh
   cd client
   npm ci
   npm run dev
   ```

3. Ouvrir `http://127.0.0.1:5173`. Choisir un profil existant et déposer un fichier. Le [cas de recette OCR](recette-ocr.md) fournit un PDF hybride synthétique ainsi qu’un exemple pour créer un profil si la base est vide.
4. Pour un PDF, vérifier l’aperçu si nécessaire, puis saisir les pages à traiter ou laisser le champ vide. Lancer l’adaptation et attendre « Word prêt à télécharger ».
5. Télécharger le Word et relire le résultat. Un rechargement dans le même onglet reprend le suivi de la dernière tâche.

Le parcours local couvre une adaptation à la fois dans un onglet. La création et l’édition des profils restent accessibles par l’API. Les comptes et la gestion des droits ne sont pas encore implémentés. Utiliser uniquement des documents synthétiques pour la recette.

Un profil possède un `name` et peut indiquer son auteur via `author`. Par exemple, ajouter `"author": "Camille Dupont"` au JSON de création du profil. L’auteur distingue les profils dans la liste et s’affiche sous le sélecteur. Les profils existants gardent leur nom et affichent « Auteur non renseigné » si le champ est absent.

## Vérifier le client

Depuis `client/`, exécuter `npm run format:check`, `npm run lint`, `npm test` et `npm run build`. GitHub Actions relance ces vérifications sur les changements du client.
