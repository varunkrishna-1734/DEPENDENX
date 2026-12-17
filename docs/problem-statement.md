# Problem statement
In a microservice system a small change in one service (a renamed response field, a changed event payload, a renamed
database column) can silently break services that depend on it. Teams discover this late – in staging or production –
because dependencies are implicit: spread across HTTP calls, event topics, shared tables and config.

**DependenX** answers four questions before merge: *What changed? Who depends on it? What may break? What should we test?*

Differentiators: evidence-backed impact (file, line and snippet for every claim), honest confidence levels
(CONFIRMED / POSSIBLE / UNLIKELY), and a transparent risk score where each factor is explained.
