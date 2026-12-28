# Audit validation notes

The application was not modified. Audit artifacts were added under `docs/audits/2026-12-24`.

## Performed

- Frontend `npm.cmd run typecheck` passed (`tsc -b --noEmit`).
- Existing frontend/API checker: 193 frontend calls, 261 backend operations, 181 schema paths. Exit 1 for `/offers/{}/versions/{}/{}` at `preProjectsApi.ts:229`. Manual inspection resolves its final segment to `file` or `pdf`; both endpoints exist. Its 91 apparently uncalled operations include helper/dynamic calls, so missing UI claims were cross-checked against routes/components instead of accepted automatically.
- Database-free permission probe: PM member resource with `project:view=false` returned `False` for project view and `True` for task view.
- Database-free lifecycle probe: `ensure_writable` accepted a `Project(status='completed')`.
- Computed current `can()` results for six roles, nine resource scenarios and all Action values: 54 rows in permission-matrix.csv. This is default in-memory policy, not live saved settings or endpoint behavior.
- Current API schema inventory: 261 operations. Source/module/component index generated from local files.
- Literal localization scan: 2,166 translation calls, 44 missing occurrences and 41 distinct keys. Dynamic and untranslated raw text require further review. This scanner is intentionally narrower than complete localization coverage.
- Backlog validated: 37 unique IDs; all requested planning fields populated; referenced files/line positions and relative artifact links checked.

## Not performed

No production/shared database access, migrations, seed scripts, paid AI calls, live service checks, provider requests, dependency installations, full regression run or rendered UI review. No claim that existing integration tests passed. Existing tests were inspected only as source evidence.

Runtime app-schema construction and policy probes used explicit `ENVIRONMENT=test`, `AUTH_MODE=dev` and `DATABASE_URL=postgresql+asyncpg://audit:audit@127.0.0.1:1/audit_unused`. No connection was opened. No real credentials were read into the deliverables.

## Snapshot

Git HEAD: `77a74f4239d73fe87f331d2162f5edd79695a2b2`. Extensive modified and untracked application changes predated the audit and were included in the reviewed working tree. `reviewed-source-hashes.csv` records content hashes of referenced source files; the commit hash alone does not capture this state. Hashes identify source, not validation success.

The original Final Changes document was unavailable. The audit verifies source implementation and records the resulting requirements limitation; it does not invent completion status for missing criteria.
