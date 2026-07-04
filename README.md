# trip-graph

## What is this?

A travel planning agent built with LangGraph. You describe a trip in plain English and it researches the destination, builds a day-by-day itinerary, self-checks it against your budget and pace, then asks for your feedback before finalising. Change your mind about a day? It revises only that day, leaving the rest untouched.

## Why I built this

Most agent demos are a single LLM call with a system prompt and a bit of luck.
That's fine for a chatbot, but it falls apart the moment you need something
that runs multiple steps, checks its own work, and knows when to stop and ask
a human before doing something dumb — like committing to a $2,000 trip plan
nobody asked for.

LangGraph is built for exactly that gap. Where LangChain gives you the
building blocks — model calls, tools, prompts — LangGraph gives you the
control flow: a graph where state is explicit, steps can run in parallel,
edges can loop back on themselves, and execution can pause mid-run and wait
for a person. That's closer to how real agent systems behave in production
than the "one prompt, one response" demos most tutorials stop at.

I wanted to actually build with that instead of just reading about it, so I
went through [KodeKloud's LangGraph course](https://learn.kodekloud.com/user/courses/langgraph)
and used it as the excuse to build something real: a travel itinerary agent
that researches a destination, drafts a plan, critiques its own draft against
your budget and pace, and revises just the parts you push back on — without
losing everything else you'd already agreed on.

It's open source in case any of it is useful to someone else working through the same course or building their own agent. The critic loop, the partial-revision logic, and the checkpoint setup are probably the most reusable pieces.

## Demo

![Trip Graph demo](assets/demo.gif)

**Example input:**
> 5 days in Tokyo, $2000 budget, love food, hate museums, medium pace

**Example output:** a day-by-day itinerary with real named places, cost subtotals, and a total — plus a review step where you can request changes to specific days.

## Quickstart

### Prerequisites

### Installation

```bash
git clone ...
cd trip-graph
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env   # add ANTHROPIC_API_KEY and TAVILY_API_KEY
```

### Run (Streamlit UI)

```bash
streamlit run streamlit_app.py
```

### Run (CLI)

```bash
python app.py "5 days in Tokyo, $2000 budget, love food, hate museums, medium pace"
```

## Debugging with LangSmith

trip-graph emits traces to [LangSmith](https://smith.langchain.com) automatically — no code changes needed beyond setting three env vars:

```bash
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=<your key from smith.langchain.com>
LANGCHAIN_PROJECT=trip-graph
```

Add these to your `.env` file (see `.env.example` for placeholders). A trace shows per-node wall-clock time, token counts, and full LLM input/output for every `intake`, `planner`, and `critic` call — plus the Tavily search spans nested under each research node.

## How it works

Your request goes through `intake` (parsed into structured constraints), then three research nodes run in parallel to search for attractions, food, and logistics. The `planner` waits for all three before building the itinerary. The `critic` checks it against your budget and pace, looping back to the planner if something is wrong. Once satisfied (or after three attempts), it hands off to `human_review` which pauses the graph and waits for you. Approve and it finalises; give feedback and only the affected days get replanned.

## Graph Architecture

```mermaid
flowchart TD
    START([START]) --> intake

    intake -->|"valid request"| attractions_research
    intake -->|"valid request"| food_research
    intake -->|"valid request"| logistics_research
    intake -->|"invalid input"| END([END])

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


## Stack

| | |
|---|---|
| Language | Python 3.12 |
| Agent framework | LangGraph |
| LLM | Anthropic Claude (Haiku for extraction + critique, Sonnet for planning) |
| Web search | Tavily |
| UI | Streamlit |
| Persistence | SQLite via `langgraph-checkpoint-sqlite` |
| Tests | pytest (all LLM/search calls mocked) |
