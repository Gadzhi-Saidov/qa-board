# QA Board

[![CI](https://github.com/Gadzhi-Saidov/qa-board/actions/workflows/ci.yml/badge.svg)](https://github.com/Gadzhi-Saidov/qa-board/actions/workflows/ci.yml)

**One page that shows a client or a manager how well their API is tested**: swagger coverage against a target,
test results, the trend across runs, a service catalog and an endpoint table with what is still not covered.
It is rebuilt by CI after every run and published to GitHub Pages or GitLab Pages: **no server, no database,
nobody has to update it by hand.**

![QA Board](docs/qa-board.png)

**Live demo:** https://gadzhi-saidov.github.io/qa-board/ (example data) ·
**In a real project:** [api-test-framework board](https://gadzhi-saidov.github.io/api-test-framework/)

## How it works

```
tests ─┬─► tracker ───► calls-*.json ─────────────┐
       └─► allure-results ─► Allure report ───────┼─► qa-board run ─► site/ ─► GitHub / GitLab Pages
OpenAPI spec of every service (URL or file) ──────┤        │
history.json of the previous run (from Pages) ────┘        └─ index.html · data.json · history.json
                                                             coverage/<service>/ · allure/
```

1. **Tracker** records `(service, method, path, status)` for every API call of the tests.
   `path` can be the template (`/pet/{petId}`) or the real path (`/gateway/api/v3/pet/42`):
   real paths are matched to the spec, after removing the spec base path and a gateway prefix.
2. **Coverage** compares the calls with the OpenAPI spec of each service:
   operations covered, documented status codes covered, codes the service returns but **the spec does not document**,
   calls that match no operation at all (a wrong path in the tracker or an undocumented endpoint).
3. **Board** merges coverage, the Allure summary and the previous `history.json`, and writes a static site.

## Quick start: GitHub Actions

1. Track calls in your tests (Python; for other languages see [Tracker contract](#tracker-contract)):

   ```bash
   pip install "git+https://github.com/Gadzhi-Saidov/qa-board@v1"
   ```

   ```python
   # any httpx client: every request is tracked automatically
   http = httpx.Client(base_url=URL, event_hooks={"response": [qa_board.httpx_event_hook("petstore")]})


   # or explicitly, with the exact template from the spec
   @qa_board.track("GET", "/pet/{petId}", service="petstore")
   def get_pet(self, pet_id): ...
   ```

   The bundled pytest plugin writes `qa-board-results/calls/*.json` when the session ends.

2. Describe the services in `qa-board.json`:

   ```json
   {
     "title": "QA Board",
     "project": "Client name",
     "coverage_target": 80,
     "services": [
       {
         "key": "petstore",
         "name": "Petstore API",
         "openapi": "https://api.example.com/api/v3/openapi.json",
         "strip_prefix": "/gateway",
         "exclude_endpoints": ["^GET /health"],
         "env": "staging",
         "mark": "petstore"
       }
     ]
   }
   ```

3. Add one step after the tests:

   ```yaml
   permissions:
     contents: write          # push to gh-pages

   jobs:
     tests:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v4
         - run: pip install -r requirements.txt && pytest
         - uses: Gadzhi-Saidov/qa-board@v1
           if: always()        # publish the board for red runs too
   ```

4. Once: **Settings → Pages → Deploy from a branch → `gh-pages`**. The board is at `https://<owner>.github.io/<repo>/`.

To keep it fresh without commits, add `schedule: - cron: "0 6 * * *"` to the workflow triggers.

## Quick start: GitLab CI

```yaml
include:
  - remote: https://raw.githubusercontent.com/Gadzhi-Saidov/qa-board/v1/gitlab/qa-board.gitlab-ci.yml

api-tests:
  stage: test
  script: pytest
  artifacts:
    when: always
    paths: [allure-results, qa-board-results]
```

The included `pages` job builds the board and publishes it to GitLab Pages (`$CI_PAGES_URL`) on the default
branch. For daily runs create a schedule in **Build → Pipeline schedules**. Variables (`QA_BOARD_CONFIG`,
`QA_BOARD_CALLS_DIR`, `QA_BOARD_FAIL_BELOW_TARGET`, ...) are listed at the top of the template.

## The rule that makes numbers right

Three things must agree, otherwise a service shows "no report" or 0 %:

| Where | Field |
|---|---|
| `qa-board.json` | `services[].key` |
| tracker | `service=` (or `QA_BOARD_SERVICE`) |
| tracked path | a path from the spec (template or real path; base path / `strip_prefix` are removed) |

Calls that match nothing are listed under the coverage table of the service, so a typo is visible at once.

## Tracker contract

Any test stack can feed the board: write JSON files like this to the calls folder.

```json
[{"service": "petstore", "method": "GET", "path": "/pet/{petId}", "status": 200, "count": 3}]
```

Java / TestNG: a RestAssured filter or an OkHttp interceptor that collects these rows and writes them in
`@AfterSuite`. Postman / Newman: a reporter that maps executions to the same rows.

## CLI

```bash
qa-board run --config qa-board.json --calls qa-board-results/calls \
             --allure-summary allure-report/widgets/summary.json \
             --history https://<owner>.github.io/<repo>/history.json --out site [--fail-below-target]

qa-board coverage --spec openapi.yaml --service petstore --calls DIR --out DIR --min 80
qa-board build    --config qa-board.json --coverage coverage-report.json --out site
```

## What can break and how it is handled

| Situation | Behaviour |
|---|---|
| Tests failed | the board is still published (use `if: always()`) and shows the red run in the trend |
| First run, no history | a new history is started |
| Spec URL is down | the step fails loudly: coverage without a spec would be a lie |
| Service has no calls yet | shown as "no report" in the catalog, the rest of the board works |
| Jenkins, TeamCity or another CI | set `QA_BOARD_RUN_NUMBER` (run number for the history), the rest works the same |
| Scheduled runs in an inactive public repo | GitHub pauses schedules after 60 days without commits: re-enable in the Actions tab |

## Development

```bash
pip install -e ".[dev]" && pytest && ruff check .
qa-board run --config examples/qa-board.json --calls examples/calls \
             --allure-summary examples/allure-summary.json --out /tmp/site
```

MIT License.
