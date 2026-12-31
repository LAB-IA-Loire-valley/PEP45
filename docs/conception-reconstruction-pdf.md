# Reconstruction des pages de manuels

## Méthode validée

L’atelier reconstruit un Word éditable à partir du manuel brut et des paramètres du profil. L’élève doit retrouver les consignes, les figures, les légendes, les mesures et les espaces nécessaires pour répondre. Chaque règle doit fonctionner sur plusieurs manuels et profils.

La méthode choisie exploite les blocs du PDF et leurs positions. Qwen propose leurs rôles et leurs associations. Le générateur Word applique les règles du profil. Un détecteur de mise en page dédié reste une possibilité si la recette montre des zones que les sources disponibles permettent mal de délimiter.

## Premier lot

1. Construire une liste de blocs pour chaque page. Utiliser le texte et les positions de PDFium quand ils sont exploitables, et les lignes de l’OCR pour les scans. Représenter les blocs dans le même repère que l’image de la page, avec des identifiants locaux à la page. Une page peut contenir en même temps des titres, des figures et un tableau.
2. Donner à Qwen l’image et les blocs détectés pour identifier titres, consignes, figures, légendes et zones de réponse. Accepter les rôles et associations qui renvoient à des blocs connus. Les valeurs, mesures et signes viennent de la source. Une proposition invalide ou ambiguë garde le bloc et déclenche un signalement pour la relecture.
3. Rendre les titres et les consignes éditables, et placer les figures ou zones de tracé avec leur exercice. Les figures proviennent de régions délimitées de la source, avec leurs repères et légendes. Les réglages de présentation s’appliquent via le profil. Le bandeau noir est une règle de présentation à paramétrer, comme la police et la taille du titre.

Le premier lot cible la coexistence et l’ordre des blocs. La recomposition complète des tableaux, les exercices à relier et la pagination fine restent des lots distincts. L’identification d’un tableau ou d’une zone complexe doit permettre de la signaler pour relecture.

## Recette depuis l’atelier

| Manuel | Vérification |
| --- | --- |
| Florence, *Maths en CE2*, pages physiques 1 et 2 | Vérifier le numéro et le titre éditables, les deux tracés de cercles, les serpents avec leurs flèches et mesures, et le segment A–B sous sa consigne. |
| Baptiste, *Le monde de Cléo*, pages physiques 4, 9 et 20 | Vérifier l’ordre des blocs et des titres. Les tableaux et les associations de texte déjà pris en charge doivent rester utilisables. |
| Paul, *Lecture Piano* | Vérifier les blancs au milieu des mots et les zones d’écriture. Les exercices doivent rester faisables sans intervention sur les données du manuel. |
| Manuel de recette tenu à l’écart des réglages du moteur | Vérifier qu’un titre, une consigne, une figure légendée et les espaces de réponse suivent les mêmes règles sur un PDF et un profil différents. |

Pour chaque adaptation, lancer la tâche depuis l’atelier et comparer le Word téléchargé à la référence humaine après génération. Consigner séparément les éléments perdus, ceux qui changent de sens, les écarts de présentation et les retouches nécessaires. Utiliser des médias synthétiques pour les tests versionnés. Les fichiers réels et les références restent dans le corpus local.
