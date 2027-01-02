# `SPEC.md`: contracts and rules

What goes in and out of each step, and what Apollo refuses to do.

## 1. Understanding

A sentence, in French or English, goes through `reflex.plan` first. It only answers when the whole sentence matches a rule; one extra word and the sentence goes to the model.

The model (`brain.understand`) is called with temperature 0 and a JSON schema built from [`app/tools.py`](app/tools.py):

```json
{"steps": [{"action": "stop_project", "target": "Atlas"}, {"action": "git_pull", "target": "Atlas"}]}
```

One to five steps. Each action accepts only its own fields.

Two fields are then overridden by code (`brain.check`), because a mistake there is expensive:

- `all`: several files are only touched if the sentence says so.
- `day`: only set if the sentence names one.

If the same action comes back on several projects and the sentence names none of them, the whole plan becomes `unknown`.

## 2. Tools

| Group | Actions |
| :--- | :--- |
| Projects | `run_project`, `stop_project`, `restart_project`, `git_pull`, `git_push`, `open_project` |
| Files | `open_file`, `open_folder`, `move`, `rename`, `trash`, `undo` |
| PC | `volume`, `brightness`, `media`, `wifi`, `bluetooth`, `lock`, `screenshot`, `open_app`, `close_app`, `start_session` |
| Services | `remind`, `reminders`, `calculate`, `search`, `open_site`, `take_note`, `help` |
| Read only | `info`, `repo_state`, `project_status`, `find_files`, `help`, `answer` |
| Other | `agent` (a real task for a coding agent), `unknown` |

`project_status` and `find_files` are only offered inside the loop.

## 3. Running a plan

- Steps run in order and stop at the first failure.
- `git_push`, `trash`, `lock`, `search`, `close_app` and `agent` are marked `addressed`: during a conversation, a sentence the model reads as one of these is ignored unless it was said to Apollo.
- Trashing two files or more asks first. "Yes" or « oui » is accepted for 30 seconds, and it trashes exactly the files that were listed.
- A push always goes through a window that shows the message before anything is sent. Files or text that look like secrets stop it.

## 4. The loop

Used when the request has a condition (`if`, `unless`, `otherwise`, `si`, `sinon`, `à moins que`…) and at least one step would change something, or when a file step fails with "not found".

1. First turn: read only (`project_status`, `repo_state`, `info`, `find_files`).
2. Later turns: read, or one step of the original plan, or `finish`.
3. The chosen step is matched back to the plan. A step that is not in it is not run.
4. It stops on `finish`, on a failure, on a repeated step, or after six turns.
5. A step that needs confirmation still asks.

After "not found", only the folder and the search words of that step may change. The destination may not.

## 5. Files

- Inside the home folder only, never through a hidden folder.
- Nothing is overwritten. If the name exists at the destination, nothing moves.
- Delete means the trash.
- At most 200 files in one request.
- The last move or rename can be undone.

## 6. Listening

| Delay | Effect |
| :--- | :--- |
| 0.4 s of silence | what was said so far is transcribed |
| 0.8 s | a short order matched by a rule is run |
| 1.8 s | another finished request is run, unless it is something being dictated |
| 5 s | time to say "cancel" or « annule » before a task is sent to the coding agent |
| 20 s | after an order, the next one does not need "Apollo" |

"Done" or « terminé » ends a request and closes the conversation. Because "done" is a common word, it only counts when it is a sentence of its own or in "I'm done". The wake word does nothing while the screen is locked.

## 7. What is kept

- Short memory: last project, last file, last request. Forgotten after ten minutes.
- History: one JSON line per request in `~/.local/share/apollo/historique.jsonl`, readable only by the user, halved when it passes 1 MB. Sentences not addressed to Apollo in a conversation are not written.
- Audio: a temporary file per transcription, deleted right after.

## 8. What the evals count

- **Exact plan**: same actions, same order, expected fields.
- **Exact result**: the actions performed in the simulated PC are exactly the expected ones.
- **Unrequested action**: something was changed that nobody asked for.

Reading something never counts against the result.
