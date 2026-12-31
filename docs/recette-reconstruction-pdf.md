# Essayer la reconstruction PDF sur la RTX

L’atelier de recette utilise une base et un stockage dédiés. Il appelle Qwen4 quantifié sur le serveur RTX. Ouvrir `http://127.0.0.1:15182` avec le tunnel de recette actif. Si le tunnel a été fermé, le rouvrir dans un terminal.

```sh
ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215
```

Dans **Adapter**, importer le PDF brut indiqué, choisir le profil de recette et saisir les pages physiques. Lancer l’adaptation puis télécharger le Word dans **Suivi**. Si la tâche indique des pages à vérifier, les numéros renvoient au fichier PDF importé.

| Manuel et profil de recette | Pages à saisir | Vérification |
| --- | --- | --- |
| *Maths en CE2*, pages imprimées 122 à 133, Florence | `1-2` | Vérifier le bandeau noir éditable `30. CERCLES`, les figures sous leurs consignes et les deux mesures des serpents. Le bandeau se règle dans **Typographie avancée**. |
| *Le monde de Cléo*, Baptiste | `4,9,20` | Vérifier les deux tableaux éditables de la page 15, l’ordre des rubriques de la page 20 et les conjugaisons de la page 31. |
| *Lecture Piano*, Paul | `1` | Vérifier les fragments de mots et les pointillés à compléter sous les consignes. Vérifier également les polices et espaces dont la reproduction demande une retouche. |
| *Pilotis*, Lucie | `1` | Vérifier les dessins récupérés et leur relation avec les consignes. Examiner la disposition des éléments à relier dans le Word. |

Comparer le Word téléchargé à l’adaptation humaine lorsque le corpus en fournit une. Les figures et certains exercices graphiques sont insérés comme régions d’image. Le texte des titres et des consignes reste éditable. Le format paysage de Lucie et la recomposition des exercices à relier restent des points de recette distincts.

## Résultats du 11 décembre 2026

- Florence, deux pages en 45 secondes. Un bandeau noir centré et éditable, cinq figures et les deux mesures des serpents sous leur consigne.
- Baptiste, trois pages en 78 secondes. Trois titres numérotés et deux tableaux Word éditables.
- Paul, une page en 33 secondes. Quatre zones pointillées sous leurs consignes. La page est signalée à relire. Le titre en cursive et les réglures d’écriture demandent encore une reprise.
- Lucie, une page en 39 secondes. Six illustrations récupérées. La page est signalée à relire pour la disposition de l’exercice à relier.
