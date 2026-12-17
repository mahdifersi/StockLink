# Audit final — StockLink V1

Date : 2026-12-17. Méthode : relecture de [StockLink-Claude-Code.md](StockLink-Claude-Code.md) section par section contre le code (détail : [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)), recherche de code inachevé, sondes d'erreurs, exécution complète des tests, de la stack Docker et d'une panne réelle de la base. Deux passes : la première a trouvé les anomalies listées en « Corrigé pendant l'audit », la seconde a vérifié leurs corrections.

## Synthèse

| Domaine | Verdict |
|---|---|
| Exigences fonctionnelles §04–§12 | Implémentées et couvertes par des tests automatisés |
| Recette T01–T28 | 28/28 automatisés ; tous passent (résultats ci-dessous) |
| Parcours navigateur (Playwright) | Inscription → approbation, publication, achat multi-vendeurs → réception, mobile arabe, clavier, cloisonnement, disponibilité : tous passent |
| Sécurité §13 | Conforme, second facteur administrateur inclus ; points juridiques à trancher |
| Exploitation §17 | Compose, migrations au démarrage, santé, sauvegarde + restauration testées ; CI GitHub Actions verte (backend, frontend, e2e) |
| Prêt pour la production | **Non sans les actions de la section « Avant production »** (aucune n'est un développement manquant de la V1) |

## Résultats des contrôles (dernière exécution)

| Contrôle | Commande | Résultat |
|---|---|---|
| Backend local (PostgreSQL 16, concurrence réelle) | `cd backend && .venv/Scripts/python -m pytest` | **141 réussis, 1 ignoré** (benchmark opt-in), 0 échec |
| Backend dans Compose, base créée de zéro (migrations depuis zéro) | `docker compose run --rm backend pytest --create-db` | **141 réussis, 1 ignoré**, 0 échec |
| Lint Python | `ruff check .` (local et conteneur) | 0 erreur |
| Migrations manquantes | `manage.py makemigrations --check --dry-run` | aucune |
| Schéma OpenAPI | `manage.py spectacular` | 0 avertissement, 0 erreur |
| Frontend | `docker compose run --rm frontend npm run check` | eslint 0 problème, tsc OK, vitest **14/14** |
| Build frontend | `npm run build` | OK (680 kB, 201 kB gzip) |
| Playwright (Chromium desktop + Pixel 7) | `docker compose run --rm e2e` | **9/9 réussis** |
| Stack Compose | `docker compose up -d --build --wait` | 5 services sains (backend, scheduler, postgres, mailpit, proxy) |
| Panne réelle PostgreSQL | `docker compose stop/start postgres` | 503 puis 200, bandeau affiché puis retiré |
| Sauvegarde / restauration isolée | `sh infra/backup.sh` puis `sh infra/restore-test.sh` | sommes OK, `pg_restore` OK, volumes identiques, triggers présents |
| Performance | `STOCKLINK_BENCH=1 pytest tests/test_bench.py` | p50 57 ms, **p95 102 ms**, max 173 ms (10 000 offres) |
| CI GitHub Actions (commit `93ff389`) | [run 50144050033](https://github.com/mahdifersi/StockLink/actions/runs/50144050033) | backend, frontend et e2e réussis (1re exécution : schéma OpenAPI non déterministe, corrigé) |
| Données de démonstration | `seed_demo` (2 passages) | 3 grossistes, 5 détaillants, 40 produits, 66 offres, 10 commandes ; relance sans doublon ; réconciliation stock 0 écart |

## Corrigé pendant l'audit

| # | Anomalie | Gravité | Correction | Preuve |
|---|---|---|---|---|
| 1 | Second facteur administrateur absent (exigence §13) | Haute | TOTP RFC 6238 (sans dépendance), enrôlement, code à chaque connexion, anti-rejeu, limite de tentatives, réinitialisation auditée, obligatoire en production | `test_admin_otp.py` (7 tests) |
| 2 | Contrôles directs `is_platform_admin` (incidents plateforme, messages, justificatifs, actions d'administration en service) contournant le second facteur | Haute | Middleware global : un administrateur non vérifié n'atteint que l'authentification | `test_admin_otp.py::test_no_admin_capability_without_second_factor` |
| 3 | Retour à la page de connexion juste après une connexion réussie (cache client vidé sans notifier les composants) | Haute | `replaceSession` (connexion, inscription, invitation, changement d'entreprise, déconnexion) | `session.test.ts`, tous les parcours Playwright |
| 4 | Bandeau d'indisponibilité interrogeant une URL inexistante : ne pouvait jamais s'afficher | Moyenne | URL `/api/v1/health/ready` | panne réelle rejouée, `health.spec.ts` |
| 5 | Identifiant mal formé en paramètre → erreur 500 | Moyenne | `ValidationError` Django → `400 VALIDATION_ERROR` | `test_ops.py::test_malformed_identifiers_are_input_errors_not_500` |
| 6 | En-tête `Host` sans port dans le proxy → échec CSRF hors port 80 | Moyenne | `proxy_set_header Host $http_host` | parcours Playwright via `proxy:8080` |
| 7 | Tentatives de code échouées annulées avec la transaction (limite inopérante) | Moyenne | Enregistrement hors transaction | `test_admin_otp.py::test_otp_attempts_are_limited` |
| 8 | Aucun journal d'accès structuré (request_id, durée, entreprise) ; identifiants SMTP non configurables | Basse | Middleware de journalisation (sans paramètres de requête), variables `EMAIL_HOST_USER/PASSWORD/USE_TLS` | `test_ops.py` |
| 9 | 8 avertissements de génération OpenAPI (operationId et enums en collision) | Basse | `operation_id` explicites, `ENUM_NAME_OVERRIDES` | génération sans avertissement |
| 10 | Réponse du contrôle de santé jamais lue par le client : requête restant ouverte (connexion occupée, test mobile T18 bloqué) | Basse | Lecture systématique du corps | T18 Playwright |
| 11 | `docker compose run --rm frontend npm run check` impossible sur un clone neuf (`node_modules` absent) | Basse | Installation automatique au premier usage | commande vérifiée |
| 12 | Scheduler sans contrôle de santé ; cache `ruff` non inscriptible dans l'image | Basse | Heartbeat + healthcheck ; `RUFF_CACHE_DIR` | `docker compose up --wait` |

## Recherche de code inachevé

- `TODO`, `FIXME`, `XXX`, `HACK`, lorem ipsum, « bientôt disponible », `NotImplemented` : **aucune occurrence** dans `backend/apps`, `backend/config`, `frontend/src`, `tests/e2e`.
- Liens morts (`href="#"`), gestionnaires vides, `console.log` : **aucune occurrence** dans le frontend.
- `pass` restants (6) : tous justifiés (course d'insertion idempotente `IntegrityError`, import optionnel, nettoyage de connexion).
- Données fictives : uniquement dans `seed_demo` (interdit en production) et les fixtures de test ; aucun compteur, avis ou chiffre commercial inventé dans l'interface.

## Non vérifié ou partiellement vérifié

| Élément | Raison | Comment le vérifier |
|---|---|---|
| Affichage aux largeurs 768 et 1440 px en arabe, lecteur d'écran | Contrôle automatique limité au mobile (360–412 px) arabe et au desktop français | Revue manuelle NVDA/VoiceOver + `npx playwright test` avec projets supplémentaires |
| Audit d'accessibilité outillé (axe) | Non intégré | Ajouter `@axe-core/playwright` aux parcours existants |
| Latence via proxy et sous charge | Mesure faite en processus (p95 102 ms) | `hey -z 60s -c 20 http://<hôte>/api/v1/offers?q=huile` avec cookie de session |
| Rendu arabe des PDF | Généré et ouvert (police DejaVu, mise en forme bidi) mais pas de comparaison automatique | Ouvrir un bon de commande d'une entreprise au nom arabe |
| Envoi d'emails réels | Uniquement Mailpit local (aucun envoi réel, conformément à la spec) | Configurer un relais SMTP de préproduction |

## Dette technique

- Bundle frontend unique de 680 kB (201 kB gzip) : découper par espace (`React.lazy`) pour accélérer le premier chargement mobile.
- Scheduler mono-processus sans file de messages : suffisant pour le pilote ; à remplacer si plusieurs instances sont nécessaires (les tâches sont déjà idempotentes et verrouillées).
- Secret TOTP stocké en clair dans la base (comme la plupart des implémentations) : envisager un chiffrement applicatif avec une clé hors base.
- Les tests e2e créent des commandes et entreprises supplémentaires dans la base de démonstration à chaque passage (aucun nettoyage destructif volontairement).

## Sécurité

Contrôlé : cloisonnement par entreprise revérifié à chaque requête (T03, T17, T24, e2e), 404 hors périmètre, CSRF + cookies `HttpOnly`/`SameSite`, `Secure`/HSTS en production, CSP et en-têtes de sécurité (API et proxy), limites de tentatives (connexion et second facteur), réponses neutres de récupération, jetons à usage unique hachés, justificatifs privés servis après contrôle et audit, type de fichier vérifié par signature, neutralisation des formules CSV, journaux sans paramètres de requête ni secrets, `DEBUG` et données de démonstration refusés en production, second facteur administrateur obligatoire en production, historique immuable par triggers.

Aucune faille connue ouverte. Points à faire valider (non techniques) : durées de conservation et export des données personnelles, hébergement, mentions légales — voir [docs/DECISIONS.md](docs/DECISIONS.md#à-valider-avant-commercialisation).

## Avant production

1. Renseigner les variables de production ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)), relais SMTP, TLS, sauvegardes planifiées hors serveur.
2. Enrôler les administrateurs (second facteur), synchroniser l'horloge (NTP).
3. Faire les vérifications « non vérifiées » ci-dessus (accessibilité, charge, PDF arabe).
4. Trancher les décisions métier et juridiques.
