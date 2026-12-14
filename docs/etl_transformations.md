# ETL transformations

The source qualifier reads CSV, Excel, or relational input. The reusable transformation module exposes expressions, filtering, routing, lookup, validated joins, sorting and duplicate removal, grouping, stable keys, union, ranking, and normalization.

The employee pipeline trims strings, normalizes status and dates, validates required fields and references, calculates total salary, and applies updates in timestamp order. Exact repeats are accounted for as deduplicated. Conflicting business keys reject each distinct candidate. Invalid parent records can cause downstream reference rejections. Database upserts preserve unique business keys and loading is transactional.

SQLite retains original rejected records and their validation rule. It also stores the action and row identity for each source row. Target reconciliation checks the actual values written before commit.
