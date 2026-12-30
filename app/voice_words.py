"""Les mots qui finissent une demande, communs à la dictée et à la veille."""
import re

END = re.compile(r"[\s,.;:!?…-]*\b(?:(?:c['’]est|j['’]ai)\s+)?(?:termin(?:é|ée|er|ez|e)|j['’]ai\s+fini)[\s.!…]*$", re.I)
