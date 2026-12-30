# Apollo

Apollo turns the Ubuntu wallpaper into a dashboard that I can talk to. I say "Apollo, stop Atlas, pull and start it again" (in French) and it does it, with speech recognition and a small language model both running on my laptop.

Tests run without a microphone, a model or the network. Installing the packages and models needs network access. Transcription and planning then run locally.

![The Apollo desktop with sample data: projects on the left, a black hole and a search bar in the middle, agents and local servers on the right](docs/apollo.png)

*The wallpaper with made-up projects and figures, produced by [`docs/capture.sh`](docs/capture.sh). The interface is in French.*

## Why

I develop several projects on my own, with several AI agents working on them at the same time. A lot of my time went into going from one to the other: which project has something to push, which server is running, which discussion was about what. I wanted to multitask without losing the thread, so I put everything I need for a work session in one place, on the wallpaper, and made it something I can talk to.

## What it does

What I use it for:

- Starting a new agent discussion in one of my projects, or picking up an old one, by voice. This goes to Antigravity.
- Starting and stopping dev servers, one terminal per project.
- Git: seeing what needs committing, pushing or pulling, and doing it.
- The dashboard: projects and agent sessions (Claude, Codex, Antigravity) at a glance.

It also handles files, volume, brightness, Wi-Fi, timers, calculations and web search, and has optional panels for CI failures and App Store Connect numbers. A commit and push always goes through a confirmation window, and trashing several files asks first.

Apollo is recent. I am still building it more than I am relying on it, and it does less than I want.

The model on the machine is small (Qwen3.5 4B) and it never gets a shell. It can only answer with a JSON object built from a closed list of tools, and plain orders do not reach it at all.

## What was hard

- **Voice.** The recogniser is French and half of my vocabulary is English, so "pull" came out as « poule ». Knowing when a sentence is finished took several tries too.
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

| French | What happens |
| :--- | :--- |
| « Apollo » | Starts listening |
| « Baisse le son » | Volume down |
| « Arrête Atlas, récupère les commits et relance » | Stop, pull, start |
| « Si Nova ne tourne pas, lance-le » | Checks first |
| « Push Atlas » | Opens the commit window |
| « Déplace le dernier PDF dans Documents » | Moves it. « Remets en place » undoes it |
| « Merci » | Stops listening |

## Results

Measured on a Ryzen 7 7735U with no discrete GPU, on the test sets. Method and failures are in [`evals/README.md`](evals/README.md).

| Planning, 48 sentences | Exact plan | Unrequested action | Median time |
| :--- | ---: | ---: | ---: |
| Model alone | 94 % | 4 % | 2.8 s |
| Rules, then model | 96 % | 4 % | 2.3 s |

| Outcome in a simulated PC, 22 scenes | Exact result | Unrequested action | Median time |
| :--- | ---: | ---: | ---: |
| Plan run as is | 45 % | 41 % | 2.9 s |
| With the loop | 82 % | 14 % | 8.6 s |

The loop helps, and it is slow: it roughly triples the number of model calls. That is why it only runs when the request needs it. These sets are small and written as text, so they say nothing about how well speech is recognised.

## Known limits

- The loop still gets 4 scenes out of 22 wrong. One of them: asked to turn Bluetooth off below 30 % of battery, it did so at 31 %.
- A misheard project name ("Arbor" for "Harbor") is passed through by the model, and Apollo answers that it does not know the project.
- The loop only decides whether to run planned steps. It cannot work out new ones, so open-ended tasks go to a coding agent or are refused.
- It speaks French only, and it expects Ubuntu with GNOME Shell 50.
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
| `obsidian.vault_path` | Notes, if you use Obsidian |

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

The voice agent, the loop, both evals and the installer are in place. Still open: evals on recorded speech, a comparison between models, a dedicated wake word detector and a fresh install on a second machine. Code comments are in French. License: [MIT](LICENSE). Fonts: [SIL Open Font License](fonts/LICENCE.txt).
