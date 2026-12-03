from aedrova.desktop.agent_components import StepChecklist
from aedrova.desktop.agent_stream import AgentStream


def labels(checklist):
    return [(s["label"], s["state"]) for s in checklist.steps]


def test_chat_steps_are_replaced_and_follow_the_real_phases(qtbot):
    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    checklist.observe("Checking workspace access…")
    checklist.personalize(
        ["Reading the onboarding thread", "Comparing the three screens", "Writing the advice"]
    )
    assert labels(checklist) == [
        ("Reading the onboarding thread", "running"),
        ("Comparing the three screens", "pending"),
        ("Writing the advice", "pending"),
    ]
    checklist.observe("Reading shared messages…")
    assert checklist.current()["label"] == "Comparing the three screens"
    checklist.observe("Writing a response…")
    assert checklist.current()["label"] == "Writing the advice"
    checklist.finish()
    assert [s["state"] for s in checklist.steps] == ["done", "done", "done"]


def test_chat_steps_never_drop_skipped_personal_rows(qtbot):
    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    checklist.observe("Checking workspace access…")
    checklist.personalize(["Reading the thread", "Checking the numbers", "Writing the reply"])
    checklist.observe("Writing a response…")  # context was skipped for this request
    assert labels(checklist) == [
        ("Reading the thread", "done"),
        ("Checking the numbers", "done"),
        ("Writing the reply", "running"),
    ]


def test_build_keeps_safety_rows_and_names_the_work(qtbot):
    checklist = StepChecklist()
    qtbot.addWidget(checklist)
    checklist.observe("Preparing an independent build copy…")
    checklist.personalize(["Adding the keypad", "Wiring the arithmetic", "Styling the display"])
    assert [s["label"] for s in checklist.steps] == [
        "Preparing a safe copy of your project",
        "Reading the project and planning",
        "Adding the keypad",
        "Wiring the arithmetic",
        "Styling the display",
        "Running checks",
    ]
    checklist.observe("Plan ready")
    assert checklist.current()["label"] == "Adding the keypad"
    checklist.observe("Files changed: index.html")
    assert checklist.current()["label"] == "Adding the keypad"
    checklist.advance_work()
    assert checklist.current()["label"] == "Wiring the arithmetic"
    checklist.advance_work()
    checklist.advance_work()
    checklist.advance_work()  # never runs past the last work step on its own
    assert checklist.current()["label"] == "Styling the display"
    checklist.observe("Running: npm test")
    assert checklist.current()["label"] == "Running checks"
    assert all(s["state"] == "done" for s in checklist.steps[:5])


def test_feed_applies_steps_that_arrive_before_the_list(qtbot):
    feed = AgentStream()
    qtbot.addWidget(feed)
    feed.personalize(["Reading the request", "Writing the reply"], "chat")
    feed.set_status("Aedrova", "Checking workspace access…")
    assert [s["label"] for s in feed.status_row.checklist.steps] == [
        "Reading the request",
        "Writing the reply",
    ]
    feed.clear()
    feed.set_status("Aedrova", "Checking workspace access…")
    assert feed.status_row.checklist.steps[0]["label"] == "Checking workspace access"


def test_feed_update_moves_a_personal_build_on(qtbot):
    feed = AgentStream()
    qtbot.addWidget(feed)
    feed.set_status("Aedrova", "Preparing an independent build copy…")
    feed.personalize(["Adding the keypad", "Wiring the arithmetic"], "build")
    feed.set_status("Aedrova", "Plan ready")
    feed.add_narration("The keypad is in place; wiring the sums next.")
    assert feed.status_row.checklist.current()["label"] == "Wiring the arithmetic"


def fake_window(qtbot):
    from types import SimpleNamespace

    feed = AgentStream()
    qtbot.addWidget(feed)
    service = SimpleNamespace(realtime_credentials=lambda: ("u", "k", "token", "user"))
    return SimpleNamespace(
        workspace_id="w", agent_feed=feed, account_dialog=SimpleNamespace(service=service)
    )


def test_request_steps_reaches_the_task_list(qtbot, monkeypatch):
    from aedrova.desktop import step_plans

    monkeypatch.setattr(step_plans, "application_ai_origin", lambda: "https://aedrova.test")
    monkeypatch.setattr(
        step_plans.step_plan, "steps_for", lambda *a: ["Reading the thread", "Writing the reply"]
    )
    window = fake_window(qtbot)
    assert step_plans.request_steps(window, "Summarise the launch thread", "chat")
    qtbot.waitUntil(lambda: window.agent_feed.personal_steps is not None)
    assert window.agent_feed.personal_steps == (["Reading the thread", "Writing the reply"], "chat")


def test_request_steps_ignores_a_finished_request(qtbot, monkeypatch):
    from aedrova.desktop import step_plans

    monkeypatch.setattr(step_plans, "application_ai_origin", lambda: "https://aedrova.test")
    monkeypatch.setattr(step_plans.step_plan, "steps_for", lambda *a: ["One step", "Two step"])
    window = fake_window(qtbot)
    job = step_plans.request_steps(window, "x", "chat", current=lambda: False)
    qtbot.waitUntil(lambda: getattr(window, "step_plan_job", job) is job, timeout=500)
    qtbot.wait(200)
    assert window.agent_feed.personal_steps is None


def test_request_steps_needs_included_ai(qtbot, monkeypatch):
    from aedrova.desktop import step_plans

    monkeypatch.setattr(step_plans, "application_ai_origin", lambda: "")
    assert step_plans.request_steps(fake_window(qtbot), "x", "chat") is None
