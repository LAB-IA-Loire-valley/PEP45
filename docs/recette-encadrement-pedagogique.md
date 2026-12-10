# Encadrer le gras d’un exercice

Ce premier cas reprend l’exemple de Michel associé aux issues #24 et #27. Le profil cible une consigne du type « Recopie les mots en gras » suivie directement d’un paragraphe Word contenant un mélange de mots en gras et en texte ordinaire.

## Essayer depuis l’atelier

1. Depuis `server/`, exécuter `uv run --locked alembic upgrade head`, puis redémarrer l’API et le worker. Ouvrir l’atelier en suivant le [parcours web](parcours-web.md).
2. Créer un profil ou l’ajuster pour une adaptation. Cocher **Encadrer les mots en gras d’origine** et **Mettre en gras**.
3. Déposer le fichier de recette local `storage/recette-web/encadrement-pedagogique.docx` s’il a été préparé. Pour le recréer dans Word, saisir « Recopie les mots en gras. » dans un premier paragraphe, puis « Le chat et le chien dorment. » dans le paragraphe suivant. Mettre uniquement **chat** et **chien** en gras à la source.
4. Lancer l’adaptation et ouvrir le Word téléchargé. Vérifier que la consigne dit « Recopie les mots encadrés. », que tout le texte est en gras et que seuls **chat** et **chien** sont encadrés.
5. Pour vérifier le contrôle de relecture, adapter un DOCX dont le paragraphe de support est entièrement en gras. La consigne conserve « mots en gras » et Word affiche un commentaire PEP45 demandant une vérification.

Le moteur retrouve le gras directement appliqué aux mots et le gras des styles de caractères. La première règle couvre les consignes reconnues qui disent « mots en gras » ou « mots écrits en gras » avec le texte ciblé dans le paragraphe Word suivant. Les références pour lesquelles le moteur ne peut pas identifier les mots restent à relire dans les commentaires Word. Cela inclut les références trouvées après reconstruction d’un PDF, où le gras source ne remonte pas dans le texte extrait.
