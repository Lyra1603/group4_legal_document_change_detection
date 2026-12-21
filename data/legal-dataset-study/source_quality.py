"""Conservative source screening; ACCEPT is not a completeness certificate."""
from pathlib import Path
import sys
import re
import unicodedata
from difflib import SequenceMatcher
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import sha256_bytes

from backend.app.document_processing.html_content import parse_html_content, html_identity_text


def words(value):
    value=unicodedata.normalize('NFC',value).casefold()
    return re.findall(r'[^\W_]+',value,re.UNICODE)


def assess_source(content, row):
    result={'decision':'ACCEPT','rule':'NO_BLOCKING_SIGNAL','id':row.get('id',''),
            'html_sha256':sha256_bytes(content.encode('utf-8'))}
    try:
        _,body,_,_=parse_html_content(content)
    except ValueError as error:
        result.update(decision='REJECT',rule='NO_READABLE_BODY',evidence=str(error))
        return result
    text=html_identity_text(body)
    tokens=words(text)
    # A title-only record has almost no text outside metadata title. Preserve acts
    # with an operative clause, even if they are shorter than a typical title.
    substantive=bool(re.search(r'(?:Điều\s+\d+|QUYẾT\s+NGHỊ\s*:|QUYẾT\s+ĐỊNH\s*:|có\s+hiệu\s+lực|chịu\s+trách\s+nhiệm|nay\s+công\s+bố)',text,re.I))
    title=words(row.get('title',''))
    overlap=SequenceMatcher(None,title,tokens,autojunk=False).ratio() if title else 0
    result.update(characters=len(' '.join(tokens)),title_similarity=round(overlap,4),evidence=text.strip()[:500])
    if len(tokens)<=90 and not substantive and title and overlap>=.75:
        result.update(decision='REJECT',rule='TITLE_OR_SUMMARY_ONLY')
    elif len(tokens)<100 or '\ufffd' in text:
        result.update(decision='REVIEW',rule='SHORT_OR_DAMAGED_TEXT')
    return result
