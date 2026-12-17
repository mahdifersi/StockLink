# PROJECT_STATUS — StockLink

Dernière mise à jour : 2026-12-17. Source de vérité fonctionnelle : [StockLink-Claude-Code.md](StockLink-Claude-Code.md). Audit : [FINAL_AUDIT.md](FINAL_AUDIT.md).

## Reprise (lire en premier)
1. `git status` puis relire cette page et [CLAUDE.md](CLAUDE.md).
2. Deux façons de travailler :
   - **Docker (recommandé)** : `.env` à la racine (copie de `.env.example`, ignoré par Git ; ici `HTTP_PORT=8088` car le port 8080 du poste est occupé), `docker compose up -d --build --wait`.
   - **Local** : cluster PostgreSQL isolé sur le port 55432 (`.localdb/`, voir CLAUDE.md), venv `backend/.venv`.
3. Contrôles avant toute modification : voir « Dernière exécution » ci-dessous (mêmes commandes).
4. **Point de reprise** : V1 livrée ; il ne reste que les actions « Avant production » de FINAL_AUDIT.md (aucune fonctionnalité V1 manquante connue).

## État par lot
| Lot | Contenu | État | Preuve |
|---|---|---|---|
| L0 | Socle, Compose, migrations, CI, santé | Fait | stack vérifiée, panne réelle de la base rejouée, `health.spec.ts`, CI GitHub Actions verte |
| L1 | Inscription, approbation, sessions, équipes, FR/AR, accès | Fait | T01, T17, T24, T26, `registration.spec.ts`, second facteur administrateur |
| L2 | Produits, offres, inventaire, zones, recherche | Fait | T13, T20, T23, T28, `publication.spec.ts`, p95 = 102 ms / 10 000 offres |
| L3 | Panier, devis, validation concurrente | Fait | T04–T09, T12, T14, T25, T27 |
| L4 | Traitement vendeur, réception, paiement, PDF, expiration, réassort | Fait | T02, T03, T10, T11, T16, T21, T22, `order-flow.spec.ts` |
| L5 | Imports, favoris, comparaison, notifications, messagerie, retours, incidents | Fait | T13, T15, T19, T23, T28 |
| L6 | Abonnements, droits, administration, tableaux de bord, exports | Fait | T16, `test_subscriptions.py`, `test_admin_otp.py` |
| L7 | Recette, accessibilité, performance, sauvegarde/restauration, documentation | Fait avec réserves | voir FINAL_AUDIT.md « Non vérifié » |

## Dernière exécution

| Contrôle | Commande | Résultat |
|---|---|---|
| Backend local (PostgreSQL 16, concurrence réelle) | `cd backend && .venv/Scripts/python -m pytest` | **139 réussis, 1 ignoré** (benchmark opt-in), 0 échec |
| Backend dans Compose, base créée de zéro (migrations depuis zéro) | `docker compose run --rm backend pytest --create-db` | **139 réussis, 1 ignoré**, 0 échec |
| Lint Python | `ruff check .` (local et conteneur) | 0 erreur |
| Migrations manquantes | `manage.py makemigrations --check --dry-run` | aucune |
| Schéma OpenAPI | `manage.py spectacular` | 0 avertissement, 0 erreur |
| Frontend | `docker compose run --rm frontend npm run check` | eslint 0 problème, tsc OK, vitest **12/12** |
| Build frontend | `npm run build` | OK (680 kB, 201 kB gzip) |
| Playwright (Chromium desktop + Pixel 7) | `docker compose run --rm e2e` | **8/8 réussis** |
| Stack Compose | `docker compose up -d --build --wait` | 5 services sains (backend, scheduler, postgres, mailpit, proxy) |
| Panne réelle PostgreSQL | `docker compose stop/start postgres` | 503 puis 200, bandeau affiché puis retiré |
| Sauvegarde / restauration isolée | `sh infra/backup.sh` puis `sh infra/restore-test.sh` | sommes OK, `pg_restore` OK, volumes identiques, triggers présents |
| Performance | `STOCKLINK_BENCH=1 pytest tests/test_bench.py` | p50 57 ms, **p95 102 ms**, max 173 ms (10 000 offres) |
| CI GitHub Actions | [run 50144050033](https://github.com/mahdifersi/StockLink/actions/runs/50144050033) | backend, frontend, e2e réussis |
| Données de démonstration | `seed_demo` (2 passages) | 3 grossistes, 5 détaillants, 40 produits, 66 offres, 10 commandes ; relance sans doublon ; réconciliation stock 0 écart |

## Blocages connus
- Node système v16 : outillage frontend exécuté via Docker (`docker compose run --rm frontend …`).
- Le service PostgreSQL système du poste demande un mot de passe inconnu : cluster isolé dans `.localdb/` (ignoré par Git).
- Le port 8080 du poste est occupé par un autre logiciel : stack locale publiée sur 8088 via `.env`.
