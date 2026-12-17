# Démonstration StockLink — 5 minutes, deux navigateurs

Objectif : montrer le parcours complet d'une commande, des données initiales jusqu'à la réception, avec une détaillante (navigateur 1) et un grossiste (navigateur 2, ou fenêtre privée).

## Préparation (1 fois, ~2 min)

```sh
docker compose up -d --build
docker compose run --rm backend python manage.py seed_demo
```

`seed_demo` affiche **une seule fois** les comptes créés et leurs mots de passe générés (domaine `example.test`, aucun email réel). Pour les régénérer : `docker compose run --rm backend python manage.py seed_demo --reset-passwords`. La commande refuse de s'exécuter avec `STOCKLINK_ENV=production`.

| Rôle | Compte | Utilité dans la démo |
|---|---|---|
| Détaillante (propriétaire) | `epicerie-sfax@example.test` | Acheteuse du scénario chiffré, adresse à Sfax éligible à la livraison |
| Grossiste A (propriétaire) | `grossiste-a@example.test` | Abonnement Pro, offre `HUILE-12`, zone Sfax à 8,000 TND |
| Grossiste B | `grossiste-b@example.test` | Essai, offres comparables (`EAU-6`) |
| Commercial A | `commercial-a@example.test` | Traite les commandes, ne modifie ni prix ni paiements |
| Administrateur | `admin@example.test` | Validations, catégories, journal d'audit, emails |

Application : http://localhost:8080 — Emails capturés : http://localhost:8025

Fichiers d'import prêts à l'emploi (grossiste A) : [demo/catalogue-valide.csv](demo/catalogue-valide.csv), [demo/catalogue-avec-erreurs.csv](demo/catalogue-avec-erreurs.csv), [demo/catalogue-valide.xlsx](demo/catalogue-valide.xlsx) (régénérables avec `python manage.py demo_files`).

## Déroulé

| Temps | Navigateur 1 — détaillante | Navigateur 2 — grossiste A |
|---|---|---|
| 0:00 | Connexion → tableau de bord acheteur (commandes en cours, réassort, fournisseurs) | Connexion → « À accepter », alertes de stock bas |
| 0:30 | Catalogue → recherche « tournesol » → comparaison A/B/C : prix par pièce, lot, frais, délai | — |
| 1:00 | Ajouter `HUILE-12` (A) : saisir **9** → message « Quantité impossible… quantité valide la plus proche : 10 » (minimum 2, par 2) ; choisir **10** → palier appliqué | — |
| 1:30 | Panier : sous-total 225,000 + livraison 8,000 = **233,000 TND**, progression vers le minimum. « Vérifier et valider » → récapitulatif serveur → « Valider 1 commande(s) » | — |
| 2:00 | Écran de succès, référence `SL-…`, délai d'acceptation de 24 h affiché | La commande apparaît dans « À accepter » (rafraîchissement ou alerte) |
| 2:30 | — | Ouvrir la commande → **Accepter** → **Commencer la préparation** → **Marquer expédiée** ; message « Livraison prévue demain » dans le fil |
| 3:15 | Le statut et le message apparaissent dans la commande (fil rafraîchi toutes les 15 s) | **Marquer livrée** (date de livraison) ; bon de livraison PDF |
| 3:45 | **Confirmer la réception** ; bon de commande PDF (FR/AR) ; « Commander à nouveau » montre l'aperçu sans créer de commande | **Déclarer le règlement** (espèces) → statut de paiement mis à jour |
| 4:30 | Basculer en **العربية** (sélecteur de langue) : interface RTL, montants identiques | Stock → historique des mouvements : réservation puis sortie unique à l'expédition |
| 5:00 | Fin : indicateurs du mois sur le tableau de bord | Fin : indicateurs vendeur (CA livré, commandes, panier moyen) |

À la première connexion de chaque compte, une **visite guidée** présente les services de l'espace : cliquez « Commencer la visite » pour la montrer, ou « Passer le tutoriel ». Le bouton « ❓ Guide » de l'en-tête la relance à tout moment.

## Variantes utiles (si le temps le permet)

- **Import** (grossiste A) : Offres → Importer → `catalogue-avec-erreurs.csv` : aperçu ligne par ligne, rien n'est appliqué ; puis `catalogue-valide.csv` : créations/mises à jour, confirmer.
- **Droits** : se connecter en `commercial-a@example.test` → pas de bouton de modification de prix ni de déclaration de règlement ; le serveur répond 403 même via l'API (T02).
- **Code promo** : le détaillant saisit `BIENVENUE10` dans le groupe du grossiste A du panier (10 %, dès 100,000 TND, une fois par détaillant) : remise visible au panier, au récapitulatif, sur la commande et le bon de commande PDF. Le grossiste A gère ses codes dans Réglages → Codes promo.
- **Abonnement expiré** : les offres du grossiste C n'apparaissent pas dans le catalogue ; ses commandes en cours restent traitables.
- **Administration** : `admin@example.test` → Validations → dossier « Épicerie Sakiet » en attente avec justificatif PDF ; motif public vs note interne.

## Remise à zéro de la démo

Aucune commande de suppression n'est fournie : relancer `seed_demo` ne crée pas de doublons. Pour repartir d'une base vierge, l'opérateur supprime **lui-même** le volume `stocklink_pgdata` (opération destructive, à faire en connaissance de cause).
