# Licenses

Every dependency, model and committed media file goes here (AGENTS.md §7 "Dependencies & licenses").
Rows marked **NON-COMMERCIAL** must be replaced before any commercial use (TODO.md D2, backlog B17).

## Models

| Name | Version / file | Code license | Weights license | Source | Notes |
|---|---|---|---|---|---|

## Engine (Python) — direct dependencies

| Name | Version | License | Purpose |
|---|---|---|---|
| fastapi | 0.168 | MIT | HTTP API |
| uvicorn | 0.57 | BSD-3-Clause | ASGI server |
| pydantic | 2.14 | MIT | schemas, validation |
| pydantic-settings | 2.16 | MIT | typed `RW_*` settings |
| *dev:* pytest, pytest-timeout, hypothesis, httpx2, ruff, mypy | see `uv.lock` | MIT / MPL-2.0 (hypothesis) / BSD-3 (httpx2) | tests, lint, types |

## Desktop (Node) — direct dependencies

| Name | Version | License | Purpose |
|---|---|---|---|
| react, react-dom | 19.3 | MIT | UI |
| react-aria-components | 1.23 | Apache-2.0 | accessible UI primitives |
| i18next, react-i18next | 27.2 / 18.0 | MIT | Polish UI strings |
| zod | 4.6 | MIT | IPC/API validation |
| *dev:* electron | 45.7 | MIT | desktop runtime |
| *dev:* electron-vite, vite, @vitejs/plugin-react | 6.0 / 8.4 / 6.3 | MIT | build |
| *dev:* typescript | 6.0 | Apache-2.0 | types (pinned to 6.x: typescript-eslint needs the JS compiler API) |
| *dev:* eslint, typescript-eslint, eslint-plugin-jsx-a11y, eslint-plugin-react-hooks, prettier | see lockfile | MIT | lint/format |
| *dev:* vitest, jsdom, @testing-library/* | see lockfile | MIT | unit tests |
| *dev:* @playwright/test | 1.66 | Apache-2.0 | E2E |

## Committed media fixtures

| File | Source | License | Notes |
|---|---|---|---|
