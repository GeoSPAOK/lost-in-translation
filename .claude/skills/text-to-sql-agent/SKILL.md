---
name: text-to-sql-agent
description: Develops, tests and evaluates Text-to-SQL agents for English and Roman Urdu using Claude API, SQLite, self-correction and Reflexion memory. Use when implementing or modifying the research agent.
---

# Text-to-SQL Agent Skill

## Instructions

1. Read the database schema and understand the user's question.
2. Use Claude API to generate valid SQL.
3. Execute SQL through a read-only SQLite tool.
4. Support three experimental modes:
   - Single attempt.
   - Self-correction with a maximum of three attempts.
   - Self-correction with Reflexion memory.
5. Use execution feedback to repair failed queries.
6. Store reusable lessons from failures without leaking reference answers.
7. Evaluate execution accuracy against verified SQL results.
8. Log errors, attempts, token usage, latency and API costs.
9. Maintain identical model settings across experimental conditions.
10. Test each component before integration.

Never assume successful SQL execution means a correct answer. Never fabricate results.
