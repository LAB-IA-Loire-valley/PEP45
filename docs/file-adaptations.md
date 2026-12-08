# File d’adaptations DOCX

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

- Envoyer un `POST /adaptations/jobs` avec les champs `profile_id` et `document`. La réponse `202` donne l’adresse de suivi dans l’en-tête `Location`.
- Consulter cette adresse pour connaître l’état (`queued`, `running`, `succeeded`, `failed`).
- Télécharger le DOCX via `result_url` lorsque l’état vaut `succeeded`.

Les paramètres sont ceux enregistrés au dépôt de la tâche. Si le worker s’arrête en cours de traitement, la réservation expire après cinq minutes. Une tâche interrompue trois fois est signalée en échec. La conservation et la purge des fichiers seront définies avec les règles d’exploitation.
