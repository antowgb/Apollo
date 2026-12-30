# Evals

Two benchmarks that answer two different questions. Both call the real model, and neither touches the PC.

| Script | Question | Set |
| :--- | :--- | :--- |
| `plan_eval.py` | Is the sentence turned into the right steps? | 90 sentences: 42 dev, 48 test |
| `loop_eval.py` | In a simulated PC, was the right thing done and nothing else? | 34 scenes: 12 dev, 22 test |

A scene is a sentence plus the state of a PC: running servers, battery, time, repositories, files. Doing nothing is the right answer when a condition is false. Each scene runs twice, without the loop and with it.

## Results

Qwen3.5 4B, temperature 0, Ryzen 7 7735U, Ollama on the integrated GPU. Raw files are in [`results/`](results).

| Test set | First measure | Now |
| :--- | ---: | ---: |
| Planning, model alone | 92 % | 94 % |
| Planning, rules then model | 94 % | 96 % |
| Scenes, without the loop | | 45 % |
| Scenes, with the loop | | 82 % |

The fixes were made from failures on the dev sets. The first test run had already been read by then, so the gain on test is only indicative.

## What still fails

- Misheard names ("Arbor", "Lumène") go through unchanged.
- A threshold read wrong: Bluetooth turned off at 31 % when asked for below 30 %.
- "Push if there are commits to send" acted when there were only commits to pull. The confirmation window still comes before any push.
- One "if it runs restart it, otherwise start the other" took the wrong branch.

## Commands

A sample takes about a minute, the full sets a few minutes each.

```bash
python3 evals/plan_eval.py
```

```bash
python3 evals/plan_eval.py --split test --all
```

```bash
python3 evals/loop_eval.py --split test --all
```

`--model` picks another model already pulled in Ollama. Answers are cached in `runs/` with their original duration; `EVAL_FRESH=1` measures again.

To add a sentence, edit `make_plans.py` and run it. Scenes are in `loop_eval.py`. A test case that leads to a change belongs in dev afterwards.
