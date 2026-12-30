"""Score the two user-visible answers; distinguish final spoken text from a nonempty result."""
import re


def usable(answer):
    text=answer['answer'].strip()
    if not text or answer.get('error') or re.search(r'<\||<think>|</think>|^analysis\b',text,re.I):
        return False
    if 'two plus three' in answer['question'].lower():
        return bool(re.search(r'\b(five|5)\b',text,re.I))
    return bool(re.search(r'\b(stop|cancel|off|reset|zero|silence)\b',text,re.I) and
                re.search(r'\b(press|push|tap|turn|hit|switch|button)\w*\b',text,re.I))
