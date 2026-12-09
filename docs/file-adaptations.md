# File d’adaptations de documents

L’issue #21 comporte trois étapes :

1. Persister les tâches et la copie des réglages. Une réservation identifiée expire et permet à un worker de reprendre une tâche interrompue.
2. Stocker les fichiers localement et exécuter l’adaptation dans un processus Python distinct. Chaque tentative écrit un résultat distinct et seul le worker qui possède encore la réservation peut le publier.
3. Exposer le dépôt HTTP, le suivi et le téléchargement. Valider le parcours sur SQLite et PostgreSQL.

L’API et le worker partagent la base et le répertoire de stockage. Le premier parcours est destiné aux essais locaux avec des documents synthétiques, en attendant les comptes et les droits d’accès.

## Lancer le processus de traitement

Lancer l’API comme indiqué dans le [guide du backend](backend-premier-parcours.md), après `alembic upgrade head`. Dans un deuxième terminal, depuis `server/` :

```sh
uv run --locked python -m src.worker.main
```

Le worker et l’API utilisent la même variable `PEP45_DATABASE_URL` et le même `PEP45_STORAGE_DIR`. Sans configuration, ils utilisent SQLite et `storage/` à la racine du dépôt. Démarrer un seul worker pour le prototype.

## Suivre une adaptation

- Envoyer un `POST /adaptations/jobs` avec les champs `profile_id` et `document` (DOCX ou PDF textuel simple). La réponse `202` donne l’adresse de suivi dans l’en-tête `Location`.
- Consulter cette adresse pour connaître l’état (`queued`, `running`, `succeeded`, `failed`).
- Télécharger le DOCX via `result_url` lorsque l’état vaut `succeeded`.

Le champ facultatif `isbn_ean` associe une référence bibliographique au PDF ou au DOCX. La référence est normalisée, validée par son chiffre de contrôle et renvoyée avec l’état de la tâche. Aucune recherche dans un catalogue n’est effectuée.

Le champ de formulaire facultatif `profile_overrides` accepte un objet JSON avec les réglages ponctuels (`font`, `font_size`, `line_spacing`, `bold`), par exemple `{"font_size":24,"bold":false}`. Les autres valeurs viennent du profil enregistré. Le worker utilise la copie effective enregistrée dans la tâche. Avec `bold:false`, il ne force pas le gras dans tout le document, et le gras du DOCX source est conservé.

Les paramètres sont ceux enregistrés au dépôt de la tâche. Si le worker s’arrête en cours de traitement, la réservation expire après cinq minutes. Une tâche interrompue trois fois est signalée en échec. La conservation et la purge des fichiers seront définies avec les règles d’exploitation.

## PDF textuel

Le parcours PDF produit un Word éditable à partir du texte extractible. Le fichier est limité à 10 Mio, et jusqu’à 30 pages peuvent être traitées par demande. Le champ facultatif `pages` de `POST /adaptations/jobs` accepte une sélection comme `2,5-7` en numérotation physique à partir de 1. Les pages sont traitées dans l’ordre du PDF, sans doublons. Une page choisie hors du document est signalée par le worker.

Pour prévisualiser le texte, envoyer le PDF et le numéro facultatif `page` à `POST /adaptations/jobs/pdf-preview`. La réponse indique le nombre de pages, un extrait du texte de la page ou une limite détectée. L’aperçu ne crée pas de tâche.

Quand une page sélectionnée contient une image détectée, le worker peut utiliser l’OCR local et signaler les mots incertains dans le Word. Suivre la [recette OCR](recette-ocr.md) pour l’installation et la validation. Vérifier la mise en page et l’ordre de lecture avant utilisation. Les PDF chiffrés et les éléments graphiques vectoriels non pris en charge restent signalés. La conversion ne reconstruit pas les colonnes, tableaux, formules ou styles source.
