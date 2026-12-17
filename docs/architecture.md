# Architecture

```
React (Vite, TS, Tailwind, React Flow, Monaco)  ──/api──▶  FastAPI
                                                            ├─ utils: archive (safe ZIP), diffing (GitPython + parser/applier), pyparse (AST)
                                                            ├─ engines: dependency → change_detector → impact → risk → test → ai → pipeline
                                                            └─ db: SQLAlchemy (SQLite local / PostgreSQL prod)
```

## Workspace per repository
`data/repos/<repo_id>/{base, head, changes.diff}`. `head` is `base` with the diff applied (or the uploaded changed ZIP).
Nothing in either tree is ever executed.

## Engines
1. **Dependency discovery** – edges point consumer → provider. Sources: HTTP calls (f-strings, `os.getenv` defaults and
   `${ENV}` markers are resolved), event publish/subscribe topics, SQL table ownership and usage, `service.yaml`
   (`depends_on`, `publishes`, `subscribes`).
2. **Change detection** – Python AST contract diff (routes, response models/dict returns, events, signatures, body hashes),
   OpenAPI diff, SQL `CREATE/ALTER`, config diff. Renames are inferred by value/type equality plus name similarity.
   Each change is classified BREAKING / POTENTIALLY_BREAKING / NON_BREAKING / INTERNAL.
3. **Impact analysis** – candidate consumers come from the *base* graph (who relied on the old contract); evidence is searched
   in the *head* source. Result per service: impact (SOURCE / DIRECT / INDIRECT / NONE) and confidence. Indirect impact is a
   BFS over reverse edges from impacted services.
4. **Risk** – five weighted factors (30 breaking, 20 dependents, 20 schema, 15 critical service, 15 missing tests);
   LOW 0–29, MEDIUM 30–59, HIGH 60+. Internal-only changes score 0.
5. **Tests & remediation** – unit/integration/contract/schema tests with P0–P2 priority, plus before/after snippets.
6. **AI explanation** – Gemini gets only structured findings; its output is validated against known service ids.
   A rule-based explanation is always generated as the fallback.

## Frontend
Eight routes (landing, dashboard, repository, analysis, dependencies, results, recommendations, history). The rain engine
(`src/lib/rain.ts`) is a canvas overlay: drops splash on any element tagged `data-rain-surface`, give it a small nudge,
form beads that run along the edge and fall off, and wet components drip onto those below. Storm mode adds lightning.
It respects `prefers-reduced-motion` and can be turned off.
