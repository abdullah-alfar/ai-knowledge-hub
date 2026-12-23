# Kestrel Bay Systems — Production Database Access Policy

Policy owner: Database Administration with IT Security. This policy controls who can read and change production databases.

Access to production databases is read-only by default. Developers receive read-only accounts only for the databases their team owns.

Write access is granted through a break-glass request and is limited to 4 hours. Each break-glass request must be approved by the on-call database administrator.

Passwords for service accounts are rotated every 90 days by the secrets manager. Service account credentials must never be stored in source code repositories.

Direct login with the root account is prohibited on all production servers. Administrators use personal named accounts so that every action can be audited.

All queries run through production database consoles are logged and kept for 1 year. Before you leave a database console, close the session and commit or roll back any open transaction.
