# Demo script (about 4 minutes)
1. **Landing (20s)** – "One renamed field can break three services." Let the rain land on the cards; switch to Storm.
2. **New analysis → Run scenario 1 (30s)** – sample e-commerce system, `payment_status` renamed to `status`.
3. **Changes tab (40s)** – Monaco side-by-side diff; 3 breaking changes detected (field, endpoint, event).
4. **Dependency graph (45s)** – red animated edges: Order and Notification break; User Service has no dependency. Click a node to see evidence.
5. **Impact & risk (40s)** – score 84 HIGH; walk through the five factors. Stress that weights are explainable, not magic.
6. **Recommendations (40s)** – P0 tests, before/after code, AI explanation (rule-based if no Gemini key).
7. **Contrast (30s)** – run scenario 2: score 0 LOW – no false alarm. Then scenario 4 to show indirect impact.
8. **History & report (15s)** – compare two runs, download the Markdown/HTML report.

Likely questions: *Does it run our code?* No – static parsing only. *Does the AI invent dependencies?* No – it only explains validated findings.
