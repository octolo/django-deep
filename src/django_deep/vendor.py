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
