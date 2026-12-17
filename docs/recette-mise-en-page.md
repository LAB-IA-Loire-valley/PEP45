# Recette des formats de page et du plafond d’exercices

La section **Mise en page** des profils propose les formats suivants. Elle est aussi disponible via **Ajuster pour ce document** pour un essai ponctuel.

| Réglage | Résultat dans le Word |
| --- | --- |
| Automatique | Le DOCX garde sa géométrie source. Un PDF est reconstruit en A4 portrait. |
| A4 portrait ou paysage | Une colonne, avec la taille et l’orientation choisies. |
| Double A5 | Une feuille A4 paysage de 297 × 210 mm avec deux colonnes de lecture. Les marges et la gouttière sont symétriques autour de la pliure. |
| A3 portrait ou paysage | Une feuille de 297 × 420 mm, dans l’orientation choisie. |
| Exercices par page | Sans plafond ou de 2 à 6 exercices repérés sur une feuille physique. En double A5, le plafond s’applique aux deux colonnes ensemble. |

## Tester dans l’atelier

1. Ouvrir [l’atelier de recette](http://127.0.0.1:15182). Si le tunnel est fermé, exécuter `ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215` depuis le poste et garder le terminal ouvert.
2. Dans **Profils**, créer un profil de recette. Choisir une police installée, par exemple DejaVu Sans, puis ouvrir **Mise en page**. Enregistrer et rouvrir le profil pour vérifier les valeurs. L’option **Ajuster pour ce document** permet ensuite de comparer deux formats avec le même profil.
3. Dans **Adapter**, importer une source du tableau, sélectionner le profil, renseigner les pages physiques si indiqué, puis **Lancer l’adaptation**. Le document complet est traité si le champ des pages est vide.
4. Dans **Suivi**, télécharger le Word. Pour un PDF source, **Relire** permet aussi de vérifier la pagination. Pour un DOCX source, ouvrir le résultat dans Word ou LibreOffice.
5. Contrôler le format dans les propriétés de mise en page de Word. Vérifier les numéros source et adaptés, les consignes, les figures, les tableaux et les zones de réponse dans l’aperçu.

| Lot | Document et réglage | Vérification |
| --- | --- | --- |
| 1 · Portrait et paysage | Lucie, *Pilotis*, pages 1 et 2. Faire un essai dans chaque orientation. Pierre offre aussi un DOCX source. | A4 210 × 297 ou 297 × 210 mm. Le contenu reste éditable. |
| 2 · Double A5 | Éric, *Maths en CE2*, pages 1 à 3. Choisir **Double A5** et laisser le plafond désactivé pour ce contrôle. | A4 paysage, deux colonnes Word. Tester un tirage à 100 % et vérifier les visuels de monnaie ou de tracé. |
| 3 · A3 | Baptiste, *Le monde de Cléo*, pages 4 et 20. Choisir **A3 paysage**. Florence, page physique 10, fournit aussi un tableau large. | 420 × 297 mm. Vérifier la lisibilité et la présence de cellules éditables. L’A3 se choisit dans le profil ou ponctuellement. |
| 4 · Plafond | Florence, *Maths en CE2*, page physique 4 ou 12. Choisir **2 exercices par page**, puis 3 pour comparer. | Compter les débuts de problèmes par feuille. Les blocs repérés au-delà du plafond doivent commencer sur une nouvelle feuille. En mode double A5, compter les deux colonnes ensemble. |

Pour Terry, les noms semblent inversés. Le PDF nommé `adaptation.pdf` est utilisé comme source probable dans la recette, et aucun fichier du corpus n’a été renommé.

## Ce que couvre le réglage

Le plafond s’appuie sur les groupes reconstruits dans les PDF illustrés, et sur les titres ou consignes numérotés repérables dans les PDF simples et Word. Le réglage ne compte pas les exercices que l’extraction n’a pas identifiés. Les ruptures ajoutées sont conservatrices. Une feuille peut contenir moins que le maximum ou présenter de l’espace vide, en particulier en double A5. Les exercices longs peuvent encore s’étendre sur plusieurs feuilles et exigent une relecture. Le passage à l’A3 est manuel.

Les images inline et les grands tableaux Word sont ajustés à la largeur disponible pour les formats explicites. Les visuels trop larges sont réduits à la largeur disponible lors de la reconstruction PDF. Pour les exercices de mesure, contrôler l’échelle imprimée et sélectionner un format plus large si nécessaire. Les documents complexes contenant des objets flottants ou des tableaux imbriqués demandent un contrôle visuel distinct.

### Cas court reproductible du plafond

Le fichier synthétique `storage/recette-web/mise-en-page/exemples/mise-en-page.pdf` contient sept exercices sur une page source. Lancez-le avec **Double A5** et un maximum de **2**. L’éditeur doit présenter quatre feuilles adaptées rattachées à la page source 1. Le Word doit contenir les exercices dans l’ordre, répartis en 2, 2, 2 et 1.

Les changements sont préparés en quatre lots distincts pour l’issue #28. Ils peuvent être appliqués dans l’ordre indiqué dans la table de recette. Les commits restent soumis à la validation prévue dans AGENTS.md.

## Maintien des exercices sur une page

1. Importer le PDF brut *Maths en CE2* de Florence et sélectionner la page physique 10, imprimée 131. Choisir **Double A5**, un corps de **24 pt** et un interligne de **1,5**. Lancer l’adaptation avec Surya et Qwen.
2. Sur la première feuille adaptée, vérifier que « CHERCHONS ENSEMBLE » reste avec sa consigne et son illustration. Sur la deuxième feuille, vérifier que « JE M’ENTRAÎNE », l’énoncé de l’exercice 2, la figure d’Enzo et sa réponse restent dans la demi-page de gauche. Les sous-questions suivantes gardent chacune leur figure et leur réponse sur la demi-page où elles commencent.
3. En **A3 paysage** au même corps, vérifier que le titre « JE M’ENTRAÎNE », l’énoncé et les quatre sous-questions tiennent sur la même page adaptée. Vérifier dans le Word téléchargé les mêmes regroupements. Le contrôle automatique porte sur le PDF paginé par LibreOffice. Le Word conserve les liens de pagination. Vérifier son aperçu avant impression si le moteur de rendu ou les polices diffèrent.
4. Sur un PDF avec un exercice court qui commence en bas de page, vérifier que l’énoncé, la question et son tableau passent ensemble sur la page suivante. Si une seule sous-question et son support dépassent la hauteur d’une page, vérifier que l’atelier émet une alerte et essayer un format plus grand au même corps.

La règle concerne les exercices que l’application reconnaît dans les PDF importés. La demi-page est l’unité de lecture du double A5. Le contrôle peut déclencher un second rendu pour autoriser des coupures entre des sous-questions reconnues. Les cas où la structure ou les coupures restent incertaines demandent une relecture. Le profil conserve sa taille de texte et son format.

## Résultats de la recette RTX du 15 décembre

Les cinq formats ont été générés et rendus sur les dix sources complètes du corpus, soit 69 pages PDF et le Word de Pierre. Quatre Word de référence ont aussi été testés. Les contrôles comparent les dimensions dans le DOCX et dans le PDF de rendu, le nombre de colonnes Word, les textes des paragraphes et des cellules, et le nombre d’images entre formats. Les pages PDF utilisent la structure enregistrée des recettes précédentes quand elle est disponible. Les autres pages passent par PDFium et Surya, avec le secours OCR prévu par l’application. Un réglage commun en DejaVu Sans 18 points isole l’effet du format. La recette porte sur la mise en page, avec une relecture visuelle ciblée. Elle ne constitue pas une validation éditoriale de toutes les pages.

Les 16 problèmes numérotés de Florence se retrouvent dans chacun des cinq rendus, avec deux problèmes par feuille au maximum. Le test synthétique de sept exercices couvre les cinq plafonds de 2 à 6 en A4 portrait et en double A5. Le parcours Chromium a créé un profil, déclenché une adaptation, retrouvé les quatre feuilles attendues dans l’éditeur et téléchargé le Word. Les formats ont aussi été manipulés à 390 pixels.

Le Word de Terry a servi à vérifier le passage d’un tableau paysage vers le portrait. Les terminaisons de conjugaison coupées avant l’ajustement des largeurs restent présentes dans le PDF du résultat corrigé.
