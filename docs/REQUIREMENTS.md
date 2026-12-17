# Exigences ↔ implémentation

Correspondance entre les sections de [StockLink-Claude-Code.md](../StockLink-Claude-Code.md) et le code, avec la preuve associée. Légende : ✅ fait et vérifié par test · 🟡 fait, vérification partielle (détail indiqué) · ⛔ non fait.

## §01–03 Méthode, produit, architecture

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Monolithe modulaire, services métier, vues minces | ✅ | `backend/apps/*/services.py` — [ARCHITECTURE.md](ARCHITECTURE.md) |
| Scénario de référence chiffré (A + B, Sfax) | ✅ | `tests/factories.reference_scenario`, T04/T05, `seed_demo` |
| PostgreSQL, migrations réelles, Compose | ✅ | `apps/*/migrations`, `compose.yaml`, migrations appliquées au démarrage |

## §04 Comptes, organisations et droits

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Adhésions multiples, entreprise active, revérification à chaque appel | ✅ | `apps/common/context.py` — T17, T24 |
| Caches privés vidés au changement d'entreprise | ✅ | `replaceSession` (`frontend/src/lib/session.tsx`) — `session.test.ts` |
| Profils propriétaire/acheteur/commercial/magasinier/administrateur | ✅ | table `PERMISSIONS` — T02 (commercial), tests de rôle dans `test_orders.py` |
| Inscription en étapes, +216 normalisé, justificatif privé si demandé | ✅ | `organizations/services.py`, `Onboarding.tsx` — T01, e2e `registration.spec.ts` |
| Email par lien expirant à usage unique | ✅ | `OneTimeToken` (haché) — T01, e2e |
| États DRAFT → PENDING_REVIEW → APPROVED/REJECTED/SUSPENDED, motif communicable, correction après refus | ✅ | T01 |
| Aucun accès commercial avant approbation ; suspension bloquant les nouvelles transactions | ✅ | T01, e2e (catalogue refusé avant approbation) |
| Connexion, déconnexion, mot de passe oublié, réinitialisation | ✅ | `test_accounts.py` |
| Invitation avec expiration, révocation, transfert, dernier propriétaire protégé | ✅ | T26, `test_accounts.py` (`LAST_OWNER`) |
| Aucun rôle plateforme par inscription publique | ✅ | `register` force `is_platform_admin=False` |

## §05 Catalogue et offres

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Product / SellerOffer / PriceTier, SKU unique par vendeur, paliers croissants | ✅ | `catalog/models.py` (contraintes), `INVALID_TIERS` |
| Proposition de référence, validation, fusion de doublon sans fusion automatique | ✅ | `admin/products/{id}/review` (MERGE explicite) — `test_catalog.py` |
| Recherche nom/marque/SKU/GTIN, filtres combinables, tri stable, pagination, filtres dans l'URL | ✅ | `OfferSearchView`, `Catalog.tsx` (`useSearchParams`) — benchmark 10 000 offres |
| Comparaison même variante, besoin en pièces, surplus, montant manquant | ✅ | `pricing/engine.propose_for_need` — T23 |
| Favoris, fournisseurs suivis, réassort, offres modifiées signalées | ✅ | T22, `test_catalog.py` |
| Modèles CSV/XLSX, colonnes imposées, zéros initiaux préservés | ✅ | `catalog/imports.py` — `test_imports.py`, `test_demo.py::test_demo_import_files` |
| Aperçu, erreurs par ligne, fichier d'erreurs, atomicité, versions, rejeu sans effet, limites 5 000 lignes / 5 Mo | ✅ | T13, T28, `test_imports.py` |
| Neutralisation des formules à l'export, aucune macro | ✅ | `common/csvsafe.py`, lecture openpyxl `data_only` |

## §06 Tarification, livraison et panier

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Millimes entiers, Decimal, arrondi au millime moitié vers le haut | ✅ | `common/money.py` — `test_unit_pricing.py` |
| Zones gouvernorat/ville (ville prioritaire), minimum, frais, gratuité, délai, retrait, pas de règles concurrentes | ✅ | `DeliveryRule`, `RULE_CONFLICT` — T14 |
| Quantité : minimum + pas, refus serveur avec valeur admissible suivante | ✅ | `pricing/engine`, `QuantityStepper` — T04 |
| Panier persistant par utilisateur et entreprise, groupes sélectionnables, aucune réservation | ✅ | `checkout/models.py` — T05, T06 |
| Exemple contractuel (4, 9, 10, 12 cartons ; 278 000 = 233 000 + 45 000) | ✅ | T04, T05, e2e `order-flow.spec.ts` |
| Comparaison par besoin réel (50 bouteilles → 72 / 54) | ✅ | T23 |

## §07 Validation transactionnelle et inventaire

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Devis 15 min lié à l'utilisateur, l'entreprise, les groupes et les versions | ✅ | `CheckoutQuote` — T12 |
| Idempotency-Key stockée avec empreinte et résultat ; même clé autre contenu → conflit | ✅ | `common/idempotency.py` — T08, T09 |
| Transaction atomique, verrous ordonnés, `select_for_update` des stocks, un devis = une validation | ✅ | T06, T07, T25 (concurrence réelle) |
| Revérification complète, échec d'un groupe = annulation totale, panier intact | ✅ | T06, T12, T16 |
| CheckoutGroup + une Order par vendeur, valeurs figées, outbox dans la transaction | ✅ | T05, T19 |
| 409 avec disponible, sans exposer les autres acheteurs | ✅ | `INSUFFICIENT_STOCK` — T07 |
| Registre : soldes contraints, mouvements immuables à clé unique, table des deltas | ✅ | `inventory/services.py`, triggers — T11, T20, T15 |
| Ajustement manuel avec motif et version, jamais sous le réservé, alerte seuil bas réarmée, réconciliation | ✅ | `VERSION_CONFLICT`, `reconcile_stock` — T20, `test_orders.py` |

## §08 Commandes, livraison et litiges

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Service central de transitions, table d'états, événements, versions | ✅ | `orders/services.transition` — `test_orders.py` (transitions interdites) |
| Expiration à 24 h configurable, délai revérifié en base | ✅ | `expire_due_orders` — T10 |
| Demande d'annulation après acceptation via conversation | ✅ | action `request_cancellation` |
| Paiement UNPAID/PAID/REFUNDED déclaré, distinct de la logistique | ✅ | `PaymentEvent` — T02, T21 |
| Incidents (types, lignes, pièces jointes, états, décision motivée), retours plafonnés, revendable confirmé par le vendeur, intervention admin auditée | ✅ | T15, `admin/orders/{id}/delivery-failed` |
| PDF bon de commande / bon de livraison depuis les instantanés, arabe, droits | ✅ | `orders/documents.py` — T03, vérification manuelle du rendu arabe |

## §09 Interfaces

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Charte (couleurs, typographie, 44 px, focus, pas de couleur seule) | 🟡 | `tailwind.config.js`, `index.css` ; cibles 44 px vérifiées en e2e sur la navigation mobile uniquement |
| Pages publiques, attente, refus, correction, invitation, récupération | ✅ | `pages/public/*` |
| Détaillant : navigation basse, accueil, fiche, panier, suivi, réassort | ✅ | `pages/buy/*`, `pages/orders/*` — e2e |
| Grossiste : tableau de bord, catalogue, import, inventaire, commandes, boutique, abonnement | ✅ | `pages/sell/*` — e2e (traitement de commande) |
| Administration : files, justificatifs, incidents, catégories, plans, audit, motif public vs note interne | ✅ | `pages/platform/*` — e2e (approbation) |
| États chargement / vide / erreur / refus / succès sur chaque écran | ✅ | `QueryState`, `ErrorText` |
| FR et AR à 360, 768, 1440 px, lecteurs d'écran | 🟡 | e2e mobile arabe (Pixel 7, 5 écrans acheteur sans débordement) ; autres largeurs et lecteur d'écran non vérifiés automatiquement |
| Montants masqués au magasinier (API et documents) | ✅ | `amounts.view` absent du rôle — `test_orders.py` |

## §10 Messages, alertes, indicateurs

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Fil par commande, échappé, paginé, non-lu, consultation périodique en pause en arrière-plan | ✅ | `messaging`, `refetchIntervalInBackground: false` |
| Notifications et emails dédupliqués, tentatives limitées, journal, relance | ✅ | T19, écran Administration → Emails |
| Indicateurs en base par période, définitions affichées, exports CSV selon permissions | ✅ | `reporting` — T21 |

## §11 Monétisation

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Plans essai / essentiel / pro modifiables, essai unique, demande, activation manuelle, reçu, rappels J−7/J−1 | ✅ | `subscriptions` — `test_subscriptions.py` |
| Quotas en transaction (import, invitation), expiration sans perte, baisse avec sélection | ✅ | T16, T26, `test_subscriptions.py` |

## §12 Modèle et API

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Diagramme Mermaid, migrations, contraintes, index (vendeur+état+date, acheteur+date, échéance, outbox) | ✅ | [DATABASE.md](DATABASE.md), `orders/models.py` Meta |
| Contrats `/api/v1` et OpenAPI | ✅ | [openapi.yaml](openapi.yaml) (0 avertissement de génération), [API.md](API.md) |
| 400/403/404/409, montants `_millimes`, ISO 8601 UTC, actions permises fournies | ✅ | `common/errors.py`, `next_actions` |

## §13 Sécurité

| Exigence | État | Implémentation / preuve |
|---|---|---|
| Refus par défaut, filtrage à l'accès aux données, 404 hors périmètre | ✅ | T03, e2e cloisonnement |
| Prix et stocks cachés aux visiteurs et entreprises non approuvées | ✅ | T01, e2e |
| Hachage, limites de tentatives, réponses neutres | ✅ | `LoginAttempt`, `password-reset` neutre |
| **Second facteur administrateur en production** | ✅ | TOTP — `test_admin_otp.py` ; configuration : [DEPLOYMENT.md](DEPLOYMENT.md#second-facteur-administrateur) |
| Justificatifs isolés, type réel, noms aléatoires, téléchargement contrôlé | ✅ | `common/uploads.py`, `private_media` |
| Secrets par environnement, cookies Secure, HSTS, CSRF, CSP, logs sans données sensibles, DEBUG et démo interdits en production | ✅ | `config/settings.py`, `test_ops.py`, `test_demo.py`, `test_admin_otp.py` |
| Conservation, export des données, points juridiques | 🟡 | listés dans [DECISIONS.md](DECISIONS.md#à-valider-avant-commercialisation), à trancher |

## §14–18 Démonstration, recette, livraison

| Exigence | État | Implémentation / preuve |
|---|---|---|
| `seed_demo` complet, relançable, dev uniquement, secrets générés ; fichiers d'import ; DEMO.md | ✅ | `test_demo.py`, [DEMO.md](DEMO.md) |
| Recette T01–T28 automatisée, concurrence réelle | ✅ | [TESTING.md](TESTING.md) |
| Playwright : inscription, achat multi-vendeur, préparation → réception, clavier, console | ✅ | `tests/e2e/specs` |
| Playwright : publication | ✅ | `publication.spec.ts` (import → validation plateforme → visible en catalogue) |
| Performance p95 < 500 ms sur 10 000 offres | ✅ | p95 = 102 ms ([TESTING.md](TESTING.md#performance-de-la-recherche-catalogue)) |
| README, Compose, commandes §17, sauvegarde + restauration testée, déploiement VPS documenté | ✅ | [README](../README.md), [DEPLOYMENT.md](DEPLOYMENT.md), `infra/*.sh` |
| CI (lint, types, tests, migrations manquantes, schéma API) | ✅ | `.github/workflows/ci.yml` — [exécution verte](https://github.com/mahdifersi/StockLink/actions/runs/50144050033) |
