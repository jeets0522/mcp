# MySQL Orders MCP Server

A [FastMCP](https://github.com/jlowin/fastmcp) server that exposes a MySQL
orders database to MCP clients (Claude Desktop, etc.) as **tools**, a
**resource**, and a **prompt**.

## Layout

```
.
├── server.py            # the MCP server
├── .env.example         # copy to .env and fill in DB credentials
└── resources/
    ├── db-docs.md       # served as a resource  (docs://db-docs)
    └── prompts.md       # served as a prompt     (analyze_orders)
```

## What it exposes

**Tools** (all read-only):

| Tool                    | Purpose                                        |
|-------------------------|------------------------------------------------|
| `recent_orders`         | Most recently placed orders                    |
| `get_order`             | One order plus its line items                  |
| `orders_by_customer`    | A customer's order history (by email)          |
| `order_count_by_status` | Order counts grouped by status                 |
| `top_products`          | Best-selling products by quantity              |
| `list_tables`           | List tables in the database                    |
| `describe_table`        | Describe a table's columns                     |
| `run_select_query`      | Ad-hoc, single-statement `SELECT` only         |

**Resource:** `docs://db-docs` — serves `resources/db-docs.md`.
**Prompt:** `analyze_orders` — serves `resources/prompts.md` (optional `task` arg).

## Setup

```powershell
copy .env.example .env   # then edit .env with your MySQL details
```

The packages (`fastmcp[cli]`, `aiomysql`, `python-dotenv`) are already installed
in `.venv`.

## Run

```powershell
# For an MCP client (stdio transport):
fastmcp run server.py

# Or directly:
python server.py
```

To register with Claude Desktop:

```powershell
fastmcp install claude-desktop server.py
```

## Adapting to your schema

`server.py` and `resources/db-docs.md` assume an `orders` / `customers` /
`order_items` / `products` schema. Edit the SQL in the order tools and the
table in `db-docs.md` to match your real database. `list_tables`,
`describe_table`, and `run_select_query` work against any schema as-is.
