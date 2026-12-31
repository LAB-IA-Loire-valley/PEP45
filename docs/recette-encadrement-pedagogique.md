# Adapter les repères pédagogiques et les consignes

La priorité 1 couvre le gras et le soulignement d’origine pour les issues #24 et #27. Les deux réglages de profil fonctionnent indépendamment. Les anciens profils qui activent l’encadrement du gras conservent ce réglage.

## Recette DOCX et PDF

1. Depuis `server/`, exécuter `uv run --locked alembic upgrade head`, puis redémarrer l’API et le worker. Ouvrir l’atelier en suivant le [parcours web](parcours-web.md).
2. Créer un DOCX avec « Recopie les mots en gras. » puis « Le chat et le chien dorment. » dans le paragraphe suivant. Mettre uniquement **chat** en gras. Ajouter « Entoure les mots soulignés. » puis « Le lapin et le renard courent. » dans le paragraphe suivant. Souligner uniquement « renard ».
3. Activer **Mettre en gras**. Dans **Repères de l’exercice**, choisir **Encadrer** pour **Gras d’origine** et **Surligner en noir** pour **Soulignement d’origine**. Adapter le fichier, puis vérifier qu’il indique « Recopie les mots encadrés. » et « Entoure les mots surlignés en noir. ». Tout le texte est en gras. Seul « chat » est encadré. Seul « renard » apparaît en blanc sur fond noir.
4. Essayer aussi le rendu **Souligner**. Pour le parcours PDF source, exporter le DOCX d’origine en PDF, l’importer et répéter la vérification dans le Word et l’aperçu PDF. Régénérer les repères depuis les réglages de l’éditeur et valider le PDF final.
5. Pour contrôler le signalement, préparer une consigne sur le gras suivie d’un paragraphe entièrement en gras. Préparer aussi un exercice qui distingue des mots en gras et d’autres soulignés, puis choisir le même rendu pour les deux. Vérifier que les références de la consigne sont conservées et que le passage est signalé par un commentaire dans Word et par une alerte de page pour les imports PDF.

## Recette sur scan

Utiliser une image nette avec la consigne puis les mots sur une ligne séparée. Tester d’abord un seul mot en gras parmi plusieurs mots ordinaires et un soulignement court sous un mot. Refaire le test sur une capture moins nette ou une mise en forme uniforme. Quand le contraste est insuffisant, le passage demande une relecture. Le gras du PDF natif s’appuie sur la police et le soulignement sur la position du tracé. Sur un scan, l’épaisseur visible des lettres et le trait sous le mot servent d’indices.

La mise à jour automatique couvre des formulations explicites, par exemple « les mots en gras » et « les lettres soulignées », lorsque le support est identifiable dans le paragraphe suivant. Les associations à établir sur plusieurs blocs, les résultats OCR incertains et les repères qui deviendraient indiscernables doivent être contrôlés. Les anciennes adaptations PDF dont la structure enregistrée ne contient pas les repères doivent être réimportées pour les détecter. La page Michel du corpus teste des références aux couleurs, traitées dans le lot sur le codage couleur source.
