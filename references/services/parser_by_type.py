"""Правила приоритета. Набор общих полей не определяет жанр источника."""
import re

from .parser import LISTED_AUTHOR, parse_reference
from .type_fields import TYPE_FIELDS

CONFERENCE_SOURCE = re.compile(
    r'\b(?:конференц\w*|конф\.|симпозиум\w*|conference\b|conf\.|symposium\b|workshop\b)', re.I,
)


def author_count(value):
    if re.search(r'\bи др\b|\bet al\.', value, re.I):
        return 5
    return len(re.findall(LISTED_AUTHOR, value))


def infer_type(text, fields):
    lower = text.casefold()
    online = bool(fields.get('url') or fields.get('access_date') or fields.get('content_type')
                  or 'url:' in lower)
    if fields.get('standard_designation') or lower.startswith('гост '):
        return 'GOST'
    if fields.get('law_number') or 'федеральный закон' in lower:
        return 'LEGISLATION'
    if re.search(r'\bавтореф(?:\.|ерат)', lower):
        return 'DISSERTATION_ABSTRACT'
    if re.search(r'\b(?:дис\.|диссертаци)', lower):
        return 'DISSERTATION'
    if fields.get('platform'):
        return 'E_EBS_BOOK'
    if fields.get('container_title'):
        container = fields['container_title'].casefold()
        # Тема статьи может упоминать конференцию даже при публикации в журнале.
        if CONFERENCE_SOURCE.search(container):
            return 'CONFERENCE_ARTICLE'
        if 'газет' in container or fields.get('publication_date'):
            return 'NEWSPAPER_ARTICLE'
        if 'учебник' in container or 'пособие' in container:
            return 'TEXTBOOK_SECTION'
        if 'ежегодник' in container or 'сериальн' in container:
            return 'SERIAL_ARTICLE'
        if 'монограф' in container or (fields.get('publisher') and fields.get('pages')):
            return 'MONOGRAPH_ARTICLE'
        if any(fields.get(k) for k in ('number', 'volume_number', 'pages', 'doi')) or 'журнал' in container:
            return 'E_JOURNAL_ARTICLE' if online else 'JOURNAL_ARTICLE'
        return 'SITE_ARTICLE' if online else None
    if 'cd-rom' in lower:
        return 'CDROM'
    if fields.get('volumes_total'):
        return 'MULTIVOLUME'
    if fields.get('volume'):
        return 'VOLUME'
    if re.search(r'материалы .*(?:конф\.|конференц)', lower):
        return 'E_CONFERENCE' if online else 'CONFERENCE'
    if online and 'сборник' in lower:
        return 'E_COLLECTION'
    for pattern, code in ((r'\bучебник', 'TEXTBOOK'), (r'\b(?:учеб\.\s*|учебное )?пособие', 'STUDY_GUIDE'),
                          (r'\bмонографи[яи]', 'MONOGRAPH')):
        if re.search(pattern, lower):
            return 'E_' + code if online else code
    if 'словарь' in lower:
        return 'DICTIONARY'
    if online:
        if 'электронная библиотека' in lower:
            return 'E_LIBRARY'
        if 'журнал' in lower:
            return 'E_JOURNAL'
        if 'портал' in lower:
            return 'PORTAL'
        if 'официальный сайт' in lower:
            return 'OFFICIAL_SITE'
        if re.search(r'сайт организации|библиотека |университет|институт ', lower):
            return 'ORG_SITE'
        if fields.get('publisher') or fields.get('isbn'):
            return None  # Неясно, к какому электронному профилю относится книга.
        return 'SITE_ARTICLE' if fields.get('title') else None
    count = author_count(fields.get('authors_full', ''))
    if count >= 4:
        return 'BOOK_4' if count == 4 else 'BOOK_5_PLUS'
    if fields.get('first_author') or fields.get('isbn') or fields.get('publisher') or fields.get('extent'):
        return 'BOOK_1_3'
    return None


def parse_and_infer(text):
    """Для автономной проверки исходного набора профилей и примеров из приложения."""
    fields = parse_reference(text)
    code = infer_type(text, fields)
    return code, {k: fields[k] for k in TYPE_FIELDS.get(code, ()) if fields.get(k)}, fields
