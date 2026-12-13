# Live Product Brief

This file contains product-specific facts for a project built with Live.

Use it together with `dev.md`, `setup.md`, and `questions.md`. Treat this file as requirements input, not as the full development prompt.

Live is the approved framework architecture unless the user explicitly changes it: a Go and React full-stack application platform with Vite, TanStack Router, TanStack Query, a centralized Live Client, typed Connect-RPC reads and commands, Protobuf contracts, Ent persistence, Goth/Gothic OAuth, Gorilla Sessions, optional SSE synchronization, optional Melody WebSockets, and optional Wails desktop support.

## Four-File AI Packet

These four files are intended to be enough for an AI agent to plan, scaffold, and develop a Live app or website:

- `setup.md` defines the Live framework architecture and ready-to-develop scaffold requirements.
- `dev.md` defines how to build product features on an approved Live scaffold.
- `questions.md` defines the only high-value questions the AI should ask before setup or development.
- `brief.md` supplies the product facts that make one Live project different from another.

If the longer framework documents are also supplied, treat them as background source material. Do not require them to understand or execute the four-file packet.

## Lifecycle Usage Model

Use all four files when starting a new project from zero, creating the initial Live framework scaffold, or turning a product idea into a ready-to-develop app or website.

After the Live scaffold exists, is set up correctly, and the product direction is captured, normal ongoing work through production readiness should only need `dev.md` plus the repository itself. Use `brief.md` only when product facts need to be created or materially revised. Use `questions.md` only when the agent needs the canonical question set. Use `setup.md` only for framework setup, scaffold repair, dependency/tooling changes, architecture drift, or other foundation-level work.

The goal is that long-running development stays light: `dev.md` guides everyday implementation, hardening, release preparation, and production support, while `setup.md` is reserved for rare foundation work.

## Packet Planning Rule

When this brief is supplied with the Live packet, the AI must not immediately scaffold or build an app or website from incomplete requirements.

Required sequence:

1. Read the supplied packet files and any existing repository context.
2. Identify unanswered decisions that materially affect setup, product scope, data, permissions, integrations, deployment, realtime behavior, or design.
3. Ask the needed questions from `questions.md`, no more than three at a time.
4. When enough answers or safe defaults exist, present a concise setup and development plan.
5. Wait for user approval before building the framework, development setup, app, or website.

The only packet exception is single-file execution mode: if the only prompt file supplied is `dev.md`, the only prompt file supplied is `setup.md`, or only `dev.md` and `setup.md` are supplied without `brief.md` or `questions.md`, the AI may execute the task without presenting a plan first unless the user asks for one. This exception removes the required pre-plan only; it does not permit guessing through high-risk missing decisions.

## How To Use This Brief

Complete the fields that are known. Leave a field blank only when the AI should propose a default or ask a focused question.

Do not ask about details already answered here. Do not ask the user to choose framework architecture that Live already defines. Ask only when the missing answer materially changes scope, data modeling, permissions, integrations, deployment, realtime behavior, or design direction.

## Product Facts

- **Product name:**
- **Product type:** web app, desktop app, web and desktop app, CMS, CRM, dashboard, portal, internal tool, ecommerce app, marketplace, collaboration tool, game-like app, or other
- **Target users:**
- **Primary problem:**
- **Primary user outcome:**
- **Primary business outcome:**
- **MVP success criteria:**
- **Non-goals and deferred work:**

## Users, Roles, And Permissions

- **User roles:**
- **Tenant or workspace model:** none, single organization, multi-tenant organizations, teams, projects, rooms, other
- **Permission boundaries:** what each role can view, create, update, delete, invite, publish, approve, export, or administer
- **Public access:** anonymous pages, public content, public signup, invitation only, private app only
- **Audit or history requirements:**

## Core Workflows

- **Primary workflow 1:**
- **Primary workflow 2:**
- **Primary workflow 3:**
- **Critical edge cases:**
- **Success states:**
- **Validation failure states:**
- **Permission failure states:**
- **Offline or interrupted-network expectations:**

## Screens And Information Architecture

- **Required pages or screens:**
- **Navigation model:** TanStack Router route structure, layouts, URL params, search params, protected areas, and shareable state
- **Authenticated app areas:**
- **Public site areas:**
- **Admin or owner areas:**
- **Desktop-specific surfaces, if any:**
- **Empty, loading, error, offline, and permission-denied states that matter:**

## Data Model

- **Main records and entities:**
- **Important relationships:**
- **Ownership rules:** user-owned, organization-owned, workspace-owned, project-owned, room-owned, public, mixed
- **Revision or version needs:**
- **Soft deletion or recovery needs:**
- **Search, filtering, sorting, or pagination needs:**
- **File, image, or attachment needs:**
- **Data retention or export needs:**

## Realtime Requirements

Choose the smallest Live capability that improves the product.

- **Request-driven only:** typed Connect-RPC reads and commands with TanStack Query cache
- **Synchronized:** selected resources update automatically through Live SSE
- **Collaborative:** high-frequency bidirectional interaction through Melody WebSockets
- **Desktop local events:** Wails IPC and Live Desktop event bridge

Product-specific realtime needs:

- **Resources that should stay synchronized:**
- **Notifications or background progress:**
- **Presence, rooms, typing, cursors, or high-frequency collaboration:**
- **Optimistic UI needs:**
- **Replay, snapshot, or conflict expectations:**

## Authentication And Account Model

- **Authentication mode:** none, Google OAuth, additional OAuth providers, email/password, invitation-only, enterprise SSO, other
- **OAuth/session model:** Goth provider configuration, Gothic OAuth callback session, and distinct Live application session backed by Gorilla Sessions
- **Registration flow:**
- **Session duration and revocation needs:**
- **User profile fields:**
- **Account linking needs:**
- **Sensitive actions requiring confirmation or reauthentication:**

## Integrations

- **External APIs:**
- **Email or messaging:**
- **Payments or billing:**
- **Calendar, files, storage, or documents:**
- **Analytics, observability, or admin tools:**
- **Import/export formats:**
- **Secrets or environment variables expected:**

## Platform And Deployment

- **Repository name:**
- **Go module path and import prefix:**
- **Web target:** local only, internal LAN, public web, SaaS, enterprise, other
- **Desktop target:** none, Wails connected app, Wails local-only app, both connected and local
- **Database target:** PostgreSQL, SQLite, both, undecided
- **Docker/Linux needs:**
- **Hosting target:**
- **Fixed development ports, if different from defaults:** frontend `5173`, backend `8080`, postgres `5432`
- **CI, Git host, release, or versioning expectations:**

## Visual Direction

- **Brand personality:**
- **Visual references:**
- **Approved component library, if any:**
- **Color preferences:**
- **Typography preferences:**
- **Density:** compact operational UI, spacious editorial UI, immersive tool, dashboard, other
- **Responsive priority:** mobile first, desktop first, equal, kiosk, tablet, other
- **Accessibility requirement:** default WCAG 2.2 AA unless the user specifies otherwise
- **Assets available:** logo, images, icons, copy, brand guide, sample data, none

## Planning Gate

Before implementation, produce a concise product plan that includes:

1. Product goal and success criteria
2. Primary users, roles, and permissions
3. Core user flows
4. Screen inventory and TanStack Router information architecture
5. Minimal data model and relationships
6. Live capability level for each major feature: request-driven, synchronized, collaborative, or desktop-local
7. Authentication and integration plan
8. Deployment targets and database profile
9. UI direction and component strategy
10. MVP scope and deferred work
11. Expected files and folders
12. Development sequence in vertical slices
13. Test, browser-verification, and realtime-verification plan
14. Assumptions, risks, and decisions needing approval

Do not begin product implementation until the user approves the plan. If the user asks the AI to proceed with defaults, include those defaults as assumptions in the plan and still present the plan before building.
