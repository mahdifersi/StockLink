# API

Contrat machine : [openapi.yaml](openapi.yaml) (OpenAPI 3, généré par drf-spectacular, vérifié à jour en CI ; servi aussi sur `/api/v1/schema`). Les types TypeScript du frontend en sont générés (`npm run gen:api` → `frontend/src/api/schema.d.ts`).

## Conventions

| Sujet | Règle |
|---|---|
| Base | `/api/v1`, JSON UTF-8 ; envois de fichiers en `multipart/form-data` |
| Authentification | Session Django (cookie `sessionid` HttpOnly, SameSite=Lax) ; `GET /auth/csrf` pose le cookie `csrftoken`, renvoyé dans `X-CSRFToken` sur toute requête mutante |
| Entreprise active | Portée par la session (`POST /me/active-organization`). Toute requête mutante porte `X-Organization-Id` = entreprise active, sinon `409 ORG_MISMATCH` (deux onglets) |
| Montants | Entiers en millimes, champs suffixés `_millimes` (`233000` = 233,000 TND) |
| Dates | ISO 8601 UTC (`2026-12-17T08:30:00Z`) ; dates calendaires `YYYY-MM-DD` interprétées en Africa/Tunis |
| Pagination | `?page=&page_size=` (≤ 100) → `{count, page, page_size, num_pages, results}` |
| Traçabilité | Chaque réponse porte `X-Request-Id` (repris de la requête s'il est sûr), aussi présent dans les erreurs et les journaux |
| Cache | Réponses `/api/` en `Cache-Control: no-store` |
| Concurrence | Objets modifiables versionnés (`version`) : envoyer `expected_version` ; écart → `409 VERSION_CONFLICT` avec l'état courant |

## Erreurs

Enveloppe unique, jamais de trace technique :

```json
{ "code": "INSUFFICIENT_STOCK", "message": "Stock insuffisant pour 1 ligne.", "details": { "lines": [{ "offer_id": "…", "available": 2 }] }, "request_id": "req_…" }
```

| HTTP | Sens | Exemples de `code` |
|---|---|---|
| 400 | Entrée invalide | `VALIDATION_ERROR` (détails par champ), `INVALID_TIERS`, `MISSING_COLUMNS`, `FILE_TYPE`, `WEAK_PASSWORD` |
| 401 | Non authentifié / session expirée | `NOT_AUTHENTICATED` |
| 403 | Authentifié mais rôle, plan ou statut insuffisant | `FORBIDDEN`, `EMAIL_NOT_VERIFIED`, `SUBSCRIPTION_INACTIVE` |
| 404 | Inexistant **ou hors périmètre** de l'entreprise (pas de fuite d'existence) | `NOT_FOUND` |
| 409 | Conflit d'état métier | `ORG_MISMATCH`, `IDEMPOTENCY_KEY_REUSED`, `QUOTE_CHANGED`, `QUOTE_EXPIRED`, `QUOTE_ALREADY_CONFIRMED`, `INSUFFICIENT_STOCK`, `INVALID_TRANSITION`, `ORDER_EXPIRED`, `VERSION_CONFLICT`, `IMPORT_CONFLICT`, `LAST_OWNER` |
| 429 | Trop de tentatives de connexion | `TOO_MANY_ATTEMPTS`, `THROTTLED` |
| 503 | Base indisponible (`/health/ready`) | — |

Les codes sont stables et traduits côté client (`codes.<CODE>` dans `fr.json`/`ar.json`) ; `message` (français) sert de repli.

## Idempotence de la validation

`POST /checkout/confirm` exige l'en-tête `Idempotency-Key` (1 à 100 caractères `A-Z a-z 0-9 - _`, une clé par devis générée par le client et conservée jusqu'au résultat).

| Situation | Réponse |
|---|---|
| Première requête valide | `201` + commandes créées |
| Même clé, même devis (double clic, réponse perdue) | Même `201`, mêmes références, aucun nouvel effet (T08) |
| Même clé, autre devis | `409 IDEMPOTENCY_KEY_REUSED`, aucun effet (T09) |
| Même devis, autre clé | `409 QUOTE_ALREADY_CONFIRMED`, une seule validation (T25) |
| Résultat inconnu côté client | `GET /checkout/confirmations/{key}` → résultat enregistré ou `404` (jamais traité) avant toute nouvelle tentative (T27) |

## Codes promo

Un code appartient à un grossiste et ne remise que ses marchandises (jamais les frais). Le détaillant l'indique par groupe dans `POST /checkout/quote` ; le serveur calcule `discount_millimes` (pourcentage en points de base arrondi au millime, ou montant plafonné aux marchandises), applique le minimum de commande du grossiste et le seuil de livraison offerte au montant **après** remise (le minimum propre au code s'apprécie avant remise), le recontrôle sous verrou à la confirmation et le fige sur la commande (`promo_code`, `discount_millimes` ; `total = subtotal − discount + fee`). Un code inutilisable bloque le groupe (`409 CHECKOUT_BLOCKED`, erreur du groupe : `PROMO_UNKNOWN`, `PROMO_NOT_STARTED`, `PROMO_EXPIRED`, `PROMO_MIN_SUBTOTAL`, `PROMO_EXHAUSTED`, `PROMO_ALREADY_USED`) ; un code modifié entre devis et confirmation donne `409 QUOTE_CHANGED`. Un code désactivé et un code inexistant renvoient la même erreur.

## Routes

| Domaine | Routes principales |
|---|---|
| Santé | `GET /health/live`, `GET /health/ready` |
| Authentification | `GET /auth/csrf`, `POST /auth/register`, `/auth/login`, `/auth/logout`, `/auth/verify-email`, `/auth/resend-verification`, `/auth/password-reset`, `/auth/password-reset/confirm`, `/auth/change-password` |
| Contexte | `GET/PATCH /me` (dont `user.tutorials_seen`), `POST /me/active-organization`, `POST /me/tutorial` (visite guidée terminée ou passée, par espace `RETAILER`/`WHOLESALER`/`PLATFORM` ; `seen: false` la réactive) |
| Référentiels | `GET /reference/governorates`, `/reference/categories`, `/plans` |
| Entreprise | `GET/PATCH /organization`, `POST /organization/submit`, `PATCH /organization/shop`, `GET/POST /organization/documents` (+ `/download`), membres, invitations, transfert de propriété, adresses ; `GET /invitations/lookup`, `POST /invitations/accept` |
| Catalogue acheteur | `GET /offers` (q, category, seller, available, governorate, city, include_pickup, price_min/max, pieces_per_unit, sort), `GET /offers/{id}`, `GET /products/{id}/offers?need_pieces=` (comparaison pour un besoin en pièces), favoris, `GET /sellers`, `POST/DELETE /sellers/{id}/follow`, `GET /buy/dashboard` |
| Panier et validation | `GET /cart`, `PUT/DELETE /cart/lines/{offer_id}`, `POST /checkout/promo-preview` (vérifie un code pour un grossiste du panier), `POST /checkout/quote` (`groups[].promo_code` facultatif), `POST /checkout/confirm`, `GET /checkout/confirmations/{key}` |
| Commandes | `GET /orders` (filtres statut/groupe/recherche), `GET /orders/{id}`, `POST /orders/{id}/transitions`, `POST /orders/{id}/payments`, `POST /orders/{id}/incidents`, `POST /orders/{id}/returns`, `GET/POST /orders/{id}/messages`, `GET /orders/{id}/documents/{purchase_order|delivery_note}` (PDF), `GET/POST /orders/{id}/reorder` |
| Incidents | `GET /incidents`, `GET/POST /incidents/{id}` (décisions), messages, pièces jointes |
| Notifications | `GET /notifications`, `POST /notifications/read-all`, `POST /notifications/{id}/read` |
| Espace grossiste | `GET /seller/dashboard`, offres (`/seller/offers`, export CSV, archivage), `POST /seller/products` (proposition de référence), imports (`/seller/imports`, modèle CSV/XLSX, aperçu, confirmation, erreurs CSV), stock (`/seller/inventory`, ajustements, mouvements, réconciliation), zones (`/seller/delivery-rules`, aperçu des frais), abonnement et demandes de plan, codes promo (`GET/POST /seller/promo-codes`, `GET/PATCH /seller/promo-codes/{id}` avec `expected_version`, réservé à `prices.edit`) |
| Indicateurs | `GET /reports/metrics?period=`, `GET /reports/orders.csv` |
| Administration | `/admin/dashboard`, organisations (revue, renouvellement), produits (revue, fusion), catégories, plans, demandes de plan, abonnements, commandes (échec de livraison), `/admin/audit-logs`, `/admin/emails` |

Toutes les routes exigent une session, sauf santé, CSRF, inscription, connexion, vérification d'email, réinitialisation de mot de passe, consultation d'invitation et plans publics. Les routes `/admin/*` exigent un administrateur plateforme ; les autres vérifient le type d'entreprise et la permission du rôle (voir [ARCHITECTURE.md](ARCHITECTURE.md)).
