# Recette Surya sur le serveur RTX

L’atelier de recette sur `http://127.0.0.1:15182` utilise Surya 2.5. Le tunnel peut être ouvert depuis le poste de travail avec cette commande.

```sh
ssh -p 43 -N -L 127.0.0.1:15182:127.0.0.1:5182 nathan@10.0.18.215
```

Dans **Adapter**, importer le PDF brut, choisir le profil de recette et saisir les pages physiques. Lancer l’adaptation puis télécharger le Word dans **Suivi**. Les alertes de mise en page utilisent les numéros de page du fichier source.

| Manuel | Pages | Contrôle |
| --- | --- | --- |
| *Maths en CE2*, Florence | `1-2` | Lire `30. CERCLES`, retrouver les serpents et leurs mesures, puis les six divisions avec les pointillés. |
| *Le monde de Cléo*, Baptiste | `4,9,20` | Vérifier les quatre tableaux éditables des deux pages de conjugaison et relire le contenu des cellules. |
| *Lecture Piano*, Paul | `1` | Vérifier le titre `ill` et les quatre zones pointillées sous leurs consignes. |
| *Les nouveaux outils pour le français CM2*, Michel | `1` | Retrouver l’en-tête du PDF, le texte du fac-similé et l’illustration. |

## Fonctionnement sur le serveur

Le moteur Surya utilise les poids GGUF BF16 du benchmark et écoute sur `127.0.0.1:11441`. Les fichiers d’installation sont sous `/mnt/partition_secure/pep45-models/surya-2.5`. Le moteur tourne dans la session `pep45-surya`. Le worker de recette accède au moteur par le SDK Surya dans un environnement Python dédié. Il est configuré par `PEP45_SURYA_PYTHON` et `PEP45_SURYA_PORT` dans le lanceur de recette.

Après un arrêt de la session, relancer le moteur depuis le serveur avant de soumettre les documents.

```sh
surya_dir=/mnt/partition_secure/pep45-models/surya-2.5
tmux new-session -d -s pep45-surya -n engine "$surya_dir/start-engine >>$surya_dir/logs/engine.log 2>&1"
curl --fail http://127.0.0.1:11441/health
```

PDFium extrait les objets natifs des pages illustrées. Surya reconnaît les pages sans texte visible exploitable et les régions raster des pages mixtes. Le worker conserve le texte natif à l’endroit où deux extractions se recoupent, et garde les répétitions situées ailleurs. Tesseract prend le relais quand Surya échoue. Qwen4 reçoit l’image de la page et les blocs reconnus pour proposer des rôles et des associations. Les propositions invalides laissent l’ordre des blocs source et déclenchent une alerte dans **Suivi**.

Le Word utilise les tableaux éditables, l’image source pour les formules et les figures, et les styles du profil. Les tableaux et les associations signalées demandent une relecture. La recette de la chaîne complète décrit les contrôles sur les recadrages et la reformulation activée dans le profil. [Recette de la chaîne complète](recette-pipeline-adaptation.md)
