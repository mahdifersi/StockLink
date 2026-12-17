# StockLink

Place de marché B2B entre **grossistes** et **détaillants** en Tunisie : catalogue comparable, paliers de prix, minimums et frais de livraison par zone, panier multi-grossistes validé en une fois (une commande par grossiste), stock réservé à la validation, suivi jusqu'à la réception, paiement déclaré hors plateforme, litiges et retours, abonnements grossistes, administration. Interface en français et en arabe (RTL), utilisable sur mobile.

Spécification de référence : [StockLink-Claude-Code.md](StockLink-Claude-Code.md) · État d'avancement : [PROJECT_STATUS.md](PROJECT_STATUS.md) · Démo de 5 minutes : [docs/DEMO.md](docs/DEMO.md)

## Démarrage avec Docker Compose

Prérequis : Docker Desktop (Windows/macOS) ou Docker Engine + Compose v2.20+ (Linux). Rien d'autre à installer : Python et Node tournent dans les conteneurs.

**Bash (Linux, macOS, Git Bash)**

```sh
cp .env.example .env
# Remplacer DJANGO_SECRET_KEY et POSTGRES_PASSWORD dans .env (ex. : openssl rand -hex 32)
docker compose up -d --build --wait
docker compose run --rm backend python manage.py seed_demo
```

**PowerShell (Windows)**

```powershell
Copy-Item .env.example .env
# Remplacer DJANGO_SECRET_KEY et POSTGRES_PASSWORD dans .env, par exemple :
#   [Convert]::ToBase64String((1..48 | ForEach-Object { Get-Random -Maximum 256 }))
docker compose up -d --build --wait
docker compose run --rm backend python manage.py seed_demo
```

`up` construit les images, démarre PostgreSQL, applique les migrations au démarrage du backend (sans jamais réinitialiser), puis lance le scheduler et le proxy une fois le backend sain. `seed_demo` (développement uniquement, relançable sans doublon) affiche **une seule fois** les comptes de démonstration et leurs mots de passe générés.

| URL | Contenu |
|---|---|
| http://localhost:8080 | Application (port `HTTP_PORT` du `.env`) |
| http://localhost:8080/api/v1/health/ready | Disponibilité (PostgreSQL) — `/health/live` pour le processus |
| http://localhost:8080/api/v1/schema | Schéma OpenAPI (aussi versionné dans [docs/openapi.yaml](docs/openapi.yaml)) |
| http://localhost:8025 | Mailpit : tous les emails envoyés en local (aucun envoi réel) |

## Commandes

Les commandes de la spécification (§17), depuis la racine du dépôt (identiques en Bash et PowerShell) :

```sh
docker compose up -d --build                                    # stack complète
docker compose run --rm backend python manage.py migrate        # migrations (déjà faites au démarrage)
docker compose run --rm backend python manage.py seed_demo      # données de démonstration
docker compose run --rm backend pytest                          # tests backend (base de test isolée test_stocklink)
docker compose run --rm frontend npm run check                  # lint + types + tests unitaires frontend
docker compose run --rm frontend npm run build                  # build de production du frontend
docker compose run --rm e2e npm run test:e2e                    # Playwright contre la stack en cours
```

Les tests e2e se connectent avec les comptes de démo : générer le fichier de mots de passe (ignoré par Git) avant le premier lancement :

```sh
docker compose run --rm backend python manage.py seed_demo --reset-passwords --accounts-file /data/private_media/demo-accounts.json
docker compose cp backend:/data/private_media/demo-accounts.json tests/e2e/demo-accounts.json
```

Autres commandes utiles :

| Commande | Effet |
|---|---|
| `docker compose run --rm backend ruff check .` | Lint Python |
| `docker compose run --rm backend python manage.py spectacular --file /tmp/openapi.yaml` | Regénérer le schéma API |
| `docker compose run --rm backend python manage.py reconcile_stock` | Contrôle soldes de stock ↔ mouvements (0 écart attendu) |
| `docker compose run --rm backend python manage.py demo_files --out /tmp/demo` | Regénérer les fichiers d'import de démonstration |
| `docker compose logs -f backend scheduler` | Journaux JSON |
| `sh infra/backup.sh` puis `sh infra/restore-test.sh backups/<horodatage>` | Sauvegarde et test de restauration isolé ([DEPLOYMENT.md](docs/DEPLOYMENT.md)) |

## Variables d'environnement

Toutes dans `.env` (modèle commenté : [.env.example](.env.example)). Principales :

| Variable | Défaut | Rôle |
|---|---|---|
| `STOCKLINK_ENV` | `development` | `production` active cookies sécurisés/HSTS et interdit `seed_demo` et `DEBUG` |
| `DJANGO_SECRET_KEY` | — | Obligatoire en production |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `FRONTEND_URL` | localhost | Hôtes et origine publique |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `stocklink` | Base |
| `HTTP_PORT`, `MAILPIT_PORT` | `8080`, `8025` | Ports publiés sur l'hôte |
| `STOCKLINK_ORDER_ACCEPT_HOURS`, `STOCKLINK_QUOTE_TTL_MINUTES` | `24`, `15` | Délai d'acceptation grossiste, validité d'un devis |
| `INSTALL_DEV` | `1` | Inclut pytest/ruff dans l'image backend (`0` en production) |

## Développement sans Docker (optionnel)

Backend : Python 3.12 et PostgreSQL 16.

```sh
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Linux/macOS : .venv/bin/pip
# Variables POSTGRES_* vers votre instance locale (défaut : localhost:55432)
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py runserver
```

Frontend : Node ≥ 20 (`cd frontend && npm ci && npm run dev` → http://localhost:5173, proxy `/api` vers `localhost:8000`). Si Node local est trop ancien : `docker compose run --rm frontend npm run check`.

## Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| `port is already allocated` ou page d'un autre serveur sur :8080 | Un autre service utilise le port : changer `HTTP_PORT` (et l'origine dans `DJANGO_CSRF_TRUSTED_ORIGINS`/`FRONTEND_URL`) dans `.env` |
| Bandeau « service indisponible » dans l'application | `/health/ready` répond 503 : PostgreSQL arrêté ou en cours de démarrage — `docker compose ps`, `docker compose logs postgres` |
| « Session expirée » à la connexion | Origine non reconnue (CSRF) : l'URL utilisée doit figurer dans `DJANGO_CSRF_TRUSTED_ORIGINS` si elle diffère de l'hôte |
| `seed_demo est interdit hors développement` | `STOCKLINK_ENV=production` : comportement voulu |
| Mots de passe de démo perdus | `docker compose run --rm backend python manage.py seed_demo --reset-passwords` |
| Les emails n'arrivent pas | Ils sont capturés par Mailpit (http://localhost:8025) ; envoyés par le `scheduler` toutes les 30 s |
| Scripts `.sh` sous Windows | Les exécuter depuis Git Bash ; ils gèrent les chemins Docker Desktop |

## Arrêt

```sh
docker compose stop      # arrête les conteneurs
docker compose down      # supprime conteneurs et réseau, CONSERVE les volumes (base et fichiers)
```

`docker compose down -v` supprimerait aussi les volumes, donc toutes les données : à ne jamais utiliser sur un environnement à conserver.

## Documentation

| Document | Contenu |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Services, modules, règles de construction, flux de validation |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Exigences de la spécification ↔ implémentation et preuves |
| [docs/DATABASE.md](docs/DATABASE.md) | Modèle relationnel (Mermaid), contraintes, verrouillage |
| [docs/API.md](docs/API.md) | Conventions de l'API, erreurs, idempotence, routes |
| [docs/TESTING.md](docs/TESTING.md) | Stratégie, recette T01–T28, résultats réels, performance |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | VPS + TLS, variables de production, mises à jour, supervision, sauvegarde/restauration |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Décisions d'architecture et décisions à valider |
| [docs/DEMO.md](docs/DEMO.md) | Démonstration en deux navigateurs |
| [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md), [FINAL_AUDIT.md](FINAL_AUDIT.md) | Lots, historique, audit final |
