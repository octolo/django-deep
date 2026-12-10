## Development Guidelines

### General Rules

- Default to English for all code artifacts (comments, docstrings, logging, error strings, documentation).
- Keep comments minimal and only when they clarify non-obvious logic.
- Add comments only when they resolve likely ambiguity.

### Simplicity and Dependencies

- **Keep functions simple**: Write the simplest possible functions.
- **Minimize dependencies**: Limit dependencies to the minimum. Use Django's ORM and standard library first.
- **Avoid over-engineering**: Don't add abstractions unless they solve a real problem.

### Code Quality

- **Testing**: Use pytest with pytest-django. Tests go in `tests/`.
- **Type hints**: All public functions and methods must have type hints.
- **Docstrings**: Use Google-style docstrings for public APIs.
- **Linting**: Use ruff. Run `ruff check .` and `ruff format .`

### Commands

```bash
pip install -e ".[dev]"
pytest
ruff check .
ruff format .
```

### Database Support

Supported versions and backends are recorded in `docs/compatibility.md`.
SQLite is the only backend executed by the test suite, on the `default` and
`other` aliases. CI crosses Python 3.10–3.12 with Django 5.0–5.2. PostgreSQL,
MySQL, and Oracle templates are experimental until those backends run in CI.

Vendor-specific SQL uses the connection that compiles the query.

To add a backend, add its vendor name to the expression `templates` mapping.
`as_sql` selects that entry from `connection.vendor`. A missing entry raises
`NotImplementedError`. A backend is supported only after a test executes it
and checks the returned value.

### Security

Column names and JSON paths are validated as identifiers, then quoted or
inserted as SQL metadata. They are not bound parameters. A null replacement
must be a numeric literal. Date values passed to `age_expr_from_date_expr`
and extract defaults are bound by Django. Do not pass request data as a
field name or a JSON path. See `docs/errors.md`.
