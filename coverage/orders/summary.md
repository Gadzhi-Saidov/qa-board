## Swagger coverage: orders
**Operations:** 7/8 (87.5%) · **Documented status codes:** 10/25 (40%)

| Method | Path | Covered codes | Missing codes | Not in spec | Calls |
|---|---|---|---|---|---|
| GET | `/orders` | 200, 401 | — | — | 5 |
| POST | `/orders` | 201, 422 | 400, 401 | — | 8 |
| GET | `/orders/{orderId}` | 200, 404 | 401 | — | 4 |
| PATCH | `/orders/{orderId}` | — | 200, 400, 404, 409 | — | 0 |
| DELETE | `/orders/{orderId}` | 204 | 404, 409 | 200 | 3 |
| POST | `/orders/{orderId}/items` | 201 | 400, 404 | — | 2 |
| POST | `/orders/{orderId}/pay` | 200 | 402, 404, 409 | — | 1 |
| GET | `/orders/stats` | 200 | 401 | — | 1 |
