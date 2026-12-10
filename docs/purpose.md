## Project Purpose

**django-deep** is a Django library for advanced SQL expressions. It extends Django's ORM with subqueries, JSON extraction, and dynamic filter parsing.

### Core Functionality

1. **DeepManager**:
   - Subquery helpers: `get_sum_sub_query`, `get_count_sub_query`, `get_concat_values_sub_query`, `get_method_from_sub_query`, `get_json_agg_sub_query`
   - `get_json_extract` for JSONField extraction
   - `auto_related` applies inherited `select_related` and `prefetch_related` names. See `docs/manager.md`

2. **Subqueries**:
   - `SumSubquery` – SUM over a subquery
   - `CountSubquery` – COUNT over a subquery
   - `ConcatValuesSubquery` – Concatenate values (PostgreSQL and MySQL templates; not implemented for SQLite)
   - `JsonAggSubquery` – Aggregate as JSON. SQLite is tested for SQL selection; other vendors are templates only
   - `MethodFromSubquery` – Custom aggregation via subquery
   - `ExtractValueSubquery`, `ExtractMultipleValuesSubquery` – Extract values from subquery

3. **JsonExtract**:
   - Database-agnostic JSON path extraction
   - SQLite `json_extract` is covered by tests. PostgreSQL, MySQL, and Oracle templates are experimental

4. **DeepParser**:
   - Parses dynamic filter expressions from string parameters
   - Params: include (i), exclude (x), order (o), distinct (d)
   - Builds Django Q objects from a custom DSL

5. **MemoryQuerySet**:
   - In-memory cache for tests. Exact attribute filters only. See `docs/manager.md`

### Use Cases

- Annotate querysets with aggregated subquery data (counts, sums)
- Extract values from JSONFields in database-specific ways
- Build dynamic filters from request parameters
- Optimize queries with subqueries instead of Python loops
