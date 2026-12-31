# Qualité de reconstruction sur RTX A6000

Étude du 14 décembre 2026. La première étape a été validée pour implémentation. Voir la [recette par exercice](recette-exercices.md) pour le périmètre réalisé. Le transcripteur garde la validation finale de chaque adaptation. L'objectif est de réduire les réparations d'exercices et le temps de relecture.

## Essai sur le corpus

La RTX A6000 du serveur expose 49 140 Mio. Les essais ont utilisé les services locaux existants, Surya 2.5 sous llama.cpp et le modèle Ollama local identifié par `qwen4:35b-a3b-q4_K_M`, en mode vision sans raisonnement explicite, contexte de 8 192 jetons, température zéro. Le tag identifie la configuration essayée. L'empreinte Ollama commence par `2590105c1e3f`. Tous les documents et toutes les inférences sont restés sur l'infrastructure locale.

Les onze pages physiques comprennent *Maths en CE2* 1, 3, 4, 8, 10, 11 et 12 pour Florence et 2 pour Éric, *Pilotis* 1, *Lecture Piano* 1 et *Le monde de Cléo* 4. La dernière est scannée. Le test détaillé des énoncés concerne les pages imprimées 125, 129 et 133 du même manuel. Plusieurs pages avaient déjà servi au diagnostic.

### Continuité des problèmes

On cherche chacun des 16 énoncés de référence, de la première phrase à la dernière question ou demande de justification, en un seul passage. On ignore les lignes de réponse, les différences de casse, d'apostrophe, les espaces répétés et ceux devant la ponctuation. On conserve les mots, les accents et les nombres. Le numéro, l'image, le formatage et la pagination sont contrôlés séparément. La référence intervient uniquement pour la comparaison.

| Variante | Énoncés retrouvés d'un seul tenant |
| --- | ---: |
| Word actuel fourni par le responsable | 2/16 |
| Texte des blocs Surya en page entière | 15/16 |
| Objets texte PDFium regroupés dans les zones Surya, triés par numéro d'exercice | 16/16 |

Le test exporte un Word de contrôle à partir du PDF brut. Pour chaque bloc, il sélectionne les objets PDF par leur centre, regroupe les lignes à l'intérieur du bloc et utilise les espaces proposés par Surya lorsque les caractères concordent. Les problèmes sont repérés par leur en-tête et leur question. Le script exploite les classes de blocs, les formes vectorielles et l'ordre local pour rattacher dessins, cases et blancs. Il reconstruit cinq cases et le cercle légendé de la page 124, puis les quatre situations avec un blanc avant cL de la page 132. Le Word utilise Verdana gras 16 points, une unité par page demandée et une ligne de réponse standard pour les problèmes. Il couvre des extraits choisis et trois familles d'exercices. Le logiciel de production doit piloter le rendu par le profil.

Limites observées dans les 16 illustrations du Word de contrôle, dont certaines conservent une bordure, une partie de grille ou un morceau d'icône. Un contrôle Qwen par image en signale quatre, dont la grille derrière le lecteur et le bord près du panier. Ces alertes demandent une vérification humaine. La pagination réelle dans Word, la fidélité de toutes les illustrations et le temps de retouche des transcripteurs restent à mesurer.

### Rôle de la vision

La passe Qwen sur les pages entières utilise des images JPEG de 1 600 pixels au bord long, un schéma JSON à champs nommés et un budget de 1 300 jetons de sortie. Elle retrouve les quatre situations de contenance, mais compte zéro blanc dans chacune, ainsi que zéro sur les quatre lignes de *Lecture Piano*. Sur la page de Cléo, la réponse est coupée à la limite de jetons. Un autre prompt à tableaux positionnels donne des résultats variables et des valeurs mal placées.

Le second essai interroge le même modèle sur dix extraits PNG issus des zones Surya, avec une demande réduite au comptage et à la classification. Les deux essais changent à la fois le cadrage et la question posée. Les quantités visées sont vérifiées dans les originaux.

| Cible | Comptage sur les extraits |
| --- | --- |
| Florence, page 124 | 5 cases sur 5 |
| Florence, page 132 | 1 blanc par situation, soit 4 sur 4 |
| Paul, *Lecture Piano*, exercices 2 à 5 | 4, 4, 3 et 3 blancs, soit 14 sur 14 |
| Lucie, *Pilotis*, exercice 1 | 5 dessins sur 5 |

Huit extraits sur dix sont classés « autre » avec la consigne hors cadre. Le classement demande donc le contexte de la consigne. Les nombres seuls ne garantissent ni la bonne position, ni l'absence de doublons. Sur *Lecture Piano*, les 14 traits sont également repérables en dédoublonnant les tracés PDF. Sur *Pilotis*, les bordures des cadres produisent de faux candidats si on applique cette règle sans tenir compte de la tâche.

Les médianes observées sont de 4,25 s pour Surya en page entière à 2 100 pixels, 5,58 s pour l'appel Qwen de structure à champs nommés et environ 1 s pour un contrôle ciblé. La carte affiche environ 24,6 Gio utilisés après les appels Qwen, avec les deux services chargés. Mesures ponctuelles sur une file d'essai, hors génération Word. Un essai complet de 400 pages avec plusieurs utilisateurs reste nécessaire pour dimensionner le débit.

## Architecture proposée

1. **Lire les sources en parallèle logique.** PDFium conserve les caractères natifs, les styles disponibles, les positions, les images et les tracés. Surya fournit les blocs visuels sur les pages complexes, y compris les pages natives. Sur un scan, Surya fournit aussi le texte. Une zone mixte reçoit une reconnaissance locale. Le choix du parcours tient compte des colonnes, des tracés et de la qualité du texte embarqué.
2. **Former un exercice avant de trier ses lignes.** Regrouper les objets par zone, numéro, colonne locale et alignement. Garder les identifiants source, les coordonnées, le rôle et la confiance de chaque élément. Associer énoncé, question, liste de choix, figure, légende et réponse. Un exercice à relier garde ses deux listes distinctes dans l'ordre initial. Recenser les éléments sans propriétaire, les doublons et les collisions.
3. **Vérifier les ambiguïtés.** Donner à Qwen la consigne et les identifiants de blocs candidats pour choisir les associations. Lui montrer séparément la zone à vérifier en résolution suffisante pour compter cases, dessins et traits. Comparer au PDF et aux blocs Surya. Conserver les tracés source des figures de géométrie, les graduations et les données des tableaux. Les descriptions générées restent hors du contenu élève. Limiter les tentatives et signaler les désaccords.
4. **Appliquer le profil par type d'exercice.** Composer des paragraphes, cases imprimables, zones de tracé, vignettes et tableaux éditables. Conserver les dimensions physiques quand la consigne impose une mesure. Appliquer le gris uniquement s'il préserve les distinctions utiles. Réserver le modèle texte aux changements de consigne autorisés et vérifier les valeurs, unités, négations et blancs.
5. **Contrôler le rendu.** Rendre le DOCX localement avec les polices cibles et comparer les pages au plan des exercices. Détecter un dessin isolé, une consigne coupée, une superposition ou un manque d'espace. Fournir au transcripteur la vue source, la vue adaptée et le motif de chaque alerte avec correction locale et régénération de l'exercice.
6. **Exécuter hors ligne.** Conserver les poids, versions et polices sur le serveur. Garder une file GPU partagée avec reprise par page et équité entre dossiers. Mettre en cache l'extraction par document, page et version de moteur dans le périmètre du dossier. Changer de profil doit permettre de recomposer le Word sans relire tout le PDF. Mesurer la mémoire en charge avant de fixer le parallélisme.

## Décision proposée et recette

Commencer par le regroupement des exercices et les contrôles de conservation avec les moteurs installés. Si l'ordre de lecture ou les cases restent insuffisants, comparer sur les mêmes documents deux modèles spécialisés, PP-DocLayoutV3 pour l'ordre et les contours, Docling Heron-101 pour les cases et formulaires. Ils restent à tester sur la RTX. Les conditions de redistribution et d'usage des poids sont à vérifier pour le déploiement PLANET. [Surya 2.5](https://huggingface.co/datalab-to/surya-ocr-2.5) · [PP-DocLayoutV3](https://huggingface.co/PaddlePaddle/PP-DocLayoutV3) · [Docling Heron-101](https://huggingface.co/docling-project/docling-layout-heron-101)

Pour la recette suivante, réserver des pages inédites de plusieurs éditeurs et des scans. Lancer l'application de bout en bout avec deux profils sur la même source. Mesurer par famille la proportion d'exercices utilisables sans réparation, le temps médian de correction, les alertes inutiles et les erreurs bloquantes qui échappent au contrôle. Vérifier la double pagination et les dimensions sur un tirage à taille réelle. Une perte de donnée, une réponse dévoilée ou une consigne mélangée qui passe sans alerte doit bloquer la validation du lot.

Les mesures et scripts expérimentaux restent hors Git dans le répertoire serveur `/mnt/partition_secure/pep45-models/essai-structure-1412`. Le Word et les résultats copiés localement se trouvent dans `storage/recette-web/qualite-a6000/`.
