# 07 — Development process

> **Why this document exists.** Even a one-person project is easier to hand over, review and
> trust when it is run like a team project. This is the "how we work" handbook.

## 1. Git flow (GitHub Flow)
- `main` is always releasable and protected: no direct pushes, CI must be green.
- Every piece of work starts from an issue and a branch: `feat/12-persistence-timer`,
  `fix/27-camera-reconnect`, `docs/5-protocol-update`.
- A pull request links the issue (`Closes #12`). Merge with **rebase and merge** to keep the
  small, meaningful commits.

## 2. Commit messages (Conventional Commits)
```
<type>(<scope>): <imperative summary>

<body: why, not how>
```
Types: `feat`, `fix`, `test`, `refactor`, `docs`, `chore`, `ci`, `perf`.
Example: `feat(domain): add PersistenceTimer with frozen state on UNKNOWN`.

## 3. Versioning (SemVer)
`MAJOR.MINOR.PATCH`. A breaking protocol change is MAJOR. Every release gets a git tag and a
`CHANGELOG.md` entry (Keep a Changelog format).

## 4. Definition of Done
- [ ] Requirement IDs named in the issue / PR
- [ ] Tests written and passing (domain: test first)
- [ ] `ruff`, `mypy --strict` clean
- [ ] Docs updated (SRS, protocol, ADR, README) and schema regenerated if needed
- [ ] Devlog entry written

## 5. Pull-request self-review checklist
- [ ] Does the change do one thing?
- [ ] Do names say what things do?
- [ ] Did a vision/web/time import leak into `domain/`?
- [ ] Are failures handled? Is any exception swallowed silently?
- [ ] Is any image, Base64, embedding, token or key logged or written to disk? (**must not be**)
- [ ] Any magic number that belongs in the config?
- [ ] Do the tests check behaviour rather than implementation details?

## 6. Devlog
After each working session add `docs/devlog/YYYY-MM-DD.md`: what we did, decisions and why,
what was learned, open issues, next step. It doubles as the internship/project report source.

## 7. Working with Claude

### 7.1 Two workspaces, one memory
| Where | For |
|---|---|
| claude.ai chat | requirements, architecture, ADR discussions, emails to BİDB |
| VS Code + Claude Code | code, tests, git, running things |

The bridge between them is the repository: `CLAUDE.md` and `docs/`. Claude Code reads
`CLAUDE.md` in every session; every decision taken in chat lands in an ADR or a document.

### 7.2 Rules
- Permission mode **Manual**: every file change and command is approved and read.
- Larger tasks start in **plan mode**: plan first, approve, then implement.
- Domain code: test → code → refactor. After each step Claude explains *why*.
- Architectural changes need an ADR before code.

### 7.3 Session starters (copy and paste)

**New session:**
```
Read CLAUDE.md and docs/06-roadmap.md. We will work on issue #<n>: <title>
(requirements: <IDs>). Show me a plan first: files, tests, order. Do not change anything
before I approve. Explain every step with a short "Neden?".
```

**Bug:**
```
This fails: <output>. Steps: <steps>. First write a failing test that reproduces it,
then explain the root cause, then fix it.
```

**Learning:**
```
Explain <file/concept>: why we did it this way, what the alternative was, and how I would
explain it in a job interview.
```

**End of session:**
```
Close the session: update the devlog (what we did, decisions, what I learned, next step),
check the commits and write the PR description. Leave me a 3-line note for next time.
```

## 8. Weekly rhythm
Monday: pick the week's issues (GitHub Projects: Backlog → This week → In progress →
Review → Done). During the week: small PRs. Friday: milestone status and, if useful, a short
progress e-mail to BİDB.
