# Fermer les issues lors d’une fusion dans dev

Dans la description d’une PR, écrire une ligne `Closes #21` pour chaque issue entièrement résolue. Utiliser `Refs #15` pour une contribution partielle. L’automatisation ne traite que les issues ouvertes du dépôt et les PR fusionnées dans `dev` depuis une branche du dépôt.

Le workflow `.github/workflows/close-issues-dev.yml` doit être présent sur la branche par défaut, `main`, avant de pouvoir se déclencher. Il lit la description de la PR comme une donnée et n’exécute aucun fichier de sa branche.
