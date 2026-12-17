# Premier parcours web

Consulter la [recette des adaptations](recette-adaptations.md) pour le démarrage de `dev` et les vérifications par fonctionnalité.

Le premier écran couvre l’issue #33. Il utilise React, TypeScript et Vite et réutilise le backend FastAPI local.

Le logo de l’atelier est servi par l’application. Le fichier provient de [l’en-tête du site officiel des PEP Loiret](https://www.peploiret.fr/wp-content/themes/pep45/images/logo.png).

1. Un client typé transmet les demandes au backend via le proxy Vite.
2. **Adapter** réunit le document et son profil. **Profils** permet de rechercher un profil par nom ou auteur, le modifier ou le sélectionner pour le document en préparation. **Suivi** présente les traitements lancés dans l’onglet et leurs téléchargements.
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
4. Pour un PDF, vérifier l’aperçu si nécessaire, puis saisir les pages à traiter ou laisser le champ vide. Lancer l’adaptation. Dès que la tâche est acceptée, il est possible de préparer ou d’envoyer un autre document.
5. Ouvrir **Suivi**. Quand le fichier est prêt, cliquer sur **Télécharger le Word**. Un rechargement dans le même onglet reprend le suivi des adaptations lancées dans celui-ci.

Chaque adaptation garde une copie du profil utilisé au lancement. Les réglages du document en préparation restent disponibles lorsqu’on passe d’une vue à une autre. Le suivi de l’onglet conserve les identifiants, les noms de fichier et les libellés de profil. Le prototype fonctionne sans comptes ni gestion des droits. Utiliser des documents synthétiques pour la recette locale.

## Profils

**Créer un profil** permet de saisir son nom, son auteur facultatif, la police, la taille, l’interligne et le gras. Le profil est sélectionné après enregistrement. **Modifier le profil** enregistre les changements dans le profil partagé. Les tâches déjà déposées gardent la copie des réglages utilisée au lancement.

Dans **Identité du profil**, indique un nom et, si besoin, un auteur. Dans **Lisibilité**, modifie la police, la taille, l’interligne ou le gras et vérifie directement l’effet sur l’exemple. Une fois le profil enregistré, ouvre **Modifier le profil** pour vérifier ses valeurs. **Ajuster pour ce document** réutilise la section Lisibilité et son aperçu pour la tâche en cours.

Pour un essai ponctuel, sélectionne un profil à 22 points, clique sur **Ajuster pour ce document** et passe à 24 points. Télécharge le Word et vérifie que le texte est en 24 points. Après **Nouvelle adaptation**, le profil affiche de nouveau 22 points. Avant de lancer le traitement, **Revenir au profil enregistré** annule les réglages ponctuels.

L’éditeur expose les réglages réellement appliqués. La mise en page, les couleurs de repérage, les aides à la lecture et la reconstruction des tableaux ou figures seront ajoutées aux profils au fur et à mesure que le moteur sait les appliquer.

Dans **Repères de l’exercice**, les réglages **Gras d’origine** et **Soulignement d’origine** permettent de conserver le repère, d’encadrer, de souligner ou de surligner en noir. L’adaptation ajuste la consigne quand elle retrouve les mots ciblés. Suivre la [recette des repères pédagogiques](recette-encadrement-pedagogique.md).

## Essayer la typographie avancée

1. Exécuter `uv run --locked alembic upgrade head` depuis `server/`, puis redémarrer l’API et le worker.
2. Créer un profil ou l’ajuster pour un document. Ouvrir **Typographie avancée**, choisir **+2 pt** et cocher **Afficher en capitales**, **Texte en nuances de gris** et **Conserver l’écriture script**.
3. Déposer `storage/recette-web/typographie-avancee.docx` s’il a été préparé localement, ou créer un DOCX avec une phrase en minuscules et en couleur et une seconde phrase en *Cursive standard*. Sous Word, vérifier que la première phrase apparaît en capitales et en gris, avec un espacement étendu de 2 points. La seconde garde sa police, sa casse et son espacement d’origine. Pour vérifier visuellement la police, elle doit être installée sur le poste qui ouvre le document.
4. Pour vérifier un ajustement ponctuel, choisir **0 pt** et relancer une adaptation. **Revenir au profil enregistré** rétablit ensuite ses valeurs.

Le cahier des charges donne une plage de 0 à 5. Le prototype l’interprète en points d’espacement Word. **0 pt** force l’espacement standard et **Conserver l’espacement d’origine** reprend celui du document. Les capitales changent l’affichage du texte Word et sa casse reste éditable. Le gris s’applique aux couleurs de police du Word. Les images et surlignages gardent leurs couleurs, y compris les alertes OCR. Lors d’un import PDF, la reconstruction fournit du texte éditable auquel on peut appliquer les capitales et l’interlettrage. La conservation du script et la conversion des couleurs d’origine s’appuient sur les styles d’un DOCX.

## Vérifier le client

Depuis `client/`, exécuter `npm run format:check`, `npm run lint`, `npm test` et `npm run build`. GitHub Actions relance ces vérifications sur les changements du client.
