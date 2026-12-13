# Live Questions

Use this file to ask only the questions needed to create or develop a Live project. Read `brief.md`, `setup.md`, `dev.md`, the repository when one exists, and any prior answers before asking.

The four AI files are self-contained. If no other Live documentation is available, ask from this file and proceed from `setup.md` and `dev.md`.

Ask no more than three questions at a time. Each question must make one decision easier. If a missing detail is low risk, make a labeled assumption and continue.

If the user asks for defaults or asks the AI to proceed, do not ask every setup question. Apply the defaults in `setup.md`, ask only for decisions that would be expensive or risky to change later, and record assumptions in the setup plan.

For a brand-new project, use this file with `brief.md`, `setup.md`, and `dev.md` so the AI can ask the right questions before planning and building. For normal ongoing development after the scaffold exists, prefer `dev.md` and repository context; return to this file only when the agent needs the canonical question set for missing product or setup decisions.

## Question And Plan Sequence

When `brief.md` or `questions.md` is supplied as part of the Live packet, use this sequence before building an app, website, framework scaffold, or development setup:

1. Read the supplied Live packet files.
2. Ask unresolved high-impact questions from this file, no more than three at a time.
3. Use defaults from `setup.md` for low-risk missing setup details.
4. Present a concise setup and development plan that lists assumptions.
5. Wait for user approval before executing the build or scaffold.

Single-file execution mode is the exception: if the only prompt file supplied is `dev.md`, the only prompt file supplied is `setup.md`, or only `dev.md` and `setup.md` are supplied without `brief.md` or `questions.md`, the AI does not have to present a plan before executing the requested task. This exception removes the required pre-plan only; the AI should still ask a blocking question when execution would otherwise require a risky guess.

## Product Intake Questions

Ask these when `brief.md` is incomplete and the answer affects product scope.

- What is the product name?
- Who are the primary users, and what job should they complete?
- What are the required MVP features?
- Which screens or workflows must exist on day one?
- Which URL structure, layouts, route params, and search params should TanStack Router represent?
- Which user roles exist, and what can each role do?
- Is the product single-tenant, organization-based, workspace-based, room-based, or public?
- Which data records must be stored, and how do they relate?
- Which records need revisions, audit history, recovery, or soft deletion?
- Which features should be realtime synchronized through Live SSE?
- Which features need high-frequency collaboration through Melody WebSockets?
- Should the product support web only, Wails desktop only, or both?
- Should desktop mode use a shared hosted backend, local SQLite, or both?
- What authentication flow is required, and which Goth/Gothic OAuth providers or Live application session rules are needed?
- Which external services must be integrated?
- What assets, copy, seed data, brand references, or design constraints are available?
- What are the deployment targets and fixed development ports?
- What must explicitly be out of scope for the MVP?

## Framework Setup Questions

Ask these when scaffolding a new repository and the answer is not already known.

- What should the repository folder be named?
- What should the Go module path and import prefix be?
- Should the scaffold include web only, web plus Wails desktop, or a desktop-ready profile that can be enabled later?
- Should the database profile include PostgreSQL, SQLite, or both?
- Which database should local development use by default?
- Which OAuth providers should be configured first?
- Should email/password authentication be included, or OAuth only?
- What Live application session duration, revocation, and Gorilla Sessions cookie policy should be scaffolded?
- Which UI component library and styling system should be installed?
- Should Docker and Linux production files be created now?
- Which Wails desktop operating systems should be targeted?
- Which Git host and CI provider should be prepared?
- Which license and initial semantic version should be used?
- Confirm the fixed ports: frontend `5173`, backend `8080`, postgres `5432`.

## Questions To Avoid

Do not ask the user to choose core Live architecture already established by the framework:

- Do not ask whether to use React, Vite, TanStack Router, TanStack Query, Go, Chi, Connect-RPC, Protobuf, Ent, Goth/Gothic, Gorilla Sessions, SSE, or Melody.
- Do not ask whether the backend or browser owns durable state. The backend is authoritative.
- Do not ask whether persistent server state should live in React local state. It should not.
- Do not ask whether leaf components should open their own realtime streams. The Live Client owns stream lifecycle.
- Do not ask whether WebSockets should replace typed reads and commands. They should not.
- Do not ask whether stream IDs authorize access. They do not.

## Good Question Pattern

Use this shape:

`Question? This affects [specific implementation decision].`

Examples:

- Should editors publish articles directly, or should admins approve them first? This affects the workflow, permissions, and audit events.
- Should deleted customer records be recoverable? This affects whether the Ent schema needs soft deletion and restore flows.
- Should project updates appear live to all workspace members? This determines whether that resource needs SSE scopes and revision tracking.
- Should search filters be shareable in the URL? This determines TanStack Router search-param ownership.
