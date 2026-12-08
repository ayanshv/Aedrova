# Answer Buttons Implementation Plan

**Goal:** Every question the agent asks can be answered with a button or typed text.

**Spec:** `docs/superpowers/specs/2026-11-29-answer-buttons-design.md`

**Execution:** in this session, test first. The owner said "build it", so no separate plan
review. No commits (owner commits on request).

**Global constraints:** 2 to 5 options, each at most 240 characters, one line each; no second
model call; private Bud messages unchanged.

**Review focus:** rhetorical or offer endings ("Let me know if…") must not grow buttons;
questions inside code blocks must not; a typed answer must keep the question's context.

## Task 1: fallback and format (`desktop/response_actions.py`, `agents/runtime.py`)
- `response_parts(text) -> (body, options)`: a final paragraph that asks the person for a
  decision yields `("Yes, go ahead", "No, change something")`; `closing_question(text) -> str`
  returns that question or "".
- Implementation instructions require the `AEDROVA_CHOICES` line when asking.

## Task 2: planning card (`desktop/agent_components.PromptCard`)
- Each `single`/`multiple` field has an "Or type your own" box; typed text answers the field.

## Task 3: continue with context (`desktop/window.send_agent_choice`, conversation, stream)
- `send_agent_choice(author, text, free, question="")` sends
  `@author In answer to your question "…": text`.
