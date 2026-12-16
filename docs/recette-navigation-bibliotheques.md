# Bibliothèques et navigation

Fonctionnement validé le 14 décembre 2026, recette terminée le 15 décembre 2026. Le lot reste sur `feature/outillage-profils` avant validation des commits.

## Profils

Ouvrir **Profils**. La recherche interroge le serveur à chaque modification du champ et annule la requête précédente. Les résultats se chargent par lots de 20. Le bas de la liste déclenche le lot suivant. **Afficher la suite** reste disponible au clavier et en cas d’absence d’observation du défilement.

Les actions d’édition et de suppression utilisent des icônes avec nom accessible et infobulle. La corbeille ouvre une confirmation nommant le profil. Une erreur de suppression laisse le profil visible et permet de réessayer. Les adaptations conservent leur copie des réglages du profil supprimé. Les entrées de liste, les notifications et la suppression sont animées, avec respect des mouvements réduits.

Le sélecteur d’import charge les 20 premiers profils. **Parcourir tous les profils** ouvre la bibliothèque pour rechercher et utiliser un profil au-delà de cette première sélection.

## Adaptations enregistrées

**Suivi** consulte l’historique conservé par le serveur pour l’équipe du prototype. La recherche porte sur le nom du fichier, le profil utilisé ou l’ISBN/EAN. La pagination utilise un curseur pour conserver un ordre stable, avec les tâches les plus récentes en premier. Les tâches actives de la liste continuent d’être suivies.

Le nom de fichier est conservé pour les nouveaux traitements. Les anciennes lignes qui ne contiennent pas cette information affichent « Adaptation » suivi d’une partie de leur identifiant. Leurs profils et résultats restent disponibles.

## Raccourcis

Le bouton Accueil ouvre Adapter en conservant le document en préparation. Le bouton clavier affiche l’aide. Les raccourcis de navigation sont suspendus quand une fenêtre de dialogue est ouverte.

| Raccourci | Action |
| --- | --- |
| Alt + 1 | Adapter |
| Alt + 2 | Profils |
| Alt + 3 | Suivi |
| Alt + Accueil | Accueil |
| Ctrl + S ou Commande + S | Enregistrer les corrections dans l’éditeur |
| Alt + flèche gauche ou droite | Page source précédente ou suivante dans l’éditeur |
| Échap | Fermer les suggestions ou une fenêtre de dialogue |

Le changement de page de l’éditeur conserve la procédure d’enregistrement des corrections. Une erreur empêche de quitter la page. Les alertes de révision concurrente restent traitées par l’API.

## Vérifications

154 tests serveur et 25 tests client réussis. Formatage, lint et compilation réussis. Les tests couvrent les curseurs, la conservation de l’historique après suppression d’un profil, la recherche sans réponse périmée, l’ajout d’un lot à la liste et l’enregistrement au clavier.

La recette réelle dans Chromium a chargé 25 profils et 40 adaptations sur plusieurs lots. Elle a vérifié la recherche, la modification et la suppression confirmée d’un profil synthétique, les raccourcis des trois vues, l’accueil, l’aide clavier et l’absence de débordement à 390 pixels. Les neuf profils synthétiques créés pour ce contrôle ont été supprimés. Aucune erreur JavaScript observée. Les captures restent hors Git dans `storage/recette-web/bibliotheques/`.

Les raccourcis Alt + gauche/droite ont aussi été vérifiés sur les pages de Florence. Ctrl + S a enregistré une correction sur le document synthétique, retrouvée dans le DOCX téléchargé. Alt + Accueil a ramené à Adapter. Les contrôles attendent la fin du chargement d’une page avant d’en demander une autre.
