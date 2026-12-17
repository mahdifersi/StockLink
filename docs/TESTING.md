# Tests et recette

## Niveaux

| Niveau | Outil | Emplacement | Base |
|---|---|---|---|
| Unitaire backend (calculs, limites, millimes, fuseaux, transitions) | pytest | `backend/tests/test_unit_pricing.py`, parties de `test_orders.py` | — |
| Intégration API + règles métier | pytest + DRF `APIClient` | `backend/tests/test_*.py` | PostgreSQL réel, base isolée `test_stocklink` |
| Concurrence | pytest + threads, **connexions et transactions PostgreSQL distinctes** synchronisées par barrière (`tests/helpers.run_concurrently`) | T07, T08, T10 (×2), T11, T25, T28 | PostgreSQL réel |
| Unitaire frontend | vitest + Testing Library | `frontend/src/**/*.test.ts` | — |
| Bout en bout | Playwright (Chromium desktop + Pixel 7) | `tests/e2e/specs` | stack Compose + `seed_demo` |
| Performance | pytest opt-in | `backend/tests/test_bench.py` | base de test |

Les fixtures de test (`tests/factories.py`) sont indépendantes du jeu de démonstration ; seuls `test_demo.py` et les tests e2e utilisent `seed_demo`.

## Lancer

```sh
docker compose run --rm backend pytest                 # backend complet (ou en local : cd backend && .venv/Scripts/python -m pytest)
docker compose run --rm backend pytest -k t07          # un scénario
docker compose run --rm frontend npm run check         # eslint + tsc + vitest
docker compose run --rm e2e npm run test:e2e           # e2e (stack démarrée, comptes de démo exportés : voir README)
STOCKLINK_BENCH=1 python -m pytest tests/test_bench.py -s   # mesure de performance (opt-in)
```

## Recette obligatoire (spec §15)

Niveau : **I** = intégration API sur PostgreSQL, **C** = concurrence réelle, **U** = unitaire, **E** = Playwright.

| ID | Scénario | Niveau | Preuve (fichier :: test) |
|---|---|---|---|
| T01 | Inscription, email, refus, correction, approbation ; aucun tarif avant approbation | I + E | `test_accounts.py::test_t01_registration_review_correction_approval` ; `e2e/registration.spec.ts` |
| T02 | Commercial tente de modifier un tarif ou un paiement | I | `test_orders.py::test_t02_sales_cannot_change_price_or_payment` |
| T03 | PDF / messages d'une autre entreprise → 404 sans donnée | I + E | `test_orders.py::test_t03_cross_organization_access_returns_404` ; `e2e/order-flow.spec.ts` (404) |
| T04 | Quantités 4, 9, 10, 12 du cas de référence | U + I | `test_unit_pricing.py::test_t04_reference_quantities`, `test_checkout.py::test_t04_reference_quantities_through_api` |
| T05 | Validation A + B : deux commandes, 278 000 millimes, visibilité séparée | I + E | `test_checkout.py::test_t05_multi_seller_checkout` ; `e2e/order-flow.spec.ts` |
| T06 | Stock B insuffisant : zéro commande, zéro réservation, panier intact | I | `test_checkout.py::test_t06_insufficient_stock_rolls_back_everything` |
| T07 | Deux acheteurs, 8 lots chacun sur 10 : un succès, un conflit, disponible 2 | C | `test_checkout.py::test_t07_two_buyers_last_lots` |
| T08 | Double clic et réponse perdue | C | `test_checkout.py::test_t08_double_click_and_lost_response` |
| T09 | Même clé avec un autre devis | I | `test_checkout.py::test_t09_same_key_other_quote` |
| T10 | Expiration et acceptation simultanées | C | `test_orders.py::test_t10_expiry_and_acceptance_race`, `::test_t10_acceptance_wins_before_deadline` |
| T11 | Expédition répétée puis livraison : une seule sortie | C | `test_orders.py::test_t11_repeated_shipment_single_stock_exit` |
| T12 | Hausse de prix après devis | I | `test_checkout.py::test_t12_price_increase_after_quote` |
| T13 | Import erroné puis fichier corrigé rejoué | I | `test_imports.py::test_t13_errors_then_corrected_file_replayed` |
| T14 | Adresse hors zone avec retrait possible | I | `test_checkout.py::test_t14_out_of_zone_with_pickup` |
| T15 | Retour partiel déclaré deux fois | I | `test_orders.py::test_t15_partial_return_declared_twice` |
| T16 | Expiration d'abonnement pendant une commande | I | `test_orders.py::test_t16_subscription_expiry_during_order`, `test_subscriptions.py::test_t16_regression_checkout_blocked_for_expired_seller_in_quote` |
| T17 | Bascule d'organisation et révocation | I + U | `test_accounts.py::test_t17_switch_org_and_revocation_no_leak` ; `frontend/src/lib/session.test.ts` (caches client) |
| T18 | Mobile arabe et desktop français : parcours, totaux identiques, aucun débordement | E | `e2e/mobile-arabic.spec.ts` (Pixel 7, RTL, 5 écrans sans défilement horizontal, cibles ≥ 44 px, totaux identiques) ; `e2e/order-flow.spec.ts` (desktop FR) |
| T19 | Serveur email indisponible puis rétabli | I | `test_notifications.py::test_t19_email_down_then_restored` |
| T20 | Vente en magasin pendant une réservation | I | `test_orders.py::test_t20_store_sale_cannot_go_below_reserved` |
| T21 | Remboursement le mois suivant | I | `test_orders.py::test_t21_refund_next_month_attributed_by_event_date` |
| T22 | Recommande avec offre archivée | I | `test_orders.py::test_t22_reorder_with_archived_offer` |
| T23 | Besoin de 50 bouteilles, offres A et C : 72 / 54 bouteilles, 144 000 / 117 000 millimes | U + I | `test_unit_pricing.py::test_t23_need_comparison`, `test_catalog.py::test_t23_compare_need_50_bottles` |
| T24 | Deux onglets sur des entreprises différentes | I | `test_accounts.py::test_t24_two_tabs_on_different_orgs` |
| T25 | Même devis, deux clés | C | `test_checkout.py::test_t25_same_quote_two_keys` |
| T26 | Deux invitations pour la dernière place | I | `test_accounts.py::test_t26_two_invitations_for_last_seat` |
| T27 | Session expirée pendant une validation | I | `test_checkout.py::test_t27_session_expired_then_check_result` |
| T28 | Deux imports concurrents sur une offre modifiée | C | `test_imports.py::test_t28_concurrent_imports_on_modified_offer` |

Parcours Playwright exigés : disponibilité `/health` avec bandeau en cas de 503 puis retour à la normale (`health.spec.ts`), inscription → validation (`registration.spec.ts`), achat multi-vendeurs et préparation jusqu'à réception (`order-flow.spec.ts`), navigation clavier (`registration.spec.ts`, connexion au clavier et lien d'évitement), erreurs console (collectées et exigées vides dans `order-flow.spec.ts`). Publication : import d'une nouvelle référence par le grossiste, validation par la plateforme, offre visible par un détaillant (`publication.spec.ts`).

## Résultats réels

Voir la section « Dernière exécution » de [PROJECT_STATUS.md](../PROJECT_STATUS.md) pour les chiffres à jour ; résumé au 2026-12-17 :

| Suite | Résultat |
|---|---|
| Backend pytest (PostgreSQL 16 local et Compose depuis zéro) | 139 réussis, 1 ignoré volontairement (benchmark opt-in) |
| ruff | 0 erreur |
| Frontend eslint / tsc / vitest | 0 problème / OK / 12 tests passés |
| Build Vite | OK |
| Playwright | 8/8 réussis |

## Panne contrôlée de la base (L0)

Procédure rejouée le 2026-12-17 sur la stack Compose (aucune donnée supprimée) :

```sh
docker compose stop postgres
curl -i http://localhost:8080/api/v1/health/ready          # 503 {"status":"unavailable","database":"down"}, sans détail technique
docker compose run --rm --no-deps e2e node health-check.mjs down   # bandeau « Service indisponible » affiché (~4 s)
docker compose start postgres
curl -i http://localhost:8080/api/v1/health/ready          # 200 {"status":"ok","database":"up"}
docker compose run --rm --no-deps e2e node health-check.mjs up     # bandeau disparu
```

Résultat observé : 503 en 4,0 s pendant la panne, bandeau affiché, retour à 200 et page normale après redémarrage. Ce contrôle a révélé que le bandeau interrogeait une mauvaise URL (`/health/ready`, servie par le SPA en 200) : corrigé en `/api/v1/health/ready`, couvert par `health.spec.ts` et `test_ops.py::test_ready_returns_503_without_details_when_database_fails`.

## Performance de la recherche catalogue

Protocole (`backend/tests/test_bench.py`) :

- **Données** : 20 grossistes actifs (abonnement Pro, zones Tunis/Sfax/Sousse/Ariana), 2 500 produits validés, 4 offres par produit = **10 000 offres** publiées avec soldes de stock ; `ANALYZE` après chargement.
- **Requêtes** : 12 combinaisons représentatives (sans filtre, texte libre FR, marque, GTIN, fragment de SKU, catégories, disponibilité + tri prix, zone + retrait, combinaison texte + zone + disponibilité + tri, fourchette de prix + page 3, conditionnement + tri nouveautés + page 10), 1 passe de chauffe puis 15 passes = **180 requêtes**.
- **Mesure** : temps de bout en bout de la vue Django (`APIClient` en processus : routage, session, contexte d'entreprise, permissions, requêtes SQL, sérialisation JSON), hors réseau et proxy.
- **Machine de référence** : poste de développement Windows 11, AMD Ryzen (famille 23, modèle 96, 16 threads), PostgreSQL 16 local (cluster `.localdb`, configuration par défaut), Python 3.12.

Résultat observé le 2026-12-17 : **p50 = 57 ms, p95 = 102 ms, max = 173 ms** (objectif p95 < 500 ms). Requête la plus lente : disponibilité + tri par prix (médiane 80 ms).

Non mesuré : latence via le proxy nginx et sous charge concurrente (à faire sur la machine cible avant production, par exemple avec `k6` ou `hey` sur `/api/v1/offers`).

## Limites connues des tests

- La publication est testée par import ; le formulaire d'édition d'offre est couvert par l'API (`test_catalog.py`), pas par Playwright.
- Les tests e2e partagent la base de démonstration : ils créent de nouvelles commandes à chaque passage (pas de nettoyage destructif) et s'exécutent en série.
- Accessibilité : vérifications ciblées (clavier, lien d'évitement, cibles tactiles, RTL) ; pas d'audit automatisé complet (axe) ni de test lecteur d'écran.
