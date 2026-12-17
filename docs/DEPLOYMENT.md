# Déploiement et exploitation

> Rien n'a été déployé : ce document décrit une mise en production possible sur un VPS. Les procédures marquées « vérifié » ont été exécutées en local sous Docker Desktop (voir [TESTING.md](TESTING.md)).

## Cible recommandée

Un VPS Linux (2 vCPU, 4 Go RAM, 40 Go SSD suffisent pour le pilote), Docker Engine + plugin Compose, un nom de domaine, un relais SMTP authentifié (fournisseur transactionnel ou serveur de l'entreprise).

```
Internet ──443──> Caddy ou nginx (TLS Let's Encrypt) ──> proxy:8080 (stack Compose) ──> backend / postgres / scheduler
```

## Variables de production

Partir de [`.env.example`](../.env.example), copié en `.env` (droits `600`, jamais versionné) :

| Variable | Production |
|---|---|
| `STOCKLINK_ENV` | `production` — cookies `Secure`, HSTS, `seed_demo` interdit, `DEBUG` interdit |
| `DJANGO_SECRET_KEY` | ≥ 50 caractères aléatoires (`openssl rand -base64 48`) ; le démarrage échoue s'il est vide |
| `DJANGO_ALLOWED_HOSTS` | `stocklink.example.tn,backend,proxy` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://stocklink.example.tn` |
| `FRONTEND_URL` | `https://stocklink.example.tn` (liens des emails) |
| `DJANGO_SECURE_SSL_REDIRECT` | `false` si le TLS est terminé par le reverse proxy amont (qui redirige déjà) |
| `POSTGRES_PASSWORD` | mot de passe long aléatoire |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | relais SMTP réel ; retirer `mailpit` et l'override `EMAIL_HOST: mailpit` de `compose.yaml` (ou un `compose.prod.yaml`) |
| `INSTALL_DEV` | `0` (image sans pytest/ruff) |
| `GUNICORN_WORKERS` | `2 × vCPU + 1` |

Ne publier que le port du proxy, et seulement sur `127.0.0.1` derrière le reverse proxy TLS (`ports: ["127.0.0.1:8080:8080"]`). PostgreSQL n'est jamais exposé.

## Second facteur administrateur

Obligatoire dès que `STOCKLINK_ENV=production` (optionnel ailleurs via `STOCKLINK_ADMIN_2FA_REQUIRED=true`).

1. Créer le compte : `docker compose exec backend python manage.py createsuperuser`.
2. À la première connexion, l'écran « Second facteur d'authentification » affiche une clé TOTP (et un lien `otpauth://`) à enregistrer dans une application d'authentification (Google Authenticator, Microsoft Authenticator, FreeOTP…). Le premier code valide confirme l'enrôlement ; la clé n'est plus jamais affichée.
3. Ensuite, chaque connexion demande un code à 6 chiffres avant tout accès à `/platform` et `/api/v1/admin/*` (`403 OTP_REQUIRED` sinon). Codes à usage unique (anti-rejeu), tolérance ±30 s, 5 échecs → blocage temporaire (`429`).
4. Appareil perdu : `docker compose exec backend python manage.py reset_admin_otp admin@exemple.tn` (action inscrite au journal d'audit), puis nouvel enrôlement.

L'horloge du serveur doit être synchronisée (NTP), sinon les codes sont refusés.

## TLS (exemple Caddy, sur l'hôte)

```
stocklink.example.tn {
    encode gzip
    reverse_proxy 127.0.0.1:8080 {
        header_up X-Forwarded-Proto https
    }
}
```

Le backend fait confiance à `X-Forwarded-Proto` uniquement en production (`SECURE_PROXY_SSL_HEADER`). Le proxy nginx de la stack transmet `Host` avec le port (`$http_host`) pour que le contrôle d'origine CSRF de Django fonctionne.

## Première installation

```sh
git clone <dépôt> stocklink && cd stocklink
cp .env.example .env && chmod 600 .env   # puis renseigner les valeurs de production
INSTALL_DEV=0 docker compose up -d --build --wait
docker compose exec backend python manage.py createsuperuser   # compte administrateur plateforme
```

Les migrations sont appliquées par le service `backend` au démarrage (`migrate --noinput`), avant gunicorn ; `scheduler` et `proxy` attendent que `backend` soit sain.

## Mise à jour

```sh
sh infra/backup.sh                       # 1. sauvegarde (voir ci-dessous)
git fetch && git checkout <tag>          # 2. version cible
docker compose build                     # 3. images
docker compose up -d --wait              # 4. migrations au démarrage puis bascule
curl -fsS https://stocklink.example.tn/api/v1/health/ready
```

Les migrations sont écrites pour être additives (ajout de colonnes/tables, données migrées en deux temps) afin qu'un retour au code précédent reste possible sans revenir en arrière sur le schéma.

## Retour arrière

1. `git checkout <tag précédent> && docker compose up -d --build --wait` si les migrations de la nouvelle version sont additives (cas normal).
2. Sinon, restaurer la sauvegarde prise à l'étape 1 de la mise à jour (procédure ci-dessous) **après validation humaine** : la restauration remplace les données saisies depuis la sauvegarde.

## Tâches périodiques

Assurées par le service `scheduler` (`python manage.py run_scheduler --interval 30`) : expiration des commandes non acceptées sous `STOCKLINK_ORDER_ACCEPT_HOURS` (libération du stock), expiration et rappels d'abonnement, traitement de l'outbox (alertes), envoi des emails avec reprise (`STOCKLINK_OUTBOX_MAX_ATTEMPTS`). Chaque tâche est idempotente : redémarrer le service ou en lancer deux ne crée pas de doublon. Contrôle de cohérence du stock à planifier (cron hôte, quotidien) :

```sh
docker compose exec -T backend python manage.py reconcile_stock
```

## Supervision

| Signal | Source |
|---|---|
| Disponibilité | `GET /api/v1/health/ready` (200 / 503 si PostgreSQL indisponible) — sonde externe toutes les minutes |
| Processus | healthchecks Docker : `backend` (`/health/live`), `scheduler` (heartbeat < 180 s), `postgres` (`pg_isready`) — `docker compose ps` |
| Journaux | JSON sur stdout (`request_id`, utilisateur, entreprise, durée) : `docker compose logs -f backend scheduler` ; rotation via le driver Docker (`json-file`, `max-size`) |
| Emails | écran Administration → Emails (statuts, tentatives, erreurs) |
| Stock | `reconcile_stock` : 0 écart attendu |

## Sauvegarde et restauration

**Sauvegarde** (vérifié) — base au format custom + volumes `media` et `private_media` + sommes SHA-256 :

```sh
sh infra/backup.sh            # → backups/<horodatage UTC>/{db.dump,media.tgz,private_media.tgz,SHA256SUMS}
```

À planifier quotidiennement (cron hôte), avec copie hors du serveur et rétention (ex. 7 quotidiennes, 4 hebdomadaires). Le dossier `backups/` est ignoré par Git.

**Test de restauration** (vérifié) — dans un conteneur PostgreSQL jetable, jamais sur la base en service :

```sh
sh infra/restore-test.sh backups/<horodatage>
```

Le script vérifie les sommes de contrôle, exécute `pg_restore --exit-on-error`, compare le nombre de commandes, mouvements de stock, offres, journaux d'audit et utilisateurs avec la base en service, contrôle la présence des triggers d'immutabilité et la lisibilité des archives médias, puis supprime le conteneur jetable.

**Restauration réelle** (incident) — opération destructive, à décider par un humain :

```sh
docker compose stop backend scheduler proxy
docker compose exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' < backups/<horodatage>/db.dump
docker run --rm -v stocklink_media:/dst -v "$PWD/backups/<horodatage>:/b:ro" alpine sh -c 'tar xzf /b/media.tgz -C /dst'
docker run --rm -v stocklink_private_media:/dst -v "$PWD/backups/<horodatage>:/b:ro" alpine sh -c 'tar xzf /b/private_media.tgz -C /dst'
docker compose up -d --wait
```

## Arrêt

```sh
docker compose stop        # arrêt, conteneurs conservés
docker compose down        # supprime les conteneurs et le réseau, CONSERVE les volumes (données)
```

Ne jamais utiliser `docker compose down -v` sur un environnement contenant des données : cette option supprime les volumes PostgreSQL et médias.
