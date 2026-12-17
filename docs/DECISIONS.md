# Décisions

Format court : contexte → décision → conséquence. Les décisions marquées **À valider** relèvent du métier ou du juridique et doivent être confirmées avant commercialisation.

## Architecture

**D01 — Monolithe modulaire Django + PostgreSQL.** La validation d'un panier multi-grossistes doit être atomique (toutes les commandes et réservations ou aucune, T06). Une base transactionnelle unique le garantit sans saga ni transaction distribuée. Modules découpés par domaine (`apps/*`) avec services explicites, extractibles plus tard si nécessaire.

**D02 — SPA React séparée, même origine via proxy.** Le frontend est servi par nginx qui proxifie `/api`. Même origine : cookies de session `HttpOnly` + CSRF classique, pas de jeton dans le stockage du navigateur, pas de CORS.

**D03 — Sessions serveur plutôt que JWT.** Révocation immédiate (déconnexion, retrait d'un membre, T17), entreprise active stockée côté serveur et relue à chaque requête.

**D04 — Entreprise active explicite + en-tête `X-Organization-Id`.** Un utilisateur peut appartenir à plusieurs entreprises. Toute écriture doit annoncer l'entreprise visée ; si un autre onglet a changé d'entreprise entre-temps, le serveur refuse (`409 ORG_MISMATCH`) au lieu d'écrire au mauvais nom (T24).

**D05 — 404 pour tout objet hors périmètre.** Ne pas distinguer « n'existe pas » de « ne vous appartient pas » (T03).

**D06 — Montants en millimes entiers.** Aucun flottant ; le prix du lot est la référence et le prix par pièce est dérivé pour l'affichage et la comparaison, jamais l'inverse.

**D07 — Stock par journal immuable + solde contraint.** `StockMovement` (append-only, triggers PostgreSQL) + `InventoryBalance` avec CHECK `physical ≥ reserved ≥ 0`. Une `event_key` unique par effet métier rend chaque opération rejouable sans double effet (T11). `reconcile_stock` vérifie solde = somme des mouvements.

**D08 — Réservation à la validation, sortie à l'expédition.** Le panier ne réserve rien (pas de stock bloqué par des paniers abandonnés). La réservation est libérée par refus, annulation ou expiration du délai d'acceptation (24 h configurable).

**D09 — Verrouillage pessimiste ordonné pour la validation, optimiste pour les éditions.** `SELECT … FOR UPDATE` des soldes triés par `offer_id` (pas d'interblocage entre deux paniers croisés, T07) ; `version` sur les offres, soldes et commandes pour les éditions humaines (message de conflit plutôt qu'écrasement).

**D10 — Devis serveur + idempotence.** Le client ne calcule aucun total qui fasse foi : il demande un devis (durée 15 min), puis valide ce devis avec une clé d'idempotence. Toute différence au moment de la validation (prix, frais, stock, zone, abonnement) annule et renvoie les écarts (T12).

**D11 — Outbox transactionnelle pour notifications et emails.** L'événement est écrit dans la transaction métier ; un worker unique (`scheduler`) le distribue. Une panne SMTP retarde l'email sans perdre la commande ni dupliquer l'alerte (T19).

**D12 — Un seul worker périodique, sans broker.** Volumes du pilote modestes : une boucle `run_scheduler` (tâches idempotentes) évite Redis/Celery. À revoir si le volume d'emails ou de tâches l'exige.

**D13 — Imports en deux temps.** Aperçu sans effet (erreurs ligne par ligne, CSV d'erreurs), puis confirmation qui revérifie les versions des offres touchées ; tout ou rien, rejouable par `client_import_id` (T13, T28).

**D14 — Référentiel produit validé par la plateforme.** Les grossistes proposent des références ; l'administration valide, refuse ou fusionne les doublons (GTIN, nom). C'est ce qui rend les offres comparables entre grossistes.

**D15 — Paiement hors plateforme, déclaré.** V1 : le grossiste déclare règlements et remboursements (événements immuables) ; aucun flux financier ne transite par StockLink. Les indicateurs utilisent la date de l'événement (T21).

**D16 — Abonnements configurables en base.** Plans (limites d'offres, de membres, fonctionnalités comme imports ou exports) modifiables par l'administration ; activation manuelle après paiement hors ligne. Expiration : les offres sortent de la recherche, les commandes en cours restent traitables (T16).

**D17 — PDF générés côté serveur (ReportLab) avec police embarquée.** Bon de commande et bon de livraison bilingues ; mise en forme arabe par `arabic-reshaper` + `python-bidi`.

**D18 — Fichiers privés hors de la racine publique.** Justificatifs et pièces jointes dans `private_media`, servis par l'API après contrôle d'accès ; seules les images produits sont publiques.

**D19 — Données de démonstration séparées des fixtures de test.** `seed_demo` (interdit en production, idempotent, secrets générés) ne sert jamais aux tests ; les tests construisent leurs données via `tests/factories.py`.

**D20 — Outillage Node via Docker en local.** Le poste de développement n'a que Node 16 ; toute la chaîne frontend s'exécute dans `node:20-alpine` (service `frontend` du Compose).

**D21 — Invalidation du cache client au changement d'identité.** Changement d'utilisateur ou d'entreprise : suppression de tous les caches privés puis mise à jour **en place** de la requête `me` (`replaceSession`). `queryClient.clear()` est proscrit à cet endroit : il retire la requête sans notifier les composants montés, qui gardaient l'identité précédente (bug trouvé par les tests e2e).

**D22 — Codes promo propres à chaque grossiste.** Un grossiste ne peut remiser que ses propres marchandises ; la plateforme n'en finance aucun. Remise calculée et figée par le serveur, jamais par le client ; plafonds d'utilisation garantis sous verrou ; une commande refusée, annulée ou expirée rend son utilisation. Gestion réservée au propriétaire (`prices.edit`), comme les prix.

**D23 — Visite guidée mémorisée côté serveur.** Le tutoriel de première connexion est enregistré par utilisateur et par espace dans la base (`User.tutorials_seen`) plutôt que dans le navigateur : il n'apparaît qu'une fois, même sur un autre appareil, et chaque espace (un utilisateur peut être détaillant et grossiste) a sa propre visite. Les étapes ouvrent la vraie page expliquée (fenêtre modale, pas de surlignage d'éléments, plus robuste aux évolutions d'écran) et sont filtrées par les permissions du rôle.

## À valider avant commercialisation

| Sujet | Choix V1 | Question ouverte |
|---|---|---|
| Fiscalité | Montants TTC saisis par le grossiste ; aucun calcul de TVA ni facture fiscale | Les documents « bon de commande » / « bon de livraison » suffisent-ils, ou faut-il une facturation conforme (hors V1 selon la spec) ? |
| Délai d'acceptation | 24 h calendaires, expiration automatique | Faut-il exclure dimanches et jours fériés ? |
| Frais de livraison | Par gouvernorat (et ville facultative), minimum de commande et seuil de gratuité par zone | Faut-il des frais au poids/volume pour certains grossistes ? |
| Abonnements | Prix et limites des plans par défaut (essai, essentiel, pro) issus de la spec | Tarifs réels, durée d'essai, politique de relance et de suspension |
| Retours | Seuls les lots déclarés revendables réintègrent le stock ; le remboursement est déclaré séparément | Délai maximal de déclaration d'un incident après livraison |
| Données personnelles | Comptes et entreprises conservés ; historique immuable | Durées de conservation, procédure d'export/suppression (loi organique 2004-63), hébergement en Tunisie ou non |
| Emails | Relais SMTP à choisir | Fournisseur, domaine expéditeur (SPF/DKIM/DMARC) |
| Codes promo | Remise sur les marchandises seulement ; minimum de commande du grossiste et livraison offerte calculés **après** remise (décision du 2026-12-17) ; minimum propre au code calculé avant remise ; un code par grossiste et par commande | Faut-il des codes plateforme (financés par StockLink) ou réservés à certains détaillants ? |
| Validation des dossiers | Justificatif obligatoire (registre de commerce ou patente) | Liste exacte des pièces exigées selon le statut juridique |
