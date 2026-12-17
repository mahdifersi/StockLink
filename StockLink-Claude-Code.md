# StockLink — Prompt maître pour Claude Code

## 01. Mission et méthode de travail

Tu es responsable de la conception, du développement full-stack, de l'expérience utilisateur, des tests et de la livraison locale de StockLink. Construis dans le dépôt ouvert une place de marché B2B pour les grossistes et détaillants tunisiens. Livre une V1 complète selon les sections 01 à 18. Travaille en français avec moi, écris le code et les identifiants techniques en anglais. L'application ne nécessite aucun service d'intelligence artificielle.

Commence maintenant par ces actions dans l'ordre.

1. Inspecte le dépôt, les instructions applicables, git status, les manifests, les migrations, les outils disponibles et les tests existants. Préserve les changements locaux et les conventions utiles. Dans un dépôt vide, initialise la structure proposée. Si une application existe, cartographie les écarts et réutilise les composants compatibles.
2. Crée docs/REQUIREMENTS.md avec des exigences numérotées par domaine, docs/ARCHITECTURE.md avec les décisions et diagrammes, et PROJECT_STATUS.md avec une ligne par lot. Inclus les liens entre exigences, fichiers et tests. Si le présent prompt existe déjà dans le dépôt, référence-le comme source de vérité sans le recopier.
3. Donne un plan court, puis écris et exécute le code immédiatement. Poursuis les lots dans l'ordre sans attendre une confirmation entre deux lots. Décide des détails réversibles et consigne tes hypothèses. Demande une décision uniquement en cas de conflit fonctionnel majeur, de risque de perte de données ou d'action externe indispensable.
4. Livre chaque parcours de bout en bout avec migration, règles serveur, API, interface, permissions, données de démonstration et tests. Exécute les contrôles pertinents, corrige les échecs et vérifie le résultat à l'écran si un navigateur est disponible.
5. À chaque lot, mets à jour PROJECT_STATUS.md avec état, preuves, commandes réellement exécutées, erreurs restantes et prochaine action précise. Si le contexte s'épuise, enregistre un point de reprise avant de t'arrêter. À la reprise, compare ce fichier au code et aux tests avant de continuer.
6. Ne supprime aucune donnée existante. Ne pousse aucun commit distant, ne déploie rien publiquement, n'envoie aucun message réel et n'engage aucune dépense. Utilise des services locaux pour le développement. N'invente jamais de résultats de tests.

### Protocole de travail pour Claude Code

Lis cette spécification en entier. Si une lecture est tronquée, reprends à la section suivante jusqu'à la fin. Travaille directement dans le répertoire ouvert. Si le dépôt contient déjà un projet qui ne correspond pas à StockLink, préserve-le et isole StockLink dans un nouveau sous-répertoire. Si tu reçois cette spécification par copier-coller, enregistre-la dans StockLink-Claude-Code.md avant de commencer, sans écraser une version locale différente.

À la première session, crée ou complète CLAUDE.md à la racine du projet. Préserve toute instruction existante pertinente. Limite ce fichier aux informations utiles à chaque session et maintiens-les en phase avec le code.

- Indique le but de StockLink, la structure réelle du dépôt et le chemin de cette spécification.
- Inscris les commandes vérifiées pour démarrer, migrer la base locale, lancer les tests ciblés, reconstruire les types API et exécuter la recette.
- Rappelle les invariants critiques — cloisonnement par entreprise, montants en millimes, stock réservé, idempotence et historique immuable.
- Explique où lire la tâche en cours, où enregistrer les décisions et comment reprendre une session interrompue.
- N'y place ni mot de passe, ni clé, ni jeton, ni donnée client. N'écris rien dans la configuration globale de Claude Code.

Utilise le dépôt comme mémoire partagée entre sessions, y compris si je change de compte. N'exige aucune conversation précédente pour progresser. Pour chaque tâche, note la référence d'exigence, l'effet observable, le test qui le prouve et les fichiers concernés. Commence par un test de régression reproductible pour chaque correction de défaut.

### Format attendu dans PROJECT_STATUS.md

| Champ | Contenu à maintenir |
|---|---|
| Dernière vérification | Date, branche et révision locale si disponibles, présence de changements non validés |
| Lot actif | L0 à L7, dernière action terminée, prochaine exigence |
| État de chaque lot | À faire, en cours, bloqué, à vérifier ou vérifié |
| Exécution locale | Services prêts, ports, commande de lancement et migrations appliquées |
| Contrôles | Commandes exactes, résultats, tests ignorés et cause |
| Blocages | Symptôme observé, tentative effectuée, piste suivante |
| Reprise | Fichier ou fonction à ouvrir, action précise puis commande de vérification |

Mets ce fichier à jour dès qu'une tranche fonctionnelle est vérifiée, avant une opération longue et en fin de session. Après une interruption brutale, commence par examiner les modifications locales et relancer les contrôles ciblés. Une tâche partiellement implémentée reste ouverte. Ne répète pas une migration ou une initialisation de données sans vérifier l'état réel.

### Gestion des obstacles

Si Docker manque, essaie une exécution native isolée avec PostgreSQL local si disponible. Si la base manque, avance sur les composants, les calculs purs et les tests réalisables. Laisse les tests transactionnels en attente de PostgreSQL. Si une installation échoue, identifie l'erreur et conserve les versions compatibles. Ne contourne aucune autorisation et ne désactive aucun contrôle pour faire passer la CI. N'utilise ni reset destructif, ni suppression de volumes, ni migration forcée sur des données existantes. Préserve les fichiers de travail qui ne relèvent pas de ta tâche.

## 02. Produit et scénario de référence

Une épicière à Sfax prépare son réassort depuis son téléphone. Elle recherche de l'huile, compare les tarifs par bouteille et par carton, vérifie qui livre son quartier et complète son panier pour atteindre le minimum du fournisseur. Elle commande chez deux grossistes en une seule validation. chaque grossiste reçoit uniquement sa commande, voit les quantités réservées, prépare et expédie. L'épicière suit les deux livraisons indépendamment et peut renouveler sa commande la semaine suivante.

Le grossiste doit aussi pouvoir importer son catalogue depuis un tableur, ajuster un stock lors d'une vente en magasin et retrouver les commandes à traiter sans ressaisie.

Cible de lancement proposée pour le pilote — épicerie sèche, boissons sans alcool, hygiène et entretien. Catégories configurables. Priorité à la commande répétée sur mobile et au traitement en volume sur ordinateur.

- Marché initial tunisien, devise TND, affichage français à trois décimales, fuseau Africa/Tunis, horodatage UTC en base.
- Français par défaut et arabe avec sens RTL sur tous les écrans. Externalise les textes dès le premier lot. Nom produit français obligatoire, arabe facultatif avec repli explicite. Conserve SKU et téléphones lisibles en RTL.
- Un seul dépôt physique par vendeur en V1. Stock géré en unités de vente entières. Un vendeur assure ses propres livraisons et encaisse directement.
- Paiement à la livraison ou au retrait. La plateforme suit l'encaissement déclaré. Aucun transit de fonds sur StockLink.
- Services en ligne requis pour valider une commande. En cas de coupure, conserve la saisie, indique le statut inconnu si nécessaire et vérifie l'opération avant de proposer une nouvelle tentative.

## 03. Architecture à privilégier dans un dépôt neuf

Construis un monolithe modulaire avec un frontend web responsive et une API. Choisis des versions stables compatibles, vérifie les dépendances installées, fixe les versions dans les fichiers de verrouillage et documente les prérequis.

| Emplacement | Choix et responsabilités |
|---|---|
| backend/ | Python, Django, Django REST Framework, django-filter, drf-spectacular, pytest-django, Ruff |
| frontend/ | React, TypeScript strict, Vite, React Router, TanStack Query, React Hook Form, Zod, Tailwind CSS, i18next |
| backend/apps/ | accounts, organizations, catalog, inventory, pricing, checkout, orders, messaging, subscriptions, reporting, audit |
| infra/ | Docker Compose, proxy de même origine, PostgreSQL, stockage persistant des médias et Mailpit |
| tests/e2e/ | Playwright avec contextes distincts pour acheteur, vendeur et administration |
| docs/ | Modèle relationnel, OpenAPI, parcours, règles, exploitation, recette et démonstration |
| .github/workflows/ | CI reproductible sans secret de production |

Expose le frontend sur / et le backend sur /api/v1/. Utilise les sessions Django, cookies HttpOnly et protection CSRF sur les mutations, y compris la connexion. En développement, configure un proxy Vite. Génère les types clients depuis OpenAPI. Garde les calculs métier dans des services Python testables. Les vues REST valident les entrées et appellent les services. Le frontend affiche les résultats serveur.

Utilise PostgreSQL dès les tests d'intégration. Pour les expirations et notifications, fournis des commandes Django idempotentes exécutées périodiquement par un service dédié dans Compose. Évite les dépendances supplémentaires sans besoin démontré. Chaque processus doit redémarrer sans dupliquer les effets.

## 04. Comptes, organisations et droits

Un compte appartient à une ou plusieurs entreprises via Membership. L'utilisateur choisit son entreprise active. À chaque appel, le serveur vérifie l'adhésion active et l'accès à l'objet. Une entreprise a un seul type en V1. En changeant d'entreprise, vide les caches privés et les formulaires concernés.

| Profil | Actions autorisées |
|---|---|
| Visiteur | Accueil, fonctionnement, tarifs SaaS, inscription, connexion, aide |
| Propriétaire détaillant | Gérer équipe et adresses, consulter les prix, commander, annuler selon état, confirmer réception, ouvrir un incident |
| Acheteur détaillant | Même flux d'achat pour son organisation, sans administration des membres |
| Propriétaire grossiste | Gérer boutique, équipe, catalogue, prix, stock, commandes, encaissements, abonnement et exports |
| Commercial grossiste | Traiter les commandes et messages, consulter le catalogue, sans modification des prix, des droits ou des encaissements |
| Magasinier | Voir les quantités à préparer, ajuster le stock avec motif, préparer et expédier, sans exports financiers |
| Administrateur plateforme | Vérifier et suspendre les entreprises, modérer, gérer catégories et plans, instruire les incidents, consulter les audits |

Inscription en étapes — choix du profil, identité et mot de passe, raison sociale, téléphone +216 normalisé, gouvernorat, ville, adresse, identifiant professionnel et justificatif privé si demandé. Vérification email par lien expirant à usage unique, puis examen manuel. État DRAFT, PENDING_REVIEW, APPROVED, REJECTED ou SUSPENDED. Affiche le motif communicable et autorise la correction après refus. Aucun accès commercial avant approbation. Une suspension bloque les nouvelles transactions et publications. Préserve un accès contrôlé au traitement des commandes en cours et audite toute intervention administrative.

Implémente connexion, déconnexion, mot de passe oublié, réinitialisation, invitation d'équipe avec expiration, révocation et transfert de propriété. Interdis la suppression du dernier propriétaire. Aucun rôle de plateforme attribuable depuis une inscription publique.

## 05. Catalogue et offres

Sépare la référence commune Product des offres SellerOffer. Deux vendeurs peuvent proposer le même produit avec des conditionnements différents.

- Product — UUID, catégorie, marque, désignation FR/AR, variante, contenu net et unité, code GTIN facultatif, photo principale, état de validation. Une référence correspond à une variante précise, par exemple bouteille de 1 L.
- SellerOffer — vendeur, produit, SKU unique par vendeur, unité de vente, nombre de pièces par unité, minimum, pas de commande, prix de base en millimes, seuil d'alerte, publication, version.
- PriceTier — offre, quantité minimale inclusive et prix par unité de vente. Seuils uniques croissants, prix positifs décroissants. Le meilleur seuil atteint s'applique à toute la ligne.
- Un grossiste peut rattacher son offre à un produit validé ou soumettre une nouvelle référence. L'administration peut approuver ou rapprocher un doublon en conservant l'historique. Aucune fusion automatique sur la seule similarité du nom.
- Recherche par désignation, marque, SKU et code-barres. Filtres combinables par catégorie, disponibilité, lieu de livraison, fournisseur, prix et conditionnement. Tri stable et pagination serveur. Conserve les filtres dans l'URL.
- Compare uniquement les offres de la même variante. Affiche prix du carton, prix par pièce, nombre de pièces, minimum, délai, frais et montant restant pour atteindre le minimum vendeur. Pour une quantité souhaitée en pièces, calcule les lots admissibles arrondis au-dessus et indique le surplus.
- Favoris par utilisateur, fournisseurs suivis, historique d'achat et réassort rapide. Signale les offres indisponibles ou modifiées avant ajout.

### Import et export du grossiste

Fournis un modèle CSV UTF-8 et un modèle XLSX téléchargeables. Colonnes sku, gtin, name_fr, name_ar, brand, category, pack_size, min_qty, step_qty, price_tnd, physical_stock, low_stock_threshold. Préserve les zéros initiaux des identifiants.

Prévisualise créations, modifications et erreurs par ligne. Convertis les prix décimaux exactement. Rejette les doublons internes, stocks négatifs, formats ambigus et modifications incompatibles avec les réservations. Fournis le fichier des erreurs. Valide tout le lot de manière atomique après confirmation explicite, vérifie les versions observées et journalise les écarts de stock. Un second envoi du même identifiant d'import ne doit produire aucun effet supplémentaire. Limite initiale configurable de 5 000 lignes et 5 Mo. Neutralise les formules dangereuses à l'export. Ne lance aucune macro.

## 06. Tarification, livraison et panier

Stocke les montants en millimes entiers. Utilise Decimal pour les conversions et divisions, avec affichage arrondi au millime le plus proche, moitié vers le haut. N'utilise jamais le prix unitaire arrondi par pièce pour recalculer le prix d'un carton. Les prix saisis sont les montants finaux annoncés par le vendeur. N'invente aucun taux fiscal.

Chaque vendeur configure ses zones par gouvernorat et éventuellement ville, le minimum de marchandises, les frais fixes, le seuil de gratuité facultatif, le délai indicatif et l'option de retrait. La ville prévaut sur le gouvernorat. Empêche les règles concurrentes de même priorité. Un retrait coûte zéro et respecte le minimum de la boutique. Une adresse hors zone bloque la livraison concernée et propose le retrait si disponible.

Pour chaque ligne, exige q entier, q ≥ minimum et (q − minimum) modulo pas = 0. Affiche les boutons moins et plus adaptés. Refuse une quantité invalide côté serveur avec la prochaine valeur admissible. Ne corrige jamais silencieusement une quantité au moment de valider.

Un panier persistant par utilisateur et entreprise acheteuse, regroupé par vendeur. Chaque groupe affiche lignes, sous-total, seuils, méthode, adresse ou lieu de retrait, frais, délai et total. Autorise la validation des groupes sélectionnés. Laisse les autres intacts. Le panier ne réserve rien.

### Exemple contractuel à automatiser

- Vendeur A — carton de 12 bouteilles, minimum 2 cartons, pas 2, prix 24,000 TND puis 22,500 TND dès 10 cartons. Minimum vendeur 100,000 TND, frais 8,000 TND, livraison gratuite dès 250,000 TND.
- À 4 cartons, le sous-total de 96,000 TND bloque la validation. À 9, le pas est invalide. À 10, total de 225,000 TND de marchandises et 8,000 TND de livraison, soit 233,000 TND pour 120 bouteilles. À 12, total 270,000 TND, port offert.
- Vendeur B — 3 packs à 15,000 TND en retrait, minimum 30,000 TND. Avec les 10 cartons de A, le récapitulatif global affiche 278,000 TND et crée deux commandes indépendantes de 233,000 et 45,000 TND.

### Comparaison par besoin réel

Pour un besoin de N pièces et une offre de P pièces par lot, calcule d'abord k = plafond(N / P). Si k ≤ minimum, propose le minimum. Sinon propose minimum + pas × plafond((k − minimum) / pas). Affiche le nombre de lots, les pièces livrées, le surplus, le palier applicable et le coût des marchandises. Si le minimum vendeur dépend du reste du panier, indique séparément ce qui manque. Ne classe pas une option indisponible comme meilleure offre.

Exemple de recette — besoin de 50 bouteilles. Le carton A de 12 avec minimum 2 et pas 2 nécessite 6 cartons, soit 72 bouteilles, 22 de surplus et 144,000 TND de marchandises. Une offre C de 6 bouteilles à 13,000 TND, minimum et pas de 1, nécessite 9 packs, soit 54 bouteilles, 4 de surplus et 117,000 TND. L'offre A coûte moins par bouteille, C exige une dépense de marchandises plus faible pour ce besoin. Distingue sur l'écran « Prix par pièce » et « Montant à commander ». N'inclus les frais dans un classement global que si la destination et la méthode sont connues.

## 07. Validation transactionnelle et inventaire

Le serveur produit un devis temporaire de panier valable 15 minutes, lié à l'utilisateur, à l'entreprise, aux groupes choisis et aux versions des données. Affiche clairement qu'il ne garantit pas la disponibilité. Un changement de prix, de quantité, d'adresse, de frais ou de conditions exige une nouvelle confirmation visible.

Pour POST /checkout/confirm, applique le protocole suivant.

1. Exige une clé Idempotency-Key générée par le client et conservée pour les nouvelles tentatives de la même opération. Stocke la clé avec entreprise, acteur, opération, empreinte de la requête et résultat en base. Même clé et même contenu après succès renvoient le résultat initial, même si le panier est désormais vide. Même clé et contenu différent donnent un conflit.
2. Dans une transaction atomique, sérialise les appels concurrents pour la même clé. Verrouille le panier, les lignes et les enregistrements nécessaires dans un ordre déterministe partagé par tous les services. Utilise select_for_update pour les stocks. Empêche aussi deux validations du même devis avec des clés distinctes.
3. Revérifie les permissions, la validité du devis, la publication, les tarifs, la zone, les minima et le disponible. Si un seul groupe sélectionné échoue, annule toute l'opération et renvoie les lignes à corriger. Ne vide rien.
4. Crée un CheckoutGroup et une Order par vendeur, copie les valeurs commerciales dans OrderItem, fige l'adresse, les frais et le destinataire, réserve les quantités et écris le premier événement. Supprime uniquement les lignes validées et inscris les notifications dans une table outbox dans la même transaction.
5. Retourne les références des commandes et leurs totaux. En cas de réponse perdue, le client rejoue la même requête avec la même clé. Gère un conflit de disponibilité par HTTP 409 avec valeur disponible et action possible, sans exposer les autres acheteurs.

### Règles du registre de stock

Une ligne InventoryBalance par offre contient physical_qty, reserved_qty et version. Disponible = physique − réservé. Contraintes SQL et validation métier garantissent physique ≥ réservé ≥ 0. Chaque mutation produit un StockMovement immuable avec deltas physique et réservé, acteur, date, motif, référence métier et clé d'événement unique.

| Événement | Delta physique | Delta réservé |
|---|---:|---:|
| Réception de q lots | +q | 0 |
| Commande soumise | 0 | +q |
| Acceptation ou préparation | 0 | 0 |
| Refus, annulation ou expiration avant sortie | 0 | −q |
| Expédition ou remise en main propre | −q | −q |
| Retour effectivement réceptionné et revendable | +q | 0 |

Un ajustement manuel nécessite un motif et la version courante. Ne permets pas une baisse sous le réservé. Alerte au franchissement du seuil bas, puis réarme après réapprovisionnement. Fournis un outil de rapprochement entre registre et solde qui signale les écarts sans réécrire l'historique.

## 08. Commandes, livraison et litiges

Toutes les transitions passent par un service central. Stocke état précédent, état suivant, auteur, date et commentaire. Refuse les transitions hors séquence et les versions périmées. Aucune modification directe du champ status par une route générique.

| Départ | Arrivée | Acteur et condition |
|---|---|---|
| SUBMITTED | ACCEPTED | Vendeur avant échéance |
| SUBMITTED | REJECTED | Vendeur avec motif |
| SUBMITTED | CANCELLED | Acheteur de l'entreprise |
| SUBMITTED | EXPIRED | Tâche planifiée dès 24 h sans réponse, durée configurable |
| ACCEPTED | PREPARING | Équipe vendeur |
| ACCEPTED ou PREPARING | CANCELLED | Propriétaire vendeur avec motif avant sortie |
| PREPARING | SHIPPED | Vendeur, livraison uniquement |
| PREPARING | READY_FOR_PICKUP | Vendeur, retrait uniquement |
| READY_FOR_PICKUP | COLLECTED | Vendeur après remise effective |
| READY_FOR_PICKUP | CANCELLED | Propriétaire vendeur avec motif avant remise |
| SHIPPED | DELIVERED | Vendeur avec date de livraison déclarée |
| DELIVERED ou COLLECTED | COMPLETED | Acheteur après confirmation, sans incident ouvert |

Verrouille la commande pendant une transition, revérifie le délai en base et assure un effet unique sur le stock. Un vendeur ne peut pas accepter une commande échue pendant le retard du planificateur. Pour une demande d'annulation après acceptation, ouvre une conversation liée et laisse le vendeur décider avant sortie. V1 sans acceptation partielle ni substitution silencieuse.

Paiement séparé de l'avancement logistique — UNPAID, PAID, REFUNDED. Le propriétaire vendeur enregistre date, montant total, mode et référence facultative après remise ou livraison. Remboursement intégral déclaré seulement après encaissement. Garde les événements et distingue explicitement déclaration et transaction bancaire. La clôture logistique ne modifie pas le paiement.

Incident accessible après sortie pour colis manquant, retard, produit endommagé ou quantité incorrecte. Fil privé, lignes, quantités, pièces jointes, états OPEN, IN_REVIEW, RESOLVED, CLOSED, décision motivée. Empêche un retour cumulé supérieur à la quantité sortie. Une résolution ne réintègre jamais automatiquement un article. Seul le vendeur confirme la quantité revendable reçue. Prévois une intervention administrative auditée pour livraison impossible et clôture exceptionnelle.

Génère un bon de commande PDF et un bon de livraison imprimable depuis les instantanés, avec référence, date, parties, lignes, unités, prix, frais et totaux adaptés au document. Vérifie les caractères arabes, la pagination et les droits de téléchargement. Ne présente aucun document comme facture fiscale certifiée.

## 09. Interfaces à construire

Conçois une interface sobre et dense, utilisable d'une main sur mobile. Bleu nuit #102A43 pour les titres, vert pétrole #00695C pour l'action principale, fond #F6F8FA et surfaces blanches. Typographie lisible compatible arabe, chiffres tabulaires, icônes accompagnées de libellés, grille de 8 px. Vérifie les contrastes, le focus visible et les cibles tactiles de 44 px. Aucun état signalé par la seule couleur.

### Public et inscription

Accueil avec proposition « Comparez les prix de gros et préparez votre réassort », deux accès « Je suis détaillant » et « Je suis grossiste », démonstration du parcours, formules et FAQ. N'invente aucun avis client ou chiffre commercial. Prévois les pages d'attente, refus, correction, invitation et récupération de compte.

### Détaillant

- Mobile — navigation basse Accueil, Catalogue, Panier, Commandes, Compte. Barre de recherche et filtre de livraison accessibles. Sur ordinateur, facettes latérales et comparaison en tableau.
- Accueil — dernières commandes, bouton « Commander à nouveau », favoris et fournisseurs disponibles pour l'adresse courante.
- Fiche offre — photo, variante, vendeur, conditionnement, paliers, disponibilité, contrôle de quantité, sous-total dynamique et action fixe en bas. Lien vers la comparaison.
- Panier — groupes repliables, sélection, progression vers les minima, choix de livraison, récapitulatif final, prévention du double clic et écran de succès avec un lien par commande.
- Suivi — chronologie, paiement déclaré, documents, messages, aide et incident. Une nouvelle commande prépare un panier aux prix actuels avec résumé des écarts, sans validation automatique.

### Grossiste

- Tableau de bord — commandes à accepter triées par échéance, préparations, ruptures, encaissements déclarés et raccourcis.
- Catalogue — recherche, filtres, édition de fiches et tarifs, import avec aperçu, archivage, statut de validation.
- Inventaire — physique, réservé, disponible, seuil, mouvement manuel et historique filtrable.
- Commandes — liste filtrable, vue de préparation imprimable, détail et seules actions autorisées. Confirmer chaque refus, sortie ou encaissement avec résumé et conséquence.
- Boutique — logo, horaires, retrait, zones et frais, équipe, abonnement et consommation du quota.

### Administration

Files de vérification des entreprises et références, vue des justificatifs privés, incidents, catégories, abonnements, historique des interventions. Filtres, pagination et recherche. Sépare les notes internes du motif transmis à l'utilisateur.

Pour chaque écran, implémente chargement, absence de données, erreur réseau, accès refusé et succès. Conserve les valeurs après erreur. Vérifie clavier, lecteurs d'écran, FR et AR aux largeurs 360, 768 et 1440 px. Tables transformées en cartes sur petit écran si nécessaire. Aucun bouton décoratif, lien mort, compteur fictif ou texte provisoire.

### Parcours d'interface à vérifier dans le navigateur

Les chemins suivants constituent une carte de navigation proposée. Utilise des routes équivalentes si le dépôt a déjà une convention. Chaque page métier doit être accessible par navigation et par URL directe après rechargement.

| Route | Action principale | État à vérifier |
|---|---|---|
| /register | Créer son entreprise | Reprise d'un dossier incomplet et affichage des erreurs par champ |
| /buy/catalog | Rechercher puis ajouter une offre | Retour de fiche sans perdre filtres ni position |
| /buy/compare/:productId | Saisir un besoin en pièces | Recalcul des lots, surplus, coûts et disponibilités |
| /buy/cart | Choisir vendeurs et modes | Total limité aux groupes cochés |
| /buy/checkout | Vérifier puis confirmer | Nouveau devis si les conditions changent |
| /buy/orders/:id | Suivre et renouveler | Écarts de prix visibles avant modification du panier |
| /sell/offers/import | Prévisualiser le tableur | Erreurs téléchargeables, confirmation bloquée si nécessaire |
| /sell/stock | Enregistrer un mouvement | Conflit de version et actualisation explicite |
| /sell/orders/:id | Traiter une commande | Action suivante déterminée par état et permission |
| /sell/settings/delivery | Configurer une zone | Aperçu des frais pour une adresse test |
| /sell/plan | Examiner son abonnement | Expiration et consommation des quotas |
| /platform/reviews | Instruire un dossier | Motif public distinct de la note interne |

Sur la carte mobile d'une offre, place d'abord le nom et le conditionnement, puis le prix du lot en grand et le prix par pièce en secondaire. Affiche le vendeur, le prochain palier, le délai et la disponibilité. Garde la quantité et l'ajout accessibles sans ouvrir la fiche. Exemple de message actionnable — « Il manque 4,000 TND pour commander chez ce grossiste. » Propose « Voir ses produits » avec le filtre vendeur actif. Après une erreur de stock, propose la dernière quantité admissible avec accord de l'utilisateur.

Dans le tableau vendeur, distingue les colonnes commande, détaillant, date, échéance, montant, état et prochaine action. Masque les montants pour le magasinier, y compris dans la réponse API et les documents de préparation. Sur mobile, conserve la référence, l'échéance et l'action principale visibles sans défilement horizontal.

## 10. Messages, alertes et indicateurs

Un fil par commande accessible aux membres autorisés des deux entreprises. Messages texte échappés, pagination, indicateur non lu et notifications internes. Consultation périodique raisonnable avec pause en arrière-plan. L'accès administratif au contenu exige un incident et une trace d'audit.

Notifications internes et email local pour vérification, invitation, nouvelle commande, décision, expédition, retrait disponible et incident. Déduplique par événement, canal et destinataire. Prévois tentatives limitées, journal d'échec et relance contrôlée. Aucune panne email ne doit annuler une commande confirmée.

Indicateurs calculés en base, filtrables par période et entreprise. Précise les définitions dans les infobulles. Volume livré = somme des commandes livrées ou retirées, y compris clôturées, selon date de remise, frais inclus, comptées une fois. Encaissements nets déclarés = paiements moins remboursements selon date de chaque événement. Sépare volume de commandes et revenu SaaS. Exports CSV tenant compte des permissions et filtres appliqués.

## 11. Monétisation configurable

Implémente une offre gratuite pour les détaillants et des abonnements pour les grossistes. Ces valeurs sont des hypothèses de démonstration modifiables depuis l'administration.

| Formule | Prix mensuel | Offres publiées | Membres actifs, propriétaire inclus |
|---|---:|---:|---:|
| Essai de 30 jours | 0 TND | 50 | 2 |
| Essentiel | 49 TND | 300 | 3 |
| Pro | 99 TND | 2 000 | 10 |

L'essai commence à la première approbation, une seule fois par entreprise. Permets une demande de changement, une activation manuelle par l'administrateur, un historique des échéances et un reçu interne de règlement d'abonnement. Rappels à J−7 et J−1. Pas de prélèvement automatique.

Contrôle les quotas en transaction, y compris import et acceptation d'invitation. À expiration, masque les offres des nouvelles recherches et bloque les nouvelles commandes tout en préservant l'historique et les commandes existantes. À la baisse de formule, demande au propriétaire de sélectionner les offres et membres à maintenir avant activation. Ne supprime aucune donnée. Teste le renouvellement et la reprise de visibilité des seules offres publiées éligibles.

## 12. Modèle relationnel et API

Produis un diagramme entité-association Mermaid et des migrations réelles. En plus des entités déjà décrites, prévois OrganizationDocument, Address, DeliveryRule, ImportBatch, Favorite, CartLine, CheckoutQuote, IdempotencyRecord, OrderEvent, PaymentEvent, ReturnReceipt, Notification, OutboxEvent, Plan, Subscription et AuditLog. Ajoute les clés étrangères, contraintes d'unicité, index et règles d'archivage. Protège les historiques contre les suppressions en cascade. Indexe notamment vendeur + état + date, acheteur + date, échéance des commandes soumises, SKU par vendeur et événements à traiter.

Contrats minimaux sous /api/v1, à compléter pour couvrir chaque écran.

| Méthode et chemin | Résultat attendu |
|---|---|
| POST /auth/register, /auth/login, /auth/logout | Session et état du compte |
| GET /me, POST /me/active-organization | Contexte, rôles et permissions |
| GET /offers, /products/{id}/offers | Recherche et comparaison paginées |
| POST /seller/offers, PATCH /seller/offers/{id} | Création et édition avec version |
| POST /seller/imports, /seller/imports/{id}/confirm | Aperçu puis application |
| POST /seller/inventory/{id}/adjustments | Mouvement et nouveau solde |
| GET /cart, PUT ou DELETE /cart/lines/{offerId} | Panier recalculé |
| POST /checkout/quote, /checkout/confirm | Devis puis commandes |
| GET /orders, /orders/{id} | Vue filtrée selon rôle |
| POST /orders/{id}/transitions | Action explicite avec version et motif |
| POST /orders/{id}/payments, /orders/{id}/incidents | Événement déclaré ou dossier |
| GET ou POST /orders/{id}/messages | Fil privé |
| POST /admin/organizations/{id}/review | Décision auditée |
| GET /seller/subscription, POST /seller/plan-requests | Plan, consommation et demande |

Exemple de confirmation avec en-tête Idempotency-Key et jeton CSRF valide. Les identifiants sont illustratifs.

```json
{"quote_id":"40e61a40-dcb0-46b4-9e3f-9ed96447a641","cart_version":12}
```

Exemple de réponse métier en conflit.

```json
{"code":"INSUFFICIENT_STOCK","message":"Il reste 6 cartons disponibles.","details":{"sku":"HUILE-12","requested":10,"available":6},"request_id":"req_demo_001"}
```

Documente les schémas, règles de pagination, erreurs et permissions dans OpenAPI. Utilise 400 pour une entrée invalide, 403 pour une action interdite, 404 pour un objet hors périmètre et 409 pour conflit de version ou métier. Limite le nombre de requêtes SQL par liste et vérifie l'absence de lectures répétées par ligne.

### Contraintes et cas limites à implémenter

- Une seule ligne par offre dans un panier. Une seule commande par couple groupe de validation et vendeur. Un seul solde par offre. Une seule adhésion par utilisateur et entreprise.
- Pour empêcher une confusion entre deux onglets ouverts sur des entreprises différentes, chaque mutation porte l'identifiant d'entreprise attendu. Vérifie-le contre le contexte authentifié. En cas d'écart, bloque la mutation et invite l'utilisateur à recharger la page.
- Fige sur chaque ligne de commande la variante, le SKU, le conditionnement, la quantité, le tarif du lot retenu et le montant. Archive une offre déjà vendue. Pour un changement de conditionnement après mouvement de stock, crée une nouvelle offre et conserve l'ancienne pour l'historique.
- Montants JSON en entiers suffixés _millimes, horodatages ISO 8601 UTC, identifiants opaques. Les libellés traduits sont distincts des codes d'état. L'API fournit les actions permises et les revérifie à l'exécution.
- En cas de nouveau tarif inférieur comme supérieur, rends visible l'ancien total, le nouveau et l'écart. Un renouvellement de commande ne réutilise jamais un devis ou une clé de validation antérieurs.
- Enregistre un événement à chaque changement d'état et indexe les tâches arrivées à échéance. Une tâche périodique interrompue peut reprendre par petits lots. En cas de traitement concurrent, évite que deux processus ne traitent simultanément le même événement.

## 13. Sécurité et confidentialité

- Refuse par défaut. Filtre les requêtes dès l'accès aux données. Déduis l'entreprise depuis l'adhésion vérifiée. Teste les URL directes, exports, documents, messages et modifications croisées.
- Cache les prix et stocks professionnels aux visiteurs et aux entreprises non approuvées. Un détaillant ne voit jamais les autres acheteurs, les réservations internes ou les marges vendeur.
- Utilise le hachage de mots de passe du framework, la validation serveur, des limites de tentatives et des réponses neutres lors de la récupération de compte. Exige un second facteur pour l'administration en production et documente sa configuration.
- Isole les justificatifs des médias publics. Valide taille, type réel et extensions. Génère des noms aléatoires, refuse les formats actifs et contrôle chaque téléchargement privé. N'expose aucun justificatif dans les logs.
- Prévois secrets par environnement, .env.example sans secret, cookies Secure en production, HTTPS, hôtes explicites, CSRF, CSP et logs structurés sans données sensibles. Interdis DEBUG et les comptes de démonstration en production.
- Documente les durées de conservation à décider, les modalités d'export des données et les points contractuels, fiscaux et de confidentialité à faire vérifier avant lancement réel.

## 14. Données de démonstration

Crée une commande seed_demo relançable, limitée au développement. Prépare 3 grossistes fictifs, 5 détaillants, 1 administrateur, des collaborateurs aux permissions distinctes, 40 produits, au moins 60 offres dont 10 références comparables, plusieurs zones à Tunis, Sfax et Sousse, un abonnement expiré et des commandes à différents états. Utilise des adresses en example.test et des secrets locaux générés, affichés seulement à l'initialisation locale.

Inclus les vendeurs A et B actifs et l'acheteuse du scénario chiffré avec une adresse éligible. Fournis un CSV valide, un CSV avec erreurs et un XLSX valide. Crée docs/DEMO.md avec une démo de cinq minutes en deux sessions navigateur, des données initiales jusqu'à la réception. Isole les fixtures de test du jeu de démonstration.

## 15. Recette obligatoire

Automatise les scénarios ci-dessous. Note pour chacun le niveau de test, le fichier et le résultat réel. Exécute les tests de verrouillage sur PostgreSQL avec connexions et transactions distinctes, synchronisées pour provoquer la concurrence.

| ID | Scénario | Preuve attendue |
|---|---|---|
| T01 | Inscription, email, refus, correction, approbation | Aucun tarif accessible avant approbation |
| T02 | Commercial tente de modifier un tarif ou un paiement | Refus serveur, aucune mutation |
| T03 | Entreprise A demande le PDF ou les messages de B sans lien | 404 et aucune donnée privée |
| T04 | Quantités 4, 9, 10, 12 du cas de référence | Seuil, pas, remise et port exacts |
| T05 | Validation A + B | Deux commandes, 278 000 millimes, visibilité séparée |
| T06 | Stock B insuffisant lors de la confirmation | Zéro commande et zéro réservation, panier intact |
| T07 | Deux acheteurs demandent 8 lots chacun sur 10 | Un succès, un conflit, disponible 2 |
| T08 | Double clic et réponse perdue | Mêmes références, une seule réservation |
| T09 | Même clé avec un autre devis | Conflit sans nouvel effet |
| T10 | Expiration et acceptation simultanées | Une seule décision valide, stock cohérent |
| T11 | Expédition répétée puis livraison | Une seule sortie, aucune double déduction |
| T12 | Hausse de prix après devis | Nouvelle confirmation requise, ancien historique inchangé |
| T13 | Import erroné puis fichier corrigé rejoué | Aucun effet partiel, aucun doublon |
| T14 | Adresse hors zone avec retrait possible | Livraison bloquée, retrait sans frais |
| T15 | Retour partiel déclaré deux fois | Aucun dépassement, seuls les lots revendables reviennent |
| T16 | Expiration d'abonnement pendant une commande | Traitement en cours autorisé, nouvel achat bloqué |
| T17 | Bascule d'organisation et révocation d'un membre | Aucune fuite par cache ou ancienne session |
| T18 | Commande mobile arabe et desktop français | Parcours complet, totaux identiques, aucun débordement |
| T19 | Serveur email indisponible puis rétabli | Commande conservée, notification reprise sans doublon applicatif |
| T20 | Vente en magasin pendant une réservation | Impossible de descendre sous le réservé |
| T21 | Remboursement le mois suivant la livraison | Indicateurs attribués aux bonnes périodes |
| T22 | Nouvelle commande depuis historique avec offre archivée | Avertissement et aucune commande automatique |
| T23 | Besoin de 50 bouteilles, offres A et C | 72 et 54 bouteilles, 144 000 et 117 000 millimes hors frais |
| T24 | Deux onglets sur des entreprises différentes | Aucune écriture au nom de la mauvaise entreprise |
| T25 | Même devis soumis avec deux clés différentes | Une seule validation, aucun doublon de stock |
| T26 | Deux invitations acceptées pour la dernière place | Un seul nouveau membre actif |
| T27 | Session expirée pendant une validation | Reconnexion puis vérification du résultat avant toute nouvelle tentative |
| T28 | Deux imports concurrents sur une offre modifiée | Le second signale un conflit et conserve le stock valide |

Ajoute des tests unitaires de limites, de calculs en millimes, de fuseaux horaires et de transitions interdites. Exécute au minimum les parcours inscription, publication, achat multi-vendeur et préparation jusqu'à réception dans Playwright. Vérifie la navigation clavier et les erreurs console. Mesure la recherche sur 10 000 offres synthétiques avec environnement et protocole documentés. Vise un p95 inférieur à 500 ms pour l'API catalogue sur la machine de référence et publie les chiffres réellement observés.

## 16. Ordre d'implémentation

| Lot | Livraison vérifiable |
|---|---|
| L0 | Dépôt, architecture, Compose, migrations, CI minimale, page connectée à /health |
| L1 | Inscription, approbation, sessions, équipes, FR/AR et contrôle d'accès |
| L2 | Produits, offres, inventaire, zones, approbation et recherche |
| L3 | Panier, devis, validation concurrente, séparation des commandes et tests T04 à T10 |
| L4 | Traitement vendeur, réception, paiement déclaré, PDF, expiration et réassort |
| L5 | Imports, favoris, comparaison, notifications, messagerie, retours et incidents |
| L6 | Abonnements, droits, administration complète, tableaux de bord et exports |
| L7 | Recette complète, accessibilité, performances, sauvegarde, restauration et documentation |

Après L4, fais une démonstration locale du parcours principal avec les données du pilote, corrige les problèmes puis poursuis L5 à L7. Les réglages d'abonnement ajoutés en L6 doivent faire partie des tests de non-régression de la validation panier.

### Première livraison à réaliser dès la session initiale

Sur un dépôt vide, livre d'abord un projet démarrable et un premier parcours vertical. Le frontend interroge la disponibilité du backend. Distingue /health/live pour le processus et /health/ready pour la disponibilité de PostgreSQL. Ne renvoie aucun détail sensible. Vérifie qu'une panne contrôlée de la base de test génère une réponse 503 sur la disponibilité et un message compréhensible à l'écran. Après reprise, la page doit retrouver son état normal. Enchaîne avec l'inscription, l'approbation et l'accès au bon tableau de bord.

Si le projet est déjà avancé, vérifie les preuves existantes et reprends au premier critère manquant. Ne remplace pas un module fonctionnel pour reproduire cet ordre.

### Contrôle avant de clôturer chaque lot

1. Relis les modifications locales, vérifie les permissions serveur et les migrations nouvelles.
2. Exécute le test ciblé du parcours heureux, un cas d'erreur et un cas d'accès interdit pour chaque parcours privé.
3. Vérifie les régressions sur les lots antérieurs concernés, puis inspecte l'interface et les erreurs réseau.
4. Relie les preuves aux exigences et enregistre les contrôles encore impossibles. N'annonce aucune livraison complète tant qu'il reste des critères bloquants.

## 17. Livraison et exploitation

Fournis un README français avec une procédure testée depuis une copie propre sous Docker Compose, commandes compatibles PowerShell et Bash, variables, ports, migrations, initialisation, URL locales, lancement des tests, dépannage et arrêt sans suppression de volumes. Implémente les commandes ci-dessous ou documente exactement les équivalents si la structure existante diffère.

```sh
docker compose up -d --build
docker compose run --rm backend python manage.py migrate
docker compose run --rm backend python manage.py seed_demo
docker compose run --rm backend pytest
docker compose run --rm frontend npm run check
docker compose run --rm frontend npm run build
docker compose run --rm e2e npm run test:e2e
```

Prévois une base de test isolée, des contrôles de santé, la gestion des migrations au démarrage et l'attente de disponibilité des dépendances. Le contrôle frontend inclut lint, types et tests unitaires. La CI vérifie aussi les migrations manquantes, le schéma API et les tests backend. Fournis une procédure de sauvegarde PostgreSQL et médias, puis teste la restauration dans un environnement isolé. Documente le déploiement possible sur un VPS avec TLS, variables de production, mises à jour, supervision, tâches périodiques et retour arrière, sans effectuer le déploiement.

## 18. Critères de fin et compte rendu

La V1 est terminée uniquement si chaque exigence est couverte, chaque écran est relié aux données persistantes, les permissions sont vérifiées côté serveur, les migrations fonctionnent depuis zéro et la recette passe. Toute vérification impossible reste explicitement marquée « non vérifiée » avec sa raison et la commande exacte pour la reproduire. Un test ignoré ne compte pas comme succès.

Termine par un rapport synthétique indiquant les fonctionnalités opérationnelles par profil, les URL et commandes locales, la procédure de démonstration, les tests exécutés avec leurs résultats, les limites et les décisions à valider avant commercialisation. Mets à jour le statut avant de répondre.

Évolutions à laisser hors V1 — applications natives, synchronisation ERP, paiement bancaire intégré, crédit fournisseur, multi-entrepôts, optimisation de tournées et facturation fiscale automatisée. Ne les commence pas tant que les critères V1 ne sont pas satisfaits.

Démarre maintenant par l'inspection du dépôt. Sur un projet neuf, commence par L0. En reprise, identifie le premier critère incomplet et poursuis jusqu'à la livraison vérifiée.
