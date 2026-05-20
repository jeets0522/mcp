# Orders Database — Documentation

> This file is served to MCP clients as a **resource** (`docs://db-docs`).
> It tells the model what lives in the database so it can pick the right tool
> and interpret results. **Edit the schema below to match your real database.**

## Overview

This database backs a simple e-commerce store. The tables of interest for the
exposed tools are `customers`, `orders`, `order_items`, and `products`.

All timestamps are stored in UTC. Money is stored in the smallest currency unit
is **not** used here — monetary columns are `DECIMAL(10,2)` in the major unit
(e.g. dollars).

## Tables

### `customers`
| column      | type         | notes                          |
|-------------|--------------|--------------------------------|
| id          | INT PK       | auto-increment customer id     |
| email       | VARCHAR(255) | unique                         |
| full_name   | VARCHAR(255) |                                |
| created_at  | DATETIME     | when the customer registered   |

### `orders`
| column       | type                                   | notes                              |
|--------------|----------------------------------------|------------------------------------|
| id           | INT PK                                  | auto-increment order id            |
| customer_id  | INT FK → customers.id                   |                                    |
| status       | ENUM('pending','paid','shipped','delivered','cancelled','refunded') | order lifecycle |
| total_amount | DECIMAL(10,2)                           | order grand total                  |
| currency     | CHAR(3)                                 | ISO 4217, e.g. `USD`               |
| created_at   | DATETIME                                | when the order was placed          |
| updated_at   | DATETIME                                | last status change                 |

### `order_items`
| column     | type          | notes                          |
|------------|---------------|--------------------------------|
| id         | INT PK        |                                |
| order_id   | INT FK → orders.id |                           |
| product_id | INT FK → products.id |                         |
| quantity   | INT           |                                |
| unit_price | DECIMAL(10,2) | price at time of purchase      |

### `products`
| column     | type          | notes                          |
|------------|---------------|--------------------------------|
| id         | INT PK        |                                |
| sku        | VARCHAR(64)   | unique                         |
| name       | VARCHAR(255)  |                                |
| price      | DECIMAL(10,2) | current list price             |

## Common questions → which tool to use

- "What are the most recent orders?" → `recent_orders`
- "Show me everything about order 1234" → `get_order`
- "What has this customer bought?" → `orders_by_customer`
- "How many orders are in each status?" → `order_count_by_status`
- "What are the top-selling products?" → `top_products`
- Anything else read-only → `run_select_query` (SELECT only)

## Conventions for the model

- "Recent" means ordered by `orders.created_at DESC`.
- Always show order amounts together with their `currency`.
- The database is exposed **read-only**; never suggest INSERT/UPDATE/DELETE.
