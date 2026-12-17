# StockLink — mémoire de session

Place de marché B2B grossistes ↔ détaillants (Tunisie). **Source de vérité : [StockLink-Claude-Code.md](StockLink-Claude-Code.md)** (ne pas recopier).
Avancement, preuves et point de reprise : [PROJECT_STATUS.md](PROJECT_STATUS.md). Décisions : [docs/DECISIONS.md](docs/DECISIONS.md).

## Structure
- `backend/` Django 5.2 + DRF (monolithe modulaire, `apps/*`: accounts, organizations, catalog, inventory, pricing, checkout, orders, messaging, subscriptions, reporting, audit, common). Services métier dans `apps/*/services.py` ; vues = validation + appel service.
- `frontend/` React + TS strict + Vite + TanStack Query + i18next (FR/AR RTL). Types API générés depuis `docs/openapi.yaml`.
- `compose.yaml` (racine) : postgres, backend (migrations au démarrage), scheduler (heartbeat), proxy nginx (`frontend/nginx.conf`), mailpit ; profils `frontend` (outillage Node) et `e2e` (Playwright, `tests/e2e/`). `infra/` : sauvegarde et test de restauration isolé.

## Commandes vérifiées (local Windows, sans Docker)
- Base locale isolée : `"/c/Program Files/PostgreSQL/16/bin/pg_ctl.exe" -D .localdb/pgdata -o "-p 55432 -c listen_addresses=localhost" -l .localdb/pg.log start`
- Migrer : `cd backend && .venv/Scripts/python manage.py migrate`
- Tests ciblés : `cd backend && .venv/Scripts/python -m pytest tests/test_checkout.py -k t07`
- Lint : `cd backend && .venv/Scripts/ruff check .` ; schéma : `.venv/Scripts/python manage.py spectacular --file ../docs/openapi.yaml`
- Node système = v16 (trop ancien) : outillage frontend via Docker (`docker compose run --rm frontend npm run check`). Voir README.
- Stack : `.env` local (ignoré) avec `HTTP_PORT=8088` car le port 8080 de ce poste est pris par un autre service. `MSYS_NO_PATHCONV=1` devant les commandes Docker en Git Bash.
- e2e : `docker compose run --rm e2e` (comptes : `seed_demo --reset-passwords --accounts-file /data/private_media/demo-accounts.json` puis `docker compose cp` vers `tests/e2e/`).
- Après un changement d'API : regénérer `docs/openapi.yaml` puis `npm run gen:api` (le client TS est typé par chemin).

## Invariants critiques (ne jamais casser)
- **Cloisonnement** : l'entreprise active vient de la session + adhésion revérifiée à chaque requête (`apps/common/context.py`). Mutations : en-tête `X-Organization-Id` obligatoire = entreprise active, sinon 409 `ORG_MISMATCH`. Objet hors périmètre → 404.
- **Montants en millimes entiers** (`*_millimes`), `Decimal` pour conversions, jamais de recalcul d'un lot depuis le prix par pièce arrondi.
- **Stock** : disponible = physique − réservé ; contraintes SQL `physical ≥ reserved ≥ 0` ; chaque mutation = `StockMovement` immuable à `event_key` unique (`apps/inventory/services.py`). Ordre de verrouillage : Order → InventoryBalance triés par offer_id.
- **Idempotence** : `POST /checkout/confirm` exige `Idempotency-Key` (`apps/common/idempotency.py`) ; un devis = une validation (OneToOne CheckoutGroup.quote).
- **Historique immuable** : AuditLog, StockMovement, OrderEvent, PaymentEvent, ReturnReceipt protégés par triggers PostgreSQL (migration `common/0001`).
- Statuts de commande modifiés uniquement via `apps/orders/services.transition`.
- **Changement d'identité ou d'entreprise côté client** : `replaceSession` (jamais `queryClient.clear()`, qui laisse les composants sur l'ancienne identité).
- **Administration** : second facteur TOTP exigé en production (`IsPlatformAdmin` + `apps/accounts/services.otp_*`).

## Reprise d'une session
1. Lire PROJECT_STATUS.md (section Reprise) puis `git status`.
2. Relancer les contrôles ciblés avant de modifier ; ne jamais rejouer une migration ou un seed sans vérifier l'état.
3. Ne jamais pousser vers un dépôt distant (l'utilisateur pousse lui-même) ; commit local en fin de travail.
4. Aucun secret ni donnée client dans ce fichier.
