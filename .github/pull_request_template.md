## What changed
<!-- Short summary of the change and why -->

## How to test
<!-- Steps or commands a reviewer can run -->

## Branch
- [ ] Branch is named `<type>/short-description` (feature, fix, chore) and was cut from `dev`
- [ ] I did not push this work straight to `dev` or `main`

## Backend and API changes
Anyone may change the backend. If this PR adds a migration, an API field or a permission rule:
- [ ] Said so in the description above, with how to roll it back
- [ ] `docs/api/openapi.json` re-exported and the permission tests updated

## Checklist
- [ ] Tests added or updated
- [ ] CI passes (ruff, mypy, pytest for the backend; `npm run typecheck` for the frontend)
- [ ] Database migration included (yes / no)
- [ ] API change documented (OpenAPI is up to date)
- [ ] No secrets or `.env` files committed
