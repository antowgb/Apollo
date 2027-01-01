# Troubleshooting

Bugs met during development and what fixed them. Several of them have a test in `tests/`.

## "If Atlas isn't running, start it" started it anyway

The planner makes its steps in one call, before knowing anything about the PC, so the condition was simply dropped. Requests with a condition now go through `loop.py`, where the model has to read something before it can act.

## A stray noise pulled every project

The sentence « Ta poule » (a mishearing, not a request) produced `git_pull` on all four eval projects. A plan that repeats one action over several projects, none of them named, is now thrown away.

## "Open the electricity bill" opened a train ticket

The model often left out the `query` field, and Apollo then took the most recent file of the folder. `query` is now required in the response schema for `open_file`, `move` and `trash`, even if empty.

## The loop looked at the wrong thing

For "if Nova is running", it sometimes read the repository state, which says nothing about a server. The prompt now says which reading answers which kind of condition. One "if / otherwise" case in the evals still goes wrong.

## The loop dropped the day of a file

The frozen fields given to the model left out `day`, so "yesterday's PDFs" could have become all PDFs. Found while reading the code again, not by a test. The chosen step is now matched back to the original one, with all its fields.

## "Pull" was heard as "poule" or "pool"

In a French sentence, the recogniser took the English word for a French one. « T'as bien pull ? » ("did you pull?") was then answered from the wrong action. `reflex.heard` rewrites these spellings before anything else reads the sentence.

## Having to say "done" for everything

At first every longer request waited for the end word (« terminé »). It felt wrong, because that word should mean "stop listening". A finished request now runs after a silence, and only sentences being composed (a note, a task for the agent) wait.

## "Stop" could kill a coding agent

An agent working inside a project folder can listen on a port, so it looked like the project's server. Processes named like agents and editors are now skipped.

## Stopping a stopped project broke the chain

"Stop, pull, restart" failed at step one when nothing was running. Already stopped is now a success.

## Reminders after suspend

The GLib countdown does not advance while the laptop sleeps, so reminders came late. Apollo now wakes at least every 15 seconds and compares with the clock. "Tomorrow at 9" is read as a date, but "tomorrow's meeting" stays part of the text.

## The transcription engine could hang

The worker process sometimes stopped answering and the dictation waited forever. It is now killed after 60 seconds and restarted at the next request.

## The window froze for 90 seconds on shutdown

A "clean" exit could get stuck with the window on screen. `SIGTERM` now ends the process at once. A watchdog also restarts Apollo if the main loop is blocked for 20 seconds, and the Python stack goes to the journal after 4.

## A network failure stayed cached

The App Store Connect statistics are read once a day, and a failed request was kept like a good one. Failures are no longer cached. No test covers this one.
