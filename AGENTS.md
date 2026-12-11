---
description: Core project rules for all AI assistants
---

**Critical rules in project:**
- **Never use hard-coded values.** Always use `config.py/config`
- **Never use os.path.** Use pathlib instead.
- **Never insert comments into the code.** Use docstrings instead.
- **The code must be fully modular**, which means using an object-oriented design. Use `./modules` for it.
- **Minimal code for solving problems.** The task is a single surgical fix, not a complete rewrite.
- **Minimum LOC.** The repository should contain the minimum possible number of lines of code.
- **Be brief.** Answer briefly and to the point.
- **Diagnose first, then fix.** Do not change working code for the sake of a hypothetical bug fix that has not been reproduced or confirmed. 
- Don't add `queue_draw()`, `queue_resize()`, `queue_allocate()`.

**Commit style:**
- feat: feature
- chore: routine
- fix: error fix
- doc: documentation
also perf, refactor, test, build, ci, style