# Data licensing policy

This is the project's internal policy for handling third-party educational
material. It is not legal advice, and following it does not by itself make
the project compliant with any law. Get legal review before a commercial
launch.

## Principles

1. **Public availability is not permission.** A freely viewable web page,
   PDF or dataset may still be copyrighted. Being able to download
   something does not give the right to copy, redistribute, sell, or train
   AI models on it.
2. **Unknown means no.** Rights default to `unknown`, which is treated as
   *not allowed* for every use beyond linking to the original.
3. **Each use is a separate right.** Viewing for reference, republishing in
   the app, commercial use and AI training are tracked separately
   (`commercial_use_status`, `redistribution_status`, `ai_training_status`).
4. **Evidence or it did not happen.** Approval requires written permission
   evidence: the licence text, a link to the terms, or a signed agreement.
5. **No automatic approval.** No script, importer or AI may approve a
   resource. Approval is a recorded human decision.

## What is allowed in Phase 1.1

- Recording metadata about sources and resources (title, URL, type,
  language, what we know about rights).
- Reading official pages to verify exam format facts, citing them with a
  retrieval date, and storing **facts** (section names, timings, counts),
  not copied text.
- Polite link checks that honour robots.txt.

## What is not allowed

- Scraping or bulk downloading from any source.
- Downloading past papers, question banks or coaching material.
- Bypassing logins, paywalls, CAPTCHAs, bot protection, rate limits or
  robots.txt, including by disguising the client.
- Copying official sample questions into the app.
- Using copyrighted material to train or fine-tune models.
- Presenting ExamPilot content as official exam material.

## Categories

| Category | Typical use permitted (subject to the specific terms) |
|---|---|
| Official reference (exam providers, universities) | Link and cite; extract facts. No copying of questions |
| Government publications | Check each site's terms; some are reusable, many are not |
| Open licences (CC BY, CC BY-SA, CC0, public domain) | Reuse per licence terms (attribution, share-alike). CC BY-NC is **not** usable in a commercial product |
| Research datasets | Often research-only or non-commercial: check before any product use or training |
| Commercial providers | Only with a written licence |
| Learner-provided (essays, recordings) | Only for that learner's own feedback, with consent; see [DATA_PRIVACY.md](DATA_PRIVACY.md) |
| Original content (human or AI-assisted) | Owned by the project; AI-assisted items need human review and must not reproduce source text |

## Workflow

1. **Discover**: add the source/resource with unknown rights.
2. **Review**: a reviewer reads the terms, records licence, rights flags
   and evidence, and moves the record to `approved`, `restricted` or
   `rejected` with notes.
3. **Acquire** (later phases): only approved sources with
   `acquisition_allowed = true`, within their rate limits, with checksums
   and an audit record per attempt.
4. **Publish**: only resources eligible for the public question bank
   (approved + redistribution and commercial use allowed).
5. **Re-review** when terms change or a complaint arrives; set
   `restricted` immediately and investigate.

## Takedown

On a credible rights complaint: restrict the resource at once (it
disappears from public endpoints), record the complaint in review notes,
and remove derived content until resolved.

## Partners

Sources flagged `is_potential_licensing_partner` are candidates for
outreach (e.g. universities' own sample papers). Partnerships require
written agreements before any content is used.
