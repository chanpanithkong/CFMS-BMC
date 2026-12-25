# Build plan — ICTBMC-FBPOS-SRS-2026-001

The application already existed when this plan was written, so the work was to compare it with the SRS, correct it, and prove each requirement. Details per requirement are in [TRACEABILITY.md](TRACEABILITY.md).

| Phase | Scope | State |
|---|---|---|
| 1 | Compare the code with the SRS, modules M01–M16 | done |
| 2 | Correct behaviour that differed from the SRS | done |
| 3 | One automated test per acceptance criterion, AC-001 to AC-136 | done |
| 4 | Open every menu page as each of the 11 demo roles; walk through a sale and bill splits on PostgreSQL | done |
| 5 | Before go-live | open |

## Phase 5, before go-live

1. Connect a live KHQR provider and set `PAYMENT_WEBHOOK_SECRET`. Keep `PAYMENT_TEST_MODE=false`.
2. Replace every default secret and demo password, set `AUTO_SEED=false`, and turn on the second factor for administrators.
3. Install TLS certificates with `nginx/nginx.tls.conf`.
4. Add WAL archiving for the 15-minute recovery point, then rehearse a restore.
5. Fix Khmer letter shaping in PDFs and have a native reader check the translations.
6. Choose printers and cash drawers and add their driver.
7. Run load tests and staff trials (NFR-01 to NFR-25).
8. Decide on database row policies (SEC-01), station assignment (SEC-04) and retention periods (SEC-25).
