# Project Overview

**Document Version:** 2.2
**Last Updated:** 2026-12-19

> **Current baseline:** This is a Product A single-operator MVP, not a SaaS marketplace. The current source baseline includes deterministic recommendations, workspace settings, Telegram publishing, Facebook Page connection, Facebook publishing through the existing Queue/Celery path, provider-aware frontend destination selection, bounded automation controls, monitoring, administrator alerts, and accepted H11 operational evidence. Source migration head is `029`; accepted production remains at revision `028`. Execution remains disabled. The approved 12-hour intensive pilot is not active. See [PROJECT_STATUS.md](PROJECT_STATUS.md) and [product-a-mvp-roadmap.md](./product-a-mvp-roadmap.md) for status.

---

## 1. Introduction

The **AI Affiliate Automation Platform** is a practical Product A assistant for affiliate product discovery, recommendation, AI content generation, queueing, scheduling, and publishing to configured Telegram channels and Facebook Pages.

The repository contains:

- A **layered async FastAPI backend** (PostgreSQL, Celery, Redis)
- A **Next.js 15 App Router frontend** with Arabic-first workspace UX
- Integration clients for **AliExpress**, **OpenAI**, **Gemini**, **Telegram**, and the **Meta Graph API**

Primary workflow:

```text
AliExpress Discovery â†’ Product Scoring / Recommendations â†’ Inventory Review
        â†“
AI Content Studio â†’ Provider-aware Publishing Queue â†’ Telegram / Facebook Dispatch
        â†“
Operational dashboard (queue / channel / product activity)
```

---

## 2. Vision & Problem

Affiliate marketers spend excessive time on repetitive research, copywriting, scheduling, and channel management. This platform reduces manual work by combining data-driven product scoring, AI-generated Arabic marketing copy, and automated publishing pipelines.

Long-term automation ideas remain roadmap-only. Public registration UI, self-service workspace creation, billing, subscriptions, OAuth, and additional affiliate networks are outside the current MVP scope.

---

## 3. Target Users

| User | Needs |
| --- | --- |
| **Primary â€” Affiliate operator** | Discover products, evaluate recommendations, generate content, publish to Telegram or Facebook |
| **Admin operators** | Import products, manage catalog lifecycle, configure channels |
| **Future â€” Teams & businesses** | Shared workspaces, roles, analytics, automation rules |

The current UI is login/bootstrap oriented. Public registration is not exposed in the frontend; admin accounts are provisioned operationally before catalog import is available.

---

## 4. System Architecture

```text
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ
â”‚  Next.js Frontend (workspaces: discovery, products, queue) â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”ک
                             â”‚ REST /api/v1 + JWT
                             â–¼
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ
â”‚  FastAPI API Layer (app/api/v1/*, app/auth/router.py)       â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”ک
                             â”‚
         â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ
         â–¼                   â–¼                   â–¼
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ
â”‚ Service Layer   â”‚  â”‚ Repositories â”‚  â”‚ Integration      â”‚
â”‚ app/services/*  â”‚  â”‚ app/repos/*  â”‚  â”‚ ai, telegram,    â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”ک  â””â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”ک  â”‚ aliexpress       â”‚
         â”‚                  â”‚          â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”ک
         â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”ک
                    â–¼
           â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”گ
           â”‚ PostgreSQL 16  â”‚
           â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”ک

        â”Œâ”€â”€â”€â”€ Celery Worker â”€â”€â”€â”€â”گ
        â”‚  Redis broker/beat    â”‚
        â”‚  Scheduled publishing â”‚
        â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”ک
```

### Backend layers

| Layer | Location | Responsibility |
| --- | --- | --- |
| API | `app/api/v1/` | Routes, Pydantic validation, auth guards |
| Services | `app/services/` | Business rules, orchestration |
| Repositories | `app/repositories/` | Database access only |
| Models | `app/models/`, `app/auth/` | SQLAlchemy 2.0 ORM |
| Schemas | `app/schemas/` | Pydantic v2 DTOs |
| Workers | `app/worker/` | Celery tasks (publish, discovery refresh) |
| Integrations | `app/ai/`, `app/telegram/`, `app/facebook/`, `app/aliexpress/` | External API clients |

### Request lifecycle

1. HTTP request â†’ FastAPI router
2. Dependencies inject DB session, `CurrentUser`, role guards
3. Service executes business logic
4. Repository persists/queries PostgreSQL
5. Pydantic response returned; session auto-commits on success

### Background processing

Celery Beat triggers `process_publish_queue` on a configurable interval (default 60s). Workers publish due **scheduled** and ready **queued** items through the provider-aware queue service, dispatching to the configured Telegram channel or validated Facebook Page. Ambiguous Facebook outcomes are not automatically retried.

---

## 5. Technology Stack

### Frontend

| Technology | Role |
| --- | --- |
| Next.js 15.5 / React 19 | App Router, client feature views |
| TypeScript | Type safety |
| Tailwind CSS 3.4 | Styling, density/layout tokens |
| TanStack Query 5 | Server state, caching |
| Axios | HTTP via shared `apiClient` |
| React Hook Form + Zod | Form validation |
| Lucide React | Icons |
| next-themes | Light/dark mode |

UI primitives live in `frontend/src/components/ui/primitives.tsx` (Button, Input, Select, Card, Badge, Skeleton, **Drawer**, **Popover**). shadcn/ui is not installed.

### Backend

Python 3.12 آ· FastAPI آ· PostgreSQL 16 آ· SQLAlchemy 2.0 async آ· Alembic آ· Celery آ· Redis آ· Docker

### External services

AliExpress Affiliate API (IOP SDK) آ· OpenAI آ· Gemini آ· Telegram Bot API آ· Meta Graph API

---

## 6. Core Workflows (Current)

### Discovery workspace (`/discovery`)

Browse AliExpress products by intent (hot, deals, trending, category, general), use hard filters and deterministic recommendations, sort, bulk-select, inspect in a slide-over drawer, import (admin), and hand off to AI Studio or queue. **Image search** (URL or uploaded file) calls global `POST /products/search/image` and renders through the same discovery results/inspector â€” no workspace header.

### Products inventory (`/products`)

Server-paginated catalog grid with density controls, column visibility, bulk selection, row-click **ProductDetailsDrawer**, admin delete, status updates, and queue/AI shortcuts.

### AI Content Studio (`/ai`)

Multi-variant content workspace with tone/type/language controls, local session persistence, performance scoring (client-side), and queue/distribution actions.

### Publishing queue (`/queue`)

KPI summary cards, filterable table, **QueueDetailsDrawer**, inline scheduling dialog, bulk publish/schedule/delete, channel routing indicators, and publish-failure tracking (client-side).

### Channels & settings

Telegram channel and Facebook Page management; workspace settings forms (`/workspace-settings`) plus `/ready` for database/Redis badges. Facebook Page access tokens are server-side encrypted and never returned to the UI.

---

## 7. MVP Scope & Boundaries

**In scope today:** Login (with workspace runtime for tenant routes), dashboard, discovery (including image search and recommendations), products inventory, AI studio, provider-aware queue operations, Telegram channels, Facebook Pages, editable workspace settings.

**Partial / roadmap:** Workspace selector UI, full discovery filter surface, server-side AI variant persistence.

**Phase E boundary (implemented vs open):**

| Global APIs | Workspace-scoped APIs |
| --- | --- |
| Products آ· Discovery آ· Image search | Dashboard آ· Queue آ· Channels آ· Queue SSE آ· Workspace settings |

---

## 8. Documentation Suite

| Doc | Topic |
| --- | --- |
| [01-project-overview.md](./01-project-overview.md) | This document |
| [02-Frontend-Architecture.md](./02-Frontend-Architecture.md) | Frontend structure & state |
| [03-design-system.md](./03-design-system.md) | Visual tokens & patterns |
| [04-component-library.md](./04-component-library.md) | Shared & feature components |
| [05-routing-and-navigation.md](./05-routing-and-navigation.md) | Routes & navigation |
| [06-api-integration.md](./06-api-integration.md) | API contracts & integration matrix |
| [07-development-guidelines.md](./07-development-guidelines.md) | Coding standards |
| [08-implementation-roadmap.md](./08-implementation-roadmap.md) | Feature checklist & phases |
| [09-cursor-prompts.md](./09-cursor-prompts.md) | AI-assisted development prompts |
| [10-production-readiness.md](./10-production-readiness.md) | Release & security runbook |

Legacy root documents `ARCHITECTURE.md` and `HANDOFF.md` were consolidated into this suite on 2026-07-29.

---

## 9. Success Criteria

A provisioned user can:

1. Discover and inspect products with AI score breakdowns
2. Import products (admin) and manage inventory from `/products`
3. Generate and refine Arabic marketing content in AI Studio
4. Create, schedule, and publish queue items to Telegram or Facebook
5. Monitor queue KPIs and inspect provider publish attempts

Scheduling and real-time status are implemented in the existing queue flow. Facebook live validation, controlled Telegram failure/retry verification, and future automation remain incremental goals documented in [product-a-mvp-roadmap.md](./product-a-mvp-roadmap.md); [08-implementation-roadmap.md](./08-implementation-roadmap.md) is historical and superseded.

