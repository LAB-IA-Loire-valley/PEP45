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

Le Word présente le contenu adapté et les figures que le moteur a pu isoler. Pour les pages entièrement scannées, isoler les dessins et les replacer dans leur exercice reste à traiter. Le PDF brut sert de support à la relecture.

Pour essayer sur le manuel de Baptiste, suivre la [recette de reconstruction](recette-reconstruction-manuels.md). La page physique 9, numérotée 20 dans le manuel, contient deux rubriques éditables, **Féminin** puis **Masculin**.
