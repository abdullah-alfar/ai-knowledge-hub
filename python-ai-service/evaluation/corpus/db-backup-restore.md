# Kestrel Bay Systems — Database Backup and Restore Policy

Policy owner: Database Administration. This policy applies to all production MariaDB clusters.

A full backup of every production MariaDB cluster runs nightly at 01:30 UTC. Binary log backups run every 15 minutes, which allows point-in-time recovery.

Database backups are retained for 35 days. After 35 days the backup files are deleted automatically from both storage locations.

All backups are encrypted with AES-256 before they leave the database server. Backup copies are stored in a second cloud region, separate from the primary database region.

A restore test is performed every quarter for each production cluster. The test restores the latest full backup into an isolated environment and records the restore time.

If a restore test fails, the Database Administration team opens a SEV2 incident and must repeat the test within 7 days. This policy does not cover the analytics data warehouse, which has its own procedures.
