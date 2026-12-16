# Benchmark OCR sur la RTX A6000 du 14 décembre 2026

## Résultats

Surya 2.5 en page entière récupère **60 des 61 repères** avec une médiane de **2,64 s par page**. PDFium retrouve **38 repères sur 38** sur les six pages natives. Sur les trois pages sans texte natif de *Le monde de Cléo*, Tesseract avec la relecture Qwen4 et Surya par blocs avec mise en page guidée retrouvent 17 repères sur 17. Surya en page entière en retrouve 16.

| Parcours | 6 pages natives | 3 pages sans texte natif | Page mixte | Total | Temps médian par page | Pages sans résultat exploitable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PDFium, extraction du texte et des objets PDF | 38/38 | 0/17 | 2/6 | 40/61 | 0,002 s | 3 pages sans texte PDF |
| Tesseract français | 25/38 | 13/17 | 6/6 | 44/61 | 0,80 s | 0 |
| Tesseract et relecture Qwen4, réglages PEP45 | 25/38 | 17/17 | 6/6 | 48/61 | 3,33 s | 0 |
| Surya en page entière | 38/38 | 16/17 | 6/6 | **60/61** | **2,64 s** | 0 |
| Surya par blocs avec mise en page standard de llama.cpp | 26/38 | 5/17 | 6/6 | 37/61 | 3,13 s | 4 |
| Surya par blocs avec mise en page sous schéma JSON | 37/38 | 17/17 | 6/6 | **60/61** | 5,86 s | 0 |

Surya en page entière retrouve **13 figures sur 14** et **5 tableaux sur 5** avec une classe et une boîte compatibles. Une des cinq zones de réponse est reconnue en tant que formulaire. L’analyse de mise en page seule obtient la même couverture avec le schéma JSON, en **1,63 s par page** et avec une sortie sur les dix pages. Sans ce schéma, elle ne produit aucun bloc sur quatre pages.

Le rejeu du choix **PDFium sur les pages natives et Surya en page entière sur les quatre autres** donne 60 repères sur 61 pour **11,13 s cumulées**. Cette somme utilise les temps mesurés de chaque moteur. Elle exclut la détection du parcours, la fusion des zones mixtes, la génération du Word et le temps de relecture.

## Contrôle des Word

Dix Word de contrôle ont été générés depuis les blocs du mode page entière et rouverts. Les tableaux HTML détectés deviennent des tableaux Word, les figures sont recadrées dans la source et les consignes restent éditables. Ces exports utilisent une mise en forme de contrôle. Le temps de retouche par un transcripteur reste à mesurer sur des adaptations qui appliquent les profils.

| Cas | Observation |
| --- | --- |
| Florence, page physique 1 | Les deux mesures des serpents et leur région sont retrouvées. La première zone de tracé des cercles échappe à la détection des figures. |
| Florence, page physique 2 | PDFium et Surya lisent les six divisions. Tesseract confond plusieurs signes de division dans cette configuration. |
| Baptiste, page physique 4 | Les deux tableaux sont éditables. Surya introduit un blanc dans « jouent » sur la dernière ligne du tableau de conjugaison en mode page entière. La passe par blocs guidée retrouve la forme attendue. |
| Paul, page physique 1 | Les six consignes ciblées sont retrouvées en page entière. Les pointillés et les réglures demandent toujours un repérage dédié. |
| Lucie, page physique 1 | Les cinq dessins de l’exercice sont repérés. Les liens pédagogiques entre dessins et intitulés restent à reconstruire. |

## Protocole

- Dix pages du corpus local issues de sept manuels. Les pages physiques testées sont Florence 1 et 2, Baptiste 4, 9 et 20, puis Paul 1, Lucie 1, Éric 2, Michel 1 et Arthur 1. Les trois pages sans texte natif viennent du même manuel. La page Michel contient du texte embarqué en en-tête et une reproduction de la page en image.
- Les 61 repères ont été relevés dans les originaux. Le score mesure leur présence exacte après normalisation de la casse, des espaces, des apostrophes et de quelques notations de symboles. Les chiffres, signes et accents restent discriminants. Ce score ne représente pas un taux d’exactitude sur l’intégralité du texte. Les 24 régions annotées sont évaluées par intersection sur union des boîtes, avec un seuil de 0,35, et par classe attendue.
- Les deux OCR reçoivent les mêmes rastérisations PDFium à 192 ppp. Tesseract 4.1.1 est lancé trois fois par page en français avec `--psm 3`. La médiane de ces trois passes sert au résultat de la page. Pour le parcours Qwen4, la mesure ajoute la relecture au temps de Tesseract. Le premier appel de ce parcours a pris 24,06 s.
- Surya utilise `surya-ocr` 0.24.1, les poids GGUF BF16 du dépôt officiel à la révision `bb8e8dc4ee1dd3609bf31b3f738d70589ffb7ec2` et llama.cpp `b13171` avec CUDA 12.8. Surya occupe environ **2,1 Gio** de mémoire GPU au chargement. La coexistence avec le Qwen4 d’Ollama a été observée sur la même carte. Le temps du mode par blocs guidé inclut l’analyse de mise en page et l’OCR.
- Les scripts, sorties JSON, CSV et Word de contrôle se trouvent sur le serveur dans `/mnt/partition_secure/pep45-models/benchmark-ocr-2026-12-14`. Les documents ont été traités localement. Le conteneur temporaire était arrêté à la fin de la recette et les deux ateliers PEP45 répondaient.

## Recommandation

Extraire le texte et les objets natifs avec PDFium en priorité. Tester Surya en page entière comme moteur de secours pour les régions ou pages où le texte natif manque, et comme source de blocs pour les figures et tableaux. Garder les positions au mot de Tesseract quand l’alignement fin en dépend. Réserver la passe par blocs guidée aux cas qui justifient sa latence, notamment les tableaux ambigus. La décision d’intégrer Surya inclut la validation des conditions d’usage des poids. [Documentation et licence de Surya](https://github.com/datalab-to/surya) · [Poids GGUF officiels](https://huggingface.co/datalab-to/surya-ocr-2.5-gguf)
