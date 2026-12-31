# Outillage des profils et suivi animé

Périmètre validé le 14 décembre 2026. Conserver React et CSS, avec des contrôles accessibles et les trois vues existantes. L’éditeur utilise une navigation interne par sections et un aperçu permanent. Chaque paramètre actuellement appliqué par le moteur dispose d’un widget. Le catalogue des polices provient du serveur, avec recherche et saisie assistée. Les animations respectent la préférence de réduction des mouvements.

Les étapes affichées reflètent les appels exécutés par le worker pour chaque page. Les documents natifs peuvent passer directement à l’analyse visuelle. La reformulation dépend du profil. Les animations ne constituent pas une estimation du temps restant.

- [x] Catalogue local des polices et extension de leur stockage, tests API et validation.
- [x] Progression par page et étape, isolée par tentative, tests worker et API.
- [x] Widgets, recherche de police au clavier et aperçu réactif, tests React.
- [x] Cartes de suivi animées et transitions des vues, contrôle des mouvements réduits.
- [x] Vérifications backend, frontend et navigateur, documentation de recette.

Les commits et la publication de ce nouveau lot attendent la validation du responsable après recette.

## Ajustement validé

Le responsable a validé une page Éditeur dédiée avec deux volets repliables et redimensionnables, un zoom et un panneau de correction latéral. La recette est décrite dans [Éditeur et outils directs](editeur-comparaison.md). Les choix d’interligne et d’interlettrage sont directement visibles. La référence du manuel est accessible sans ouvrir de section.
