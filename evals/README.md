# Evals

Two benchmarks that answer two different questions. Both call the real model, and neither touches the PC.

| Script | Question | Set |
| :--- | :--- | :--- |
| `plan_eval.py` | Is the sentence turned into the right steps? | 90 sentences (42 dev, 48 test), each in French and in English |
| `loop_eval.py` | In a simulated PC, was the right thing done and nothing else? | 34 scenes: 12 dev, 22 test, in French |

A scene is a sentence plus the state of a PC: running servers, battery, time, repositories, files. Doing nothing is the right answer when a condition is false. Each scene runs twice, without the loop and with it.

## Results

Qwen3.5 4B, temperature 0, Ryzen 7 7735U, Ollama on the integrated GPU. Raw files are in [`results/`](results).

| Test set | French, French prompts | French, English prompts | English, English prompts |
| :--- | ---: | ---: | ---: |
| Planning, model alone | 94 % | 92 % | 85 % |
| Planning, rules then model | 96 % | 94 % | 90 % |
| Scenes, without the loop | 45 % | 55 % | |
| Scenes, with the loop | 82 % | 77 % | |

The first column is the French-only version (`plan-test.json`, `loop-test.json`), the other two are the current one (`*-fr.json`, `*-en.json`).

The fixes were made from failures on the dev sets. The test set had already been read by then, so its numbers are only indicative.

## What still fails

- Misheard names ("Arbor", "Lumène") can go through unchanged.
- A threshold read wrong: Bluetooth turned off at 31 % when asked for below 30 %.
- Some conditions are still misjudged in the loop: a server stopped or started when the condition was false.
- In English, file requests are the weakest: "the quote", "the report file" are not always read as file names.

## Commands

A sample takes about a minute, the full sets a few minutes each.

```bash
python3 evals/plan_eval.py
```

```bash
python3 evals/plan_eval.py --split test --all --lang en
```

```bash
python3 evals/loop_eval.py --split test --all
```

`--model` picks another model already pulled in Ollama. Answers are cached in `runs/` with their original duration; `EVAL_FRESH=1` measures again.

To add a sentence, edit `make_plans.py` (French and English lists, same order) and run it. Scenes are in `loop_eval.py`. A test case that leads to a change belongs in dev afterwards.
