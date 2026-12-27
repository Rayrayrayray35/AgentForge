# AI Tools Reflection

## 1. Tools used and their contributions

| Tool category | Examples used in this project | Contribution |
|---|---|---|
| General LLM coding assistants | ChatGPT / Claude-style chat and coding assistants | Code scaffolding, test generation, documentation rewriting, alternative designs, review prompts |
| Agentic repository assistant | OpenClaw agent sessions | Branch review, diff analysis, test execution, GitHub issue/PR coordination, documentation generation |
| IDE / code completion | Editor autocomplete and inline suggestions | Boilerplate completion, repetitive React/TypeScript and Python edits |
| Local verification tools | pytest, TypeScript/Vite, browser smoke script, Ruff | Verify AI-generated changes and catch regressions |

AI was used for both **generation** and **review**: generating initial implementations and then comparing code against the SDD, UI preview and test evidence. It was not used as an unreviewed authority.

## 2. Strengths

- **Speed on boilerplate:** schemas, API route lists, CSS, test skeletons and docs were produced quickly.
- **Breadth of alternatives:** useful for comparing architecture options, naming, UI layouts and edge-case checklists.
- **Review support:** an agent could read a branch, run tests and spot mismatches such as an undocumented route or stale test result.
- **Documentation consistency:** tables, interface matrices and acceptance summaries could be generated from the repository and then corrected.
- **Fault discovery:** asking “what could bypass the approval gate?” and “where can sample size fail?” produced useful review questions.

## 3. Limitations observed

- **Plausible but incomplete:** generated implementations often passed the happy path while missing a boundary, e.g. public approval creation or L2 defaulting to auto-delivery.
- **Hallucinated confidence:** generated summaries sometimes described features as complete when the code only had a stub or config screen.
- **Documentation drift:** generated acceptance docs reflected an older commit (`531d457`) and became stale after later fixes.
- **Over-generalisation:** AI suggestions tended toward broader tool access or “flexible” architecture, which conflicted with the deliberately narrow product boundary.
- **UI/UX judgement:** AI could produce valid TypeScript and CSS but could not replace human visual review and browser testing.
- **Security review:** generated code needed independent checks for PII regexes, SSRF bypasses, secret handling and approval binding.

## 4. Critical assessment of output quality

- **Usefulness:** high for scaffolding, documentation drafts, test ideas and code search/review.
- **Reliability:** medium; outputs required tests and human review. The most serious defects found were exactly at invariants rather than syntax.
- **Quality:** good for well-scoped, testable modules; weak for cross-cutting security/acceptance reasoning unless the reviewer supplied explicit invariants.
- **Reproducibility:** generated text should always be pinned to a commit and re-verified; this project added commit baselines and refreshed evidence to address that.

## 5. Lessons for future use

1. Give the assistant explicit invariants and a test contract before asking for code.
2. Require small diffs and a regression test for each defect.
3. Run automated tests and a targeted review checklist after every AI-assisted change.
4. Never publish generated documentation without checking date, commit hash and current test count.
5. Use AI for alternatives and review prompts, but keep product scope, risk acceptance and final decisions with the human owners.
