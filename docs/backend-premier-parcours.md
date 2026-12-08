# Premier parcours backend

1. Démarrer l’API FastAPI, vérifier `GET /health` et exécuter formatage, lint et tests en CI.
2. Créer un profil persistant et vérifier le CRUD, les valeurs invalides et le cas d’un profil absent.
3. Envoyer un DOCX et l’identifiant du profil. Vérifier la lisibilité et la conservation du contenu avant de renvoyer le Word adapté.

Le CRUD prépare PostgreSQL et peut être testé sur SQLite. La transformation travaille directement sur le DOCX afin de conserver sa structure. Elle couvre le texte courant, y compris les tableaux et les en-têtes et pieds de page. Les réglages de ce premier lot sont la police, la taille, le passage en gras et l’interligne.

## Démarrer en local

Avec uv installé, depuis la racine du dépôt :

```sh
cd server
uv sync --locked --python 3.12
uv run --locked alembic upgrade head
uv run --locked uvicorn src.api.main:app --host 127.0.0.1
```

Ouvrir `http://127.0.0.1:8000/docs` pour essayer l’API. En développement, la base est le fichier local `server/pep.sqlite3`. Pour utiliser PostgreSQL, définir `PEP45_DATABASE_URL` avec une URL `postgresql+psycopg://…` avant la migration et le démarrage.

## Essayer le parcours

1. Envoyer un `POST /profiles` avec un profil synthétique :

   ```json
   {"name":"Lecture agrandie","font":"Luciole","font_size":22,"bold":true,"line_spacing":1.5}
   ```

2. Copier l’identifiant du profil. Envoyer un `POST /adaptations/docx` avec les champs de formulaire `profile_id` et `document`. La réponse contient le fichier Word adapté.
3. Vérifier le texte, les repères et les zones de réponse dans un traitement de texte disposant de la police demandée.

## Limites du prototype

Utiliser des documents synthétiques en local. L’API n’intègre pas encore de comptes ni de droits d’accès. L’adaptation est synchrone et limitée au DOCX de 10 Mio. Le gras désactivé conserve le gras source. Si le gras global est activé, vérifier manuellement les consignes qui désignent une mise en évidence d’origine. La reconstruction de ces repères relève des tickets #24 et #27.

## Vérifier les changements

Depuis `server/` :

```sh
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked pytest
```

La CI exécute les tests avec SQLite et avec une base PostgreSQL temporaire. Pour tester PostgreSQL en local, définir `PEP45_TEST_DATABASE_URL` sur une base consacrée aux tests.
