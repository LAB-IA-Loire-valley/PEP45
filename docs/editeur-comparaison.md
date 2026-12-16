# Éditeur de comparaison et outils directs

Organisation validée le 14 décembre 2026. La comparaison devient une page dédiée accessible depuis **Suivi → Relire**, avec une adresse de la forme `#editeur/<identifiant>`.

L’original et l’adaptation sont visibles dès l’ouverture. Chaque volet peut être replié et réaffiché. Au moins un document reste visible. La séparation se déplace à la souris et avec les flèches du clavier. Le zoom s’applique aux deux documents. La navigation source et la pagination de sortie restent distinctes, car une page source peut produire plusieurs pages adaptées.

**Corriger** ouvre un panneau latéral sans remplacer le rendu. L’enregistrement actualise le Word et l’aperçu. Changer de page enregistre les corrections préalablement et reste sur la page en cas d’erreur. **Valider et continuer** valide la page puis ouvre la suivante. Le retour au suivi et le départ du navigateur protègent les corrections non enregistrées.

Le panneau corrige les textes structurés. Les images et tableaux restent à modifier dans Word. La vue ne permet pas encore de déplacer les objets librement comme dans un traitement de texte. Le rendu s’actualise après enregistrement.

Dans l’éditeur de profil, l’interligne et l’interlettrage se choisissent par tuiles visibles, et le corps du texte dispose d’un curseur et de boutons d’incrément. Dans l’import, la référence ISBN/EAN est directement visible, accompagnée d’une explication courte. La sélection des pages propose **Tout le manuel** et un accès direct au champ de sélection.

## Recette

1. Ouvrir une adaptation terminée dans Suivi, cliquer sur Relire. Vérifier les deux documents avant toute autre action.
2. Replier et réafficher chaque volet, déplacer la séparation et régler le zoom.
3. Ouvrir Corriger, modifier un texte et enregistrer. Vérifier le Word téléchargé.
4. Modifier un texte puis changer de page. Vérifier son enregistrement et l’actualisation de l’aperçu.
5. Vérifier Valider et continuer et le retour au suivi. Contrôler le comportement sur un écran étroit et avec la réduction des animations.

Les 21 tests client passent, ainsi que le lint, le formatage et la compilation. Les tests incluent l’affichage immédiat des deux documents, le repli et la restauration des volets, l’enregistrement d’une correction, la validation suivie de la navigation et le changement de document par son adresse. La recette utilise une adaptation Florence pour les contrôles visuels et un document synthétique pour les corrections.

Recette réelle sur la RTX terminée dans Chromium, sans erreurs JavaScript. Le redimensionnement au clavier, le repli des volets, le zoom, l’affichage à 390 pixels et les tuiles des profils sont vérifiés. Une correction sur le document synthétique a été retrouvée dans le DOCX téléchargé avec une réponse HTTP 200. Les captures restent dans `storage/recette-web/editeur/`, hors Git. Les figures et tableaux du corpus n’ont pas été modifiés.

## Pages et paramètres de l’adaptation

Le volet **Pages** s’ouvre à gauche des documents, y compris sur une fenêtre étroite. Il affiche les pages source, leurs miniatures chargées au défilement, leur état de relecture et le numéro de feuille adaptée en cours. En double A5, la liste affiche les feuilles adaptées sous la page source quand celle-ci en produit plusieurs. Replier le volet laisse son bouton de réouverture sur le bord gauche. Les raccourcis Alt+← et Alt+→ changent de page source.

La vue **Paramètres** affiche le nom du profil utilisé, les réglages de cette adaptation et la note du transcripteur. **Appliquer et régénérer** repart des pages structurées et des corrections enregistrées, puis ramène à la page source en cours. Les modifications de rendu demandent une nouvelle validation. Le lien du PDF final donne accès à la dernière version validée pendant la relecture du nouveau rendu. La reformulation des consignes se règle à l’import.

Pour la recette, adapter `storage/recette-web/navigation-editeur/trois-volets.pdf` en A4 portrait. Ouvrir la deuxième page dans le volet latéral, puis passer en **Double A5** et augmenter la police dans **Paramètres**. Après régénération, vérifier la sélection de la deuxième page, les feuilles adaptées qu’elle occupe et l’accès à l’ancienne version finalisée si une validation a précédé la modification.

## Navigation de l’atelier

La barre latérale principale mène à **Accueil**, **Adapter**, **Profils**, **Suivi** et **Paramètres**. Elle reste accessible dans l’éditeur et se présente sous forme d’icônes sur les fenêtres étroites. La page **Paramètres** de l’atelier regroupe les raccourcis clavier. Depuis l’éditeur, l’onglet **Paramètres** reste consacré au rendu de l’adaptation en cours.
