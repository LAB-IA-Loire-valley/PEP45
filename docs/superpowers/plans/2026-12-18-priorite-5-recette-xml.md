# Priorité 5 — Plan d’implémentation de l’import XML

> Suivre les étapes avec `superpowers:executing-plans` après validation du périmètre. Chaque étape commence par une vérification qui reproduit l’écart et se termine par un résultat testable.

**Objectif.** Recetter un DTBook réel de PLANET depuis l’import jusqu’au Word éditable et au PDF validé. Corriger les écarts observés et traiter les formules courantes si le corpus en contient.

**Architecture.** Aujourd’hui, `read_dtbook` lit le XML et les médias du ZIP et le worker passe le document Word à `WordFormatter.format_document` avec le profil de la tâche. LibreOffice produit le PDF de travail et le parcours **Suivi** valide le résultat. La proposition ajoute une passe d’adaptation ciblée sur les consignes et les supports visuels qui demandent une interprétation, détaillée à l’étape 4.

**Outils.** `lxml`, `zipfile`, `python-docx`, LibreOffice et `pytest`, déjà utilisés par le projet. Si le lot formules est activé, produire des équations natives de Word en Office Math (OMML) avec les outils existants.

**Sources.** Le CDC demande l’import XML à la page 2 et ne précise aucun schéma. L’issue #15 identifie DTBook 2005-3 comme premier format livré. Le contexte du projet demande une recette sur un vrai fichier PLANET. [CDC](../../CDC/2026%2006%20PLANET%20-%20CDC%20IA%20TA.pdf) · [Issue #15](https://github.com/LAB-IA-Loire-valley/PEP45/issues/15) · [Recette actuelle](../../recette-export-final-dtbook.md)

**État initial.** L’import accepte déjà un DTBook 2005-3 `.xml` seul ou un `.zip` contenant un livre et ses images. Le socle conserve titres, listes, repères de page, tableaux, fusions, légendes et textes alternatifs dans le Word. La recette est synthétique. Le corpus local consulté ne contient aucun DTBook réel identifié. Toute formule MathML provoque actuellement un refus du document.

**État de la mise en œuvre.** Le périmètre a été validé pour la branche `feature/recette-xml`. Le parcours synthétique, les erreurs d’import et l’adaptation ciblée ont été vérifiés. La recette terrain et l’étape MathML attendent un fichier PLANET autorisé. [Résultats de recette](../../recette-export-final-dtbook.md#vérifications-effectuées)

## Périmètre proposé

- Couvrir le DTBook 2005-3 et ses images incluses, dans le parcours **Adapter → Suivi → Valider le PDF**. Conserver les sorties Word et PDF et la référence ISBN/EAN facultative.
- Lire le texte, les structures et les associations déclarées dans le XML, puis appliquer les règles explicites du profil par code. Pour l’adaptation qui demande une interprétation, proposer Surya 2.5 sur les images porteuses de texte, Qwen en vision sur les supports visuels ambigus et Qwen 4 en mode texte pour simplifier les consignes quand le profil l’active.
- Exécuter l’import hors réseau, préserver les limites actuelles de volume et d’images, conserver les sources PLANET hors Git et utiliser des fixtures synthétiques en CI.
- Réserver le lot MathML aux formes rencontrées dans un échantillon autorisé, avec un périmètre maximal détaillé à l’étape 3. Un format XML propre à un éditeur sera cadré à partir d’un exemplaire et de son schéma. L’export XML et l’éditeur de comparaison XML par page feraient l’objet de lots distincts.

## 1. Recetter l’import sur un fichier réel

**Fichiers.** `server/tests/test_dtbook.py`, `server/tests/test_job_api.py`, `docs/recette-export-final-dtbook.md`. Pour chaque écart confirmé, corriger `server/src/adapters/dtbook/reader.py` s’il concerne la lecture et réutiliser les règles de composition Word si l’écart apparaît à l’application du profil.

- [ ] Inventorier un fichier PLANET autorisé et, si elle existe, son adaptation de référence. Relever le schéma et sa version, les repères source, les images et légendes, les tableaux et les formules. Pour les vérifications reproductibles, créer un DTBook synthétique qui représente ces structures sans reprendre le contenu du document.
- [ ] Faire l’aller complet dans l’atelier avec un profil PLANET. Comparer dans l’ordre les titres et paragraphes, les repères source, les cellules et leurs en-têtes, chaque figure et la légende associée. Vérifier les textes alternatifs dans le Word. Contrôler dans le PDF paginé la lisibilité au corps du profil, notamment en double A5, puis valider et télécharger le PDF final.
- [ ] Pour chaque écart constaté, écrire un test de régression qui isole la structure perdue avant de la corriger. Étendre le test HTTP du ZIP illustré pour vérifier que `POST /adaptations/jobs` renvoie `202`, que le Word conserve le repère `Page source 12`, la cellule `12 cm` et l’image avec le texte alternatif `Cercle`. Vérifier que le PDF final renvoie `409` avant validation, puis `200` après `POST /adaptations/jobs/{id}/validate-pdf`.
- [ ] Rejouer `pytest tests/test_dtbook.py tests/test_job_api.py -k dtbook` et documenter les vérifications sur les deux sorties. Le cas synthétique permet d’avancer dans l’attente d’un fichier réel. La recette PLANET est acquise après comparaison du fichier réel et de ses rendus.

## 2. Rendre les échecs d’import compréhensibles

**Fichiers.** `server/src/adapters/dtbook/reader.py`, `server/tests/test_dtbook.py`, `server/tests/test_job_api.py`. Réutiliser `InvalidDocument`, `DocumentTooLarge` et l’affichage d’erreur existant de **Suivi**.

- [ ] Écrire des tests unitaires avec un XML mal formé, un DTBook d’une autre version, un ZIP contenant deux livres DTBook valides et une image référencée absente. Pour le XML seul et le ZIP à un seul fichier XML, attendre la même cause précise. Pour deux livres, attendre un message qui demande un seul livre. Pour un livre accompagné d’un XML auxiliaire, vérifier l’import du livre. Pour l’image absente, attendre la mention de son nom `cercle.png`. Ajouter un cas avec une image pointant vers une ressource externe et vérifier le refus de la référence.
- [ ] Dans `read_dtbook(source: bytes)`, propager l’erreur précise de `_parse` quand le ZIP contient un seul XML. Dans un ZIP contenant plusieurs XML, continuer à sélectionner l’unique DTBook valide. En cas d’ambiguïté, demander une archive contenant un seul livre. Ajouter le nom du fichier attendu à l’erreur de média manquant.
- [ ] Dans le test HTTP d’un ZIP avec image absente, vérifier que le worker rend l’adaptation `failed`, que `job.error` indique l’image attendue et qu’aucun résultat final n’est disponible. Confirmer l’affichage du message dans **Suivi**, puis rejouer `pytest tests/test_dtbook.py tests/test_job_api.py -k dtbook`.

## 3. Ajouter les formules effectivement rencontrées

**Condition proposée.** Activer ce lot avec un exemple DTBook contenant des formules à traiter. Les limites de la première version couvrent les symboles et groupements, les fractions, les exposants, les indices et les racines carrées. Toute structure supplémentaire trouvée dans le corpus revient à la validation du périmètre.

**Fichiers.** `server/src/adapters/dtbook/reader.py`, `server/src/adapters/dtbook/dtbook_math.py`, `server/tests/test_dtbook.py`. L’interface proposée `to_office_math(node: etree._Element) -> etree._Element` produit un élément `m:oMath` pour les constructions prises en charge.

- [ ] Écrire un test avec une formule en ligne représentant `1/2` comme une fraction, et les formes réellement présentes dans le fichier de recette. Vérifier l’ordre des éléments Office Math et les textes qui encadrent la formule. Tester le refus explicite d’une structure hors périmètre, par exemple `mtable`, sans aucun résultat partiel.
- [ ] Appeler la même conversion locale depuis `_inline` et `_block` selon l’emplacement de la formule. Utiliser le namespace MathML et une liste fermée de balises prises en charge. Lever une erreur compréhensible pour une formule non convertible et indiquer le recours à la version PDF. La conversion conserve la forme mathématique et reste déterministe.
- [ ] Rejouer `pytest tests/test_dtbook.py`. Ouvrir le Word de recette pour éditer l’équation, puis contrôler la fraction, les indices et les autres formes effectivement couvertes dans le PDF rendu au corps du profil. Vérifier leur lisibilité en A4 et en double A5 avant de valider le support MathML.

## 4. Ajouter une adaptation par IA ciblée

**Décision à valider.** Étendre la priorité 5 à l’adaptation de consignes et de visuels sur une source DTBook. Aujourd’hui, le worker appelle les adaptateurs Surya et Qwen dans la branche PDF. Le lecteur DTBook traite déjà le texte et les relations déclarées par balises.

**Intégration.** Garder `read_dtbook` indépendant des modèles. Dans le parcours XML du worker, exploiter des consignes identifiées et des images du ZIP avec leur contexte immédiat. Réutiliser la configuration des trois rôles et les contrôles existants de `surya_reader.py`, `ollama_vision.py` et `ollama_text.py`. L’environnement de recette utilise le tag local `qwen4:35b-a3b-q4_K_M` pour les appels vision et texte, tracés séparément. [Configuration de recette](../../recette-exercices.md#configuration-de-recette)

- [ ] Pour une image liée à un exercice dont la légende ou la description est absente, soumettre le support à **Surya 2.5** pour repérer et lire d’éventuels libellés, puis à **Qwen Vision** avec la consigne et le texte détecté pour qualifier le contenu et signaler une association incertaine. Conserver l’illustration d’origine dans la sortie. Un lien déclaré dans le XML reste la référence. Faire apparaître les incertitudes de l’analyse dans **Suivi**.
- [ ] Lorsque `simplify_instructions` est activé, envoyer à **Qwen 4 Texte** les consignes identifiées avec une confiance suffisante et compatibles avec les protections du pipeline. Vérifier `Tu dois entourer 12 cm.` → `Entoure 12 cm.` et le rejet d’une proposition modifiant l’action, les nombres, les unités ou les blancs de réponse. Préserver la consigne source et demander une relecture si le contrôle échoue. Vérifier aussi un document textuel ordinaire avec le réglage désactivé et des images déjà correctement décrites, pour couvrir le coût des appels inutiles.
- [ ] En recette locale, traiter un DTBook illustré contenant une consigne simplifiable et une figure à interpréter. Vérifier dans les journaux les trois appels justifiés et contrôler le Word et le PDF. Mesurer le temps ajouté par l’analyse visuelle. Utiliser des doublures de tests en CI pour contrôler le routage, la conservation de la source et les réponses invalides.

## Points à contrôler en recette

| Cas | Résultat attendu |
| --- | --- |
| XML auxiliaire dans le ZIP | Si un seul livre DTBook est valide, l’archive s’importe. Deux livres rendent l’archive ambiguë. Étape 2. |
| XML illisible ou version différente | Le message explique la cause. Étape 2. |
| Image absente ou référencée à distance | L’échec est visible dans **Suivi** et aucune ressource externe n’est lue. Étape 2. |
| Tableau ou figure en double A5 | Les cellules, l’en-tête et la légende restent associés et lisibles au corps demandé. Étape 1. |
| Formule non convertible | Le traitement échoue explicitement et indique le recours à la source PDF. Étape 3. |
| Visuel peu décrit ou reformulation qui modifie une donnée | La sortie garde le support et le texte d’origine. La relecture signale l’incertitude. Étape 4. |

En fin de lot, lancer les vérifications backend et le parcours PDF de référence avec Surya 2.5 et Qwen. Mettre à jour `docs/context.md` en distinguant les résultats synthétiques, les résultats sur le fichier PLANET et les structures encore non couvertes. Soumettre les changements par étape avant commit, push et fusion, conformément à [AGENTS.md](../../../AGENTS.md).

## Décision demandée

Valider les étapes 1 et 2 pour DTBook 2005-3, l’étape 3 si un échantillon autorisé contient du MathML à prendre en charge et l’ajout de l’IA ciblée décrit à l’étape 4. Un XML d’éditeur pourra être examiné dès sa mise à disposition pour déterminer son schéma et décider du périmètre d’un lot ultérieur.
