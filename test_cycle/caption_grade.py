"""Conservative provisional caption triage. No dataset label or app decision as input."""
import re
UNCLEAR=re.compile(r'\b(?:possible|possibly|potential|may|might|could|uncertain|unclear|cannot (?:tell|determine))\b',re.I)
FALL=re.compile(r'\b(?:fell|fallen|fall(?:s|ing)?|collaps(?:e|ed|es|ing))\b',re.I)
MOTION=re.compile(r'\b(?:walk(?:s|ed|ing)?|bend(?:s|ing)?|pick(?:s|ed|ing)? up|squat(?:s|ting)?|push.?ups?|stretch(?:es|ing)?|read(?:s|ing)?|(?:sit|sits|sitting|seated|standing|stands) (?:upright|still|on|at)|lies on (?:a |the )?bed)\b',re.I)
def grade(captions):
    ordinary=False;ambiguous=False
    for caption in captions:
        for sentence in re.split(r'[.!?;\n]',caption):
            if FALL.search(sentence):
                if UNCLEAR.search(sentence):ambiguous=True;continue
                if re.search(r'\b(?:not|no|never|without|prevent|risk|avoid|signs of|evidence of)\b',sentence,re.I):continue
                return 'Fall'
            if UNCLEAR.search(sentence):ambiguous=True
            elif MOTION.search(sentence):ordinary=True
            elif re.search(r'\b(?:lying|lies|horizontal)\b',sentence,re.I):ambiguous=True
    if not captions:return 'No evidence'
    return 'Non-fall' if ordinary and not ambiguous else 'Uncertain'
