# Aides à la lecture dans PEP45

Proposition pour les issues #22 et #23. Le périmètre couvre les arcs syllabiques, les lettres muettes, les phonèmes, la colorisation des mots et celle des syllabes. L’application continue à produire le Word dans le worker local. Le même profil doit donner les mêmes annotations sur un texte inchangé avec la même version des règles.

## Exigences et corpus

Le CDC PLANET, page 2, demande des arcs sous les syllabes, un choix de couleur pour les lettres muettes, des couleurs ou styles Word par phonème et la colorisation des mots et des syllabes. Les classeurs locaux précisent plusieurs réglages à reproduire.

| Profil | Vérification prévue |
| --- | --- |
| Arthur | Générer les arcs et atténuer les lettres muettes sur la fiche d’orthographe. Vérifier que les mots et les espaces sont préservés. |
| Éric | Combiner la couleur des syllabes et le repérage des phonèmes en gardant les consignes, nombres et figures. |
| Lucie | Repérer les lettres muettes et le son étudié dans Pilotis. Dans une leçon sur /f/, traiter les graphèmes f et ph en fonction de leur son. Préserver les zones à compléter. |
| Michel | Vérifier les palettes syllabiques sur le PDF et leur comportement en double A5. |
| Paul | Vérifier les phonèmes sélectionnés en présence de capitales, de nuances de gris et d’espaces de réponse. |
| Odéon | Respecter le codage phonétique présent dans la source et vérifier la coexistence avec la coloration des syllabes. Le motif par ligne relève de l’issue #17. |
| Pierre | Reproduire l’alternance rouge/noir sur les mots et contrôler la règle de syllabes sur un mot sur deux. |

L’annexe Stéphanie prévoit une cadence pour les syllabes, avec des regroupements de un, deux ou trois mots. Certaines cellules marquées X donnent le principe sans détailler la couleur, le phonème ou la façon de combiner les repères. Les références et le transcripteur servent à fixer ces valeurs. À défaut, l’écran affiche les réglages réellement choisis dans le profil.

## Place dans l’architecture

```text
PDF ou DOCX
  → extraction, OCR et structure selon le document
  → reformulation de la consigne si le profil la demande
  → repérage des syllabes, lettres muettes et graphèmes
  → mise en forme Word
  → rendu, relecture et corrections
```

Ajouter au backend un module d’analyse français et un module d’application des marques Word. L’analyse prend le texte corrigé d’un bloc et rend des intervalles dans le texte original, avec le type de marque, la position et le motif d’une éventuelle ambiguïté. Les séquences concaténées doivent restituer exactement la chaîne reçue. Le même travail s’applique aux paragraphes natifs du DOCX et aux blocs reconstruits d’un PDF. L’analyse peut être répétée en mémoire après une correction de texte et l’aperçu Word est régénéré par le chemin actuel. Les paramètres du profil restent enregistrés dans la base et dans la copie de profil de chaque tâche.

En Word, découper les *runs* de texte sur les frontières pertinentes, conserver les propriétés existantes et appliquer les couleurs ou les styles de caractères. Les hyperliens, champs, formules, traits de réponse et images conservent leur structure. Les passages protégés, comme les mots qu’un exercice demande de repérer ou les syllabes à compléter, sont exclus si une marque risque de révéler la réponse. Quand des couleurs d’origine sont demandées, le DOCX permet de conserver les propriétés disponibles. Pour un PDF, vérifier que les couleurs sont localisées au bon segment, par extraction native ou mesure du visuel selon le cas. Le code actuel peut fusionner plusieurs mots et leurs styles dans un bloc lors de l’extraction PDF. Le mode de conservation devra signaler les couleurs dont la position n’est pas récupérable.

Prévoir des options distinctes dans « Aides à la lecture », avec aperçu sur le texte saisi. Une palette s’applique aux mots ou aux syllabes suivant le mode et la cadence. Les arcs sont indépendants de la palette. Pour un même segment, les styles pédagogiques protégés ont priorité, puis le codage phonétique source en mode conservation, puis les marques explicites des lettres muettes et phonèmes, puis la couleur d’alternance. Montrer les conflits dans l’aperçu. Vérifier la lisibilité lorsque le profil demande des nuances de gris. Les deux modes d’alternance peuvent être combinés par une règle explicite du profil, par exemple ne coloriser les syllabes que dans un mot sur deux. La ponctuation et les nombres ne font pas avancer une séquence de mots.

## Choix du moteur

| Approche | Intérêt | Limite |
| --- | --- | --- |
| Analyseur pédagogique local de la famille LireCouleur | Offre un point de départ pour les syllabes écrites/orales, les phonèmes et les graphèmes. Le port syllabify-fr expose des paires code phonétique et lettres. Sur CPU et intégrable derrière une interface locale. | Tester la version, les variantes françaises et les cas ambigus du corpus. Vérifier la licence de la version et des données retenues avant intégration ou distribution. |
| Lexique français et règles d’alignement | Ressource de référence pour les prononciations, catégories et nombres de syllabes. Peut aider à vérifier des résultats ou compléter des exceptions. | La prononciation seule ne fournit pas nécessairement les positions de toutes les marques dans l’orthographe. L’alignement et la convention pédagogique restent à vérifier. |
| LLM généraliste ou spécialisé | Peut aider à choisir entre deux prononciations lorsque la phrase suffit, par exemple le nom « couvent » et le verbe « couvent ». | Demande des données annotées et une mesure des erreurs. Un modèle à lui seul ne rend pas les arcs et n’applique ni palette, ni format Word. |

Proposition. Tester d’abord un moteur pédagogique local comme candidat, par blocs de texte, et le confronter aux exemples annotés par PLANET. Garder les sorties et les exceptions versionnées. Laisser les cas incertains sans marque et les faire apparaître en relecture. Le mécanisme doit distinguer un véritable graphème muet d’une lettre qui contribue à un digramme. Le h de « photo » contribue à ph et ne doit pas recevoir un marquage de lettre muette isolée. Les familles telles que « parlent » et « prudent » démontrent pourquoi une règle uniforme sur -ent serait insuffisante. Retenir un arbitrage optionnel à partir de Qwen seulement si le banc d’essai révèle un gain sur les cas incertains et si ce gain est validé. Ce lot ne requiert pas de nouveau modèle ni de fine-tuning.

- [LireCouleur et ses capacités de traitement hors ligne](https://lirecouleur.forge.apps.education.fr/)
- [API de syllabify-fr et licence de son implémentation](https://docs.rs/crate/syllabify-fr/latest)
- [Base lexicale et phonologique Lexique](https://www.lexique.org/?lang=en)
- [Propriétés de caractères dans Open XML](https://learn.microsoft.com/en-us/office/open-xml/word/working-with-runs)

## Vérification des arcs

Le marquage coloré vit dans le texte Word. L’arc est un objet graphique dont la position dépend du rendu de la syllabe. Vérifier séparément un prototype d’arc vectoriel lié au texte dans Word et un tracé calculé sur la pagination effectivement rendue par LibreOffice pour l’aperçu. Un tracé dérivé du PDF ne se déplace pas après une modification manuelle dans Word. Pour accepter cette fonction, produire un arc exactement sous la bonne syllabe dans le document retenu, puis vérifier la cohérence après changement de police, retour à la ligne, passage en double A5 et régénération. Tester les descendantes, les apostrophes, les accents et l’espacement. Si les arcs exacts ne suivent pas le texte de manière fiable dans le DOCX, présenter ce résultat à PLANET pour arbitrer le livrable Word et le rendu paginé. Un soulignement ondulé est seulement un test de compatibilité et ne valide pas les arcs.

## Ordre des lots et recette

1. **Colorisation des mots.** Ajouter palette et cadence et conserver le texte, la ponctuation, les espaces et les styles protégés. Contrôler l’alternance rouge/noir du Word de Pierre.
2. **Segmentation et couleurs des syllabes.** Évaluer les conventions écrites et orales. Tester une alternance et une cadence sur plusieurs mots, puis l’appliquer dans le DOCX reconstruit comme dans le DOCX natif.
3. **Lettres muettes.** Ajouter une couleur et la détection des segments muets sur le même moteur. Contrôler Arthur et Lucie, y compris les finales en -ent et les digrammes.
4. **Phonèmes.** Choisir les phonèmes et leurs couleurs ou styles Word. Contrôler /f/, les homographes, les champs où le code d’origine doit rester visible, ainsi que les combinaisons avec les syllabes.
5. **Arcs.** Faire la vérification des supports graphiques dès le début, puis intégrer le rendu retenu avec la segmentation validée. Comparer les arcs à la fiche Arthur dans l’aperçu et dans Word après changement de largeur.
6. **Recette transversale.** Charger les profils anciens sans nouvelle marque. Activer les cinq aides sur des extraits représentatifs et contrôler les consignes, les blancs, les chiffres, les hyperliens, les tables, les couleurs originales, les pages doubles A5 et les corrections dans l’éditeur. Pour les cas d’ambiguïté, mesurer les marques correctes, les marques erronées et les abstentions. Faire valider les valeurs pédagogiques dans les profils de référence.

Chaque fonctionnalité suit le développement piloté par les tests et fait l’objet d’un commit distinct après validation. Les données réelles restent dans le corpus local, et les tests automatisés utilisent des exemples synthétiques ou autorisés.
