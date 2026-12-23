# oligostore

`oligostore` is a Django + Docker application for managing oligonucleotides, including primers, primer pairs, projects, and sequence files.

## What the Tool Does

- Manage primers and primer pairs
- Group laboratory work into projects
- Upload and associate sequence files with projects
- Run sequence and primer-binding analysis workflows
- Export selected primers and primer pairs

## Quick Start (Development)

### 1. Create `.env`

Create a `.env` file in the project root with at least:

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
POSTGRES_DB=oligostore
POSTGRES_USER=oligostore
POSTGRES_PASSWORD=oligostore
POSTGRES_HOST=db
POSTGRES_PORT=5432
```

### 2. Start services

```bash
docker compose up --build
```

### 3. Run migrations and create an admin user

In a second terminal:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

The repository includes the existing core migrations through 0005. For an existing
installation, back up the database and compare `python manage.py showmigrations core`
and `python manage.py migrate --plan` inside the web container with the deployed
migration files. If the names and schema match, apply pending migrations normally.
If the installation generated a different history, reconcile it against a copy
of the database before upgrading. Do not reset the database or blindly fake migrations.

### 4. Open the app

Open `http://localhost:8000`.

## Construct validation and historical data

New two-enzyme previews without junction evidence show **Unsupported**, return
no sequence and cannot be saved. The server checks the request even when the
save form is bypassed. A passing preview only describes the software checks.

New saves record a validation version in the existing display snapshot. For
older two-enzyme records marked valid, the list and detail pages show **Legacy
unverified** unless the saved messages document a generated-end check. This
conservative rule may flag records with incomplete history. Stored sequences,
messages and flags remain unchanged. Historical export still needs accessible
source data and exact sequence reproduction. It labels unverified records in
the GenBank comment.

## Tests

Use the development stack with a PostgreSQL role allowed to create a disposable
test database. The commands below run from the repository root.

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
node --test oligostore/static/js/cloning_assembly_state.test.js
```

Default discovery includes the original three `*_tests.py` modules and new
`test_*.py` modules. Six integration tests require private files in
`media/sequence_files`. To include them locally, run
`docker compose exec -e OLIGOSTORE_TEST_LOCAL_MEDIA=1 web python manage.py test`.
CI uses Python 3.11, PostgreSQL 15 and Node 24. Rebuild the development image
after changing the pinned direct dependencies.

## How to Use oligostore

After starting the stack and logging in:

1. Create or import primers from `Primer List`.
2. Create primer pairs from existing primers.
3. Create a project from `Projects`.
4. Attach primer pairs and sequence files on the project dashboard.
5. Run sequence analysis or primer-binding analysis.
6. Download selected primers, primer pairs, or project sequence files.

## Local HTTPS Setup (OpenSSL + Docker + NGINX + Django)

Use this for production-like local HTTPS.

### Architecture

```text
Browser
  -> HTTPS (443)
  -> NGINX (TLS termination)
  -> HTTP (8000)
  -> Gunicorn
  -> Django
```

- TLS is terminated by NGINX.
- Django and Gunicorn run behind NGINX over internal HTTP.

### 1. Generate a self-signed certificate

From the project root:

```bash
mkdir -p nginx/certs
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout nginx/certs/localhost.key \
  -out nginx/certs/localhost.crt \
  -subj "/CN=localhost"
```

Expected files:

```text
nginx/certs/localhost.crt
nginx/certs/localhost.key
```

### 2. Prepare production env files

`docker-compose-production.yml` uses `.env.production` (and currently `.env` for `worker`), so ensure both files exist with required Django/PostgreSQL values.

At minimum in `.env.production`:

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost
POSTGRES_DB=oligostore
POSTGRES_USER=oligostore
POSTGRES_PASSWORD=oligostore
POSTGRES_HOST=db
POSTGRES_PORT=5432
```

### 3. Start the production stack

```bash
docker compose -f docker-compose-production.yml up --build
```

### 4. Verify HTTPS

```bash
openssl s_client -connect localhost:443 -servername localhost
curl -vk https://localhost
```

### 5. Trust certificate on Windows (optional)

Export and import the certificate into your trusted root store:

```bash
openssl x509 -in nginx/certs/localhost.crt -out localhost.crt
```

If the certificate is not trusted, browser warnings are expected for self-signed certificates.

# TODO's
