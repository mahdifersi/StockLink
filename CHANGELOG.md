# Changelog

Format inspiré de Keep a Changelog. Dates au format AAAA-MM-JJ.

## [1.2.0] — 2026-12-17

### Ajouté

- **Visite guidée à la première connexion** : tutoriel détaillé propre à chaque espace (détaillant 11 étapes, grossiste jusqu'à 13, administration 7) qui ouvre la page de chaque service expliqué ; étapes filtrées selon le rôle (un magasinier ne voit ni prix, ni codes promo, ni encaissements) ; mémorisé côté serveur par utilisateur et par espace (`POST /me/tutorial`), passable (bouton ou Échap) et rejouable à tout moment avec le bouton « Guide » ; français et arabe.

### Tests

- Scénarios e2e rendus rejouables sur les données de démonstration : réapprovisionnement préalable par le grossiste (mouvement de stock « réception ») lorsque le disponible ne suffit plus.

## [1.1.0] — 2026-12-17

### Ajouté

- **Codes promo des grossistes** : création par le propriétaire (pourcentage ou montant fixe, période de validité, minimum de marchandises, plafond global et par détaillant, activation/désactivation, statistiques d'utilisation), saisie par le détaillant dans le panier par grossiste avec vérification immédiate, remise recalculée au devis, recontrôlée sous verrou à la confirmation et figée sur la commande (API, PDF, export CSV). Code `BIENVENUE10` dans les données de démonstration.
- Minimum de commande du grossiste et livraison offerte calculés sur les marchandises **après** remise (le panier, le devis et la confirmation appliquent la même règle).

## [1.0.0-rc1] — 2026-12-17

Première version candidate de la V1 (lots L0 à L7 de la spécification).

### Ajouté

- **Socle** : Django 5.2 + DRF, PostgreSQL 16, monolithe modulaire (`apps/*`), enveloppe d'erreur unique, `request_id`, journaux JSON (accès structuré : méthode, chemin sans paramètres, statut, durée, utilisateur, entreprise), en-têtes de sécurité, sondes `/health/live` et `/health/ready`.
- **Comptes et entreprises** : inscription en étapes, vérification d'email, dossier et justificatifs privés, revue plateforme (motif public / note interne), équipes, invitations avec expiration, révocation, transfert de propriété, entreprise active et protection deux onglets.
- **Second facteur administrateur** (TOTP RFC 6238, sans dépendance) : enrôlement, code à chaque connexion, anti-rejeu, limite de tentatives, réinitialisation auditée (`reset_admin_otp`) ; obligatoire en production.
- **Catalogue** : référentiel produits validé (fusion des doublons), offres vendeurs avec lot, minimum, pas et paliers, recherche filtrable paginée, comparaison par besoin en pièces, favoris, fournisseurs suivis.
- **Imports** CSV/XLSX en deux temps (aperçu, erreurs téléchargeables, confirmation atomique, rejeu sans effet, contrôle de version), export neutralisant les formules.
- **Stock** : soldes contraints et journal immuable, réservation à la validation, sortie à l'expédition, ajustements versionnés, alertes de seuil bas, réconciliation.
- **Panier et validation** : panier persistant multi-grossistes, zones et frais par gouvernorat/ville, retrait, devis serveur de 15 min, validation idempotente et concurrente (une commande par grossiste).
- **Commandes** : machine d'états centralisée, expiration automatique, paiements déclarés, PDF bon de commande / bon de livraison (FR/AR), messagerie, incidents et retours, réassort sans validation automatique.
- **Notifications** : outbox transactionnelle, alertes internes, emails avec reprise et journal.
- **Abonnements** : plans configurables, essai unique, quotas, demandes de changement, rappels J−7/J−1, expiration sans perte de données.
- **Administration** : files de validation, produits, catégories, plans, commandes, audit, emails ; indicateurs par période et exports CSV.
- **Interface** : React + TypeScript, FR/AR avec RTL, navigation mobile basse, états de chargement/vide/erreur/refus, accessibilité clavier.
- **Exploitation** : `compose.yaml` (postgres, backend avec migrations au démarrage, scheduler avec heartbeat, proxy nginx, Mailpit, outillage `frontend`, `e2e`), Dockerfiles, `.env.example`, CI GitHub Actions (lint, migrations manquantes, schéma OpenAPI, tests, build, e2e), scripts de sauvegarde et de test de restauration isolé.
- **Démonstration** : `seed_demo` (3 grossistes, 5 détaillants, 40 produits, 66 offres, 10 commandes à tous les états, secrets générés, interdit en production), fichiers d'import de démo, `docs/DEMO.md`.
- **Tests** : recette T01–T28 automatisée (dont concurrence réelle PostgreSQL), tests Playwright (disponibilité, inscription → approbation, publication par import, achat multi-vendeurs jusqu'à réception, mobile arabe, clavier, cloisonnement), mesure de performance sur 10 000 offres.

### Corrigé pendant la recette

- Bandeau d'indisponibilité : il interrogeait `/health/ready` (servi par le SPA, toujours 200) au lieu de `/api/v1/health/ready` ; il ne pouvait jamais s'afficher. Vérifié par une panne réelle de PostgreSQL.
- Second facteur : plusieurs contrôles directs `is_platform_admin` (incidents en portée plateforme, messages, justificatifs, actions d'administration dans les services) contournaient la vérification du code. Verrouillage global par middleware + test.
- Identifiants mal formés dans les paramètres (`?seller=abc`, `offer_id: "abc"`…) : erreur 500 → `400 VALIDATION_ERROR`.
- Réglage du second facteur lu à l'import du module (instantané) : les surcharges par environnement n'étaient pas toujours prises en compte.
- Image backend : `ruff` ne pouvait pas écrire son cache (utilisateur non root).
- CI : déclenchement sur `master` et schéma OpenAPI rendu déterministe (motifs de mouvement de stock ordonnés).
- Contrôle de santé côté client : le corps de la réponse n'était jamais lu, laissant la requête ouverte.
- Service d'outillage `frontend` : installation des dépendances au premier usage (clone neuf).
- Connexion : l'application renvoyait vers la page de connexion juste après une connexion réussie (cache client vidé sans notifier les composants montés). Remplacé par `replaceSession` ; test de non-régression.
- Proxy : l'en-tête `Host` transmis sans le port faisait échouer le contrôle d'origine CSRF hors port 80.
- Second facteur : les tentatives échouées étaient annulées avec la transaction et ne comptaient pas dans la limite.
- Seed de démonstration : relance impossible à cause d'une ville non normalisée dans la recherche des zones.
- Libellé du compte commercial de démonstration (il voit les montants mais ne modifie ni prix ni paiements).
