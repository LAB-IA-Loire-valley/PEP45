# Benchmark des dix profils sur le serveur de recette

Le serveur interroge GitHub toutes les cinq minutes. Il traite les pushs et fusions de NathanBourdere sur `dev` et `main` quand le workflow **Recette serveur** a réussi. Le workflow appelle les contrôles Backend et Client. Une demande de fusion seule ne lance aucun traitement des fichiers réels.

## Installer le contrôle périodique

1. Choisir un répertoire privé sur le volume chiffré, distinct du dépôt et de l’atelier. Installer les fichiers de `server/benchmark/` depuis une révision vérifiée. Le compte du cron doit posséder le répertoire en mode 0700. Donner le droit d’exécution au lanceur `surya-python`.
2. Créer le fichier `.env` en mode 0600 à partir de `.env.example`. Le script lit uniquement les clés attendues et ne lance aucune commande issue de ce fichier. Renseigner les chemins absolus, les ports locaux et le modèle Qwen approuvé. Le dépôt public est lu en HTTPS sans jeton. L’accès SSH reste réservé à l’administration.
3. Préparer `CORPUS/entrees/` et `CORPUS/profils.json` dans le stockage privé. Le manifeste associe dix identifiants de cas à leur source, son empreinte SHA-256, le nombre de pages PDF ou une valeur nulle pour le Word et les réglages du profil. Le nom du fichier doit correspondre à l’identifiant suivi de `.pdf` ou `.docx`. Le script vérifie les dix empreintes avant de créer la première tâche.
4. Mettre à disposition Python 3.12, les dépendances serveur, le SDK Surya, Node, le moteur de lecture et les polices. Installer Git, Bubblewrap, socat, Fontconfig et LibreOffice. Les services Surya 2.5 et Qwen doivent être accessibles sur la boucle locale. Le script utilise les bibliothèques et modèles installés. Vérifier leurs versions après toute modification des fichiers de dépendances.
5. Contrôler la configuration avec `/usr/bin/python3 -Es ci.py` dans le répertoire privé. Installer la ligne suivante dans le cron du compte en remplaçant le chemin et en conservant les autres entrées.

```cron
*/5 * * * * umask 077 && cd /srv/pep45/benchmark && /usr/bin/python3 -Es ci.py >> cron.log 2>&1
```

## Fonctionnement et limites

Après un redémarrage, vérifier les services locaux avant la recette. Le contrôle périodique vérifie que Surya expose le modèle 2.5 et que le modèle Qwen configuré est disponible. Si un moteur manque, il attend le passage suivant du cron avant de créer l’état de la révision. La relance des moteurs reste à la charge de l’administrateur. [Démarrage de Surya](recette-surya.md)

Le contrôle lit les 100 derniers événements de push disponibles via l’API publique. Il vérifie le dépôt, l’auteur, le workflow, la branche, le résultat et l’identifiant complet du commit. Il récupère la branche en HTTPS, vérifie que le commit appartient à son historique et extrait uniquement le serveur de cette révision. Une interruption prolongée ou un volume plus important de pushs peuvent laisser des révisions hors de cette fenêtre.

Le processus de recette dispose d’une base SQLite neuve et d’un dossier de tâches par révision. Le code, les dépendances, les sources et les profils sont montés en lecture seule. Le bac à sable ne possède aucune route vers Internet. Deux relais locaux limitent les échanges aux requêtes de lecture et d’inférence des moteurs. Les fichiers de configuration privés, le dépôt Git, la base de l’atelier et le reste du stockage ne sont pas montés. Le secours Tesseract est désactivé. En cas d’erreur de lecture Surya, le même appel est retenté une fois et comptabilisé. Qwen Texte intervient seulement si le profil demande une reformulation.

Un verrou sérialise les benchmarks. Une révision produit un seul état dans `<branche>-<sha>.json`. Un échec ou une interruption demande une vérification avant toute reprise. Le détail reste dans `runs/<branche>-<sha>/recette.log` et le rapport dans `runs/<branche>-<sha>/resultats/rapport.json`. Le rapport indique les durées, les appels aux adaptateurs, les reprises, la pagination, les tableaux, les images, les polices et les alertes. Pour chaque cas, les champs `dossier`, `word` et `pdf` permettent de retrouver les livrables dans `resultats/taches/`. La mémoire relevée est le pic du processus Python du worker. Les modèles et LibreOffice ont leurs propres processus.

Le rapport confirme la production et l’ouverture des fichiers, avec les pages source attendues. La qualité pédagogique et le temps de retouche se mesurent avec les transcripteurs. Les documents, les profils et les rapports détaillés restent sur le serveur. La rétention est locale et l’espace disponible doit être suivi.

## Vérifier les signets du rendu PDF

Sur le serveur de recette, LibreOffice 7.3.7.2 a produit un PDF sans destinations nommées pour un Word de deux pages contenant quatre signets. LibreOffice 26.2.7.3 a conservé les quatre signets avec la même option d’export. Un signet associe une position du Word à une feuille et à des coordonnées dans le PDF. L’éditeur utilise les deux extrémités d’une page source pour retrouver toutes ses feuilles.

Pour tester un moteur séparé, installer la distribution Linux officielle dans un répertoire privé dédié, vérifier son empreinte et indiquer son répertoire racine dans `LIBREOFFICE_DIR`. Le dossier doit contenir `program/soffice`, exécutable. Le bac à sable monte ce dossier en lecture seule et utilise son binaire pour le rendu. En l’absence du paramètre, le moteur système reste utilisé. [Archive de référence et empreinte](https://download.documentfoundation.org/libreoffice/stable/26.2.7/deb/x86_64/LibreOffice_26.2.7_Linux_x86-64_deb.tar.gz.mirrorlist) · [Option d’export des signets](https://help.libreoffice.org/latest/fr/text/shared/guide/pdf_params.html)

Le rapport privé indique la version de LibreOffice et le nombre de pages rattachées par document. Pour les neuf PDF, comparer `pages_rattachees` à `pages_source` et vérifier les intervalles de `mapping` dans les fichiers de relecture. Le Word d’entrée ne possède pas de pages PDF source. Une feuille de note du transcripteur peut précéder la première page source.

Un signet manquant rend le contrôle concerné indisponible. Les alertes distinguent ce cas d’un débordement mesuré, d’un blanc coupé ou d’un mot incomplet. Vérifier également les polices réelles. La recette utilise Luciole et des substitutions pour Arial et Verdana quand elles sont absentes.

La comparaison à contenu constant reprend les neuf Word de `46e9c10`. Le moteur système avait laissé les 69 correspondances vides. Le moteur isolé a retrouvé les 69 pages. Sur la base de `6160858`, une nouvelle série complète puis un second rendu des neuf Word avec la correction des signets de tableau ont confirmé les 69 correspondances. Les 752 signets de mots ont été vérifiés dans les PDF. Le total de 308 pages de la série inclut le DOCX d’entrée. La comparaison de pagination à contenu constant porte uniquement sur les neuf PDF.

## Publier le rapport agrégé dans GitHub Actions

Le workflow **Rapport du benchmark** doit être présent sur la branche par défaut `main`. Il vérifie l’identité de l’émetteur, le commit, la branche et le succès de la CI d’origine. La page du run présente le nombre de profils terminés, la durée totale, les pages PDF et un lien vers la CI. L’artefact contient `rapport.csv` et `rapport.json` pendant 30 jours. Le dépôt étant public, ces données sont accessibles aux utilisateurs connectés à GitHub.

1. Installer `ci.py` et `artifact.py` ensemble dans le répertoire privé du cron. Conserver les permissions du répertoire et du fichier `.env`.
2. Créer un jeton GitHub à permissions fines pour le seul dépôt PEP45, avec **Actions** en lecture et écriture. Ajouter `GITHUB_TOKEN` au fichier `.env` du serveur après intégration du workflow dans `main`. Le jeton est lu par le contrôleur et retiré des réglages transmis au bac à sable.
3. Le prochain passage du cron traite les révisions éligibles terminées, y compris les résultats existants dans la fenêtre de consultation. Sans jeton, seul le benchmark local s’exécute. Le fichier `runs/<branche>-<sha>/publication.json` identifie la demande. L’état `dispatched` signifie que GitHub a accepté le déclenchement. Contrôler le succès du run et l’artefact dans **Actions**.
4. Si l’état reste `pending`, vérifier les exécutions GitHub avant de relancer. Ce marqueur évite une double publication après une réponse perdue. Un échec de publication ne relance pas le traitement des documents.

Le filtre transmet uniquement la révision, la branche, l’identifiant CI, la durée en secondes, le nombre de profils et le total des pages PDF. Les noms, chemins, empreintes des fichiers, alertes et journaux restent privés.

## Vérifier la première exécution automatique

Après intégration du workflow dans `dev`, vérifier que les deux contrôles GitHub sont verts et que le fichier d’état correspond au SHA du push. La tâche démarre au prochain passage du cron lorsque le verrou est libre. Confirmer les dix résultats et les vingt livrables dans le rapport. Vérifier qu’un nouveau passage du cron ne répète pas la révision. Une branche de travail ou une CI en échec ne doit pas produire de dossier de recette.

La comparaison matérielle demande des essais avec des versions identiques, les mêmes polices et les mêmes modèles. Les mesures de la série PC avec Qwen 3 et de la RTX avec Qwen 4 sont des mesures de configurations complètes. Elles ne suffisent pas à isoler l’effet du matériel. [Critères de recette](couverture-cdc-prototype.md)
