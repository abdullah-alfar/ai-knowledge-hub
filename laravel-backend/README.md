# AI Knowledge Hub — Laravel backend

Phase 4.6 application API using Laravel 12, Sanctum, native MariaDB, private file
storage, Laravel HTTP Client and the database queue. Python performs all AI work.

Follow [setup, API commands and study guide](../docs/LARAVEL_API_GUIDE.md).
See [real verification evidence](../docs/PHASE_4_6_VERIFICATION.md).

After configuring both services and creating MariaDB databases:

```bash
composer install
php artisan migrate --seed
php artisan serve --host=127.0.0.1 --port=8002
```

Run a worker in another terminal:

```bash
php artisan queue:work database --sleep=1 --timeout=900
```

Checks (tests require the separate `ai_knowledge_hub_test` MariaDB database):

```bash
php artisan test
vendor/bin/pint --test
composer validate --strict
```

No frontend, Redis, SQLite, Docker requirement or duplicated AI implementation.
