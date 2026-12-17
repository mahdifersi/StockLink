# Base de données

PostgreSQL 16. Schéma géré exclusivement par les migrations Django (`backend/apps/*/migrations`). Les migrations s'appliquent au démarrage du service `backend` (`migrate --noinput`, jamais de remise à zéro) et sont vérifiées en CI (`makemigrations --check`).

## Conventions

- **Montants** : entiers en **millimes** (`*_millimes`, `BigIntegerField`), 1 TND = 1 000 millimes. Conversions avec `Decimal`, arrondi explicite ; un prix de lot n'est jamais recalculé depuis un prix par pièce arrondi.
- **Horodatages** : `timestamptz` stockés en UTC, affichés en `Africa/Tunis`. Les périodes des indicateurs sont calculées en heure de Tunis.
- **Identifiants** : UUID pour les objets exposés (offres, commandes, organisations, devis…), entiers internes pour les utilisateurs et adhésions.
- **Suppression** : `on_delete=PROTECT` par défaut sur tout ce qui fait partie de l'historique ; archivage (`archived_at`) plutôt que suppression des offres.

## Modèle relationnel

```mermaid
erDiagram
    User ||--o{ Membership : "appartient"
    Organization ||--o{ Membership : "équipe"
    Organization ||--o{ Invitation : ""
    Organization ||--o{ Address : "adresses (détaillant)"
    Organization ||--o{ OrganizationDocument : "justificatifs privés"
    Organization ||--o{ DeliveryRule : "zones (grossiste)"
    Organization ||--o{ Subscription : ""
    Plan ||--o{ Subscription : ""
    Organization ||--o{ PlanRequest : ""
    Subscription ||--o| SubscriptionReceipt : ""

    Category ||--o{ Category : "parent"
    Category ||--o{ Product : ""
    Brand ||--o{ Product : ""
    Product ||--o{ SellerOffer : "offres comparables"
    Organization ||--o{ SellerOffer : "vend"
    SellerOffer ||--o{ PriceTier : "paliers"
    SellerOffer ||--|| InventoryBalance : "stock"
    SellerOffer ||--o{ StockMovement : "journal immuable"
    Organization ||--o{ ImportBatch : ""
    Organization ||--o{ PromoCode : "codes promo (grossiste)"
    PromoCode ||--o{ PromoRedemption : "utilisations"
    Order ||--o| PromoRedemption : ""

    User ||--o{ Cart : ""
    Cart ||--o{ CartLine : ""
    Cart ||--o{ CheckoutQuote : "devis serveur"
    CheckoutQuote ||--o| CheckoutGroup : "une seule validation"
    CheckoutGroup ||--o{ Order : "une commande par grossiste"
    Order ||--o{ OrderItem : "lignes figées"
    Order ||--o{ OrderEvent : "historique immuable"
    Order ||--o{ PaymentEvent : "paiements déclarés (immuable)"
    Order ||--o{ Message : "fil acheteur/vendeur"
    Order ||--o{ Incident : ""
    Incident ||--o{ IncidentLine : ""
    Incident ||--o{ IncidentMessage : ""
    Incident ||--o{ IncidentAttachment : ""
    OrderItem ||--o{ ReturnReceipt : "retours reçus (immuable)"

    OutboxEvent ||--o{ Notification : ""
    OutboxEvent ||--o{ EmailDelivery : ""
    AuditLog }o--|| Organization : ""
```

## Tables par module

| Module | Tables | Rôle |
|---|---|---|
| accounts | `User`, `OneTimeToken`, `LoginAttempt` | Comptes (email unique, vérification), jetons à usage unique hachés, verrouillage après échecs |
| organizations | `Organization`, `Membership`, `Invitation`, `Address`, `OrganizationDocument`, `DeliveryRule` | Entreprises (grossiste/détaillant), statut de validation, rôles et permissions, zones de livraison par gouvernorat/ville |
| subscriptions | `Plan`, `Subscription`, `PlanRequest`, `SubscriptionReceipt` | Offres d'abonnement configurables (limites, fonctionnalités), périodes, demandes de changement |
| catalog | `Category`, `Brand`, `Product`, `SellerOffer`, `PriceTier`, `Favorite`, `FollowedSeller`, `ImportBatch` | Référentiel produits validé par la plateforme, offres vendeurs (lot, minimum, pas, paliers), imports en deux temps |
| pricing | `PromoCode`, `PromoRedemption` | Codes promo des grossistes (pourcentage ou montant, période, minimum, plafonds global et par détaillant) ; une utilisation par commande, libérée si la commande est refusée, annulée ou expirée |
| inventory | `InventoryBalance`, `StockMovement` | Stock physique/réservé par offre ; chaque mutation est un mouvement immuable à `event_key` unique |
| checkout | `Cart`, `CartLine`, `CheckoutQuote`, `IdempotencyRecord`, `CheckoutGroup` | Panier par utilisateur et entreprise, devis serveur à durée limitée, idempotence de la validation |
| orders | `Order`, `OrderItem`, `OrderEvent`, `PaymentEvent`, `Incident*`, `ReturnReceipt` | Commandes par grossiste avec prix figés, machine d'états, paiements déclarés, litiges et retours |
| messaging | `Message`, `MessageReadState`, `OutboxEvent`, `Notification`, `EmailDelivery` | Messagerie liée à la commande, outbox transactionnelle, alertes et emails avec reprise |
| audit | `AuditLog` | Journal des actions sensibles (validation, droits, prix, paiements, administration) |

## Contraintes d'intégrité notables

| Contrainte | Où | Garantie |
|---|---|---|
| `physical_qty ≥ reserved_qty ≥ 0` | `InventoryBalance` (CHECK) | Jamais de vente sous le réservé ni de réservé négatif (T20) |
| `event_key` unique | `StockMovement` | Une expédition rejouée ne sort le stock qu'une fois (T11) |
| `uniq_seller_sku` | `SellerOffer` | Pas de doublon de SKU par grossiste (T13, T28) |
| prix > 0, `min_qty`, `step_qty`, `pieces_per_unit` ≥ 1 | `SellerOffer`, `PriceTier` (CHECK) | Données tarifaires cohérentes |
| OneToOne `CheckoutGroup.quote` | `CheckoutGroup` | Un devis = une seule validation (T25) |
| clé d'idempotence unique par entreprise | `IdempotencyRecord` | Double clic / réponse perdue sans doublon (T08, T09) |
| `client_import_id` unique par grossiste | `ImportBatch` | Rejeu d'un import sans effet double |
| Triggers `*_immutable` (UPDATE/DELETE interdits) | `AuditLog`, `StockMovement`, `OrderEvent`, `PaymentEvent`, `ReturnReceipt` | Historique non modifiable, même par SQL direct (migration `common/0001`) |
| `total = subtotal − discount + fee`, `0 ≤ discount ≤ subtotal` | `Order` (CHECK) | Totaux cohérents même en cas d'écriture directe |
| `uniq_seller_promo_code`, valeur cohérente avec le type (1–9 000 pb ou montant > 0) | `PromoCode` | Pas de doublon, pas de remise aberrante |
| Index GIN trigramme | `SellerOffer.sku` | Recherche par fragment de SKU |

## Verrouillage et concurrence

- Validation du panier : `SELECT … FOR UPDATE` sur les `InventoryBalance` **triés par `offer_id`** (ordre global, pas d'interblocage), dans une transaction unique pour toutes les commandes du devis (T05–T07).
- Transitions de commande : verrou sur `Order` puis sur les soldes triés (même ordre partout) — `apps/orders/services.transition`.
- Codes promo : verrou des `PromoCode` utilisés (triés par id) entre le panier et les soldes, puis recomptage des utilisations : le dernier usage d'un code plafonné ne peut pas être pris deux fois.
- Ajustements de stock manuels : verrou optimiste par `version` (`VERSION_CONFLICT` si la version attendue a changé).
- Les tests de concurrence ouvrent de vraies connexions PostgreSQL distinctes synchronisées par barrière (`tests/helpers.run_concurrently`).

## Sauvegarde et restauration

Voir [DEPLOYMENT.md](DEPLOYMENT.md#sauvegarde-et-restauration) : `infra/backup.sh` (pg_dump format custom + archives des volumes médias + sommes SHA-256) et `infra/restore-test.sh` (restauration dans un conteneur PostgreSQL jetable, comparaison des volumes de lignes et présence des triggers).
