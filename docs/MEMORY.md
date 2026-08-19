# Memory & Context (Phase 4.10)

**Package:** `packages/agent_runtime` only.

```text
AutonomousLoop → MemoryProvider → ContextBuilder → Brain → UAB
```

## Layers

| Layer | Role |
|-------|------|
| Working / conversation | Active messages |
| Task | Task-local notes |
| Durable findings | Survive compaction |
| Observations | Tool results (bounded in prompt) |

## Compaction

Deterministic truncation + drop oldest history when over limits. No mandatory LLM summarizer.

## Security

- Tool/memory content is untrusted; cannot authorize tools
- Optional redaction of tokens/passwords on write
- Task isolation by `task_id`

## Future

Vector/graph stores implement the same `MemoryProvider` surface without rewriting the loop.
