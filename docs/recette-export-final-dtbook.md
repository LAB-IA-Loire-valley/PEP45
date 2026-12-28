# Recette du PDF final, de la note et de l’import DTBook

## Note et PDF final

1. Dans **Profils → Repères de l’exercice**, renseigner **Note du transcripteur** ou saisir une note propre au document avec **Ajuster pour ce document**. La note apparaît en tête du Word et du PDF adaptés.
2. Pour une source PDF, ouvrir **Relire** dans **Suivi**. Le panneau **Corrections** permet de modifier la note. Enregistrer et vérifier son rendu dans l’aperçu. Une modification de la note demande de revalider les pages, car elle peut déplacer le texte.
3. Après la validation de toutes les pages, cliquer sur **Télécharger le PDF final**. Pour une source Word ou DTBook, cliquer sur **Valider le PDF** dans **Suivi** avant le téléchargement.
4. Rouvrir l’éditeur et enregistrer une correction. Le lien du PDF final doit fournir la version précédemment validée. Le PDF de travail et l’aperçu montrent la correction. Revalider pour publier le nouveau rendu final.

## Import XML DTBook

Le format traité est DTBook 2005-3, documenté par la BnF comme format pivot pour les livres adaptés diffusés via PLATON. Importer le fichier `.xml` seul pour un document textuel ou un `.zip` contenant un seul livre DTBook et ses images référencées. Le lecteur de l’atelier peut charger un ZIP directement. Les titres, paragraphes, listes, repères de page, tableaux et figures servent à reconstruire le Word. Les fusions de cellules et les textes alternatifs des figures sont repris. [Référentiel BnF](https://www.bnf.fr/fr/les-referentiels-de-numerisation-de-la-bnf) · [Structure DTBook](https://daisy.org/activities/standards/daisy/daisy-3/)

Importer `storage/recette-web/exports-xml/manuel-synthetique-illustre.zip`. Vérifier le titre du chapitre, le repère de page source 12, la liste, le tableau et l’image légendée dans le Word. Ajouter une note et sélectionner **Double A5**. Vérifier la même note dans le PDF final, puis essayer `manuel-synthetique.xml` pour le cas textuel.

Les XML aux schémas propres aux éditeurs nécessitent un adaptateur. Les formules MathML nécessitent leur version PDF pour garder leur présentation dans ce lot. Les images doivent être fournies dans l’archive. L’import ne consulte aucune ressource externe.

## Adaptation DTBook de la priorité 5

1. Importer un DTBook en ZIP illustré avec le réglage **Rendre les consignes plus directes** et un profil en double A5. Dans le Word, contrôler la consigne simplifiée et la conservation des mots, de la casse, des nombres, des unités, des signes et des blancs qui suivent le verbe. Une consigne portant une mise en forme pédagogique reste protégée.
2. Contrôler une figure d’exercice dont la légende ou le texte alternatif manque. Surya 2.5 lit les libellés, puis Qwen en vision reçoit l’image, la consigne et les libellés relevés. Les images d’un même groupe restent rattachées à leur contexte XML. L’image embarquée dans le Word reste celle de la source. Une image transparente est présentée sur fond blanc aux modèles pour rendre ses libellés lisibles.
3. Vérifier les messages de relecture dans **Suivi**. Une analyse visuelle incertaine garde l’image, et une reformulation qui modifie une donnée est écartée. Tester aussi un ZIP auquel manque une image et un ZIP contenant un seul XML illisible. Le premier message indique le fichier attendu et le second indique la cause XML.
4. Depuis **Suivi**, valider puis télécharger le PDF final. Les journaux de la recette permettent de distinguer Surya, Qwen Vision et Qwen Texte. Les deux rôles Qwen utilisent le tag local `qwen4:35b-a3b-q4_K_M`. [Configuration de recette](recette-exercices.md#configuration-de-recette)

## Vérifications effectuées

Le ZIP de recette a été importé depuis Chromium. Le Word obtenu contient la note, le tableau et l’image avec son texte alternatif. Le PDF final en double A5 contient la note, la figure, les marques de lecture et les polices incorporées. Sur une deuxième adaptation issue d’un PDF, une correction de texte et de note a produit un nouveau brouillon. Le PDF validé précédent est resté identique octet pour octet.

Le 18 décembre, le ZIP synthétique de la priorité 5 a utilisé Surya 2.5, Qwen Vision et Qwen 4 Texte, sans le secours Tesseract. Surya a lu les trois libellés de l’image transparente sur le fond blanc prévu pour l’analyse. Qwen Vision a confirmé le support et la consigne est devenue « Entoure 12 cm. ». La consigne portant du gras a conservé son texte. Les deux fichiers image du Word sont identiques aux originaux du ZIP. En double A5 à 24 pt, la légende et le tableau sont dans la même colonne. Le PDF final et le Word ont été téléchargés dans Chromium. Deux exécutions du ZIP ont pris environ 4 et 14 secondes sur l’atelier local, dont environ 2 et 12 secondes pour le passage Surya et Qwen Vision. Ces mesures concernent cette seule fiche synthétique. Un DTBook réel de PLANET reste nécessaire pour la recette terrain et pour cadrer les formes MathML à convertir.

Le 28 décembre, les trois fichiers synthétiques de `storage/recette-xml/A-importer/` ont servi à la validation du lot. Utiliser **Recette tableaux** en double A5 à 24 pt avec **Rendre les consignes plus directes**. Le fichier `livre-texte.xml` et le ZIP `priorite5-dtbook-illustre.zip` produisent chacun un Word et un PDF. Surya a lu les trois mesures de l’illustration, Qwen Vision a confirmé le support et Qwen Texte a simplifié la première consigne. Les deux illustrations originales et la consigne en gras sont préservées. Le fichier `image-manquante.zip` déclenche une erreur qui nomme `cercle.png`. Les fichiers d’essai et les résultats sont locaux.
