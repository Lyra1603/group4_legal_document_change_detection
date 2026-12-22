"""Presentation equivalence only. Never rewrite sources or remove Vietnamese tones."""
import re
import unicodedata


def _tone_table():
    table = {}
    for first, second in [('o', 'a'), ('o', 'e'), ('u', 'y')]:
        for mark in '\u0300\u0301\u0303\u0309\u0323':
            for a in (first, first.upper()):
                for b in (second, second.upper()):
                    table[a + unicodedata.normalize('NFC', b + mark)] = (
                        unicodedata.normalize('NFC', a + mark) + b)
    return table


TONES = _tone_table()
OPEN_ENDING = re.compile('(?:' + '|'.join(TONES) + r')\b')
LIST_COLON = re.compile(r'(?<=[^\W\d_]):(?= \(i\) )')


def presentation(text):
    text = unicodedata.normalize('NFC', ' '.join(text.split()))
    text = OPEN_ENDING.sub(lambda m: TONES[m[0]], text)
    text = LIST_COLON.sub('', text)
    return re.sub(r'(?<=\w)[.;]$', '', text)
