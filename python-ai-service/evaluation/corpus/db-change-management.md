# Kestrel Bay Systems — Database Change Management Policy

Policy owner: Database Administration. This policy governs schema and configuration changes on production databases.

Every production schema change must have a change ticket with the prefix DBCHG, for example DBCHG-1042. The ticket describes the change, the expected impact and the rollback plan.

Each DBCHG ticket requires peer review and approval by 2 database administrators before deployment. The author of the change cannot be one of the reviewers.

Schema changes are deployed only during the change window on Tuesday and Thursday between 18:00 and 20:00 UTC.

A rollback script is mandatory for every change. Changes without a tested rollback script are rejected during review.

No changes are allowed during a change freeze, except emergency fixes for a SEV1 incident. Emergency fixes require approval from the Chief Technology Officer and must be documented in a DBCHG ticket within 24 hours.
