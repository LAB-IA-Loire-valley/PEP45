# Conserver un dessin dans le Word d’adaptation

Ce premier cas couvre une image isolée sur une page PDF qui contient aussi du texte natif visible. Les positions des mots reconnus et de la figure servent à replacer la figure dans le Word. Le scénario vérifie la première étape des issues #16, #26 et #34.

## Essayer depuis l’atelier

1. Démarrer l’API, le worker et le client depuis la branche `feature/structure-document` en suivant le [parcours web](parcours-web.md). Le worker a besoin de Tesseract et de la langue française.
2. Créer un profil Arial 22, interligne 1,5. Importer `storage/recette-web/figure-source.pdf` s’il a été préparé localement.
3. Lancer l’adaptation et ouvrir le Word téléchargé. La phrase « Observe le dessin. » précède le triangle bleu. La question « Combien de sommets ? » est placée après le dessin. Vérifier la forme et la couleur en comparant avec le PDF source. Sélectionner la question dans Word pour vérifier qu’elle est éditable.

Pour recréer le PDF synthétique depuis `server/` avec l’environnement existant :

```sh
PYTHONPATH=tests .venv/bin/python -c 'from pathlib import Path; from ocr_samples import build_illustrated_page; p = Path("../storage/recette-web"); p.mkdir(parents=True, exist_ok=True); (p / "figure-source.pdf").write_bytes(build_illustrated_page())'
```

## Pages entièrement scannées

Quand le moteur OCR lit une page et qu’aucune figure isolée n’a pu être récupérée, le Word ajoute **Visuel original — page source N** après le texte éditable correspondant. L’image de la page conserve les dessins, les couleurs et leur disposition pour la consultation et la relecture.

Pour essayer sur le manuel de Baptiste, importer `le monde de cleo BRUT.pdf` et commencer par la page physique 9, numérotée 20 dans le manuel. Dans le Word, vérifier le texte éditable et l’image avec les deux colonnes **Féminin** et **Masculin**. Sur un traitement complet, vérifier un visuel pour chacune des 22 pages source. La reconstruction des colonnes et la réintégration individuelle des figures du scan restent à traiter.
