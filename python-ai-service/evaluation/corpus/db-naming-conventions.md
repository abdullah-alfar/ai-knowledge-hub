# Kestrel Bay Systems — Database Naming Conventions

Policy owner: Database Administration. These conventions apply to new tables and columns in all MariaDB schemas.

Table names use plural snake_case nouns, for example customer_orders and employee_records. Table names must not contain spaces, capital letters or the prefix tbl_.

Every table has a primary key column named id of type BIGINT UNSIGNED. Composite primary keys are not allowed for new tables.

Every table includes created_at and updated_at timestamp columns. Both columns are stored in UTC.

Index names start with the prefix idx_ followed by the table and column names, for example idx_customer_orders_order_number. Foreign key constraints start with the prefix fk_.

Boolean columns start with is_ or has_, for example is_active. Columns that store money use DECIMAL(12,2) and never floating-point types.
