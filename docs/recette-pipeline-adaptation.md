# Recette de la chaîne complète sur la RTX

Les résultats ci-dessous décrivent la version antérieure à la [reconstruction par exercice](recette-exercices.md).

La chaîne est disponible sur l’atelier de recette à `http://127.0.0.1:15182`. Le tunnel se lance avec cette commande si nécessaire.

```sh
ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215
```

1. Dans **Profils**, créer ou modifier un profil. Dans **Repères de l’exercice**, cocher **Rendre les consignes plus directes** pour activer la reformulation des consignes. L’option peut aussi être appliquée à un seul document. Le contrôle des espaces ambigus est indépendant de cette option.
2. Dans **Adapter**, importer un PDF et choisir le profil. Saisir les pages physiques ou laisser le champ vide pour traiter le fichier entier.
3. Dans **Suivi**, télécharger le Word et examiner les pages signalées à relire.

## Étapes vérifiables

1. PDFium lit les éléments natifs, dont les tracés vectoriels que le moteur sait délimiter. Surya reconnaît les pages sans texte visible exploitable et les régions raster des pages mixtes. Tesseract est le secours de l’OCR.
2. Qwen4 Vision reçoit l’image de la page et la liste des blocs connus. Il propose des rôles, des liens et des positions pour les régions utiles qui manquent. Un second appel vérifie les extraits retenus et un nombre limité de blocs existants. Un extrait confirmé est recadré dans la page source. Les cas qui déplaceraient un élément à travers une autre consigne ou masqueraient une consigne connue sont écartés.
3. Qwen Texte peut départager les espaces ambigus entre PDFium et Surya. Il traite uniquement les positions proposées par le moteur. Avec le réglage de profil activé, un appel distinct porte sur les consignes identifiées. Une reformulation est appliquée si elle conserve la signature de la consigne, dont l’action, les mots porteurs de sens, les nombres, les signes et les blancs. Une proposition rejetée laisse la phrase d’origine et peut signaler la page pour relecture. Les phrases déjà directes peuvent rester telles quelles.
4. Le code compose le Word. Les tableaux structurés restent éditables. Les figures et les formules graphiques sont reprises par des extraits de la source. Une formule insérée comme extrait reste une image dans Word.

## Cas de recette

| Source | Pages | Contrôle |
| --- | --- | --- |
| PDF synthétique `pipeline-synthetique.pdf` | `1-2` | La page native porte une consigne et un triangle vectoriel. La seconde page combine un titre natif et des consignes dans une image. Avec le profil de test, vérifier « Calcule 12 + 3 : ___. » et « Entoure les 2 cercles. ». |
| Florence, *Maths en CE2* | `1-2` | Vérifier le titre noir `30. CERCLES`, les deux serpents et leurs mesures, puis les six divisions. |
| Baptiste, *Le monde de Cléo* | `4,20` | Vérifier les quatre tableaux éditables et le titre complet de la leçon 31. |
| Michel, *Les nouveaux outils pour le français CM2* | `1` | Vérifier l’en-tête natif, le texte du fac-similé et son illustration. |

Le worker utilise le Qwen4 installé sur le serveur pour la vision et la reformulation. `PEP45_TEXT_MODEL` permet de définir un modèle local distinct si nécessaire. Sur la recette, les appels partagent une fenêtre de contexte pour garder le même modèle chargé. Les journaux du worker indiquent le parcours d’extraction, le nombre de régions contrôlées ou ajoutées et le nombre de consignes reformulées.

## Résultats sur la RTX

| Cas | Durée observée | Résultat dans le Word | Pages à relire |
| --- | ---: | --- | --- |
| Synthétique | 21,1 s | Triangle retrouvé par Qwen4 Vision et deux consignes reformulées, dont une lue par Surya. | Aucune |
| Florence | 15,1 s | Bandeau noir, deux serpents et leurs mesures sous la consigne, six divisions. | 1 et 2 |
| Baptiste | 18,1 s | Deux pages lues par Surya, quatre tableaux éditables et titre complet de la leçon 31. | Aucune |
| Michel | 12,1 s | En-tête PDF natif, texte lu par Surya et illustration. | 1 |

Ces durées correspondent aux extraits ci-dessus, avec deux pages au maximum par tâche.
