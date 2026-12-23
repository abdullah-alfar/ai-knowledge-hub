# Kestrel Bay Systems — Data Retention and Data Quality Policy

Policy owner: Data Governance Office. This policy sets retention periods and data quality rules for business data.

Customer records are retained for 7 years after the end of the customer contract. They are then deleted or anonymised within 30 days.

Application logs are retained for 18 months. Security audit logs are retained for 3 years because of regulatory requirements.

Data quality rule DQ-017 states that the customer_orders table must not contain duplicate order_number values. The DQ-017 check runs every day at 06:00 UTC.

When a data quality check fails, the responsible data steward must correct the records within 3 business days. Fixed issues are recorded in the data quality register.

Data quality rule DQ-022 requires every row in employee_records to have a valid cost_center_code. Rows without a valid code are reported to the HR data steward weekly.
