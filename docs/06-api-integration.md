# API Integration Guide

**Document Version:** 2.19
**Last Updated:** 2026-12-19

**2026-12-19 reconciliation:** The current source baseline is
`50abd93408c4ba040f2485991eab4c9eaadf49be`
(`origin/main`) and the Alembic source head is `029`; accepted production
remains at revision `028`. H11 operational acceptance and closed Ubuntu
deployment evidence are preserved. Execution is still disabled; the approved
12-hour intensive pilot is not active. See
[PROJECT_STATUS.md](./PROJECT_STATUS.md) and the
[current automation roadmap](./12-current-state-and-automation-roadmap.md).

The activation endpoints and policy response expose recorded activation state
separately from effective execution availability. This distinction is accurate
for the API surface; scheduled-claim enforcement and PostgreSQL concurrency
coverage are accepted in the current source, while live provider execution
remains disabled.

**2026-12-04 revision (Phase 9C.2 Telegram publishing safety):** Phase 9B.5.2 safe operator actions and
workspace-scoped audit history are merged in migration `023`. The frontend
operations page is merged via PR #35 at `/automation/operations`; PR #36 corrected
the deterministic PostgreSQL accounting-date regression test. The page uses
server-side pagination, workspace-scoped query keys, stable action idempotency
keys, explicit release/review confirmation, and safe handling of 401/403/404/409
and ambiguous network outcomes. Phase 9B.5.4 integrated validation and closeout
is merged via PR #37. Phase 9C.2 keeps unresolved Telegram ``started`` attempts
blocked after idempotency TTL expiry; the claim is serialized by the locked
QueueItem row. No operator-resolution API exists yet, so such attempts remain
blocked until a separately approved resolution workflow is provided. The
execution gate remains closed.

**2026-12-04 revision (Phase 10.2 worker/event health):** the workspace-scoped
Dashboard response now has an additive `health` section. It reports durable
worker-heartbeat freshness, explicitly unavailable scheduler health (the
existing heartbeat has no separate scheduler signal), and process-local event
consumer/broadcaster observations. Counters are not system-wide totals and
missing telemetry is not represented as healthy or as zero failures.

**Phase 10.3 Dashboard integration:** the existing Dashboard frontend consumes
the additive `automation.observability` and `health` fields without changing
the API contract. It presents latest-run status and bounded counts, authoritative
AI budget capacity, uncertain reservations, current operational alerts, and
worker/event health. `null` or unavailable metrics remain unavailable rather than
being shown as zero. Discovery counts may be unavailable, scheduler health is
unavailable when no direct signal exists, and process-local event counters reset
on restart. Unresolved Telegram attempts remain read-only and blocked because
there is no operator-resolution workflow; the Dashboard adds no retry, release,
activation, or provider actions.

**2026-12-01 revision (Phase 9B.5.1):** Documented the five read-only,
workspace-scoped automation operations endpoints, owner/admin authorization,
bounded deterministic pagination/filtering, and safe reservation/run
serialization. Unattended execution remains disabled.

**2026-11-24 revision (Phase 9B.4):** Documented migration `022`, durable AI
usage reservations, request/token budget admission, trusted-usage settlement,
and retention of uncertain reservations. `execution_available` remains false;
operator reservation APIs and audit history are not implemented. See آ§4.17.

**2026-11-21 revision (Phase 6B):** Added the authenticated, read-only
catalog-first automation discovery preview. It reuses the Recommendation
Engine, applies workspace publishing-history exclusions, and never creates
Queue items or invokes providers. See آ§4.13.

**Phase 7B revision:** Added an explicitly triggered, stateless automation
content-generation preview. It re-runs the saved discovery policy server-side,
processes at most two products sequentially, may incur AI provider charges, and
never creates Queue items or publishes. See آ§4.14.

**2026-09-06 revision (Product B removal):** The affiliate-network layer is gone. There are no `/affiliates`, `/campaigns`, `/conversions`, `/clicks`, or `/analytics` routes. Registration creates `user` (not `affiliate`). Product A catalog fields `affiliate_url` and `commission_rate` remain. Historical notes below that describe Product B APIs are superseded by this revision.

**2026-09-04 revision (Phase E Task 14):** Editable workspace settings (`GET/PATCH /workspace-settings`) and self-service `PATCH /auth/me`. Secrets stay env-only; responses expose connection booleans. See آ§4.11.

**2026-09-04 revision (Phase E Tasks 12â€“13):** Workspace-scoped analytics â€” `GET /analytics/overview` and `GET /analytics/campaigns/{campaign_id}/funnel`. Tenancy via Campaign FK chain; no `workspace_id` on clicks/conversions. See آ§4.10.

**2026-09-04 revision (Phase E Tasks 9â€“11 closeout):** Frontend workspace runtime (Task 9), Discovery image search UI (Task 10), and public click tracking (Task 11) documented with global vs workspace-scoped boundaries, migration `014_add_clicks`, live-verified click behavior, and conversion correlation. See آ§1.1, آ§4.9, آ§7.2.

**2026-08-04 revision:** Phase A.1 **frontend tasks are complete** â€” queue KPIs, `QueueHealthBadge`, and `QueueTable` now resolve failures from backend attempt data (`resolveQueueFailure`) with the client failure map only as a short-lived gap-filler until per-item enrichment resolves; `QueueDetailsDrawer` renders read-only publish attempt history from `GET /queues/{id}/attempts` and retries via the existing `POST /queues/{id}/publish`. Statuses below for آ§4.6 and آ§5 are updated accordingly. Also reflects three post-implementation bug fixes (scheduled publishing, queue item deletion, Telegram long-message publishing) â€” see [10-production-readiness.md](./10-production-readiness.md) آ§10.

**2026-08-08 revision (Phase B closeout):** Documented root operational endpoint `GET /worker/health` (Phase B Task 2). `/ready` semantics unchanged (database + Redis only).

**2026-08-13 revision (Phase D closeout):** Auth refresh tokens, route rate limits, and `POST /conversions` authorization. See آ§1 and آ§4.8. Design: [planning/phase-d-auth-security-design.md](./planning/phase-d-auth-security-design.md).

**2026-08-23 revision (Phase E Task 11):** Public `GET /clicks/{affiliate_campaign_id}` records a `Click` and 302-redirects to `AffiliateCampaign.tracking_link`. No JWT and no `X-Workspace-Id`. Server-generated `click_id` can be sent later as `POST /conversions.click_id`.

**2026-08-22 revision (Phase E Task 10):** Discovery UI now calls global `POST /products/search/image`. No `X-Workspace-Id`. Results reuse the existing discovery table/inspector.

**2026-08-19 revision (Phase E Task 6):** Queue, channel, dashboard, and `GET /queues/stream` HTTP APIs require `X-Workspace-Id`. Queue/channel rows store `workspace_id` (migration `012`, closed to NOT NULL in Task 8 / migration `013`). Product aggregates remain global. Frontend workspace header plumbing shipped in Task 9 (2026-09-04).

**2026-08-19 revision (Phase E Task 7):** Product remains a **global shared catalog** (no `workspace_id`). Affiliate remains a **global user-owned 1:1 profile** (no `workspace_id`). `POST /affiliates/join-campaign` now requires `X-Workspace-Id` and enrolls only into a campaign in that workspace.

**2026-08-19 revision (Phase E Task 8):** `Campaign.workspace_id`, `QueueItem.workspace_id`, and `TelegramChannel.workspace_id` are **NOT NULL** with `ON DELETE RESTRICT` (migration `013`). Upgrade **fails closed** if any of those columns are still NULL â€” no automatic backfill. `telegram_channel_id` remains **globally unique**.

**Backend source of truth:** FastAPI routers + Pydantic schemas  
**Default API base:** `http://localhost:8000/api/v1`  
**Frontend env:** `NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1`

OpenAPI: `/docs` آ· ReDoc: `/redoc` آ· Health: `GET /health` آ· Readiness: `GET /ready` آ· Worker health: `GET /worker/health`

> **Current Product A contract:** The implementation is a single-operator MVP. The current source baseline is PR #61 at `2827cadd556356872e91ccc4c8f5d6ad07b4a099` and Alembic source head is `027`. Phase 6B discovery, Phase 7B content preview, Phase 8B Queue preparation, Phase 8C.3 durable runs, Phase 9B.4 AI request/token accounting, Phase 9B.5 operations, Phase 9C.2 Telegram expiry protection, Phase 10 observability, Phase 11 validation, supervised deployment hardening, and Phase 12.1B/12.1C.2 frontend workflow handoff are implemented as described by their evidence. Phase 12.1C.2 uses explicit import before product-backed AI navigation; it does not auto-generate, queue, or publish. Unattended execution remains disabled: `WORKSPACE_ACTIVATION_IMPLEMENTED` is false and the runtime Redis latch is required. Scheduled claiming and bounded publishing remain DEVELOPMENT REQUIRED; see [PROJECT_STATUS.md](PROJECT_STATUS.md). Older Product B sections are historical notes, not available endpoints. Publish providers are `telegram` and `facebook`; Facebook Page credentials are managed server-side and never returned.

### Current provider-aware routes

| Area | Implemented routes | Contract notes |
| --- | --- | --- |
| Recommendations | `GET /products/recommendations` | Authenticated deterministic ranking over the global catalog; filters and `top_n` are request parameters. |
| Facebook Pages | `GET/POST /facebook/pages`, `POST /facebook/pages/{id}/validate`, `PATCH /facebook/pages/{id}`, `DELETE /facebook/pages/{id}` | Workspace-scoped; creation/replacement is owner/admin protected; only sanitized metadata is returned. |
| Queue | `GET/POST/PATCH/DELETE /queues*`, `GET /queues/{id}/attempts`, `POST /queues/{id}/publish` | Queue payloads include `provider`, `channel_id` for Telegram, or `facebook_page_id` for Facebook. `confirm_ambiguous=true` is explicit and never bypasses an active attempt. |
| Queue events | `GET /queues/stream` | Authenticated workspace-scoped SSE with polling fallback in the frontend. |
| Telegram setup | `GET/POST/PUT/DELETE /channels*`, `POST /channels/{id}/refresh-permissions` | Workspace-scoped channel management; refresh checks permissions and never publishes. |
| Workspace settings | `GET/PATCH /workspace-settings` | Workspace-scoped; `default_discovery_mode` supports `recommended`. |
| Automation configuration | `GET/PATCH /automation/config` | Workspace-scoped policy configuration; members read, owner/admin write; virtual disabled defaults; no discovery, AI, Queue, Celery, or provider side effects. |
| Automation discovery preview | `POST /automation/discovery/preview` | Workspace-scoped, authenticated, read-only catalog selection; bounded deterministic ranking; `preview_only: true`, `execution_available: false`; no Queue, Celery, or provider side effects. |
| Automation content preview | `POST /automation/content/preview` | Explicit cost acknowledgment; saved-policy revision; server-selected catalog products; maximum two sequential AI calls; stateless, human-review-required results; no Queue or publishing side effects. |

Affiliate CTA resolution is `button_url` first, then `Product.affiliate_url`; `Product.product_url` is never substituted. Missing affiliate URLs are represented as missing data and do not invent a marketing destination.

---

## 1. Authentication

### Login

`POST /auth/login` â€” `application/x-www-form-urlencoded`

| Field | Value |
| --- | --- |
| `username` | Email address |
| `password` | Password |

Response (additive `refresh_token`):

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "refresh_token": "<opaque-token>"
}
```

Protected requests: `Authorization: Bearer <access_token>` only. Refresh tokens must **not** be sent as Bearer.

Rate limit (policy): **10** requests / **5 minutes** per client IP (`request.client.host`). HTTP **429** + `Retry-After` when exceeded. Redis failure **fail-open**.

### Refresh

`POST /auth/refresh` â€” JSON

```json
{ "refresh_token": "<opaque-token>" }
```

Response: `{ "access_token", "token_type": "bearer", "refresh_token" }` (rotated pair).

- Refresh tokens expire per `refresh_token_expire_days` (default **7**).
- Each refresh token is single-use; successful refresh rotates.
- Reuse of a consumed/revoked token revokes the userâ€™s active refresh tokens.
- Rate limit (policy): **20** / **5 minutes** per client IP.

### Logout

`POST /auth/logout` â€” JSON `{ "refresh_token": "<opaque-token>" }` â†’ HTTP **204**. Idempotent revocation of the supplied refresh token.

### Frontend session behavior

- Access + refresh tokens stored in `sessionStorage`; middleware cookie remains presence-only.
- On **401** (excluding `/auth/login`, `/auth/refresh`, `/auth/logout`): one single-flight refresh, then retry the original request once; refresh failure clears session â†’ `/login`.
- **403** does not trigger refresh or auto-logout.
- Logout (`useLogout`): best-effort `POST /auth/logout`, then clears access + refresh tokens, active workspace id, middleware cookie, and TanStack Query cache â†’ redirect `/login`. Tenant-protected routes are unreachable afterward until the user signs in again.

### Workspace initialization (Phase E Task 9)

After login, the frontend resolves the active workspace from the authenticated user â€” not from client guesswork alone:

```text
Login â†’ POST /auth/login
  â†“
GET /auth/me
  â†“
default_workspace_id (when exactly one membership)
  â†“
sessionStorage key affiliate_active_workspace_id
  â†“
Axios interceptor attaches X-Workspace-Id on workspace-scoped paths only
```

`default_workspace_id` is returned when the caller has **exactly one** workspace membership; otherwise `null`. The client stores a usable UUID in `sessionStorage` when present (`frontend/src/lib/workspace.ts`, `frontend/src/services/session.ts`). Workspace-scoped API calls without a stored id fail client-side with `missing_workspace` before the network request is sent.

There is **no workspace selector UI** in this milestone. `NEXT_PUBLIC_WORKSPACE_ID` may seed development only; production flow relies on `/auth/me`.

### Register

`POST /auth/register` â€” public backend route, creates a `user` account. It is not exposed in the current frontend UI; the internal MVP uses the operator bootstrap/login flow.

### Current user

`GET /auth/me` â†’ `UserRead` (`id`, `email`, `full_name`, `role`, `is_active`, timestamps, additive `default_workspace_id`)

`default_workspace_id` is the caller's workspace UUID when they have **exactly one** membership; otherwise `null` (zero or multiple memberships). It does not invent a workspace for `ADMIN`. Tenant routes still require `X-Workspace-Id`.

---

## 2. Errors & Pagination

Errors: `{ "detail": "..." }` or validation array for `422`.

**Standard pagination** (`products`, `channels`, `queues`): `skip`, `limit` â†’ `{ items, total, skip, limit }`

**Discovery pagination**: `page`, `page_size` â†’ includes `total_pages`, `mode`, `sort`, `persisted_count`

---

## 3. Frontend Integration Pattern

```typescript
// services/api-client.ts â€” shared Axios instance
// features/*/api/*.api.ts â€” feature contracts
// features/*/hooks/*.ts â€” TanStack Query wrappers
```

Query keys must include all server filter params. Mutations invalidate minimal key prefixes.

---

## 4. API Integration Status Matrix

Status definitions:

| Status | Meaning |
| --- | --- |
| **Connected** | Frontend calls live backend route in production UI |
| **Partial** | Connected with UI gaps or client-side augmentation |
| **Backend only** | Route exists; no frontend consumer |
| **Client-side** | No backend route; local state / derived UI |
| **Pending backend** | UI stub or future capability waiting on API |

### 4.1 Authentication & account

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `POST /auth/login` | `auth.api.ts` | Connected | `LoginInput` â†’ `TokenResponse` (includes `refresh_token`) |
| `POST /auth/refresh` | `api-client.ts` | Connected | Rotates access + refresh; not called from UI hooks directly |
| `POST /auth/logout` | `useAuth.ts` | Connected | Best-effort revoke; local clear always |
| `GET /auth/me` | `auth.api.ts` | Connected | `User` â€” role gating for admin import/delete |
| `PATCH /auth/me` | `auth.api.ts` | Connected | Self-service `full_name` / `email` only. **No** `X-Workspace-Id`. `role` and `is_active` rejected (**422** extra forbid). |
| `POST /auth/register` | â€” | Backend only | Public registration not in UI |

### 4.2 Dashboard

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `GET /dashboard` | `dashboard.api.ts` | Connected | `DashboardOverview` â€” counts, activity, DB status, reporting window, publishing summary, and additive `health` indicators. **Requires** `X-Workspace-Id`. Queue, channel, publishing aggregates/activity, and response access are scoped to the authorized header workspace; **product** counts remain global (shared catalog). |
| `GET /ready` | `categories.api.ts` | Connected | `ReadinessResponse` â€” settings pages still use this for **database + redis** badges only |
| `GET /health` | â€” | Backend only | API process liveness (ops) |
| `GET /worker/health` | â€” | Backend only | Celery Beatâ†’worker pipeline heartbeat (ops; root path, not under `/api/v1`) |

`GET /dashboard` returns the backward-compatible overview fields plus:

- `reporting`: the validated workspace timezone, UTC start/end of the current local calendar day (the end is exclusive), and one request timestamp shared with `system_status.generated_at`.
- `publishing`: daily metrics (`published_today` and distinct queue items with a failed attempt today), unresolved latest ambiguous attempts, and current-state published/failed counts by `telegram` and `facebook`.
- `attention_items`: at most 10 deterministic, workspace-scoped failed or unresolved-ambiguous Queue items. Diagnostic messages are nullable and never contain raw provider payloads.
- `destination_readiness`: persisted Telegram channel posting-permission readiness and Facebook Page active/validated counts. Facebook validation does not imply verified publishing permission.
- `automation`: the explicit `not_configured` placeholder with a null `last_run_at`; a saved Phase 5B policy does not imply that automation is scheduled or running.

The daily metrics `published_today` and `failed_today` use the workspace-local reporting window and exclude its end boundary. Provider breakdowns are current Queue-state snapshots: they use the Queue item's persisted provider and current `published` or `failed` status, with no reporting-day filter and no publish-attempt requirement. Thus, a historical published item and a failed item with no attempts are included in the provider breakdown. `failed_today` remains an event-based distinct-item metric; a failed item may contribute to it even if a later attempt publishes it. An ambiguous item is counted only when its latest attempt remains ambiguous and the queue item is not published. Invalid or absent workspace timezones fall back to UTC.

The Phase 4.3 Dashboard UI consumes these fields directly. Attention items link to the existing Queue detail view without triggering retries, and Facebook readiness is labeled as Page validation only rather than verified publishing permission. The Phase 4.4 operational layout now shares the existing authenticated Queue SSE lifecycle between Dashboard and Queue; events invalidate authoritative REST queries and bounded polling is used only while the stream is unavailable.

### 4.3 Products catalog

Product is a **global shared catalog**. There is no `products.workspace_id`, `user_id`, `campaign_id`, or `affiliate_id`. AliExpress identity (`aliexpress_product_id`) is globally unique; discovery, import, and Celery persistence upsert into the same table. Reads do **not** require `X-Workspace-Id`. ADMIN mutations are global catalog writes, not workspace-scoped. Queue items may attach the same Product from any workspace (`product_id` is existence-only).

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| --- | --- | --- | --- |
| `GET /products` | `products.api.ts` | Connected | `ProductListParams` â†’ `ProductListResponse`; server pagination |
| `GET /products/{id}` | `products.api.ts` | Connected | `Product` â€” detail page + drawer context |
| `PATCH /products/{id}` | `products.api.ts` | Connected | Admin status updates from inventory |
| `DELETE /products/{id}` | `products.api.ts` | Connected | Admin bulk delete dialog |
| `POST /products` | â€” | Backend only | No create-product form in UI |
| Client search/sort/density | `useProductInventoryState` | Client-side | Operates on fetched page |
| Pipeline badges | `lib/inventory.ts` | Partial | Joins product list + `GET /queues` client-side |

### 4.4 Product discovery & import

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `GET /products/discover` | `discovery.api.ts` | Connected | General mode. Transient AliExpress HTTP failures are retried only inside `api_client._execute_with_retries`; API maps domain `AliExpressAPIError` â†’ **502** (existing contract; Phase C' did not change the surface) |
| `GET /products/discover/hot` | `discovery.api.ts` | Connected | Same client-owned retry boundary |
| `GET /products/discover/deals` | `discovery.api.ts` | Connected | |
| `GET /products/discover/trending` | `discovery.api.ts` | Connected | Same client-owned retry boundary |
| `GET /products/discover/category/{id}` | `discovery.api.ts` | Connected | Requires `category_id` |
| `GET /products/search` | â€” | Backend only | Keyword mode uses discover paths |
| `POST /products/search/image` | `discovery.api.ts` | Connected | DS image search; env-gated (`ALIEXPRESS_ENABLE_DS_IMAGE_SEARCH`). Global â€” no `X-Workspace-Id`. UI: `ImageSearchPanel` |
| `POST /products/import` | `discovery.api.ts` | Connected | Single import (admin) |
| `POST /products/import/batch` | `discovery.api.ts` | Connected | Bulk import from selection bar |
| `POST /products/import-url` | â€” | Backend only | URL import not in UI |
| `GET /aliexpress/categories` | `categories.api.ts` | Connected | Category picker |
| `POST /aliexpress/import` | â€” | Backend only | Duplicate of `/products/import` |
| Discovery session persistence | `discovery/lib/session.ts` | Client-side | Filters/UI prefs in `sessionStorage` |
| Score breakdown display | `lib/product-score.ts` | Partial | Uses server `score`; breakdown fallback if no `score_breakdown` |
| `persist=true` on discover | â€” | Pending backend UI | API supports; UI does not expose toggle |

### 4.5 AI content

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `POST /ai-content/generate` | `ai.api.ts` | Connected | Extended request: `content_type`, `tone`, `language`, `length`, `instruction_modifiers`. Provider-owned retries (OpenAI/Gemini via `app/ai/retry.py`, max **2** attempts) are transparent to the HTTP contract. Exhaustion / permanent failures still surface as existing `AIProviderError` â†’ **502** `detail` string. Malformed provider JSON shape does **not** retry. No Celery involvement. Phase C' added **no** new fields/endpoints |
| Variant session | `useContentSession` | Client-side | Variants, edits in `sessionStorage` â€” not persisted server-side |
| Content quality scores | `ai/lib/scores.ts` | Client-side | Heuristic scoring for UI badges |
| Prompt profiles / history API | â€” | Pending backend | No save/list endpoints |

**GenerateContentInput** (frontend) â†” **GenerateContentRequest** (Pydantic) â€” keep enums in sync via `features/ai/types/api.ts` and `app/schemas/ai_content.py`.

**Provider selection:** request `provider` (`openai` \| `gemini`) selects exactly one configured provider â€” no cross-provider fallback (Phase C' preserved).
### 4.6 Publishing queue

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `GET /queues` | `queue.api.ts` | Connected | Fetches up to 200 items for the `X-Workspace-Id` workspace. List items do **not** populate attempt summary fields (defaults: `last_attempt=null`, `failure_reason=null`, `retry_count=0`); `useQueueAttemptSummaryEnrichment` backfills non-published rows via `GET /queues/{id}` with bounded concurrency (5) |
| `GET /queues/{id}` | `queue.api.ts` | Connected | Returns `QueueRead` with attempt summary: `last_attempt`, `failure_reason`, `retry_count`. Used both for drawer detail and list enrichment |
| `GET /queues/{id}/attempts` | `queue.api.ts` (`getQueuePublishAttempts`) | Connected | `QueuePublishAttemptListResponse` â€” attempt history newest-first. Wired via `useQueuePublishAttempts`, rendered read-only in `QueueDetailsDrawer` while the drawer is open |
| `POST /queues` | `queue.api.ts` | Connected | Draft/queued creation from AI, products, discovery |
| `PATCH /queues/{id}` | `queue.api.ts` | Connected | Schedule, channel assign, content edit via drawer |
| `POST /queues/{id}/publish` | `queue.api.ts` | Connected | Single + bulk via `useQueuePublishingOperations`. Idempotency guard returns **409** when an unexpired `started`/`succeeded` attempt blocks the same content hash (no attempt row created on suppression); if the blocking attempt already `succeeded` but the queue row had not reached `published` (e.g. a batch rollback), the service heals the row to `published` server-side before returning 409. `QueueDetailsDrawer`'s primary action also serves as "Retry publish" (relabelled "ط¥ط¹ط§ط¯ط© ط§ظ„ظ…ط­ط§ظˆظ„ط©") â€” same endpoint, no new route |
| `DELETE /queues/{id}` | `queue.api.ts` | Connected | Bulk delete with confirmation; ORM cascade (`cascade="all, delete-orphan"` on `QueueItem.publish_attempts`) deletes attempt history â€” fixes a prior bug where deleting an item with attempts raised a `NOT NULL` violation instead of cascading |
| Publishing KPI "publishing" | `useQueuePublishingOperations` | Client-side | In-flight publish IDs (legitimately ephemeral) |
| Failed today KPI | `lib/operations.ts` (`resolveQueueFailure`, `getQueueOperationalStats`) | Connected | Backend-owned via `queue_publish_attempts` (`error_code`, including `dead_letter`); `resolveQueueFailure` prefers `item.last_attempt` / `item.failure_reason` and falls back to the client failure map only until enrichment for that row resolves |
| Real-time status stream | `queue` feature SSE client + `useQueueRealtimeInvalidation` | Connected (Phase A.2 + Task 9) | Authenticated `GET /api/v1/queues/stream` (SSE) **requires** JWT and `X-Workspace-Id`. Events: `queue.status_changed`, `queue.deleted`, `queue.attempt_*`. The subscriber callback delivers only events whose `workspace_id` matches the active workspace. Redis channel remains `queue-events`. Debounced TanStack Query invalidation (never cache patch). Adaptive polling fallback 5sâ†’30s when SSE unavailable. No `dashboard.stats_updated`. Frontend sends workspace header via fetch-based SSE client (`useQueueEventStream`). Unauthenticated or missing workspace â†’ **401** / client-side error (no stream). |

**Queue request contract:** `POST /queues` and `PATCH /queues/{id}` accept `provider: telegram | facebook`. Telegram destinations use `channel_id`; Facebook destinations use `facebook_page_id`. A Facebook Page must belong to the active workspace and be active/validated. `image_url`, `content`, `button_text`, and `button_url` are provider-neutral payload fields. For CTA safety, `button_url` wins, then `Product.affiliate_url`; `Product.product_url` is never substituted.

`POST /queues/{id}/publish` publishes only the already configured destination; selecting a destination or creating a queue item does not publish. `confirm_ambiguous=true` is accepted only for an existing ambiguous Facebook attempt after the backend's active-attempt guard permits it. It does not prove that Meta did not accept the original request.

Queue and channel HTTP routes require `Authorization: Bearer <access_token>` and `X-Workspace-Id`. Missing/invalid/unknown/non-member workspace â†’ **403**. Unauthenticated â†’ **401**. Cross-workspace queue or channel ids â†’ **404** (existence is not leaked). `workspace_id` is taken from the header, never from the JSON body. `Campaign.workspace_id`, `QueueItem.workspace_id`, and `TelegramChannel.workspace_id` are **NOT NULL** with `ON DELETE RESTRICT` (migration `013`; upgrade aborts if NULL tenant rows remain). Attaching or publishing a queue item to a channel in another workspace â†’ **404** (`Channel not found`). `GET /queues/{id}/attempts` authorizes the parent `QueueItem` in the active workspace first; attempts have no `workspace_id` column. `UserRole.ADMIN` may name any existing workspace without membership, still scoped to that header. Celery `process_publish_queue` / `publish_queue_item_task` remain workspace-agnostic.

#### Operational Dashboard realtime (Phase 4.4)

The authenticated dashboard layout owns one workspace-scoped Queue SSE connection, enabled only on `/dashboard` and `/queue`; Queue and Dashboard consume the same connection status and bounded fallback polling. SSE events are freshness signals only: known Queue events debounce invalidation of the workspace Queue, Dashboard, and attempt-history query families, while the backend REST responses remain authoritative. Deleted Queue detail cache is removed, and reconnect performs an authoritative refresh because events are not replayed. Queue, destination, and workspace-settings mutations also invalidate Dashboard when they can change its snapshot without an emitted event. The Dashboard revalidates at the server-provided `reporting.day_end_utc` boundary and on return from a hidden tab, using the workspace timezoneâ€™s UTC boundary rather than browser midnight or a fixed 24-hour interval. Queue list retrieval remains bounded at 200 items; a deep link uses `GET /queues/{id}` to resolve an accessible item outside the first page. No live or exactly-once delivery guarantee is implied.

#### Publish attempt schemas (Phase A.1 backend)

**`QueuePublishAttemptRead`** â€” attempt-scoped only; `status` is **not** a `QueueStatus` value:

| Field | Type | Notes |
| --- | --- | --- |
| `attempt_number` | `int` | Per-queue, one-based |
| `status` | `str` | `started` \| `succeeded` \| `failed` \| `ambiguous` |
| `provider` | `str` | `telegram` or `facebook` |
| `occurred_at` | `datetime` | Attempt start time |
| `error_code` | `str \| null` | Set on failure; terminal exhaustion uses `dead_letter` |
| `error_message` | `str \| null` | Human-readable detail |
| `provider_chat_id` | `str \| null` | Set on success |
| `provider_message_id` | `int \| null` | Set on Telegram success; Facebook uses the string `provider_message_ref` |

**`QueuePublishAttemptListResponse`:** `{ queue_id, items: QueuePublishAttemptRead[], total }`

**Long content handling (transparent to the API contract):** `TelegramPublisher` splits outbound text exceeding Telegram's limits (4096 chars per message, 1024 chars per photo caption) into sequential messages at paragraph/line/word boundaries, never truncating content. `provider_message_id` on the attempt always refers to the first outbound message (the photo, or the first text chunk); the inline button (if any) attaches only to the final chunk. No schema or endpoint changes â€” this only affects what is posted to Telegram for long queue items.

**`QueueRead` additive fields** (populated on `GET /queues/{id}` via `QueueService.get_read`):

| Field | Type | Notes |
| --- | --- | --- |
| `last_attempt` | `QueuePublishAttemptRead \| null` | Latest attempt row |
| `failure_reason` | `str \| null` | Latest attempt `error_message` when status is `failed` or `ambiguous` |
| `retry_count` | `int` | Latest `attempt_number` (0 when never attempted) |

### 4.7 Telegram channels and Facebook Pages

| Endpoint | Frontend module | Status | Types / notes |
| --- | --- | --- | --- |
| `GET /channels` | `channels.api.ts` | Connected | Paginated list |
| `POST /channels` | `channels.api.ts` | Connected | Register channel |
| `PUT /channels/{id}` | `channels.api.ts` | Connected | Active toggle + metadata |
| `DELETE /channels/{id}` | â€” | Backend only | Not exposed in Channels UI |

Channel routes require `X-Workspace-Id` with the same membership/ADMIN rules as queues. Create assigns `TelegramChannel.workspace_id` from the header. `workspace_id` is **NOT NULL** (`ON DELETE RESTRICT`, migration `013`). `telegram_channel_id` remains **globally unique**. Facebook Page routes use the same workspace boundary; a Page must be active and validated before it can be selected for publishing. Page access tokens are encrypted at rest and never returned.

### 4.8 Affiliates, campaigns, conversions

Affiliate is a **global user-owned 1:1 profile** (`affiliates.user_id` unique; `referral_code` globally unique). There is no `affiliates.workspace_id`. Workspace participation is `User â†’ WorkspaceMembership â†’ Workspace`. Profile routes stay Phase D owner-or-admin and do **not** require `X-Workspace-Id`. ADMIN profile mutation does not require a workspace header.

| Endpoint | Status | Notes |
| --- | --- | --- |
| `GET /affiliates/me`, `POST /affiliates`, `PATCH /affiliates/{id}`, `GET /affiliates` | Backend only | No MVP screens. User-owned profile (ADMIN list is global). No workspace header. |
| `POST /affiliates/join-campaign` | Backend only | **Requires** `Authorization: Bearer <access_token>` and `X-Workspace-Id`. Enrolls the caller's Affiliate into a campaign that belongs to the header workspace (`CampaignRepository.get_by_id_in_workspace`). Missing/invalid/unknown/non-member workspace â†’ **403**. Campaign in another workspace or unknown id â†’ **404** (`Campaign not found`). Inactive campaign â†’ **409**. Duplicate enrollment â†’ **409**. Tracking-link format unchanged. `UserRole.ADMIN` may name any existing workspace without membership, still scoped to that header (no all-workspaces bypass). Frontend attaches header via Task 9 interceptor when integrated. |
| `GET/POST/PATCH /campaigns/*` | Backend only | No MVP screens. **Requires** `Authorization: Bearer <access_token>` and `X-Workspace-Id`. Workspace members see/update only campaigns in the active workspace; missing/invalid/unknown/non-member workspace â†’ **403**. Cross-workspace campaign ids â†’ **404** (`Campaign not found`). `GET /campaigns/active` and `GET /campaigns/{id}` are no longer public. `POST /campaigns` remains admin/advertiser; `workspace_id` is taken from the header, not the body. `UserRole.ADMIN` may use any existing workspace without a membership row (global admin), still scoped to the header workspace. |
| `POST /conversions` | Backend only | **Requires** `Authorization: Bearer <access_token>` and `X-Workspace-Id`. Owner of `affiliate_id` or `ADMIN`. Non-owner **403**; anonymous **401**; missing/invalid/unknown/non-member workspace â†’ **403**. Campaign must belong to the active workspace (**404** if not). The affiliate's user must be a workspace member (**404** if not), which blocks cross-workspace affiliate/campaign pairing. Workspace is derived from `Campaign.workspace_id` (no `conversions.workspace_id` column). `external_order_id` remains **globally unique**. Rate limit (policy): **30** / **1 minute** per user id (when valid access Bearer present) else client IP. Amount remains client-supplied; commission and `PENDING` status unchanged (access control only â€” not amount fraud verification). |
| `GET/PATCH /conversions/*` | Backend only | `GET /conversions/me` lists the caller's conversions whose campaign is in the active workspace. `GET /conversions` and `PATCH /conversions/{id}` remain admin-only and are workspace-scoped via the campaign relationship. No conversion delete route. `UserRole.ADMIN` may name any existing workspace without membership (global admin), still scoped to that header. No MVP screens. |

### 4.9 Click tracking

Public redirect that records a durable `Click` and produces the optional `Conversion.click_id` attribution token. **No frontend.** A click does not necessarily result in a conversion â€” clicks are persisted independently.

**Data model** (`app/models/click.py`, migration `014_add_clicks.py` â€” revises `013`; migrations `010`â€“`013` unchanged):

```text
AffiliateCampaign
       â”‚
       â””â”€â”€ Click (affiliate_campaign_id FK, ON DELETE CASCADE)
             â”‚
             â””â”€â”€ click_id (unique, server-generated)
```

| Field | Notes |
| --- | --- |
| `id` | UUID primary key |
| `affiliate_campaign_id` | FK â†’ `affiliate_campaigns.id`, indexed |
| `click_id` | Unique `String(64)`; default `uuid4().hex` (32 chars); compatible with nullable `Conversion.click_id` |
| `created_at`, `updated_at` | Timestamps |

There is **no** `workspace_id` column on `clicks`. Campaign tenancy is transitive: `Click â†’ AffiliateCampaign â†’ Campaign.workspace_id`.

**Public endpoint**

| Item | Value |
| --- | --- |
| Method / path | `GET /clicks/{affiliate_campaign_id}` (mounted at `/api/v1/clicks/{affiliate_campaign_id}`) |
| Auth | **None.** JWT is not required. Missing/invalid Bearer does not change the outcome. |
| Workspace header | **`X-Workspace-Id` is NOT required** and does not change behavior if sent. |
| Path parameter | `affiliate_campaign_id` â€” UUID of the `AffiliateCampaign` row (the join-campaign enrollment). |
| Success | **302** `Location` = stored `AffiliateCampaign.tracking_link`. |
| Persistence | One `Click` row is committed **before** the redirect response is returned. Clients cannot supply a `click_id`. |
| Rate limit | Existing Phase D Redis fixed-window primitive (`limit_clicks` in `app/core/rate_limit.py`); identity = client IP. Policy: **30** / **60 seconds**. **429** + `Retry-After` when exceeded. Redis failure fail-open. |
| Errors | Unknown enrollment id â†’ **404**. Malformed UUID â†’ **422** (path validation). Missing/blank or unsafe `tracking_link` â†’ **422**. No `Click` row is created on error. |

**Processing order** (behavioral guarantee):

```text
Incoming GET
  â†’ resolve AffiliateCampaign by id
  â†’ validate tracking_link (http/https, host present, no userinfo, no control chars)
  â†’ generate server-side click_id
  â†’ persist Click + commit
  â†’ HTTP 302 redirect to stored tracking_link
```

**Redirect security:** The endpoint is not an open redirect. Destination comes only from persisted `AffiliateCampaign.tracking_link`. Blank links, non-http(s) schemes (e.g. `javascript:`), missing hosts, embedded credentials, and client-supplied redirect URLs are rejected. Verified live: blank and `javascript:` tracking links return **422** with no new click row.

**Conversion correlation:** `POST /conversions.click_id` remains **optional** â€” conversions may omit click attribution. Unknown/opaque values (legacy `"click123"`) are still accepted when no matching `Click` row exists. When the value matches a stored `Click`, it must belong to the same affiliate+campaign enrollment or the conversion is **422** (`click_id does not match this affiliate campaign`). Cross-enrollment correlation is rejected.

**OpenAPI gap (code follow-up):** Runtime responses include **302**, **404**, **422**, and **429**, but route metadata documents primarily **302**. Markdown here is authoritative for integrators until OpenAPI metadata is extended in application code.

**Verified (live runtime, Task 11):** valid click **302** + persistence; public access without auth/workspace header; arbitrary workspace header ignored; unsafe/blank tracking links **422** without insert; conversion correlation **201** / cross-enrollment **422**; rate limit **429** + `Retry-After`; migration **014** applies; no `workspace_id` on `clicks`.

### 4.10 Analytics

Read-only workspace metrics over persisted clicks and conversions. **Connected** (`features/analytics`). A click does not require a conversion; analytics count both independently, then correlate when `Conversion.click_id` matches a `Click` on the same enrollment.

**Tenancy:** No `clicks.workspace_id` or `conversions.workspace_id`. Scope is `Click â†’ AffiliateCampaign â†’ Campaign.workspace_id` and `Conversion â†’ Campaign.workspace_id` (same chain as conversion authorization). Cross-workspace campaign ids return **404** (`Campaign not found`) â€” existence is not leaked.

| Item | Value |
| --- | --- |
| Auth | `Authorization: Bearer` **and** `X-Workspace-Id` (same `HttpWorkspaceId` dependency as `/dashboard` / `/queues`). Missing JWT â†’ **401**. Missing/invalid/non-member workspace â†’ **403**. |
| Date range | Query `from` and `to` (ISO-8601). Default: last **30 days** ending now (UTC). Inclusive both ends. Inverted range or span **> 366 days** â†’ **422**. `by_day` is filled per calendar day in the window (cap **366** points). |
| Indexes | Migration `015_add_analytics_indexes` (revises `014`): composite `(affiliate_campaign_id, created_at)` on `clicks`; `(campaign_id, created_at, status)` on `conversions`. Additive indexes only. |

**`GET /analytics/overview`**

```json
{
  "from": "2026-08-05T12:00:00Z",
  "to": "2026-09-04T12:00:00Z",
  "total_clicks": 0,
  "total_conversions": 0,
  "conversion_rate": 0.0,
  "total_revenue": "0.00",
  "by_day": [{ "date": "2026-08-05", "clicks": 0, "conversions": 0 }]
}
```

`conversion_rate` is `total_conversions / total_clicks` rounded to 4 decimals, or **0** when `total_clicks` is 0 (no division by zero). `total_revenue` is the sum of `Conversion.amount` in the window (all conversion statuses). Product catalog metrics are **not** included.

**`GET /analytics/campaigns/{campaign_id}/funnel`**

Per-campaign clickâ†’conversion funnel for a campaign in the active workspace.

```json
{
  "campaign_id": "<uuid>",
  "campaign_name": "â€¦",
  "from": "â€¦",
  "to": "â€¦",
  "total_clicks": 0,
  "total_conversions": 0,
  "attributed_conversions": 0,
  "conversion_rate": 0.0,
  "total_revenue": "0.00",
  "by_day": [{ "date": "2026-08-05", "clicks": 0, "conversions": 0 }]
}
```

`attributed_conversions` counts conversions whose `click_id` matches a `Click` on an enrollment of that campaign. Unknown campaign or campaign in another workspace â†’ **404**.

**Frontend:** `/analytics` â€” `useAnalyticsOverview` / `useCampaignFunnel`; query keys include workspace id and `from`/`to`. Campaign selector uses existing `GET /campaigns/active`. Charts: `recharts`.

**Not in this slice:** payouts, Productâ†”Campaign redesign, funnel metrics beyond click/conversion counts.

---

### 4.11 Workspace settings

**Connected** (`features/settings`). One `workspace_settings` row per workspace (`workspace_id` UNIQUE, `ON DELETE CASCADE`). Upserted on first `PATCH`. Missing header â†’ **403**. Unknown workspace or non-member (non-admin) â†’ **404** (`Workspace settings not found`). `GET` is allowed for members; `PATCH` requires `User.role = admin` or membership `OWNER`.

**Secrets never appear in any response.** Connection flags are booleans derived from â€œis this env var setâ€‌ â€” not the value, not last-4 masking:

| Flag | Source |
| --- | --- |
| `connections.aliexpress` | `ALIEXPRESS_APP_KEY` **and** `ALIEXPRESS_APP_SECRET` set |
| `connections.telegram_bot` | `TELEGRAM_BOT_TOKEN` set |
| `connections.openai` | `OPENAI_API_KEY` set |
| `connections.gemini` | `GEMINI_API_KEY` set |
| `connections.image_search` | `ALIEXPRESS_ENABLE_DS_IMAGE_SEARCH` |

`JWT_SECRET_KEY` and other infra secrets are not readable or writable. `QueueStatus` / `ProductStatus` are not settings fields.

**`GET/PATCH /workspace-settings`** â€” Bearer + `X-Workspace-Id`.

`PATCH` body is an allow-list (`extra=forbid`); unknown keys including secret names â†’ **422**.

| Field | Section | Notes |
| --- | --- | --- |
| `timezone` | general, scheduling | IANA or `UTC` |
| `ui_language` | general | `ar` \| `en` |
| `aliexpress_target_currency` | AliExpress | 3-letter display pref |
| `aliexpress_ship_to_country` | AliExpress | 2-letter display pref |
| `aliexpress_target_language` | AliExpress | display pref |
| `default_ai_provider` | AI | `openai` \| `gemini` |
| `default_content_type` / `default_tone` / `default_content_language` / `default_content_length` | AI | existing content enums |
| `discovery_default_mode` | discovery | `general` \| `hot` \| `deals` \| `trending` \| `category` |
| `discovery_page_size` | discovery | 1â€“50 |
| `default_telegram_channel_id` | Telegram | UUID of a channel in this workspace, or null |

Response also includes `workspace_id`, `can_edit`, `connections`, timestamps (null until first PATCH).

Migration **`016_add_workspace_settings`** revises **`015`**. Additive table only.

**Profile (user-global):** `PATCH /auth/me` â€” no workspace header, matching `/affiliates*` (except join-campaign).

### 4.12 Automation configuration (Phase 5B)

`GET/PATCH /automation/config` uses Bearer authentication and `X-Workspace-Id`.
Members may read; workspace owners and global admins may write. The policy is a
single row per workspace in `automation_policies` (migration `020`). A missing
row is returned as a virtual disabled policy with revision `0`; GET never creates
that row.

The Phase 5C frontend route `/automation/settings` is an authenticated Arabic
RTL client of this contract. It uses workspace-scoped query keys and the same
workspace header, sends `expected_revision` on every PATCH, submits only changed
sections, preserves explicit nullable inheritance, and does not retry stale
revision writes automatically. A `409` keeps local edits visible until the
operator explicitly reloads the latest policy. Destination selection is one
active/eligible Telegram channel or validated Facebook Page; an unavailable
saved destination is shown with a warning and is never silently replaced.

PATCH is an allow-list with `extra=forbid`. An existing policy requires its
current `expected_revision`; a successful update increments the revision once,
and a stale revision returns **409**. The initial write accepts revision `0` or
omits it. Destination is a provider-specific object containing either a
workspace-owned Telegram `channel_id` or Facebook `page_id`; switching providers
clears the previous destination atomically. Explicit `destination: null` clears
both destinations.

The response exposes discovery filters, daily scheduling preferences, nullable AI
overrides, sanitized destination readiness, `configuration_ready`, and the
server-controlled `execution_available: false`. `enabled` records operator intent
only. Saving or updating the policy does not call AliExpress, AI, Telegram,
Facebook, Queue, Celery, or the scheduler. The Dashboard automation field remains
`not_configured` until a later execution phase.

Nullable AI overrides inherit the corresponding workspace settings. The policy
uses the workspace timezone, validates daily `HH:MM` preferences, and does not
precompute UTC execution times. Future execution must define DST handling and an
explicit activation gate separately.

### 4.13 Catalog-first automation discovery preview (Phase 6B)

`POST /automation/discovery/preview` uses Bearer authentication and
`X-Workspace-Id`. Authorized workspace members may preview the saved policy;
the endpoint does not accept policy overrides or an arbitrary workspace ID in
the request body. A missing saved policy returns **404** rather than inventing
virtual defaults.

The response is explicitly `preview_only: true` and
`execution_available: false`. It reads at most 1000 deterministically ordered
active catalog candidates (with a one-row truncation probe), applies the saved
Recommendation Engine filters and weights, and returns Top N selected product
IDs with recommendation scores. Products without a valid HTTP(S)
`affiliate_url` are excluded; `product_url` is never substituted.

For keyword searches, numeric filters and an optional PostgreSQL `ILIKE`
prefilter for ASCII tokens are applied before the bounded candidate slice.
The exact all-token, case-insensitive semantics remain authoritative in
Python using `casefold()` across title, description, category, and store name.
Because PostgreSQL `ILIKE` is not universally equivalent to Python Unicode
`casefold()`, non-ASCII searches use the deterministic bounded window without
claiming global catalog coverage. When truncation is reported, ranking is
limited to the inspected slice and is not a global Top N claim.

Candidates are also excluded when the same workspace has them queued or
scheduled, published within the rolling seven-day UTC window, or associated
with an unresolved ambiguous publishing attempt. The response reports the
policy revision, selection timestamp, ranking scope, truncation, bounded
inspection counts, exclusion counts, and readiness warnings. It does not write
policy, run, Queue, or attempt rows and does not call AliExpress, AI, Celery,
Telegram, or Facebook.

### 4.14 Safe automation content-generation preview (Phase 7B)

`POST /automation/content/preview` is an explicitly triggered authenticated
operation, not a read-only catalog request. It requires `X-Workspace-Id`, a
saved policy revision, an opaque idempotency key, and
`acknowledge_ai_cost: true`. OpenAI or Gemini calls may incur charges.

The service re-runs the Phase 6B selection server-side and never accepts
client-supplied product IDs, product metadata, provider overrides, prompts, or
affiliate URLs. It processes at most two selected products sequentially. Each
product is revalidated as active with a valid `Product.affiliate_url` immediately
before generation; `Product.product_url` is never used as a fallback.

Results are stateless and returned directly. They include per-product status,
validated content, canonical affiliate URL metadata, recommendation rank, safe
failure categories, and a human-review warning. Generated content containing
HTTP(S) URLs, credential-like strings, or clearly prohibited sensitive claims is
rejected. Provider errors are sanitized and no raw provider response body is
returned.

The endpoint does not create Queue items, schedule posts, publish to Telegram or
Facebook, invoke Celery, call AliExpress, persist generated content, or change
`execution_available`, which remains `false`. Redis provides short-lived
duplicate protection; it is not durable exactly-once generation or billing
protection. The client idempotency identity is scoped to the authenticated user,
workspace, and supplied key. Separately, the generation fingerprint covers the
authenticated user and workspace, effective policy revision and AI preferences,
the selected product limit, and the cost acknowledgement, but deliberately
excludes the client key. Thus the same key with different parameters conflicts,
while equivalent requests with different keys are suppressed during the same
protection window. The request deadline is 180 seconds and the Redis guard is
kept for 240 seconds; a provider call that may have started retains that bounded
guard after timeout, cancellation, or transport uncertainty. Deliberate retries
after the guard expires may incur new charges.

### 4.15 Explicit automation-to-scheduled-Queue preparation (Phase 8B)

`POST /automation/queue/prepare` is an authenticated, explicitly requested
workspace operation. Authorized workspace members may invoke it with the saved
policy revision, `max_products` from 1 to 2,
`acknowledge_ai_cost: true`, `confirm_scheduled_publishing: true`, and an
opaque idempotency key. The request does not accept product IDs, generated text,
provider overrides, destination IDs, or affiliate URLs from the client.

The service reuses Phase 6B discovery and Phase 7B generation, then revalidates
the current active product, workspace-owned ready destination, policy revision,
publishing history, and canonical `Product.affiliate_url` before each Queue
write. `Product.product_url` is never substituted. Successful results create
`SCHEDULED` items through the existing QueueService; no draft, parallel Queue,
automation run table, Celery automation task, direct provider call, or
publishing adapter is added. Queue writes are committed per product so one
failure does not erase an earlier successful item.

The saved workspace timezone and `posts_per_day` limit determine future UTC
slots. The limit is scoped to the workspace, provider, and selected destination.
During final Queue allocation, PostgreSQL takes a transaction-scoped advisory
lock for that scope, re-reads scheduled and published occupancy, allocates a
slot, and inserts the Queue row before the transaction commits. This prevents
concurrent automation requests in separate application processes from
committing conflicting reservations. SQLite development tests do not provide
this cross-process guarantee. Scheduled rows count by `scheduled_at`; published
rows count by authoritative `published_at`, even when both timestamps exist.
Delayed publication is therefore counted in the local day in which it actually
published. DST gaps are moved to the first valid wall clock minute and
ambiguous fall-back times choose the earlier occurrence. Invalid timezone, stale
policy, missing destination readiness, missing affiliate URL, duplicate/history
conflict, or no available slot fails closed with a typed per-product result. The
response always keeps `execution_available: false` and warns that due scheduled
items may later be published by the existing Queue scheduler. The short-lived
Redis guard reduces repeated preparation requests; it is not a durable
exactly-once claim. Manual Queue creation does not consume this automation
capacity lock or claim the same daily-limit policy, so a manual operator action
can still exceed the automation quota; this remains an explicit scope
limitation.

### 4.16 Disabled automation orchestration foundation (Phase 8C.3)

Migration `021` adds durable `automation_runs` and `automation_run_items`.
Exactly one logical run is allowed per `(workspace_id, policy_id, local_date)`;
the saved policy revision is recorded as a snapshot but is not part of the
uniqueness key. Product checkpoints preserve selected/generation/Queue states,
sanitized failures, and timestamps. Each successful product's generated text
and canonical affiliate URL are committed before the next provider call, so a
later failure can resume Queue creation without another AI call.

Celery Beat registers one global `dispatch_due_automations` task. The global
execution flag defaults off, emergency stop defaults on, and the workspace
activation and AI budget gates are not implemented in this phase. Therefore the
task returns before opening a database session and creates no run claims. It does
not invoke discovery, AI, Queue, Celery publishing, or provider APIs. The public
policy contract continues to return `execution_available: false`; `enabled`
remains saved operator intent only.

The internal orchestration boundary reuses Phase 6B discovery, Phase 7B content
generation, and Phase 8B Queue scheduling. It creates no alternate Queue or
publisher. A non-uncertain expired run can recover for at most five minutes
after lease expiry; an older incomplete run is marked missed instead of caught
up. Expired work with a durably started AI request becomes
`needs_operator_review`; uncertain generation is not automatically retried.
Operator run-history controls and live unattended validation remain future work.
AI budget enforcement is now provided by Phase 9B.4, while the execution gate
remains closed. The existing manual
`POST /automation/queue/prepare` path remains available and unchanged.

### 4.17 AI usage accounting (Phase 9B.4)

Migration `022` adds durable PostgreSQL AI usage reservations. Automation
admission checks workspace-local and global UTC daily request/token limits,
reserves a conservative supported-model token bound before provider submission,
and settles only when provider usage is trusted. OpenAI Chat Completions and
Gemini GenerateContent usage metadata are parsed, including applicable visible
and non-visible generation token categories. Unsupported model bounds or
missing/disabled budget configuration fail closed.

These are request/token limits, not monetary or USD spending limits. If provider
usage is incomplete or the outcome may be uncertain, the reservation remains
held as uncertain; it is not released, automatically retried, or automatically
reconciled. Phase 9B.5.1 now provides read-only operator run/reservation history
APIs. Workspace policy preferences do not authorize unattended execution.

### 4.18 AI usage operational reads (Phase 9B.5.1)

Phase 9B.5.1 adds read-only, workspace-scoped operational endpoints for global
administrators and active workspace owners:

- `GET /automation/runs` and `GET /automation/runs/{run_id}` expose bounded run
  history, safe counts, statuses, and paginated run-item checkpoints.
- `GET /automation/ai-reservations` and
  `GET /automation/ai-reservations/{reservation_id}` expose reservation state,
  provider/model identifiers, reserved tokens, and trusted usage metadata.
- `GET /automation/ai-budget/summary` reports the current workspace accounting
  day by reservation state. Remaining capacity is `null` when it cannot be
  calculated exactly.

List responses default to 25 records and cap pages at 100. Results are
deterministically ordered with a UUID tie-breaker. Date filters use inclusive
UTC-aware timestamps; invalid ranges are rejected. Resource lookups remain
workspace-scoped and use non-disclosing not-found responses.

The read APIs do not expose provider submission identifiers, lease ownership,
credentials, raw provider payloads, generated content, or raw provider errors.
They do not modify reservations or runs, invoke AI/Celery/Queue/publishing, or
change the closed automation execution gate. Reservation release, uncertain
review, and audit history are merged in PR #34; the operations UI is merged in
PR #35 at `/automation/operations`. Phase 9B.5.4 validation closeout is merged
via PR #37. Phase 9C.1 is an investigation only, not a new backend contract.

### 4.19 Safe operator actions and audit (Phase 9B.5.2, merged PR #34)

Phase 9B.5.2 adds owner/admin-only, workspace-scoped actions:

- `POST /automation/ai-reservations/{reservation_id}/release` releases a
  reservation only when the locked row is still `reserved` and has no submitted
  timestamp. Submitted, settled, uncertain, and already released reservations
  return a deterministic conflict; no replacement reservation is created.
- `POST /automation/ai-reservations/{reservation_id}/review` records bounded
  operator review metadata for an `uncertain` reservation without changing its
  accounting status, tokens, retry behavior, or provider state. Repeating the
  same review is idempotent; conflicting notes return `409`.
- `GET /automation/audit-events` returns bounded, deterministic,
  workspace-scoped successful operator-action history. The MVP audit table
  records successful actions only; rejected actions are not exposed as audit
  events.

Successful state changes and their audit records are committed in one database
transaction. Reservation-row locking makes release and submission conditional
transitions mutually exclusive; the internal provider checkpoint also verifies
the active run lease before marking a reservation submitted. These endpoints do
not call AI, Queue, Celery, or publishing providers. Audit behavior is
application-level append-only; database superusers are outside this guarantee.
Migration `023` adds the review and operator-audit tables. Composite
workspace/reservation foreign keys prevent either table from naming a
reservation owned by another workspace. Their `RESTRICT` relationships retain
review/audit history by blocking deletion of referenced workspaces, actors, or
reservations. The execution gate
remains closed. Downgrading from `023` removes newly recorded review and audit
rows; it does not alter the existing reservation records. Phase 9B.5.3 uses
these contracts without changing the backend. Phase 9B.5.4 does not introduce a
new migration, activation behavior, monetary budget, settlement action, or
automatic uncertain-provider retry.

### 4.20 Long affiliate URLs and Import First handoff (Phase 11.3E.4 and 12.1C.2)

Migration `024` changes `products.affiliate_url`, `queue_items.button_url`, and
`automation_run_items.affiliate_url_snapshot` from `VARCHAR(512)` to `TEXT`.
The downgrade refuses to proceed when an affected value exceeds 512 characters,
so it cannot silently truncate a provider URL. The source-of-truth URL flow is:

`Discovery â†’ Product â†’ AI product context â†’ Queue button_url â†’ Publisher`.

The Import First frontend handoff uses an explicit import for an unimported
discovery result, then navigates with the authoritative returned product ID.
Navigation alone does not import, generate, queue, or publish. A missing
affiliate URL remains missing; `product_url` is never substituted as a CTA.
Connected Phase 12.1C.2 browser evidence used mocked APIs and does not establish
live commission attribution or public-provider behavior.

---

## 5. View â†’ Contract Mapping

| View | Primary endpoints | Key response fields |
| --- | --- | --- |
| **Discovery grid** | `GET /products/discover*` | `items[].score`, `rating`, `sales`, `discount`, `commission_rate`, `gallery_images` |
| **Discovery inspector drawer** | Same + optional import | Score breakdown, shipping, affiliate URL |
| **Products inventory** | `GET /products`, `GET /queues` | `ProductRead`, pipeline via queue join |
| **Product details drawer** | `GET /products/{id}` (from list) | `image_url`, `gallery_images`, `score`, `affiliate_url` |
| **AI Studio** | `POST /ai-content/generate` | `content`, `provider`, `content_type`, `tone`, `language` |
| **Queue KPI cards** | `GET /queues` + enrichment `GET /queues/{id}` + client ops | Status counts; failed-today resolves from backend attempt data first, client map as short-lived fallback |
| **Queue table/drawer** | `GET /queues`, `GET /queues/{id}`, `GET /queues/{id}/attempts`, `PATCH`, `POST publish` | `content`, `scheduled_at`, `provider`, `channel_id` or `facebook_page_id`, `status`; attempt summary/history read from backend truth |
| **Schedule dialog** | `PATCH /queues/{id}` | `scheduled_at`, `provider`, and the provider-specific destination; mixed-provider bulk scheduling is guarded |
| **Channels / Pages** | `GET/POST/PUT /channels`, `GET/POST/PATCH/DELETE /facebook/pages` | Telegram permission status and active state; Facebook Page name, active/validated state, and `has_access_token` only |
| **Dashboard** | `GET /dashboard` | Product counts remain global (shared catalog); queue/channel aggregates and queue activity are workspace-scoped via `X-Workspace-Id` |
| **Automation settings / Queue preparation** | `GET/PATCH /automation/config`, `POST /automation/queue/prepare`, and frontend `/automation/settings` | Saved policy and destination readiness; explicit cost-confirmed preparation creates up to two scheduled Queue items; `execution_available` remains false |
| **Analytics** | `GET /analytics/overview`, `GET /analytics/campaigns/{id}/funnel` | Workspace-scoped click/conversion KPIs and `by_day`; funnel uses `GET /campaigns/active` for the selector |
| **Settings** | `GET/PATCH /workspace-settings`, `GET /ready` | Workspace prefs + connection booleans; `/ready` is db/redis only |
| **Profile** | `GET/PATCH /auth/me` | `full_name`, `email`; role/`is_active` read-only |

---

## 6. Enums (must match backend)

- **User role:** `admin`, `user`
- **Product status:** `draft`, `active`, `inactive`, `archived`
- **Queue status:** `draft`, `queued`, `scheduled`, `published`, `failed`
- **Publish attempt status** (attempt-scoped only): `started`, `succeeded`, `failed`, `ambiguous`
- **Queue provider:** `telegram`, `facebook`
- **Automation provider:** `telegram`, `facebook`
- **Automation frequency:** `daily`
- **Automation execution state:** `disabled`, `configured_not_ready`, `configured_ready_not_active`
- **AI provider:** `openai`, `gemini`
- **Content type:** `social`, `description`, `telegram`, `facebook`, `blog`, `email`
- **Tone:** `professional`, `friendly`, `luxury`, `technical`, `urgent`, `minimal`, `persuasive`, `funny`
- **Language:** `ar`, `en`, `fr`, `de`
- **Length:** `short`, `medium`, `long`
- **Discovery mode:** `general`, `hot`, `deals`, `trending`, `category`
- **Discovery sort:** `orders_desc`, `rating_desc`, `discount_desc`, `price_asc`, `price_desc`, `newest`, `commission_desc`

---

## 7. Security & Tenancy Notes

- JWT **access** token in `sessionStorage`; opaque **refresh** token also in `sessionStorage` (never as Bearer); middleware cookie is presence-only
- Non-development environments reject the repository default JWT secret and secrets shorter than 32 characters (`JWT_SECRET_MIN_LENGTH`)
- Refresh tokens: SHA-256 hashes in PostgreSQL `refresh_tokens` (migration `009`); rotate on refresh; single-use; reuse detection; logout revocation
- Rate limits: Redis fixed-window on login / refresh / conversions / public click redirect via route dependencies (not global middleware); fail-open on Redis errors; IP from `request.client.host` only (no `X-Forwarded-For` claim). Click policy: **30** / **60s** per IP â†’ **429** + `Retry-After`
- `GET /clicks/{affiliate_campaign_id}` is public (no JWT, **no `X-Workspace-Id`**). Redirect targets come only from stored `AffiliateCampaign.tracking_link` after http(s) validation.
- `POST /conversions` requires authentication + affiliate ownership (ADMIN bypass); request-body identity is not an authorization source
- Import/delete require admin role in UI; backend enforces on routes
- Queue, channel, dashboard, analytics, workspace settings, and `GET /queues/stream` require `X-Workspace-Id`. Isolation is per named workspace (ADMIN included). Product is a **global shared catalog** (no `workspace_id`; AliExpress upsert/uniqueness stay global). Affiliate is a **global user-owned 1:1 profile** (no `workspace_id`; unique `user_id` and `referral_code`). `POST /affiliates/join-campaign` requires `X-Workspace-Id` and is scoped to the named campaign workspace. `PATCH /auth/me` is user-global (no workspace header). Frontend attaches the header on workspace-scoped paths only (Task 9). Public click tracking, discovery, and image search remain global.

### 7.2 Phase E tenancy boundary (Tasks 9â€“14)

Not all `/api/v1` routes are workspace-scoped. The implemented split:

| Workspace-scoped (require `X-Workspace-Id` when called from the SPA) | Global (no workspace header) |
| --- | --- |
| `GET /dashboard` | `GET/POST/PATCH/DELETE /products*` (catalog) |
| `GET /analytics/overview`, `GET /analytics/campaigns/{id}/funnel` | `GET /products/discover*`, `POST /products/search/image` |
| `GET/POST/PATCH/DELETE /queues*` | `GET /clicks/{affiliate_campaign_id}` (public) |
| `GET/POST/PUT/DELETE /channels*` | Affiliate profile routes (`GET/POST/PATCH /affiliates*`) except join-campaign |
| `GET /queues/stream` (SSE) | Discovery reads, auth session routes |
| `GET/POST/PATCH /campaigns*` | |
| `POST /affiliates/join-campaign`, `POST/GET/PATCH /conversions*` | |
| `GET/PATCH /workspace-settings` | `GET/PATCH /auth/me` (profile; no workspace header) |

Development CORS defaults allow `http://localhost:3000` and `http://127.0.0.1:3000` (`settings.cors_origins`) so the SPA can send `Authorization` and `X-Workspace-Id` cross-origin during local development.
- `/ready` checks PostgreSQL + Redis only â€” not Celery worker liveness or provider credentials
- `/worker/health` is an **unauthenticated operational infrastructure** endpoint at the app root (sibling to `/health` and `/ready`). It is **not** part of the authenticated `/api/v1` application API surface. It reports Beatâ†’worker pipeline heartbeat freshness only â€” not task-failure metrics and not Flower status.

### 7.1 `GET /worker/health` (Phase B)

| Item | Value |
| --- | --- |
| Method / path | `GET /worker/health` |
| Auth | None |
| Success | HTTP **200** â€” `{ "status": "healthy", "last_heartbeat_at": "<ISO UTC>" }` |
| Pipeline stopped / stale | HTTP **503** â€” `{ "status": "degraded", "last_heartbeat_at": "<ISO UTC>" \| null }` |
| Cannot check Redis / invalid value | HTTP **503** â€” `{ "status": "unknown", "last_heartbeat_at": null }` |

Semantics: fresh Redis key `celery:health:heartbeat` (within `celery_heartbeat_ttl_seconds`, default 90s) â†’ `healthy`; missing or older than TTL â†’ `degraded`; Redis read failure or malformed timestamp â†’ `unknown`.

---

## 8. Axios Reference

```typescript
const body = new URLSearchParams({ username: email, password });
await apiClient.post("/auth/login", body, {
  headers: { "Content-Type": "application/x-www-form-urlencoded" },
});

useQuery({
  queryKey: ["products", { status, skip, limit }],
  queryFn: () => getProducts({ status, skip, limit }),
});
```

---

## 9. Related Documents

- [02-Frontend-Architecture.md](./02-Frontend-Architecture.md)
- [08-implementation-roadmap.md](./08-implementation-roadmap.md) â€” Phase roadmap (Phase E Tasks 9â€“14 complete; payouts remain open)
- [planning/phase-a2-realtime-operations-design.md](./planning/phase-a2-realtime-operations-design.md) â€” Phase A.2 SSE design + closeout
- [planning/phase-c-prime-retry-hardening-design.md](./planning/phase-c-prime-retry-hardening-design.md) â€” Phase C' retry ownership + closeout

