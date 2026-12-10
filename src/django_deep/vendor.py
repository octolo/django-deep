"""Resolve the database vendor from the connection that compiles SQL."""


def connection_vendor(connection: object) -> str:
    """Return the vendor of the connection passed to ``as_sql``.

    Args:
        connection: Database connection Django passes when compiling a query.

    Returns:
        The backend vendor name, for example ``sqlite`` or ``postgresql``.

    Raises:
        NotImplementedError: The connection does not identify a vendor.
    """
    vendor = getattr(connection, "vendor", None)
    if not vendor:
        raise NotImplementedError(
            "Cannot compile this expression without a database vendor."
        )
    return vendor


def first_row_clause(connection: object) -> str:
    """Return the SQL that keeps one row on ``connection``.

    Oracle rejects ``LIMIT``. Oracle 12c and later accept ``FETCH FIRST``.
    """
    if connection_vendor(connection) == "oracle":
        return "FETCH FIRST 1 ROW ONLY"
    return "LIMIT 1"
