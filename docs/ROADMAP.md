# Roadmap

Phases are sequential; each ends with an independent review against its
exit criteria. Dates are not committed.

| Phase | Name | Main outcomes | Exit criteria |
|---|---|---|---|
| **1.1** | Project foundation | Monorepo, backend + DB + migrations, exam & resource registries, licensing workflow, AI abstraction, Flutter shell connected to the exam API, Docker, CI, docs | All checks green locally **and in CI**, including Flutter builds |
| **1.2** | Resource discovery (re-scoped 2026-12-10; toolchain verification folded in) | Metadata-only discovery from registered sources, classification, duplicate detection, rights workflow, admin API/CLI, scheduler (off by default), Flutter resource explorer; Flutter tests/builds and Docker verified in CI | CI green (done on `0500a88`, PR #2); nothing approved without verified rights. Still open: native Bangla review, manual device testing, accessibility pass |
| 1.3 | Content model | Tables and APIs for questions, passages, audio, answer keys; content import pipeline for **approved** sources only; reviewer tooling (CLI) | Licensed sample content flows end to end with audit trail |
| 1.4 | Practice engine (objective items) | Practice sessions, timing, auto-scoring for objective questions, results screen | Learner completes a timed practice set offline-tolerant |
| 1.5 | AI provider integration | First authorised provider behind the gateway, prices, quotas, kill switch, evaluation harness | Evaluation thresholds met; cost per request known |
| 1.6 | Writing feedback | Rubric-based essay feedback, clearly labelled estimates | Agreement with human raters measured on a held-out set |
| 1.7 | Speaking practice | Recording, speech-to-text, pronunciation feedback, consent and retention | Accuracy evaluated for Bangladeshi English accents |
| 1.8 | AI tutor | Guided explanations grounded in approved content; Banglish input | Safety and grounding evaluation passes |
| 1.9 | Accounts and security | Authentication, roles (learner, reviewer, admin), write endpoints, rate limits | Security review passes |
| 1.10 | Progress and analytics | History, weak-area detection, streaks (no fake numbers) | Correctness tests on real attempt data |
| 1.11 | Reviewer dashboard | Web UI for the review workflow and licence evidence | Reviewers can process the source backlog |
| 1.12 | University admission content | Verified formats and licensed/original practice for BRACU, NSU, AIUB, IUB, EWU, UIU | Each exam's format verified against an official source |
| 1.13 | Offline and low-bandwidth | Caching, downloadable practice packs, retry queues | Usable on 3G with intermittent connectivity |
| 1.14 | Localisation depth | Full Bangla content where licensed, Bangla number/date formats, Banglish search | Native-speaker review signed off |
| 1.15 | Accessibility | Screen-reader flows, dynamic type, contrast audit | WCAG-aligned audit with issues fixed |
| 1.16 | Observability and operations | Metrics, tracing, alerting, backup/restore drills | Restore drill passes; alerts tested |
| 1.17 | Performance and cost | Load tests, query tuning, AI cost controls | Targets met at expected launch load |
| 1.18 | Staging and deployment | Hosting chosen (with authorisation), staging environment, release pipeline | Repeatable deployment with rollback |
| 1.19 | Store readiness | App signing, store listings, privacy notice, legal review | Store submissions accepted |
| 1.20 | Pilot launch | Limited pilot with real learners, feedback loop | Pilot success metrics agreed and measured |

Phase 1.3 must not start until Phase 1.2 is accepted and PR #2 is merged with the owner's approval.

## Phase 1.2

Phase 1.2 (resource discovery) implemented; CI green on `0500a88` ([PR #2](https://github.com/AshAbiro/ExamPilot-AI/pull/2), not merged). Phase 1.3 bulk acquisition not started.
