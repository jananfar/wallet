# Wallet API

A Django REST Framework API for tracking wallet balances in Iranian rials (IRR). Each user has one wallet. Every credit or debit records the amount, the balance before and after the change, and a sequence number.

Credits simulate deposits. There is no payment gateway or transfer between users.

## Run locally

Tested with Python 3.12, Django 5.2 and PostgreSQL 16. The concurrency tests use PostgreSQL row locks.

Copy the HTTPS URL from **Code** on GitHub and pass it to `git clone`, or extract the ZIP. Run the commands below from the directory containing `manage.py`.

### 1. Install dependencies

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
```

### 2. Configure PostgreSQL

Use an existing local database or run these commands in `psql` as a PostgreSQL administrator. Enter a password when prompted. The `\password` command runs in `psql` only.

```psql
CREATE ROLE wallet_app LOGIN CREATEDB;
\password wallet_app
CREATE DATABASE wallet OWNER wallet_app;
```

The example settings use `wallet_app` and `wallet` on `127.0.0.1:5432`. Set `DB_PASSWORD` in `.env` and adjust the other `DB_*` values if needed. Django creates a separate database for tests, so the local test role needs `CREATEDB`.

Generate a key and paste it after `SECRET_KEY=` in `.env`. Keep this file out of Git.

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

### 3. Migrate, test and start the server

```bash
python manage.py migrate
python manage.py test -v 2
python manage.py runserver
```

The API runs at `http://127.0.0.1:8000`. All routes below include a trailing slash.

## Try a transaction

Use these sample credentials only for local testing. Start with a new account so the balance and sequence numbers match this example.

```http
POST /api/auth/register/
Content-Type: application/json

{"username": "wallet_demo", "password": "Local-Example-924!"}
```

Registration returns `201` with a username and token. Replace `YOUR_TOKEN` below with the returned token.

New users can check their balance and spend available funds. To simulate a deposit, grant `wallet.can_credit` in a second terminal with the same virtual environment active. Without this permission, a valid credit request returns `403 credit_forbidden`.

```bash
python manage.py credit_access grant wallet_demo
```

Send this request **twice** with the same key.

```http
POST /api/wallet/credit/
Authorization: Token YOUR_TOKEN
Content-Type: application/json
Idempotency-Key: demo-in-1

{"amount": 50000}
```

The first request returns `201`. The retry returns `200` with `Idempotency-Replayed: true` and the original entry. The balance stays at 50,000 IRR.

Now withdraw 10,000 IRR using a new key.

```http
POST /api/wallet/debit/
Authorization: Token YOUR_TOKEN
Content-Type: application/json
Idempotency-Key: demo-out-1

{"amount": 10000}
```

Check the ledger against the stored balance.

```http
GET /api/wallet/verify/
Authorization: Token YOUR_TOKEN
```

The two credit attempts and one debit produce two entries.

```json
{
  "verified": true,
  "entries_count": 2,
  "balance": 40000,
  "currency": "IRR"
}
```

To remove the direct credit permission, run `python manage.py credit_access revoke wallet_demo`.

## API reference

Registration and login are public. All other routes require `Authorization: Token YOUR_TOKEN`. Send request bodies as JSON.

| Method | Path | Behavior |
| --- | --- | --- |
| POST | `/api/auth/register/` | Create a user and an empty wallet with `username` and `password`. Return a token. |
| POST | `/api/auth/login/` | Accept `username` and `password`. Reuse the current token or issue a new one. |
| POST | `/api/auth/logout/` | Invalidate the account's token for all clients and return `204`. |
| GET | `/api/wallet/` | Return `balance`, `currency` and `version`. |
| POST | `/api/wallet/credit/` | Add funds to the caller's wallet. Requires `wallet.can_credit`. |
| POST | `/api/wallet/debit/` | Withdraw up to the available balance. |
| GET | `/api/wallet/history/` | Return entries newest first, with a `next_before` cursor. |
| GET | `/api/wallet/verify/` | Replay all entries and return `409 ledger_mismatch` if verification fails. |

**Amounts.** Send exactly one integer field, `amount`. The minimum transaction is 10,000 IRR. Both the maximum transaction and the maximum balance are 1,000,000,000 IRR. These limits are project assumptions.

**Retries.** Credits and debits require an `Idempotency-Key` of 1–64 ASCII letters, digits, dots, underscores or hyphens. Keys are unique per wallet. Reusing a successful key for a different amount or operation returns `409 key_conflict`. A retry returns the original entry, even if the balance has changed since then. Read `GET /api/wallet/` for the current balance. A failed debit does not reserve a new key, so retrying it after a deposit can succeed.

**History.** After the example, `GET /api/wallet/history/?limit=1` returns the debit with `next_before: 2`. Use `?limit=1&before=2` to retrieve the credit. Stop when `next_before` is `null`. The default page size is 20, with a range of 1–100.

**Errors.** A withdrawal of 50,000 IRR with a new key after the example would return `409` and leave the balance at 40,000 IRR.

```json
{"error": {"code": "insufficient_funds", "message": "wallet has insufficient funds."}}
```

## Design decisions

- **Concurrent writes.** [The posting service](wallet/services.py) locks the wallet row inside `transaction.atomic()`. Two withdrawals on the same wallet run in sequence. If the ledger insert fails, the balance and version roll back together.
- **Balance checks.** Reading the stored balance takes one wallet lookup. Each new transaction checks the last ledger entry first. Full verification walks the entire ledger from zero while holding the same lock, so writes to that wallet wait until it finishes.
- **Database constraints.** [The models](wallet/models.py) enforce balance limits, entry arithmetic and unique sequence numbers and request keys per wallet.

## Tests

The suite covers [registration and tokens](accounts/tests.py), [transactions, history, retries and rollback](wallet/tests.py), and [concurrent requests](wallet/test_concurrency.py). To run the rollback and concurrency cases separately, use the commands below.

```bash
python manage.py test wallet.tests.LedgerTests.test_rollback_when_entry_creation_fails
python manage.py test wallet.test_concurrency -v 2
```
