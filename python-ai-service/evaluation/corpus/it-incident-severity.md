# Kestrel Bay Systems — IT Incident Severity and Response Standard

Policy owner: Site Reliability Engineering. This standard defines incident severity levels and the expected response.

SEV1 means a complete outage of a customer-facing service or a confirmed data breach. The on-call engineer must acknowledge a SEV1 incident within 15 minutes, at any time of day.

SEV2 means a major degradation with a workaround available. SEV2 incidents must be acknowledged within 1 hour during and outside business hours.

SEV3 covers minor issues affecting a small number of users. SEV3 tickets are handled on the next business day.

The on-call rotation changes every Monday at 09:00. Each engineer is on call for one week at a time and receives an on-call allowance.

A written postmortem is required for every SEV1 and SEV2 incident within 5 business days of resolution. Postmortems are blameless and are stored in the engineering wiki.
