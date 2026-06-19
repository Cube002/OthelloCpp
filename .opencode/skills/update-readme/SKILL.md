# Update README Skill

Updates `Doc/README.md` with the current project status after each implementation step.

## When to use

Use this skill when:
- A new step has been completed and verified
- The user asks to "update the readme" or "update project status"
- A new file has been added that should be documented in the file reference

## Procedure

### 1. Determine current step status

Read the prompt result files in `Doc/promt_results/`:
- `Doc/promt_results/step2.md` — step 2 done
- `Doc/promt_results/step3.md` — step 3 done
- `Doc/promt_results/step4.md` — step 4 done
- `Doc/promt_results/step5.md` — step 5 done (if exists)
- `Doc/promt_results/step6.md` — step 6 done (if exists)
- `Doc/promt_results/step7.md` — step 7 done (if exists)

The presence of a `stepN.md` file in that directory means step N is complete and verified.

### 2. Read the current README

Read `Doc/README.md` to find:
- The status table in the "Status at a glance" section
- The "Status at a glance" paragraph (e.g. "Steps 1–3 are complete...")
- The file reference entries (one `###` section per file)
- The "Maintenance" frozen-file list
- The "Verification strategy" acceptance-bar table
- The "Build & run" section
- The "Roadmap" section

### 3. Update the status paragraph

Change "Steps 1–N are complete" to "Steps 1–M are complete" where M is the latest completed step.

### 4. Update the status table

For each newly completed step, change:
- `State` column from `pending` to `done, frozen` (or `done` if not frozen)
- `Where` column to list the key file(s) produced by that step

Step mapping:
| Step | Files produced |
|------|---------------|
| 1 | `bitboard6.hpp` |
| 2 | `solver.hpp`, `solver_test.cpp` |
| 3 | `run_measure_first.sh` |
| 4 | `bindings.cpp`, `solver_backend.py`, `setup.py` |
| 5 | book builder (if implemented) |
| 6 | validation scripts (if implemented) |
| 7 | multicore/endgame files (if implemented) |

### 5. Add file reference entries

For each newly completed step, add `###` heading entries to the file reference section (between the existing entries and the `---` separator before "## Build & run"). Follow the existing template:

```
### `filename` — brief description (N lines, step N)

2–3 paragraph description:
- What the file does
- Key design decisions
- Public API / surface
```

Use existing entries as templates (see `bitboard6.hpp`, `solver.hpp`, `solver_backend.py`).

### 6. Update build & run section

If the new step adds a `run_*.sh` script, add a code-block example showing how to run it, placed immediately before the `run_measure_first.sh` example.

### 7. Update verification strategy table

If the new step adds new acceptance bars, add rows to the verification table. Each `run_*.sh` script documents its bars in a table at the end of its file entry.

### 8. Update maintenance section

Add any newly frozen files to the maintenance paragraph's frozen-file list.

### 9. Update roadmap

Rephrase completed steps from future tense ("Step N adds...") to past tense ("Step N is complete: ..."). Keep remaining steps in future tense.

## Relevant files

- `Doc/README.md` — the file to update
- `Doc/promt_results/` — step completion markers
- `Doc/othello_6x6_book_plan.md` — the canonical plan (for reference on step number → description mapping)
