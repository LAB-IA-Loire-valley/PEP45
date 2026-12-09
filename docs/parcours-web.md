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

3. Ouvrir `http://127.0.0.1:5173`. Choisir un profil existant ou cliquer sur **Créer un profil**. Le [cas de recette OCR](recette-ocr.md) fournit un PDF hybride synthétique à déposer.
4. Pour un PDF, vérifier l’aperçu si nécessaire, puis saisir les pages à traiter ou laisser le champ vide. Lancer l’adaptation et attendre « Word prêt à télécharger ».
5. Télécharger le Word et relire le résultat. Un rechargement dans le même onglet reprend le suivi de la dernière tâche.

Le parcours local couvre une adaptation à la fois par onglet. Le prototype fonctionne sans comptes ni gestion des droits. Utiliser des documents synthétiques pour la recette locale.

## Profils

**Créer un profil** permet de saisir son nom, son auteur facultatif, la police, la taille, l’interligne et le gras. Le profil est sélectionné après enregistrement. **Modifier le profil** enregistre les changements dans le profil partagé. Les tâches déjà déposées gardent la copie des réglages utilisée au lancement.

Pour un essai ponctuel, sélectionne un profil à 22 points, clique sur **Ajuster pour ce document** et passe à 24 points. Télécharge le Word et vérifie que le texte est en 24 points. Après **Nouvelle adaptation**, le profil affiche de nouveau 22 points. Avant de lancer le traitement, **Revenir au profil enregistré** annule les réglages ponctuels.

L’éditeur expose les réglages réellement appliqués. La mise en page, les couleurs de repérage, les aides à la lecture, les changements de consigne et la reconstruction des tableaux ou figures seront ajoutés aux profils au fur et à mesure que le moteur sait les appliquer.

## Vérifier le client

Depuis `client/`, exécuter `npm run format:check`, `npm run lint`, `npm test` et `npm run build`. GitHub Actions relance ces vérifications sur les changements du client.
