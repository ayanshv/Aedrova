# Answer buttons for agent questions

Approved by the owner on 2026-11-29. Not committed (the owner commits on request).

## Intent
Whenever the agent asks the person to decide something, they can answer with a button, and can
always type their own answer instead.

## Goals
- Build reports that ask a question offer answers as buttons plus a text box.
- A yes/no confirmation becomes self-contained answers, for example "Yes, build that web app".
- If the model omits the format, a closing question still gets "Yes, go ahead" and a text box.
- Planning question cards always have a text box under each set of options.
- Choosing an answer continues the same work, with the question attached.

## Non-goals
- No second model call to write the buttons.
- No change to private Bud direct messages.

## Approaches
1. Ask the model to mark its choices, with a local fallback for a closing question (chosen).
2. A second model call that turns any reply into choices: adds delay and cost to every reply.
3. Local parsing only: guesses wrong on ordinary lists.

## How
- `agents/runtime.py` implementation instructions require the existing `AEDROVA_CHOICES` line
  when asking.
- `desktop/response_actions.response_parts` falls back for a closing question.
- `desktop/agent_components.PromptCard` adds an "Or type your own" box to choice fields.
- `desktop/window.send_agent_choice` quotes the question with the answer.

## Left to the builder
Wording, and what counts as a closing question (conservative: the reply's last paragraph asks
the person directly for a decision).
