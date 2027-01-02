# Apollo

Apollo turns the Ubuntu wallpaper into a dashboard that I can talk to. I say "Apollo, stop Atlas, pull and start it again", in French or in English, and it does it, with speech recognition and a small language model both running on my laptop.

Tests run without a microphone, a model or the network. Installing the packages and models needs network access. Transcription and planning then run locally.

![The Apollo desktop with sample data: projects on the left, a black hole and a search bar in the middle, agents and local servers on the right](docs/apollo.png)

*The wallpaper with made-up projects and figures, produced by [`docs/capture.sh`](docs/capture.sh).*

## Why

I develop several projects on my own, with several AI agents working on them at the same time. A lot of my time went into going from one to the other: which project has something to push, which server is running, which discussion was about what. I wanted to multitask without losing the thread, so I put everything I need for a work session in one place, on the wallpaper, and made it something I can talk to.

## What it does

What I use it for:

- Starting a new agent discussion in one of my projects, or picking up an old one, by voice. This goes to Antigravity.
- Starting and stopping dev servers, one terminal per project.
- Git: seeing what needs committing, pushing or pulling, and doing it.
- The dashboard: projects and agent sessions (Claude, Codex, Antigravity) at a glance.
- Writing down what I learn, with one shortcut. See [Notes](#notes).

It also handles files, volume, brightness, Wi-Fi, timers, calculations and web search, and has optional panels for CI failures and App Store Connect numbers. A commit and push always goes through a confirmation window, and trashing several files asks first.

Apollo is recent. I am still building it more than I am relying on it, and it does less than I want.

The model on the machine is small (Qwen3.5 4B) and it never gets a shell. It can only answer with a JSON object built from a closed list of tools, and plain orders do not reach it at all.

## Notes

I watch and read a lot, about astronomy, history, self-improvement, whatever comes up, and I forget most of it. Writing an idea down in my own words helps it stick, but only if it takes a few seconds and I don't have to decide where it goes.

So I press **Super+I** anywhere, write what I just learned from a video, a podcast or a book, in French or anything else, and press **Ctrl+Enter**. Apollo saves it, then the local model translates it into English, gives it a clear title and files it:

```text
Notes/
  Inbox/                 every note lands here first
  Knowledge/
    History/             Roman concrete gets stronger in seawater.md
    Astronomy/
    Personal Development/
```

- **The folders are the categories.** Create, rename or delete folders in `Knowledge/` to fit what you read about. On first use Apollo creates Astronomy, History, Personal Development, Science and Technology.
- **The model only picks folders that exist.** If none fits, the note stays in `Inbox/`, translated and titled. If Ollama is not running, it stays there exactly as written.
- **The translation replaces your text.** A small model can get a nuance wrong. Set `notes.language` to another language, or to `""` to keep your words as written.

Notes are plain Markdown files, so Obsidian is optional. They go to `notes.dir`, else to your Obsidian vault, else to `~/Documents/Notes`. Voice is not needed, but sorting needs Ollama with the model below. `cockpit note "an idea"` does the same from a terminal.

## What was hard

- **Voice.** I speak French with a lot of English words in it, so "pull" came out as « poule ». Knowing when a sentence is finished took several tries too.
- **Speed.** A small model on a laptop takes seconds to answer, which is long when you are waiting to do something else.
- **Trust.** An assistant that acts on the PC must not do things that were not asked for. That is what the rules, the closed list of tools and the evals are for.
- **Completeness.** There is always one more thing I would like to ask it that it cannot do yet.

## Pipeline

```text
microphone
  -> wake.py, voice.py   waits for "Apollo", cuts the sentence at the pauses
  -> voice_stt.py        Parakeet v3, on the CPU
  -> reflex.py           rules for short, unambiguous orders (no model)
  -> brain.py            Qwen3.5 4B in Ollama: one to five steps, forced JSON
  -> agent.py            runs the steps in order, asks before the risky ones
       loop.py           look, decide, act: only for conditions and lost files
  -> commands.py         does the thing
```

The loop exists because a plan made in one call cannot depend on what is true right now. Asked "if Atlas isn't running, start it", the one-shot planner just started it. In the loop the model first has to read something, then it can do a step from the original plan or stop. It cannot add a step that the plan did not contain. The exact rules are in [`SPEC.md`](SPEC.md).

## Things to say

| English | French | What happens |
| :--- | :--- | :--- |
| "Apollo" | « Apollo » | Starts listening |
| "Turn down the volume" | « Baisse le son » | Volume down |
| "Stop Atlas, pull the latest commits and restart it" | « Arrête Atlas, récupère les commits et relance » | Stop, pull, start |
| "If Nova isn't running, start it" | « Si Nova ne tourne pas, lance-le » | Checks first |
| "Push Atlas" | « Push Atlas » | Opens the commit window |
| "Move the last PDF to Documents" | « Déplace le dernier PDF dans Documents » | Moves it. "Put it back" or « Remets en place » undoes it |
| "Thank you" | « Merci » | Stops listening |

A request runs after a short silence, except something you are composing, such as a task for a coding agent. Say "done" or « terminé » to end it at once, and "cancel" or « annule » to drop it. Replies and the interface are in English.

## Results

Measured on a Ryzen 7 7735U with no discrete GPU, on the test sets. Method and failures are in [`evals/README.md`](evals/README.md). The planning sentences are written in both languages; the scenes are in French only.

| Planning, 48 sentences | Exact plan, French | Exact plan, English | Unrequested action (French / English) |
| :--- | ---: | ---: | ---: |
| Model alone | 92 % | 85 % | 4 % / 6 % |
| Rules, then model | 94 % | 90 % | 4 % / 6 % |

| Outcome in a simulated PC, 22 scenes (French) | Exact result | Unrequested action | Median time |
| :--- | ---: | ---: | ---: |
| Plan run as is | 55 % | 41 % | 3.1 s |
| With the loop | 77 % | 18 % | 6.8 s |

The loop helps, and it is slow: it roughly triples the number of model calls. That is why it only runs when the request needs it. These sets are small and written as text, so they say nothing about how well speech is recognised.

## Known limits

- The loop still gets 5 scenes out of 22 wrong. One of them: asked to turn Bluetooth off below 30 % of battery, it did so at 31 %.
- Close mishearings of a project name ("Arbor" for "Harbor") are matched when running the command, though the planner itself still passes them through as heard.
- The loop only decides whether to run planned steps. It cannot work out new ones, so open-ended tasks go to a coding agent or are refused.
- It understands French and English only, and it expects Ubuntu with GNOME Shell 50.
- Speech recognition and false wake-ups have not been measured.
- The Antigravity bridge uses that app's local server, which is not a documented API. An update can break it, and its terms are worth reading before using it. It is used when you explicitly ask for a discussion; letting the model hand it a task on its own is a separate setting, off by default.

## Resource ceilings and scaling

Apollo is sized for what my laptop can do: a 4B model on an integrated GPU, a few seconds per call, nothing paid. That decides most of the design, from the rules that skip the model to the loop that only runs when it has to. What I would do with more is in [`docs/scaling.md`](docs/scaling.md).

## Install

You need Ubuntu with GNOME Shell 50 and these packages:

```bash
sudo apt install git jq ripgrep iproute2 ptyxis wl-clipboard zenity python3-gi python3-numpy gir1.2-gtk-4.0 gir1.2-webkit-6.0 gir1.2-webkit2-4.1
```

```bash
git clone https://github.com/antowgb/Apollo.git && cd Apollo && ./install.sh
```

For voice, install [Ollama](https://ollama.com), pull the model, then add the speech recogniser (about 500 MB, needs [uv](https://docs.astral.sh/uv/)):

```bash
ollama pull qwen3.5:4b
```

```bash
./install.sh --voice
```

`./install.sh --check` says what is missing and `./uninstall.sh` removes what was added. Log out and back in once so GNOME loads the extension, then run `gnome-extensions enable apollo@weissgerber.dev`.

## Settings

They live in `~/.config/apollo/config.json`, created from [`config.example.json`](cockpit/config.example.json). Nothing personal is stored in the repository.

| Key | What it sets |
| :--- | :--- |
| `projects_dir`, `git.repos` | Where the projects are |
| `local`, `local_autodetect` | Dev servers started in one click. Expo and `npm run dev` projects are found on their own |
| `name` | The name in the greeting |
| `links`, `dock`, `session` | Shortcuts, bottom bar, apps opened by "start my day" |
| `delegate.antigravity` | Let the model hand coding tasks to Antigravity on its own |
| `obsidian.vault_path` | Your vault, if you use Obsidian |
| `notes.dir`, `notes.inbox`, `notes.folder` | Where [notes](#notes) are written and sorted |
| `notes.language`, `notes.starters` | Language of the notes, folders created on first use |

`APOLLO_MODEL` and `APOLLO_OLLAMA` pick another model or Ollama address.

## Privacy

Audio is transcribed on the machine and not kept. Requests are logged as text in `~/.local/share/apollo/historique.jsonl`, which can be deleted at any time. The network is used for Git, for the optional GitHub and App Store Connect panels, and for whatever you ask it to open.

## Develop

```bash
python3 -m unittest discover tests
```

## Repository layout

```text
app/               listening, understanding, acting, and the page in app/ui/
cockpit/           shell and Python scripts that read the PC, example settings
gnome-extension/   window list, wallpaper placement, the small status card
evals/             planning and outcome evals, raw results
tests/             offline tests
docs/              screenshot, scaling notes
SPEC.md            tools, plan format, loop and safety rules
TROUBLESHOOTING.md bugs met during development and their fixes
```

## Status

The voice agent, the loop, both evals, the notes and the installer are in place. Still open: evals on recorded speech, English versions of the loop scenes, a comparison between models, a dedicated wake word detector and a fresh install on a second machine. Code comments are in English. License: [MIT](LICENSE). Fonts: [SIL Open Font License](fonts/LICENCE.txt).
