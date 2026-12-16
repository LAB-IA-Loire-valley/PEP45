# Couverture fonctionnelle du CDC

État du 15 décembre 2026, sur la branche locale `feature/outillage-profils` et la recette RTX. Cette analyse inclut les travaux en attente de validation Git. Elle repose sur le [CDC PLANET](CDC/2026%2006%20PLANET%20-%20CDC%20IA%20TA.pdf), particulièrement ses pages 2 à 4, les paramètres du domaine et les chemins de traitement actuels. Aucun pourcentage global de conformité n’est attribué.

Le CDC ne définit pas de sous-liste fonctionnelle réduite propre au prototype. Une limitation du prototype à certaines règles doit donc être convenue avec PLANET. Un réglage visible, un test technique réussi ou un bon résultat sur un manuel ne constituent pas une validation de toutes les adaptations du corpus.

## Critères d’adaptation de la page 2

| Exigence | Couverture actuelle | Reste à traiter |
| --- | --- | --- |
| Portrait ou paysage | Partielle | Le PDF reconstruit produit de l’A4 portrait. Le DOCX conserve sa géométrie source. Pas de choix d’orientation dans le profil. |
| A4 paysage, deux colonnes double A5 | Absente | Paramètre et composition correspondante. |
| A3 au besoin | Absente | Paramètre et règle de bascule pour les grands éléments. |
| Verdana, Luciole, Arial | Implémentée avec dépendance d’installation | Les familles sont acceptées et le catalogue local est disponible. Elles sont absentes du serveur RTX de recette et y sont substituées. |
| Conserver le script | Partielle | Conservation de polices reconnues dans le DOCX. La préservation pédagogique depuis un PDF n’est pas garantie. |
| Taille de 14 à 36 points | Implémentée | Vérifier le rendu avec les polices cibles. |
| Nuances de gris | Implémentée pour le texte | La conversion des illustrations ne fait pas partie de cette option. |
| Interligne 1, 1,5, 2 | Implémentée | Contrôles sur des documents réels. |
| Interlettrage 0 à 5 | Implémentée | Contrôles sur des documents réels. |
| Capitales | Implémentée | Contrôler les supports où la forme des lettres est un objet d’apprentissage. |
| Gras | Implémentée | Distinguer le gras global des repères pédagogiques source. |
| Arcs sous les syllabes | Absente | Segmentation et rendu adaptés. |
| Lettres muettes avec choix de couleur | Absente | Identification en contexte et paramétrage. |
| Phonèmes, couleurs ou styles Word | Absente | Identification en contexte et paramétrage. |
| Lignes colorisées, toutes, une sur deux ou trois | Absente | Motifs appliqués aux lignes réellement rendues. |
| Surlignage des lignes avec choix des couleurs | Absente | Paramétrage et rendu par ligne visible. |
| Colorisation des mots | Absente comme règle de profil | Une couleur issue de l’extraction peut être conservée, sans traitement configurable de colorisation des mots. |
| Colorisation des syllabes | Absente | Segmentation, palette et rendu. |
| Double pagination | Partielle | Présente sur les PDF structurés en exercices ou avec page imprimée repérée. Couverture à étendre aux autres parcours. |
| Ajuster l’image d’origine | Partielle | Extraction, recadrage et insertion. Choix de contraste, dimensions et fidélité pédagogique à compléter. |
| Garder l’exercice entier sur une page | Partielle | Groupes, règles Word et détection de certaines coupures. Pas de garantie pour les grands ensembles et toutes leurs figures. |
| Styles Word des titres, énoncés, exercices | Partielle | Styles de titres et rubriques. Styles pédagogiques dédiés et exhaustifs à compléter. |
| Remplacer les repères source gras ou soulignés | Partielle | Encadrement de certains mots en gras dans un DOCX. Le soulignement source et tous les remplacements demandés ne sont pas couverts. |
| Changer la consigne avec le repère | Partielle | Mise à jour de formulations reconnues pour l’encadrement DOCX. Pas de couverture générale des repères et supports. La reformulation par Qwen est un parcours distinct. |
| Choisir Word ou PDF en sortie | Partielle | DOCX téléchargeable. PDF généré pour l’aperçu, sans parcours utilisateur d’export PDF final. |
| Maximum de 2 à 6 exercices par page | Absente | Paramètre et moteur de composition. |
| Repenser les tableaux et épaissir leurs contours | Partielle | Tableaux conservés ou reconstruits. Pas de paramètres complets de recomposition et d’épaisseur de bordure. |
| Note de transcripteur | Absente comme fonction demandée | Note personnalisée, réglage et insertion. Les alertes techniques et commentaires automatiques ne remplissent pas cette fonction. |

## Parcours et phase de prototypage

| Demande du CDC | Couverture actuelle |
| --- | --- |
| Import PDF et DOCX | Disponible. Extraction native, OCR local et analyse visuelle selon le document. |
| Import XML | Absent. Schémas acceptés et règles d’interprétation à définir. |
| Référence ISBN/EAN | Disponible, saisie et validation. Pas de récupération automatique d’un ouvrage depuis son identifiant. |
| Critères saisis manuellement et profils réutilisables | Disponible pour les paramètres implémentés. CRUD, réglages ponctuels et recherche. Le profil ne représente pas encore tous les critères de la page 2. |
| Première version relue, ajustée et validée | Parcours disponible. Comparaison, corrections textuelles et validation par page. Les retouches graphiques et de tableaux se font dans Word. |
| Comparaison aux adaptations humaines annexées | Recettes réalisées sur plusieurs cas. Recette exhaustive du corpus et mesure du temps de retouche encore nécessaires. |
| Quatre retours terrain | Leur réalisation et leur acceptation ne sont pas établies par les tests du logiciel. À organiser et documenter avec PLANET. |
| Comparaison serveur et PC dédiés | Essais RTX réalisés. Comparaison homogène des deux configurations à finaliser. |
| Préconisations matérielles détaillées | À consolider à partir de cette comparaison. |
| Traitements locaux sous contrôle PLANET | Architecture et recette locales. Installation pérenne chez PLANET et validation de l’exploitation encore à mener. |

## Fonctions supplémentaires et décisions de session

Les widgets, animations, raccourcis, recherches au défilement et l’historique facilitent l’usage. Leur présence ne remplace pas les règles d’adaptation manquantes. Le braille, l’audio et la gestion des droits ont été écartés du périmètre actuel en session. Le braille et l’audio ne figurent pas dans la liste des critères de la page 2 du CDC étudié. PowerPoint est une demande de session supplémentaire, sans exigence PPTX nommée dans ce document.

L’absence de plafond de huit pages et le test synthétique de 400 pages ne démontrent pas le débit, la stabilité et la qualité sur 400 pages réelles avec Qwen et plusieurs utilisateurs.

## Suite recommandée

Compléter d’abord la configuration de page et la pagination, le nombre maximal d’exercices, les styles pédagogiques, la note et l’export PDF. Traiter ensuite les règles DYS par familles avec une recette de référence. Étendre les mises en évidence et les tableaux, puis l’import XML selon les formats réellement utilisés. Le responsable tranche l’ordre et le périmètre retenu pour la restitution du prototype.
