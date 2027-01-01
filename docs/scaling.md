# Resource ceilings and scaling

Apollo is kept to what one laptop can run: a 4B model on an integrated GPU and speech recognition on the CPU. Here is what that limits and what I would try with more. None of it is built yet, and I don't know yet how much each step would gain.

## Where it stops today

- **Model.** Qwen3.5 4B. It handles a few chained steps but does not reason well over many of them.
- **Speed.** A planned request takes about 2 to 3 seconds, one that goes through the loop about 9.
- **Planning.** The loop can skip planned steps, not invent new ones.
- **Language and system.** French and English, Ubuntu, GNOME Shell 50.
- **Evals.** 90 sentences in French and English, 34 scenes in French only, all written as text.

## Next steps

- Write the loop scenes in English too.
- Record the sentences with a real voice and replay them after each change.
- Match a misheard project name to the closest real one.
- Run a dedicated wake word detector, to use less battery and wake up less by mistake.
- Transcribe while the person speaks instead of at each pause.
- Read terminal errors, wait for "server ready", say when a coding agent has finished.

## With a better GPU

I would first run the same evals on larger models and see what the loop still needs. A model that reasons better might plan new steps after reading a result, which would need tighter safety rules than the current ones. I have not tested any of this.

## Still to be measured

- Word error rate on project names and English words.
- False wake-ups per hour with a television or a conversation nearby.
- Battery cost of leaving the microphone open.
- Whether the results hold on a second machine.
