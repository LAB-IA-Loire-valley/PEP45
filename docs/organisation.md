# Organisation du dépôt

| Dossier | Rôle |
| --- | --- |
| `client/src/` | Interface des transcripteurs. |
| `client/tests/` | Tests du client. |
| `server/src/api/` | Entrées du serveur et échanges avec le client. |
| `server/src/domain/` | Règles métier et paramètres d’adaptation. |
| `server/src/application/` | Cas d’usage et orchestration du traitement des documents. |
| `server/src/adapters/` | Intégrations avec le stockage, l’IA, les formats de documents et les outils d’export. |
| `server/src/worker/` | Point d’entrée des traitements en arrière-plan. |
| `server/tests/` | Tests du serveur. |
| `tests/e2e/` | Tests des parcours du transcripteur à travers le client et le serveur. |
| `infra/` | Configuration de déploiement sur le PC ou serveur dédié. |

## Sources de travail conservées localement

- `docs/CDC/` contient le cahier des charges de référence. `docs/etudes/` contient l’étude de faisabilité.
- `data/profiles/` contient les classeurs de paramétrage, les documents sources et les adaptations des transcripteurs, regroupés par provenance.
- `data/exemples-braille/` contient l’archive des exemples PDF et ODT et les consignes de test.
- `archives/` contient le prototype historique, sous forme d’archive et d’extraction, ainsi que les copies du cahier des charges.

Ces sources restent hors de Git. Pour les tests versionnés, utiliser des données synthétiques ou des exemples explicitement autorisés.
