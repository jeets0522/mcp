"""MySQL Orders MCP server.

Exposes read-only tools over a MySQL database (built around an orders schema),
serves `resources/db-docs.md` as an MCP resource and `resources/prompts.md`
as an MCP prompt.

Run:
    fastmcp run server.py            # stdio (for MCP clients)
    python server.py                 # same, via __main__
"""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiomysql
from dotenv import load_dotenv
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError

load_dotenv()

# --------------------------------------------------------------------------- #
# Paths to the resource files
# --------------------------------------------------------------------------- #
RESOURCES_DIR = Path(__file__).parent / "resources"
DB_DOCS_FILE = RESOURCES_DIR / "db-docs.md"
PROMPTS_FILE = RESOURCES_DIR / "prompts.md"

# --------------------------------------------------------------------------- #
# Database configuration (from environment / .env)
# --------------------------------------------------------------------------- #
DB_CONFIG: dict[str, Any] = {
    "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "db": os.getenv("MYSQL_DATABASE", ""),
    "charset": "utf8mb4",
    "autocommit": True,
}
POOL_MAX = int(os.getenv("MYSQL_POOL_MAX", "5"))


# --------------------------------------------------------------------------- #
# Lifespan: open a connection pool on startup, close it on shutdown
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(server: FastMCP):
    pool = await aiomysql.create_pool(minsize=1, maxsize=POOL_MAX, **DB_CONFIG)
    try:
        yield {"pool": pool}
    finally:
        pool.close()
        await pool.wait_closed()


mcp = FastMCP(
    name="mysql-orders",
    instructions=(
        "Read-only access to a MySQL orders database. Use the order tools for "
        "common questions and `run_select_query` for ad-hoc SELECTs. The "
        "`docs://db-docs` resource describes the schema."
    ),
    lifespan=lifespan,
)


# --------------------------------------------------------------------------- #
# Query helpers
# --------------------------------------------------------------------------- #
async def _run(ctx: Context, sql: str, params: tuple | None = None) -> list[dict]:
    """Execute a query and return rows as a list of dicts."""
    pool = ctx.lifespan_context["pool"]
    try:
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, params or ())
                return list(await cur.fetchall())
    except aiomysql.Error as exc:  # surface a clean message to the client
        raise ToolError(f"MySQL error: {exc}") from exc


def _clamp_limit(limit: int, default: int = 10, maximum: int = 500) -> int:
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(limit, maximum))


async def _table_names(ctx: Context) -> set[str]:
    rows = await _run(ctx, "SHOW TABLES")
    # SHOW TABLES returns one column whose name varies (Tables_in_<db>)
    return {str(next(iter(row.values()))) for row in rows}


# Allow only a single read-only statement.
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|replace|grant|"
    r"revoke|call|set|lock|unlock|rename)\b",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #
@mcp.tool
async def recent_orders(ctx: Context, limit: int = 10) -> list[dict]:
    """Return the most recently placed orders, newest first.

    Args:
        limit: Maximum number of orders to return (1-500, default 10).
    """
    limit = _clamp_limit(limit, default=10)
    return await _run(
        ctx,
        """
        SELECT o.id, o.customer_id, c.full_name, c.email,
               o.status, o.total_amount, o.currency, o.created_at
        FROM orders o
        LEFT JOIN customers c ON c.id = o.customer_id
        ORDER BY o.created_at DESC
        LIMIT %s
        """,
        (limit,),
    )


@mcp.tool
async def get_order(ctx: Context, order_id: int) -> dict:
    """Return a single order with its customer and line items.

    Args:
        order_id: The `orders.id` to look up.
    """
    orders = await _run(
        ctx,
        """
        SELECT o.id, o.customer_id, c.full_name, c.email,
               o.status, o.total_amount, o.currency, o.created_at, o.updated_at
        FROM orders o
        LEFT JOIN customers c ON c.id = o.customer_id
        WHERE o.id = %s
        """,
        (int(order_id),),
    )
    if not orders:
        raise ToolError(f"No order found with id {order_id}")

    items = await _run(
        ctx,
        """
        SELECT oi.id, oi.product_id, p.sku, p.name,
               oi.quantity, oi.unit_price,
               (oi.quantity * oi.unit_price) AS line_total
        FROM order_items oi
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = %s
        ORDER BY oi.id
        """,
        (int(order_id),),
    )
    order = orders[0]
    order["items"] = items
    return order


@mcp.tool
async def orders_by_customer(
    ctx: Context, email: str, limit: int = 20
) -> list[dict]:
    """Return a customer's orders (newest first), looked up by email.

    Args:
        email: The customer's email address.
        limit: Maximum number of orders to return (1-500, default 20).
    """
    limit = _clamp_limit(limit, default=20)
    return await _run(
        ctx,
        """
        SELECT o.id, o.status, o.total_amount, o.currency, o.created_at
        FROM orders o
        JOIN customers c ON c.id = o.customer_id
        WHERE c.email = %s
        ORDER BY o.created_at DESC
        LIMIT %s
        """,
        (email, limit),
    )


@mcp.tool
async def order_count_by_status(ctx: Context) -> list[dict]:
    """Return the number of orders in each status."""
    return await _run(
        ctx,
        """
        SELECT status, COUNT(*) AS order_count, SUM(total_amount) AS total_value
        FROM orders
        GROUP BY status
        ORDER BY order_count DESC
        """,
    )


@mcp.tool
async def top_products(ctx: Context, limit: int = 10) -> list[dict]:
    """Return the best-selling products by total quantity sold.

    Args:
        limit: Maximum number of products to return (1-500, default 10).
    """
    limit = _clamp_limit(limit, default=10)
    return await _run(
        ctx,
        """
        SELECT p.id, p.sku, p.name,
               SUM(oi.quantity) AS units_sold,
               SUM(oi.quantity * oi.unit_price) AS revenue
        FROM order_items oi
        JOIN products p ON p.id = oi.product_id
        GROUP BY p.id, p.sku, p.name
        ORDER BY units_sold DESC
        LIMIT %s
        """,
        (limit,),
    )


@mcp.tool
async def list_tables(ctx: Context) -> list[str]:
    """List all tables in the connected database."""
    return sorted(await _table_names(ctx))


@mcp.tool
async def describe_table(ctx: Context, table: str) -> list[dict]:
    """Describe the columns of a table.

    Args:
        table: Name of the table to describe. Must be an existing table.
    """
    valid = await _table_names(ctx)
    if table not in valid:
        raise ToolError(
            f"Unknown table '{table}'. Available tables: {', '.join(sorted(valid))}"
        )
    # `table` is validated against the live table list, so it is safe to inline.
    return await _run(ctx, f"DESCRIBE `{table}`")


@mcp.tool
async def run_select_query(
    ctx: Context, query: str, limit: int = 100
) -> list[dict]:
    """Run an arbitrary read-only SELECT query and return the rows.

    Only a single `SELECT` (or `WITH ... SELECT`) statement is allowed; any
    data-modifying or multi-statement query is rejected.

    Args:
        query: The SQL SELECT statement to run.
        limit: Safety cap on rows returned (1-500, default 100). Applied as an
            outer LIMIT if the query does not already specify one.
    """
    cleaned = query.strip().rstrip(";").strip()
    if not cleaned:
        raise ToolError("Query is empty.")
    if ";" in cleaned:
        raise ToolError("Only a single statement is allowed (no ';').")
    lowered = cleaned.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ToolError("Only SELECT (or WITH ... SELECT) queries are allowed.")
    if _FORBIDDEN.search(cleaned):
        raise ToolError("Query contains a forbidden, non-read-only keyword.")

    limit = _clamp_limit(limit, default=100)
    if not re.search(r"\blimit\b", lowered):
        cleaned = f"SELECT * FROM (\n{cleaned}\n) AS _q LIMIT {limit}"
    return await _run(ctx, cleaned)


# --------------------------------------------------------------------------- #
# Resource: db-docs.md
# --------------------------------------------------------------------------- #
@mcp.resource(
    "docs://db-docs",
    name="Database documentation",
    description="Schema and query guidance for the orders database.",
    mime_type="text/markdown",
)
def db_docs() -> str:
    """Serve resources/db-docs.md as a resource."""
    return DB_DOCS_FILE.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Prompt: prompts.md
# --------------------------------------------------------------------------- #
@mcp.prompt(
    name="analyze_orders",
    description="Prime the assistant to analyze the orders database.",
)
def analyze_orders(task: str = "") -> str:
    """Serve resources/prompts.md as a prompt, filling in the user's task."""
    template = PROMPTS_FILE.read_text(encoding="utf-8")
    task_text = task.strip() or "Wait for the user's question, then answer it."
    if "{task}" in template:
        return template.replace("{task}", task_text)
    return f"{template}\n\n## Task\n{task_text}"


if __name__ == "__main__":
    mcp.run()
