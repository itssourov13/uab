# Project Packs & Engagement (Phase 7.3)

```text
Organization → Project
  ├── PolicyPack (mode, tools, risk — data for PolicyProfile)
  ├── ToolPack (enabled tool names / plugin ids)
  └── Engagement (assets, exclusions → ScopeConfig)
        ↓
     Task.config_snapshot (immutable at start)
        ↓
  Loop → PolicyEngine → Executor → Runner
```

**Visibility:** installed ∩ ToolPack ∩ policy-visible → Brain `tools[]`  
**Authorization:** still PolicyEngine only.  
**Running tasks** keep snapshot versions if project packs change later.
