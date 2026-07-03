# trip-graph

## Graph Architecture

```mermaid
flowchart TD
    START([START]) --> intake

    intake --> attractions_research
    intake --> food_research
    intake --> logistics_research

    attractions_research --> planner
    food_research --> planner
    logistics_research --> planner

    planner --> critic

    critic -->|"complaints & loops left"| planner
    critic -->|"approved OR max loops hit"| human_review

    human_review -->|"approve"| finalize
    human_review -->|"day X needs changes"| planner

    finalize --> END([END])

    style attractions_research fill:#dbeafe
    style food_research fill:#dbeafe
    style logistics_research fill:#dbeafe
    style critic fill:#fef9c3
    style planner fill:#dcfce7
    style human_review fill:#fce7f3
```

**Nodes**
| Node | What it does |
|------|-------------|
| `intake` | LLM parses natural language → `TripConstraints` |
| `attractions_research` | Tavily search → attractions findings |
| `food_research` | Tavily search → food findings |
| `logistics_research` | Tavily search → transport/logistics findings |
| `planner` | Builds full or partial itinerary from research + feedback |
| `critic` | Checks budget, pace, dealbreakers — loops back or hands off |
| `human_review` | Pauses via `interrupt()` — waits for approval or feedback |
| `finalize` | Renders markdown with cost subtotals |

**Key patterns**
- Blue = parallel research fan-out (all three run simultaneously, planner waits for all)
- Yellow = conditional edge — `route_after_critic` picks `planner` or `human_review`
- Green = planner re-entered by critic loop (max 3×) or human feedback (unlimited)
- Pink = `interrupt()` pause point — graph freezes here, resumes on human input
