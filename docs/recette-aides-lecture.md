# Recette des aides à la lecture

Dans un profil, la section **Aides à la lecture** permet de choisir une palette alternée par mot ou par syllabe. Le réglage de cadence change la couleur tous les 1, 2 ou 3 mots en mode mot. En mode syllabe, il colore les syllabes d’un mot sur 1, 2 ou 3. Les arcs, les lettres muettes et le marquage de phonèmes se règlent séparément. Le texte d’aperçu est modifiable.

## Essayer dans l’atelier

1. Ouvrir [l’atelier de recette](http://127.0.0.1:15182). Si la connexion est refusée, lancer `ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215` et garder le terminal ouvert.
2. Créer un profil avec **DejaVu Sans**, **20 pt**, un interligne de **1,5** et le format **A4 portrait**. Ouvrir **Aides à la lecture**, sélectionner **Par syllabe**, activer **Arcs sous les syllabes** et **Marquer les lettres muettes**. Ajouter le phonème **/f/** et choisir une couleur distincte.
3. Dans l’aperçu, saisir `Le chat regarde une photo. Les enfants parlent.`. Vérifier le `t` muet de `chat`, le graphème `ph` de `photo` et les arcs. Remplacer le texte par `Les fils portent des outils près du couvent.` pour voir les prononciations à vérifier.
4. Enregistrer, puis importer [le Word de recette](../storage/recette-web/aides-lecture/lecture-source.docx) dans **Adapter**. Depuis **Suivi**, télécharger le PDF pour vérifier les arcs et le Word pour modifier le texte. Vérifier les arcs à la fin des lignes et après les retours à la ligne, les accents et les blancs de la consigne à compléter. Relancer avec **Double A5** et compter les colonnes.
5. Essayer aussi le PDF brut d’Arthur `23_FicheOrthoBRUT.pdf` et le Word de Pierre `Séquences de la période 5 Brut.docx` dans `data/profiles/`. Pour Pierre, essayer le mode **Par mot**, une palette rouge/noir et une cadence de 1. Comparer les tableaux, les textes et les repères avec les sources.

## Fonctionnement local

Installer le moteur avec `npm ci --prefix server/reading-engine --ignore-scripts` sous Node 22, puis appliquer `alembic upgrade head` dans l’environnement Python du serveur. L’analyse tourne sur CPU, dans un processus Node appelé par le backend. La coloration par mot utilise directement les règles du profil. Les autres aides utilisent `@dyscolor/syllabify-fr-wasm` version 0.10.1 après extraction et éventuelle reformulation. Qwen et Surya gardent leur rôle actuel. L’exécution de l’analyseur ne requiert aucun accès réseau. Le paquet est sous GPL-3.0-or-later et son archivage pour la diffusion reste à valider avec les modalités de livraison. [Sources de syllabify-fr](https://github.com/kevinlabory/syllabify-fr)

Le lot utilise les syllabes écrites. L’analyse se fait principalement sur les mots isolés. Les règles de contexte distinguent certaines occurrences de « couvent » et de « fils ». Les homographes encore ambigus et les composés dont le découpage est incertain restent à vérifier dans l’aperçu du profil ou dans l’alerte du bloc PDF. Les liaisons et le e caduc demandent une vérification selon le document. [Couvent dans le portail lexical CNRTL](https://www.cnrtl.fr/definition/couvent/nom)

Le Word contient du texte éditable avec ses couleurs et des signets discrets pour les syllabes. L’aperçu et le PDF ajoutent les arcs à partir de la position de ces syllabes après pagination, en utilisant le même PDF pour la relecture et le téléchargement. La correction d’un paragraphe dans l’atelier régénère ce rendu et conserve le dernier PDF validé. Après une modification dans Word, importer le DOCX modifié avec les réglages effectifs du profil pour produire un PDF actualisé. Les couleurs générées suivies par signet et les styles de phonèmes générés sont recalculés au réimport. Les Word produits avant ce suivi peuvent contenir des couleurs directes dont l’origine est inconnue. Le moteur relève l’interligne des paragraphes annotés à 1,25 au minimum pour ménager la place des arcs. Le repère `[AB]` est exclu des annotations.

Pour revoir un fichier obtenu avec l’ancienne méthode, relancer l’adaptation. L’import d’un ancien Word adapté retire les dessins flottants des arcs avant de recalculer leur emplacement.

## Résultats de la recette

Le document réel de 54 pages en double A5 a été régénéré avec la police Abyssinica SIL à 23 points et un interlettrage de 2 points. Les caractères sont restés dans le même ordre sur chacune des 54 pages et à la même hauteur que dans le rendu témoin. Les arcs sont tracés dans leur colonne et les lettres muettes gardent leur couleur. Le cas synthétique force aussi des passages à la ligne et des changements de colonne.

La recette dans Chromium a téléchargé le Word et le PDF depuis **Suivi**. Une correction via l’éditeur a régénéré les arcs de la page, avec le même document paginé dans l’aperçu et le téléchargement.

## Repérage des lignes affichées · #17

Dans **Profils → Aides à la lecture → Repérage des lignes**, choisir **Couleur du texte** ou **Surlignage**, puis **Toutes**, **Une sur deux** ou **Une sur trois**. La palette suit l’ordre des lignes marquées. En double A5, le motif commence en haut de chaque colonne. Il recommence sur chaque feuille. Les repères de pagination de PEP45 et les titres en blanc sur bandeau sont exclus.

1. Créer un profil en DejaVu Sans 18 points, format **A4 portrait**. Choisir **Surlignage**, **Une sur deux** et une couleur jaune. Adapter un paragraphe assez long pour revenir à la ligne plusieurs fois.
2. Refaire le même essai en **Double A5** et augmenter la police à 24 points. Dans **Suivi → Télécharger le PDF**, contrôler les nouvelles lignes affichées et la reprise du motif en haut de chaque colonne. Pour le motif jaune, vert et bleu, choisir **Toutes** et régler les trois couleurs dans cet ordre.
3. Choisir **Couleur du texte** et essayer deux couleurs contrastées. Activer aussi le marquage des lettres muettes. Le repérage colore le texte sombre ordinaire et les lettres déjà codées gardent leur couleur.

Le calcul intervient sur le PDF paginé. L’aperçu et le PDF téléchargé utilisent le même rendu. Une correction dans l’éditeur déclenche un nouveau calcul sur les lignes affichées. Le Word éditable conserve les réglages typographiques et les marques par caractère.

La recette de ce lot compare les positions des caractères et la présence des figures sur 54 pages en double A5, dans les deux modes. Dans Chromium, le même Word a été adapté en A4 portrait à 18 points et en double A5 à 24 points. Les deux PDF ont été téléchargés depuis Suivi.

La première page de *Lecture Piano* du profil Odéon a aussi été adaptée avec un surlignage jaune une ligne sur deux. Le serveur de recette a rendu le PDF en DejaVu Sans en remplacement de Luciole. Le motif a été calculé sur ce rendu.

## Recette de conservation et de correction du 18 décembre

1. Importer la première page d’Odéon, d’Arthur ou de Michel avec le mode **Conserver le codage d’origine**. Les essais de bout en bout utilisent Surya et Qwen. Dans le Word, contrôler une plage colorée à l’intérieur d’un mot et l’exactitude du texte. Dans le PDF, vérifier la même couleur et les repères demandés par le profil.
2. Pour Michel, examiner les alertes de couleur et comparer les passages de plusieurs encres à la page source. La couleur est reprise quand elle peut être associée à un bloc avec une encre dominante distincte du fond. Les mélanges non attribuables restent signalés. Les familles script reconnues sont conservées dans le Word. La disponibilité locale de ces familles détermine leur rendu dans le PDF.
3. Valider le PDF d’une adaptation de recette, puis corriger un paragraphe et augmenter le corps ou passer en double A5. Comparer les retours à la ligne, les arcs et les repères sur le PDF courant. Vérifier que le téléchargement du dernier PDF validé reste identique avant une nouvelle validation.
4. Préparer les polices dans la configuration Fontconfig du processus qui rend le PDF. La recette locale a utilisé les familles Arial et Verdana présentes sur le poste Windows et la version de Luciole distribuée par CTAN. Les six variantes contrôlées dans le PDF sont les trois familles en romain et en gras. Vérifier la présence de la police incorporée dans les ressources PDF et la substitution signalée quand une famille manque. [Distribution Luciole sur CTAN](https://www.ctan.org/pkg/luciole)

## Relecture d’Odéon et d’Arthur

- **Odéon, *Lecture Piano*, page imprimée 66.** Les nombres de 18 à 195 dans la marge indiquent le nombre cumulé de mots lus pour l’exercice de fluence. La règle actuelle s’appuie sur le texte natif du PDF et cherche au moins quatre nombres croissants alignés en marge gauche sur une page portant « Lecture par niveau » ou « Lecture de fluence ». Comme dans le Word de référence, ces compteurs sont écartés du corps de l’adaptation. En double A5, le PDF passe de cinq à trois feuilles. Vérifier que les numéros d’urgence 15, 112, 18 et 17 restent dans la section « Alerter ».
- **Arthur, `23_FicheOrthoBRUT.pdf`, première page.** Surya analyse la mise en page entière de ce PDF mixte riche en texte natif et en tracés. La fusion avec le texte natif regroupe les petits fragments avec la ligne correspondante avant de restituer les paragraphes. Vérifier que « j’ajoute un e. » et « au féminin en trice. » restent dans leurs phrases, puis que les quatre libellés du tableau restent associés à leur vocabulaire. Le réglage **Ajuster les tableaux** est activé pour ce contrôle du PDF au corps du profil.

Les deux parcours ont été rejoués avec Surya 2.5 et Qwen. Le contrôle porte sur le Word reconstruit et sur l’aperçu paginé.
