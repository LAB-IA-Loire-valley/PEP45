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

## Vérifications effectuées

Le ZIP de recette a été importé depuis Chromium. Le Word obtenu contient la note, le tableau et l’image avec son texte alternatif. Le PDF final en double A5 contient la note, la figure, les marques de lecture et les polices incorporées. Sur une deuxième adaptation issue d’un PDF, une correction de texte et de note a produit un nouveau brouillon. Le PDF validé précédent est resté identique octet pour octet.
