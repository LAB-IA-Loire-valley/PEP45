# Relecture et reconstruction des exercices sur la RTX

Recette du 14 décembre 2026 dans l’atelier isolé. Le logiciel reçoit un PDF brut et un profil. Les Word de référence servent uniquement à mesurer le résultat après génération. Aucun contenu de manuel n'entre dans les tests de CI.

## Ce qui change

Dans la version précédente, le programme formait des lignes à l’échelle de la page, puis cherchait les rôles et les figures. Sur deux colonnes, la phrase de gauche et celle de droite pouvaient déjà être mélangées au moment de l’appel à Qwen.

La version actuelle prend pour unité l’exercice quand ses limites sont identifiables. Par exemple, page 125 de *Maths en CE2*, le problème des billes de Mila doit se terminer par la question sur les deux enfants. L’achat des dictionnaires commence un autre problème. On vérifie les deux textes, leur ordre et leurs illustrations séparément.

1. Le worker ouvre le PDF. Un texte simple peut suivre la voie rapide de pypdf. Des tracés, des colonnes détectées, un scan ou une demande de reformulation déclenchent la lecture avec positions. PDFium lit les objets, les images et les traits.
2. Surya fournit les zones des pages complexes et le texte des scans. Sur une page mixte, les zones raster peuvent être lues séparément. Si Surya échoue, le worker garde les données natives disponibles ou utilise Tesseract en secours, avec une alerte.
3. Chaque fragment natif est affecté à une zone. Le code regroupe les lignes dans ces zones, ordonne les problèmes numérotés et rattache les figures, cases et réponses. Il signale les divergences de nombres. La fusion compare les positions des espaces entre les deux lectures et consulte les coordonnées des caractères.
4. Si des exercices sont identifiés, Qwen Vision reçoit l’extrait, la consigne complète et les blocs numérotés. Dans le même appel, il vérifie les cases, les blancs, les dessins et le cadrage. Il indique si l’élève doit écrire une réponse courte, tracer ou intervenir sur un support existant. Python vérifie la référence au bloc dans l’exercice. Une association ambiguë demande une relecture. Si la page se prête mal au regroupement, le parcours de classification de page et de vérification des régions reste disponible.
5. Le passage texte de Qwen dépend du réglage **Rendre les consignes plus directes**. Le logiciel contrôle la conservation des mots, actions, nombres et blancs. Cette vérification conservatrice limite les modifications possibles.
6. Python compose le DOCX selon le profil et inscrit les numéros de page du manuel et du document adapté lorsque la structure le permet. LibreOffice produit un aperçu local. Le logiciel contrôle les espaces de réponse et les tracés, les coupures de texte, les cases absentes et les consignes sans support identifié.
7. Le dossier du traitement conserve la structure des pages et les corrections. Une modification de texte recompose le Word et son aperçu sans appel aux modèles. Une validation seule enregistre la page relue. Une ancienne révision ne peut pas écraser une correction plus récente.

## À reproduire dans l’atelier

Ouvrir [l’atelier de recette](http://127.0.0.1:15182). Si le tunnel est fermé, exécuter la commande suivante sur le poste et garder le terminal ouvert.

```sh
ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215
```

1. Dans **Adapter**, importer le PDF brut de *Maths en CE2* et choisir **Florence — exercices**. Pour un contrôle court, saisir `3,4,11`. Pour reproduire la mesure, utiliser `1-12`.
2. Dans **Suivi**, ouvrir **Relire**. Sur la page 3 du PDF, comparer le cercle de la page imprimée 124 et les cinq cases dans **Aperçu du Word**. La sélection des pages adaptées permet de voir la suite.
3. Sur la page 4, vérifier que les problèmes 1 et 2 restent distincts. Sur la page 11, contrôler les quatre blancs avant « cL ».
4. Sur une copie de test, utiliser **Corriger**, modifier un texte et **Enregistrer**. Vérifier le nouvel aperçu et le Word téléchargé. Cliquer sur **Valider cette page** après relecture. Le statut global est validé quand toutes les pages sont relues.
5. Pour une ancienne adaptation sans données de relecture, soumettre à nouveau la source. Les tableaux et les illustrations se retouchent dans le Word téléchargé. Une modification dans Word ne remonte pas dans l’atelier.

## Recomposition des tableaux

1. Appliquer la migration `0021_profile_table_settings` et redémarrer l’API et le worker. Dans le profil, ouvrir **Mise en page**, activer **Adapter les tableaux à la largeur** et choisir **1,5 pt** dans **Contour des tableaux**. Les deux réglages fonctionnent indépendamment.
2. Créer un tableau avec une première colonne de libellés, plusieurs colonnes de valeurs numériques et une ligne d’en-tête. En double A5 à 24 pt, vérifier dans Word et dans le PDF que chaque partie reprend l’en-tête et la colonne de libellés. Rechercher une valeur par son libellé et son en-tête, puis vérifier que le contour extérieur est épaissi.
3. Tester un tableau large dont la structure est ambiguë. Vérifier que les cellules restent associées et que les mots coupés sont nommés dans les alertes de l’éditeur PDF. Si le format choisi manque de place, régénérer en A3 paysage à la même taille de texte. Vérifier que « hippopotame » et les autres mots tiennent chacun sur une ligne et que les alertes disparaissent.
4. Tester un tableau à cellules fusionnées. Vérifier que sa fusion et ses en-têtes sont conservés, que les lignes s’agrandissent au besoin et qu’une valeur et son unité restent ensemble, par exemple « 25 cL ». Vérifier le Word éditable et les en-têtes répétés dans le PDF paginé.

Les en-têtes explicites de Word et de Surya sont repris. Lorsque le moteur retrouve une grille de valeurs numériques avec des libellés de lignes distincts, il peut identifier une première ligne d’en-têtes textuels. La largeur est calculée après application de la police, du corps et de l’interlettrage. Le contrôle des lignes du PDF complète ce calcul. Les tableaux plus complexes demandent une vérification manuelle. L’adaptation des tableaux s’applique aux grilles déjà reconnues par l’extraction.

Sur la page 131 de *Maths en CE2*, sélectionner la page physique 10. Quand Surya identifie une grille dont plusieurs cellules contiennent des images, le Word reprend la zone source en une seule image et laisse la consigne éditable. Vérifier la présence des six cartes, de leurs libellés et de leurs choix, ainsi que l’alerte de lisibilité dans l’éditeur PDF.

## Résultats et limites

Le serveur utilise Surya 2.5 et le modèle local identifié par le tag Ollama `qwen4:35b-a3b-q4_K_M` pour la vision et le texte. Les mesures couvrent la soumission par API, le worker, l’aperçu et le téléchargement. Le script interroge le serveur toutes les trois secondes. Les cas ont été lancés en série.

| Profil et PDF | Pages physiques | Durée observée | Contrôles dans le DOCX |
| --- | --- | ---: | --- |
| Florence, *Maths en CE2* | 1 à 12 | 177,6 s | Les 16 énoncés restent complets. On retrouve les deux serpents, le cercle légendé, cinq cases et quatre blancs avant « cL » page 132. Le logiciel signale 11 pages source. |
| Paul, *Lecture Piano* | 1 | 15,1 s | Sept consignes. Dix blancs éditables pour les exercices 3 à 5. La ligne de l’exercice 2 est conservée en image. Un espace parasite subsiste dans « cor b ». |
| Lucie, *Pilotis* | 1 | 15,1 s | Trois tableaux éditables. Les exercices à relier gardent les deux listes dans un extrait visuel. Des caractères isolés restent à retirer. |
| Baptiste, *Le monde de Cléo* | 4 et 20 | 18,1 s | Quatre tableaux Word éditables, dont les cellules restent à vérifier. |

Les 16 énoncés sont évalués suivant la [méthode de l’étude A6000](etude-qualite-a6000.md). L’ancienne adaptation fournie en contenait 2 d’un seul tenant. Le score mesure la continuité du texte uniquement. Les manuels ont déjà servi au développement. Il faut encore mesurer les résultats sur des pages inédites et le temps de retouche réel.

Les 12 pages de Florence donnent 39 pages dans l’aperçu LibreOffice. Le DOCX demande Verdana gras 16 points. La RTX lui substitue DejaVu Sans pour l’aperçu. Vérifier la pagination dans Word avec les polices cibles et les dimensions sur un tirage à taille réelle. Le tableau de la page 131 est serré et reprend aussi des éléments visuels déjà présents dans les cellules. Des quadrillages et pictogrammes subsistent. La détection des coupures de texte ne garantit pas la proximité de toutes les illustrations et légendes.

Le contrôle visuel confond parfois cases et pointillés. Il peut aussi manquer une illustration dans un groupe. Les corrections de texte ne relancent pas Qwen et les alertes visuelles initiales restent consultables. La correction et la validation ont été vérifiées dans Chromium sur un PDF synthétique, jusqu’à la lecture du DOCX téléchargé.

## Vérifier l’espace pour répondre

1. Dans **Adapter**, choisir le PDF brut de Florence, les pages physiques `3,10` et le profil **Recette pagination · Florence**. Utiliser le double A5, le corps de 24 pt et l’interligne de 1,5. Dans **Suivi**, ouvrir **Relire**.
2. Sur la page imprimée 124, vérifier le centre O de l’exercice 5 et le centre A de l’exercice 6. Le premier cercle nécessite un rayon de 30 mm et le second de 40 mm. La réserve ajoute 5 mm autour du repère. Le contrôle utilise les coordonnées réelles de la petite image et vérifie les bords de sa colonne, les textes et les illustrations voisines.
3. Sur la page 131, vérifier les réponses d’Enzo, Victor, Nassima et Aya. Chacun des cinq blancs doit rester avec son unité. Le minimum retenu pour une réponse courte est de 25 mm ou 3,5 fois le corps si cette valeur est supérieure. Le Word conserve les caractères du blanc et élargit seulement ceux qui sont trop courts. Les questions numériques de Saïd et de Mila ont une ligne supplémentaire sans unité imposée.
4. Dans la relecture, modifier le corps ou corriger une mesure. La recomposition reprend la structure enregistrée, recalcule les espaces et contrôle le PDF sans rappeler les modèles. Si l’espace vertical manque, le moteur peut déplacer l’exercice avec son support et relancer le rendu. Un tracé trop large pour la colonne reste signalé. Les coupures entre sous-questions reconnues suivent la règle de pagination existante.

La première version couvre les réponses courtes et les tracés de cercle avec une mesure en cm ou en mm et un petit repère identifiable. Un espace de dessin sans dimensions explicites, une illustration complexe ou une consigne ambiguë peut demander une relecture. Les lignes ajoutées par le logiciel sont distinguées des blancs de l’image source.

## Grilles d’écriture des PDF

Le moteur cherche les lignes rapprochées et régulières du quadrillage sur la page rendue par PDFium. Il vérifie la présence de séparations verticales et écarte les zones contenant du texte. Il conserve les coordonnées et la largeur du support. Une grille incluse dans une illustration reste dans son cadre. Les autres sont insérées sous leur tableau ou entre les fragments de la phrase. Si l’association reste incertaine, le moteur conserve l’extrait à sa position dans le déroulé et demande une relecture.

Qwen Vision reçoit les grilles numérotées avec les blocs de l’exercice dans l’appel de contrôle existant. Il indique le bloc concerné par chaque grille. Une réponse manquante ou incompatible avec les positions de la source déclenche une alerte. Le programme conserve les positions calculées. Après le rendu, il rapproche les signets Word des images du PDF et vérifie leur présence, leur largeur et leur emplacement. Une image répétée près d’une grille peut déclencher une alerte de doublon.

1. Dans **Adapter**, choisir les deux pages physiques du PDF brut de Lucie avec son profil. Dans le Word, vérifier les trois grilles sous les tableaux de l’exercice 2. Les tableaux restent éditables.
2. Sur la page imprimée 111, vérifier les quatre encadrés de l’exercice 4, puis les deux phrases de l’exercice 5 avec deux grilles chacune. L’exercice 6 conserve une grande grille. Les deux questions de l’exercice 7 gardent chacune leur espace, dont le premier à la suite de « C’est ».
3. Dans **Relire**, corriger un mot de l’exercice 5 en conservant les deux repères `________` de la phrase. L’aperçu doit garder les deux grilles. La suppression d’un repère est refusée. Vérifier les 14 emplacements dans le PDF et les alertes sur les associations incertaines.
4. Avec le profil de Florence, vérifier les cinq blancs avec leurs unités et les deux lignes ajoutées de la page physique 10. Avec celui de Paul, vérifier les réponses à compléter et la grille de l’exercice 6 sur la page physique 1.

La détection vise les quadrillages réguliers à traits visibles. Les lignes simples et les pointillés suivent le traitement des blancs existant. Les grilles très pâles, incomplètes ou déformées par un scan peuvent nécessiter une intervention. Le contrôle par signets s’applique aux exercices identifiés. Sur une page sans exercice reconnu, le transcripteur vérifie le placement des extraits.

Le 31 décembre 2026, sur les deux pages de Lucie, la RTX a produit cinq pages en 38,7 s avec Surya 2.5 et Qwen 4. Sur le PC, le premier passage avec Surya 2.5 et Qwen 3 VL 4B a duré 466,2 s avec un délai de 420 s par appel Surya. Les dernières corrections ont été vérifiées en recomposant les blocs enregistrés sur le PC. Les six pages obtenues contiennent les mêmes 14 grilles que le rendu serveur. Les trois grilles reconnues deux fois sur le PC sont conservées dans leur illustration. Le contrôle visuel de l’exercice 6 montre encore des mots accolés.

## Espaces entre les mots

Dans **Adapter**, importer les deux pages du PDF de Lucie avec son profil. Sur la page imprimée 111, l’exercice 6 contient dix groupes. Vérifier notamment « Delphine », « il pleut », « le thé » et « le photographe ». Les noms et les groupes doivent rester distincts. Vérifier la couleur des lettres, les trois tableaux de syllabes et les 14 grilles dans le Word et dans le PDF. Refaire le contrôle avec la reformulation des consignes désactivée.

La fusion compare les deux lectures lorsque les mêmes caractères apparaissent dans le même ordre. Elle mesure la distance entre les contours des lettres en proportion de la hauteur du texte. À partir de 23 % de cette hauteur, une séparation contestée est conservée. Jusqu’à 9 %, les lettres sont jointes. Lorsqu’un fragment de deux lettres au plus est isolé dans le PDF et que Surya le lit dans le mot, la limite de rapprochement passe à 20 %. Entre les seuils ou si les coordonnées manquent, le moteur demande un avis à Qwen Texte. Une nouvelle ligne conserve une séparation. Plusieurs intervalles entre lettres dépassant 125 % de la hauteur sur la même ligne indiquent une liste. Le Word utilise alors une espace cadratin entre les groupes.

Dans un même objet PDF, une espace artificielle entre deux lettres dont les contours se chevauchent est retirée avant la fusion. Le moteur recalcule les positions des couleurs. Les grands titres écrits en capitales peuvent être dessinés lettre par lettre. La fusion rapproche ces lettres si la lecture visuelle confirme les mots et si les intervalles sont faibles. Elle préserve les espaces autour des unités et des opérateurs. Les caractères, les signes et les blancs de réponse restent protégés. Le modèle reçoit la consigne et les deux lectures. Il peut seulement choisir des positions parmi celles proposées. L’atelier signale une réponse ambiguë, invalide ou indisponible et conserve la lecture native. Une page entièrement scannée ne fournit pas de seconde lecture PDFium. Les mots à compléter devant une ligne de réponse suivent leur règle propre.

### Résultats du 31 décembre 2026

Les neuf PDF ont été traités avec Surya 2.5 et Qwen 4 sur la RTX. Après les reprises ciblées, les neuf résultats totalisent 262 pages adaptées pour 69 pages source. La somme des durées des neuf derniers traitements retenus est de 747,1 s, contre 759,6 s sur `dev` à la révision `4df4bd6`. Ces mesures incluent l’extraction, les modèles et le rendu. Elles ne permettent pas d’isoler le coût des règles de placement.

La comparaison avec `dev` a apparié 949 blocs de texte par page source et suite de caractères, hors grilles. Dans les 42 blocs dont les espaces ont changé, 49 positions ont été ajoutées et 26 retirées. Ces différences comprennent aussi la ponctuation et les unités. Elles ne constituent pas un décompte d’erreurs corrigées. Les 474 alertes restantes concernent l’ensemble des contrôles de relecture.

La première série a sollicité Qwen Texte trois fois pour les espaces, soit 3,17 s. Les règles affinées ont résolu ces cas lors des reprises. Le contrôle par Qwen Texte a aussi été vérifié séparément sur une phrase ambiguë synthétique. Le modèle a sélectionné la séparation de « Le chat dort. » sans modifier les lettres.

Sur la page 22 du PDF de Paul, les deux occurrences de « l’école » conservent leurs blancs de réponse. « Il vole une pomme » reste lisible. Sur les 23 pages du manuel, les formes « écol e », « pomm e », « vol e », « voy age » et « joy eux » sont absentes du Word. Le PDF final compte 145 pages. Sur les profils d’Éric et de Florence, vérifier les titres « CALCUL CHRONO » et « CALCUL EN LIGNE » ainsi que les unités. Chez Odéon, vérifier « pour éviter », « risques » et « bouges ».

## Configuration de recette

Les parcours d’adaptation sont à valider avec Surya 2.5 et Qwen actifs sur le serveur RTX. Contrôler dans les journaux les appels à Surya sur les scans et les pages complexes, à Qwen Vision pour l’interprétation et à Qwen Texte en cas d’espaces ambigus ou lorsque le profil demande de rendre les consignes plus directes. Pour la recette de référence, désactiver le secours OCR en faisant pointer `PEP45_TESSERACT_BIN` vers une commande qui échoue explicitement. Consigner les appels réussis, les alertes et les vérifications du Word et du PDF final.

En recette, les appels de vision et de texte utilisent le même modèle sur la boucle locale. Le worker accepte les paramètres de l’atelier RTX ci-dessous en plus de la [configuration de Surya](recette-surya.md). L’aperçu nécessite LibreOffice sur le serveur et le contrôle de police utilise `fc-match`.

```sh
export PEP45_QWEN_MODEL=qwen4:35b-a3b-q4_K_M
export PEP45_QWEN_PORT=11436
export PEP45_QWEN_THINK=0
export PEP45_QWEN_TIMEOUT_SECONDS=360
export PEP45_QWEN_IMAGE_EDGE=1100
```

Le traitement garde les pages structurées par tâche. Changer de profil en lançant une nouvelle adaptation relance l’extraction. La reprise après interruption au milieu d’un manuel, le partage équitable de la carte entre plusieurs demandes et le débit réel sur 400 pages restent à vérifier et à développer.
