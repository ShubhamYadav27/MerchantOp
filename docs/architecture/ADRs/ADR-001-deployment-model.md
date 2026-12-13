# ADR-001: Deployment Model — Self-Hosted Single-Merchant

## 1. Status
Accepted (Phase 1A Architecture Lock)

## 2. Context
MerchantOp connects AI agents (via MCP) and merchant operators (via a Next.js dashboard) to a merchant's WooCommerce REST API. The existing MVP repository (`backend/app/config.py`, `docker-compose.yml`) loads one set of WooCommerce credentials (`WOOCOMMERCE_STORE_URL`, `WOOCOMMERCE_CONSUMER_KEY`, `WOOCOMMERCE_CONSUMER_SECRET`) in process memory with no database or tenant model.

## 3. Problem
Should MerchantOp's initial production architecture target a **self-hosted, single-merchant-per-deployment** model (Stage A) or a **hosted multi-tenant SaaS** platform (Stage B)?

## 4. Options Considered

### Option A: Self-Hosted Single-Merchant Deployment (One Instance per Store)
- Each merchant or integrator deploys an isolated MerchantOp stack (FastAPI + Next.js via Docker) configured via server-side environment variables for one WooCommerce store.
- Zero persistent database, zero shared credential store, zero cross-tenant routing.

### Option B: Hosted Multi-Tenant SaaS
- A shared control plane storing multiple merchants' WooCommerce credentials in a database, routing requests by tenant ID / OAuth identity, enforcing per-tenant rate limits, encrypted KMS vaults, key rotation, audit logs, and backup/recovery.

## 5. Decision
Select **Option A: Self-Hosted, Single-Merchant per Deployment** for Stage A (the initial production release). Treat **Option B (Hosted Multi-Tenant SaaS)** strictly as a separate future milestone (Stage B) requiring its own security, persistence, and isolation design.

## 6. Rationale
- **Security & Blast-Radius Containment:** Eliminates cross-tenant data leakage, shared credential vault compromise, and noisy-neighbor upstream rate-limit exhaustion at the root.
- **Operational Simplicity:** Matches the existing stateless Python/Next.js codebase without prematurely introducing PostgreSQL, Redis, KMS, migrations, or tenant RBAC.
- **Merchant Ownership:** Merchants keep WooCommerce consumer keys strictly inside their own host environment/network.
- **Reproducible Packaging:** Enables rapid delivery of a reliable Dockerized connector that works predictably on a single host.

## 7. Trade-offs
- **No Central Multi-Store Console:** Operators managing 10 stores must deploy 10 isolated instances (or front them with external infrastructure).
- **Single-Worker Rate Limiter:** Process-local in-memory rate limiting requires `--workers 1` in Stage A until a distributed store is justified.

## 8. Security Implications
- Dramatically reduces multi-tenant attack surface (no tenant ID spoofing, no shared SQL database containing `ck_`/`cs_` secrets).
- Still requires strict per-instance authentication (`ADR-002`) so an exposed container port cannot be queried anonymously.
- Any future move to Stage B is gated on: explicit tenant model, DB persistence, encrypted credential vault + KMS, tenant-scoped authZ, per-tenant rate limiting, isolation tests, audit trails, key rotation, backup/recovery, and a dedicated multi-tenant threat model.

## 9. Consequences
- No database or Redis is added in Stage A.
- Configuration remains 1:1 with a single store via `Settings`.
- `docker-compose.yml` and Dockerfiles target a clean two-container single-tenant stack (`backend` + `frontend`).

## 10. Acceptance Criteria
1. All Stage A documentation, configuration, and code enforce a single-store-per-deployment boundary with zero multi-tenant tables or credential vaults.
2. Deployment instructions require only server-side environment configuration and Docker (no external DB or cache setup).
3. Stage B multi-tenant prerequisites remain explicitly documented as out-of-scope until separately approved.
