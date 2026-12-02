## Swagger coverage: users
**Operations:** 3/5 (60%) · **Documented status codes:** 5/13 (38.5%)

| Method | Path | Covered codes | Missing codes | Not in spec | Calls |
|---|---|---|---|---|---|
| POST | `/users` | 201, 409 | 400 | — | 6 |
| GET | `/users/{id}` | 200 | 404 | — | 4 |
| PUT | `/users/{id}` | — | 200, 400, 404 | — | 0 |
| POST | `/auth/login` | 200, 401 | 429 | — | 7 |
| POST | `/auth/refresh` | — | 200, 401 | — | 0 |
