---
name: docstring-audit
description: Check or autofix Python docstrings against docs/style/sphinx.txt
argument-hint: "[check|fix] <description of which files/directories should be scanned>"
---

Read `docs/style/sphinx.txt` as the authoritative docstring style guide.

Notice the scope of application in the module docstring at the beginning of `docs/style/sphinx.txt`.

Interpret the user's request in natural language:
- Mode: check (report findings, edit nothing) or fix (fix what is deterministic/safe,  then report what could not be fixed). Default to check-only if unclear.
- Scope: resolve the requested files, globs or directories(for example, "all python files under src/ and tests/ recursively").

Output format:
- Group findings by `file:line` and symbol(offending class, function, function parameter).
- In `fix` mode, separate **Auto-fixed** from **Needs manual attention** (with exact reasons).