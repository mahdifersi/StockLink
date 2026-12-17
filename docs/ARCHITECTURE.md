# Architecture

## Vue d'ensemble

```mermaid
flowchart LR
    B[Navigateur<br/>SPA React FR/AR] -->|HTTPS :8080| P[proxy nginx<br/>SPA statique + /api + /media]
    P -->|/api/v1| API[backend<br/>Django + DRF + gunicorn]
    API --> DB[(PostgreSQL 16)]
    S[scheduler<br/>run_scheduler] --> DB
    S -->|SMTP| M[Mailpit en local<br/>relais SMTP en production]
    API --> V[(volumes media / private_media)]
    P -.->|lecture seule| V
```

| Service | Rôle | Santé |
|---|---|---|
| `proxy` | Sert le build Vite, proxifie `/api/` vers `backend:8000`, sert les images produits publiques (`/media/`), en-têtes de sécurité (CSP, X-Frame-Options, nosniff) | port publié `HTTP_PORT` |
| `backend` | API REST `/api/v1`, applique les migrations au démarrage puis gunicorn | `/api/v1/health/live` (processus), `/api/v1/health/ready` (PostgreSQL, 503 sinon) |
| `scheduler` | Boucle périodique : expiration des commandes non acceptées, expiration/rappels d'abonnement, outbox → alertes, envoi d'emails avec reprise | fichier heartbeat < 180 s |
| `postgres` | Données, contraintes, triggers d'immutabilité | `pg_isready` |
| `mailpit` | Capture des emails en local (aucun envoi réel) | — |

Monolithe modulaire volontaire (voir [DECISIONS.md](DECISIONS.md)) : une seule base transactionnelle rend la validation multi-vendeurs atomique sans transactions distribuées.

## Backend (`backend/`)

```
config/            settings (12-factor, variables d'environnement), urls, api_urls (toutes les routes /api/v1)
apps/
  common/          contexte d'entreprise, erreurs, idempotence, immutabilité, argent, géo, uploads, santé, seed_demo
  accounts/        inscription, email, sessions, mots de passe, verrouillage
  organizations/   entreprises, équipes, invitations, adresses, zones, validation plateforme, justificatifs privés
  subscriptions/   plans configurables, périodes, droits par plan, demandes
  catalog/         référentiel produits, offres, paliers, recherche, comparaison, favoris, imports CSV/XLSX
  inventory/       soldes et mouvements de stock, réconciliation
  pricing/         calculs purs : paliers, quantités, frais de port (millimes)
  checkout/        panier, devis serveur, validation idempotente et concurrente
  orders/          machine d'états, paiements déclarés, PDF, incidents, retours, réassort
  messaging/       messages de commande, outbox, notifications, emails
  reporting/       indicateurs par période (Africa/Tunis), exports CSV
  audit/           journal immuable des actions sensibles
```

Règles de construction :

- **Vues minces** : validation d'entrée (serializers) puis appel d'un service ; toute règle métier vit dans `apps/*/services.py` (ou `imports.py`, `documents.py`).
- **Contexte d'entreprise** (`apps/common/context.py`) : l'entreprise active vient de la session ; l'adhésion et le rôle sont **relus en base à chaque requête** (révocation immédiate, T17). Toute requête mutante doit porter `X-Organization-Id` égal à l'entreprise active, sinon `409 ORG_MISMATCH` (deux onglets, T24). Un objet hors périmètre répond `404` (pas de fuite d'existence, T03).
- **Permissions** par (type d'entreprise, rôle) : propriétaire, acheteur, commercial, magasinier — table `PERMISSIONS`. Les droits du plan d'abonnement (`subscriptions.services`) s'ajoutent : un grossiste expiré ne publie plus et ses offres disparaissent de la recherche, ses commandes en cours restent traitables (T16).
- **Erreurs** : enveloppe unique `{code, message, details, request_id}` ; codes stables traduits côté client (`codes.*`).
- **Stock** : disponible = physique − réservé. Toute mutation passe par `inventory.services.apply_movement` (mouvement immuable à `event_key` unique). Réservation à la validation, sortie à l'expédition, libération à l'annulation/expiration/refus, retour revendable sur réception.
- **Commandes** : statuts modifiés uniquement par `orders.services.transition` (table des transitions autorisées par statut, rôle et camp). Chaque transition écrit un `OrderEvent` et un événement d'outbox dans la même transaction.
- **Notifications** : pattern outbox — l'événement est enregistré dans la transaction métier ; le scheduler crée les alertes et emails ; un email en échec est retenté sans dupliquer l'alerte (T19).
- **Fichiers** : images produits dans `media` (public) ; justificatifs et pièces jointes dans `private_media`, servis uniquement par l'API après contrôle d'accès ; type vérifié par signature (`filetype`), taille bornée.

## Frontend (`frontend/`)

```
src/
  api/        client fetch (CSRF, X-Organization-Id, enveloppe d'erreur), schema.d.ts généré depuis docs/openapi.yaml
  lib/        session/contexte, formatage (millimes ↔ TND, dates Africa/Tunis), référentiels
  components/ kit UI accessible (Dialog natif, Alert, Badge, Money, QueryState…), QuantityStepper, MetricsPanel
  layouts/    AppShell : navigation desktop + barre inférieure mobile, sélecteur d'entreprise et de langue
  pages/      public/ (accueil, inscription, connexion…), buy/, sell/, orders/, account/, platform/
  i18n/       fr.json, ar.json (clés identiques, testées), direction RTL appliquée sur <html>
```

- **TanStack Query** pour tout l'état serveur ; aucune règle métier dupliquée côté client au-delà de l'aide à la saisie (pas/minimum) : totaux, frais et disponibilité viennent toujours du serveur.
- **Validation de commande** : clé d'idempotence conservée en `sessionStorage` ; en cas de réponse perdue ou de session expirée, le client **vérifie le résultat** (`GET /checkout/confirmations/{key}`) avant toute nouvelle tentative (T08, T27).
- **Routage** par espace : `/buy/*` (détaillant), `/sell/*` (grossiste), `/platform/*` (administration), garde côté client doublée par le contrôle serveur.
- **Accessibilité** : navigation clavier, focus visible, cibles tactiles ≥ 44 px, `prefers-reduced-motion`, styles d'impression pour les commandes.

## Flux principal : validation multi-vendeurs

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API checkout
    participant DB as PostgreSQL
    C->>A: POST /checkout/quote (groupes, modes, adresse)
    A->>DB: lecture offres, paliers, zones, abonnements
    A-->>C: devis (lignes, frais, totaux, expire_at)
    C->>A: POST /checkout/confirm {quote_id} + Idempotency-Key
    A->>DB: BEGIN ; verrou clé d'idempotence ; verrou devis
    A->>DB: SELECT … FOR UPDATE soldes triés par offer_id
    A->>DB: revalidation prix / stock / zone / abonnement
    alt écart ou stock insuffisant
        A->>DB: ROLLBACK (aucune commande, aucune réservation)
        A-->>C: 409 QUOTE_CHANGED / INSUFFICIENT_STOCK (+ détails)
    else valide
        A->>DB: CheckoutGroup + 1 Order par grossiste + réservations + outbox ; COMMIT
        A-->>C: 201 commandes (rejouable à l'identique avec la même clé)
    end
```
