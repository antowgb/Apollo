"""The words that end a request, shared by dictation and the wake listener."""
import re

# French: "terminé". English "done" is a common word, so alone it only counts as its own sentence ("…. Done.");
# "I'm done" counts anywhere at the end, unless it is part of "when I'm done".
END = re.compile(r"[\s,.;:!?…-]*\b(?:(?:c['’]est|j['’]ai)\s+)?(?:termin(?:é|ée|er|ez|e)|j['’]ai\s+fini)[\s.!…]*$"
                 r"|[\s,;:…-]*(?<!when )(?<!once )(?<!after )(?<!until )(?<!if )\b(?:i['’]?m|i\s+am)\s+(?:done|finished)[\s.!…]*$"
                 r"|(?:^|(?<=[.!?…,;]))\s*(?:okay?[\s,]+)?(?:all\s+)?done[\s.!…]*$", re.I)
