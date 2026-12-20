# Prompts for the Gemini Task example

Copy the examples to `$VPKIT_PROMPTS` as `texto_A.md` and `texto_B.md` (`chmod 600`), then write your own text. The files are sent exactly as written:
- Everything before the first `@GitHub MCP Server` is typed.
- `@GitHub` is typed and the connector is picked from Gemini's list (a pasted mention does not create the connector chip).
- The rest is pasted, line breaks included.

Text B is a short follow-up that makes Gemini upload its result if it has not. Keep your real prompts out of git.
