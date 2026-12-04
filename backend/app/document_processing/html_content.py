"""Shared offline HTML parsing for validation and DOCX conversion."""
import re
from lxml import etree, html

OMIT = frozenset(('head', 'script', 'style', 'noscript', 'template'))


def parse_html_content(content):
    if not isinstance(content, str) or not content.strip():
        raise ValueError('Nguồn HTML rỗng.')
    if '\x00' in content:
        raise ValueError('HTML có ký tự NUL; kiểm tra encoding/nguồn.')
    try:
        tree = html.document_fromstring(content, parser=html.HTMLParser(no_network=True, remove_comments=True))
    except (etree.ParserError, ValueError) as error:
        raise ValueError('HTML không đọc được hoặc rỗng.') from error
    body = tree.find('body')
    if body is None:
        raise ValueError('HTML không có phần thân văn bản.')
    # libxml may keep malformed trailing paragraphs as siblings of body.
    # Move them in document order; never pull head metadata into the content.
    if body.tail:
        body.text = (body.text or '') + body.tail if not len(body) else body.text
        if len(body):
            body[-1].tail = (body[-1].tail or '') + body.tail
        body.tail = None
    for sibling in list(body.itersiblings()):
        body.append(sibling)
    omitted = 0
    for element in list(body.iterdescendants()):
        tag = element.tag.lower() if isinstance(element.tag, str) else ''
        if tag in OMIT and element.getparent() is not None:
            element.drop_tree()
            omitted += 1
    text = ''.join(body.itertext())
    visible = re.sub(r'[\s\u200b\ufeff]+', '', text)
    if not visible:
        raise ValueError('HTML không có chữ trong body; không lưu khung HTML trắng/nguồn chỉ có ảnh.')
    return tree, body, omitted, len(visible)


def html_identity_text(body):
    """Keep inline spans together, separate blocks/cells for header recognition."""
    blocks = {'p', 'div', 'section', 'article', 'table', 'tr', 'td', 'th', 'br',
              'h1', 'h2', 'h3', 'h4', 'li', 'pre'}
    pieces = []
    def visit(node):
        tag = node.tag.lower() if isinstance(node.tag, str) else ''
        if tag in blocks:
            pieces.append('\n')
        pieces.append(node.text or '')
        for child in node:
            visit(child)
            pieces.append(child.tail or '')
        if tag in blocks:
            pieces.append('\n')
    visit(body)
    return ''.join(pieces)
