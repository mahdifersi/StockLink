# Feuille de route

Lots de la spécification (§16). État vérifié le 2026-12-17 ; preuves détaillées dans [docs/TESTING.md](docs/TESTING.md) et [FINAL_AUDIT.md](FINAL_AUDIT.md).

| Lot | Livraison vérifiable | État |
|---|---|---|
| L0 | Dépôt, architecture, Compose, migrations, CI, page connectée à /health | Fait — stack Compose vérifiée (santé, proxy, scheduler, Mailpit), CI écrite (non exécutée : aucun push) |
| L1 | Inscription, approbation, sessions, équipes, FR/AR, contrôle d'accès | Fait — T01, T17, T24, T26 ; parcours Playwright inscription → approbation |
| L2 | Produits, offres, inventaire, zones, approbation, recherche | Fait — T13, T20, T23, T28 ; recherche p95 = 102 ms sur 10 000 offres |
| L3 | Panier, devis, validation concurrente, séparation des commandes, T04–T10 | Fait — T04–T09, T12, T14, T25, T27 (concurrence réelle PostgreSQL) |
| L4 | Traitement vendeur, réception, paiement déclaré, PDF, expiration, réassort | Fait — T02, T03, T10, T11, T16, T21, T22 ; parcours Playwright jusqu'à la réception |
| L5 | Imports, favoris, comparaison, notifications, messagerie, retours, incidents | Fait — T13, T15, T19, T23, T28 |
| L6 | Abonnements, droits, administration, tableaux de bord, exports | Fait — T16, `test_subscriptions.py`, second facteur administrateur |
| L7 | Recette, accessibilité, performances, sauvegarde/restauration, documentation | Fait avec réserves — voir « Restant » |

## Restant avant une mise en production

1. Exécuter la CI sur le dépôt distant (le dépôt n'a pas été poussé).
2. Audit d'accessibilité outillé (axe) et test avec lecteur d'écran ; vérification visuelle manuelle aux largeurs 360/768/1440 px sur tous les écrans (seuls les écrans acheteur sont contrôlés automatiquement en mobile arabe).
3. Mesure de charge via le proxy sur la machine cible.
4. Découpage du bundle frontend (680 kB, 201 kB gzip) par chargement différé des espaces vendeur et administration.
5. Décisions métier et juridiques listées dans [docs/DECISIONS.md](docs/DECISIONS.md#à-valider-avant-commercialisation).

## Hors V1 (spécification)

Applications natives, synchronisation ERP, paiement bancaire intégré, crédit fournisseur, multi-entrepôts, optimisation de tournées, facturation fiscale automatisée.
