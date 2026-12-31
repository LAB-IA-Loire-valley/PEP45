# Widgets des profils et suivi animé

Le périmètre a été validé le 14 décembre 2026. La branche de travail est `feature/outillage-profils`.

## Essayer l’éditeur

Dans l’atelier de recette sur http://127.0.0.1:15182, ouvrir **Profils**, puis **Créer un profil**. La navigation interne déplace le formulaire sans changer de vue. L’aperçu reste visible sur grand écran. Sur mobile, il suit les réglages.

Saisir une partie du nom d’une police, parcourir les résultats avec les flèches et confirmer avec Entrée. Échap ferme les suggestions. Le bouton de liste affiche le catalogue complet sans effacer le choix. Régler la taille avec le curseur ou le champ numérique. Les réglages avancés sont visibles et les options utilisent des interrupteurs. Vérifier la réaction de l’aperçu à la taille, l’interligne, l’interlettrage, aux capitales, au gris et au bandeau des titres. Un exemple distinct illustre l’encadrement et les consignes directes.

Enregistrer, rouvrir le profil et vérifier ses valeurs. Répéter avec les réglages ponctuels d’un document, qui ne modifient pas le profil enregistré.

Le serveur fournit son catalogue Fontconfig via `/fonts`. La recette RTX contient 464 familles. Arial, Luciole et Verdana restent proposées pour les profils existants, avec une indication quand elles sont absentes du serveur. L’aperçu du navigateur dépend des polices du poste. Aucun téléchargement de police externe n’est effectué. Après une installation de polices sur le serveur, redémarrer l’API pour renouveler le catalogue.

## Essayer le suivi

Importer un PDF scanné, activer les consignes directes et lancer le traitement. Dans **Suivi**, la miniature de la page courante porte l’animation correspondant à l’étape rapportée par le worker.

- Lecture du document et extraction native.
- Lecture et structure, avec un balayage pour Surya ou l’OCR de secours.
- Analyse des images, avec un cadrage animé pour Qwen Vision.
- Adaptation des consignes, avec un curseur pour le modèle texte.
- Composition du Word et préparation de son aperçu.

Les étapes se répètent par page. Les phases rapides peuvent passer entre deux interrogations du suivi. Le parcours saute les moteurs inutiles ou désactivés et n’affiche aucun pourcentage estimé. Le PDF reste consultable par miniature avant la fin du traitement.

Les états de progression sont écrits atomiquement dans le dossier du traitement, par identifiant de tentative. L’API ne les retourne que pour une tâche en cours. Les documents déjà terminés restent téléchargeables.

## Vérifications

Les tests API couvrent le catalogue, les noms de polices étendus, l’isolation des tentatives, l’ordre des appels OCR, vision et texte, et les pages hors limites de la miniature. Les tests React couvrent la recherche au clavier, le libellé de progression, la sauvegarde et les réglages temporaires.

La recette Chromium contrôle la navigation interne, le contenu enregistré, les trois animations et une largeur de 390 pixels. La préférence système de réduction des animations laisse les libellés et les repères statiques visibles. Les captures et documents synthétiques restent hors Git.

Résultats du contrôle final, 152 tests serveur et 17 tests client réussis, formatage et lint réussis, compilation TypeScript et Vite réussie. La recette réelle dans Chromium a créé un profil DejaVu Sans 22 points, envoyé un PDF scanné, observé les étapes lecture, vision et aperçu, puis téléchargé le Word avec une réponse HTTP 200. La reformulation, plus rapide, n’a pas été capturée par l’interrogation périodique de ce cas. Son ordre d’appel est couvert par le test du worker et son animation par la recette navigateur avec des états simulés.
