"""Разбор одной строки. Предположения о типе делаются отдельно от извлечения."""
import re

from references.utils import clean_line

NAME = r"[А-ЯЁA-Z][А-ЯЁа-яёA-Za-z'’\-]+"
INITIALS = r"(?:[А-ЯЁA-Z]\.\s*){1,3}"
PERSON = rf"(?:{NAME},?\s+{INITIALS}|{INITIALS}{NAME})"
LEADING = re.compile(rf"^(?P<authors>{NAME},?\s+{INITIALS}(?:,\s*{NAME},?\s+{INITIALS})*)")
# В англоязычных статьях авторы часто указаны полными именами, в том числе
# с инициалом второго имени. Два слова в начале могут быть частью заглавия,
# поэтому перед заглавием выделяем только явно перечисленных через запятую авторов.
LATIN_NAME = r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿA-Z'’\-]+"
FULL_LATIN_AUTHOR = rf"{LATIN_NAME}(?:\s+[A-Z]\.)*\s+{LATIN_NAME}"
LISTED_AUTHOR = rf"(?:{FULL_LATIN_AUTHOR}|{PERSON})"
LEADING_AUTHORS = re.compile(
    rf"^(?P<authors>{FULL_LATIN_AUTHOR}(?:,\s*{FULL_LATIN_AUTHOR})+)\.\s+(?=\S)"
)
YEAR = r"(?:1\d{3}|20\d{2})"
DATE = r"(?:\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{1,2}-\d{1,2})"
MEDIA = r"(?:Текст\s*:\s*электронный|электронный ресурс|\[электронный ресурс\])"
STANDARD = re.compile(r'^(ГОСТ(?:\s+Р)?\s+\d[\d.]*[-–—]\d{4})[. ]+', re.I)
IMPRINT = re.compile(
    r'(?:^|\s[—–-]\s+|\. )(?P<city>(?:[А-ЯЁA-Z][а-яёА-ЯЁA-Za-z-]*\.?|[А-ЯЁ][а-яё-]+ [А-ЯЁ][а-яё-]+))'
    r'\s*:\s*(?P<publisher>[^:,;/—]{1,140}?),\s*(?P<year>' + YEAR + r'(?:[-–]' + YEAR + r')?)\b'
)
PARTIAL_IMPRINT = re.compile(
    r'\s— (?P<city>[А-ЯЁA-Z][а-яёА-ЯЁA-Za-z-]*\.?(?: [А-ЯЁ][а-яё-]+)?)\s*:\s*'
    r'(?P<publisher>[^:,;/—]{1,140}?)(?:,\s*(?P<year>[^.,;—]{1,12}))?\.?(?= — |$)'
)
LAW = re.compile(r'(?:федер(?:альный)?\.?\s+)?закон\s+от\s+(' + DATE + r')\s*№\s*([\w–-]+)', re.I)

# Название журнала или сборника заканчивается перед первым реквизитом.
# Используем одни и те же обозначения для границы названия и для разбора полей.
PAGE_LABEL = r'(?:[СC]|стр|pp?)\.'
VOLUME_LABEL = r'(?:[ТT]|vol)\.'
# Принимаем и «№.», при оформлении шаблон сам ставит «№» без точки.
ISSUE_LABEL = r'(?:№\.?|no\.)'
CONTAINER_END = re.compile(
    rf'\. — |[.,]\s*(?={YEAR}\b)|\s+/\s+'
    rf'|(?:[.,;]\s*|\s+)(?=(?:{PAGE_LABEL}|{VOLUME_LABEL}|{ISSUE_LABEL})\s*\d|doi\b)',
    re.I,
)


def _head(fields, head):
    head = head.strip(' —')
    named_authors = LEADING_AUTHORS.match(head) if 'container_title' in fields else None
    if named_authors and 'authors_full' not in fields:
        fields['authors_full'] = named_authors['authors']
        head = head[named_authors.end():]
    elif author := LEADING.match(head):
        authors = author['authors'].strip()
        first = re.split(r'(?<=\.),\s*', authors)[0]
        fields['first_author'] = first
        if first != authors:
            fields.setdefault('authors_full', authors)
        head = head[author.end():].strip()
    # Пометка перед уточнением «[Электронный ресурс]: ...» уже попала в content_type.
    head = re.sub(r'\s*' + MEDIA + r'(?=\s*:|\s*\.?$)', '', head, flags=re.I).strip(' .—')
    title, sep, subtitle = head.partition(' : ')
    if re.search(r'[^\W_]', title):
        fields['title'] = title.strip()
    if sep and subtitle.strip():
        fields['subtitle'] = subtitle.strip()


def _responsibility(fields, text):
    authors, sep, editor = text.partition(' ; ')
    if re.match(r'(?i)(?:под |гл\. |отв\. )?ред\.', authors):
        fields['editors'] = authors
    elif authors:
        fields['authors_full'] = authors
    if sep:
        fields['editors'] = editor


def parse_reference(text, *, cleaned=False):
    if not cleaned:
        text = clean_line(text or '')
    fields = {}

    def extract(key, pattern, source=None):
        match = re.search(pattern, text if source is None else source, re.I)
        if match:
            fields[key] = match[1].strip()
        return match

    access = extract('access_date', r'дата\s+обращ(?:ения|\.)\s*:\s*([^)]+)')
    if access:
        fields['access_date'] = fields['access_date'].rstrip('.')
    url = extract('url', r'\b(https?://[^\s\]]+)') or extract('url', r'\bURL:\s*([^\s()]+)')
    if url:
        fields['url'] = fields['url'].rstrip('.,;')
        if fields['url'].endswith(')') and fields['url'].count(')') > fields['url'].count('('):
            fields['url'] = fields['url'][:-1]
    extract('access_mode', r'режим доступа\s*:\s*([^—]+?)(?:\.\s*—|\.\s*$|$)',
            text[url.end():] if url else text)
    extract('update_info', r'((?:обновл\.?|обновлено)[^—]+?)(?:\.\s*$|$)')
    # Исключаем URL, в том числе числа и двойную косую черту в нём.
    body = text[:min([m.start() for m in (access, url) if m] or [len(text)])]
    body = re.sub(r'(?:URL|Режим доступа)\s*:\s*$', '', body, flags=re.I).strip(' —(')
    # Обозначения страниц, тома и выпуска ищем в сведениях об издании.
    # Разделитель // распознаётся и при пропущенных пробелах.
    prefix, double_slash, container = body.partition('//')
    container = container.strip()
    publication = container if double_slash else body
    extract('content_type', '(' + MEDIA + ')', body)
    extract('doi', r'\bdoi\s*:?\s*([^\s—]+)', body)
    if 'doi' in fields:
        fields['doi'] = fields['doi'].rstrip('.,')
    extract('isbn', r'\bISBN\s*:?\s*([^.,;—]+)', body)
    extract('pages', rf'(?:^|[\s.,;]){PAGE_LABEL}\s*(\d+(?:\s*[-–—]\s*\d+)?)', publication)
    extract('extent', r'(?:^|\s)(\d+\s*(?:с\.|стр\.|страниц[аы]?\b|эл\.\s*опт\.\s*диск\s*\(CD-ROM\)))', body)
    extract('illustrations', r'\d+\s*с\.\s*:\s*([^—]+?)(?:\s*—|$)', body)
    extract('edition', r'(\d+\s*[- ]?е\s+изд\..*?)(?=\s+—\s|$)', body)
    extract('series', r'—\s*\(([^()]+)\)(?:\.|$)', body)
    extract('number', rf'(?:^|[\s.,;]){ISSUE_LABEL}\s*(\d+(?:\s*\(\d+\))?)', publication)
    extract('volumes_total', r'\bв\s+(\d+)\s+т\.', body)
    extract('part', r'\bЧ\.\s*(\d+)', body)
    extract('volume', rf'(?:^|[\s.,;]){VOLUME_LABEL}\s*(\d+)', publication)
    imprint = IMPRINT.search(body)
    if not imprint:
        for candidate in PARTIAL_IMPRINT.finditer(body):
            if candidate['city'].casefold() not in ('текст', 'isbn', 'doi', 'url', 'режим доступа', 'введ.'):
                imprint = candidate
                break
    if imprint:
        fields.update({key: value for key, value in imprint.groupdict().items() if value})
        # При отсутствии разделителя точка после инициалов может походить на границу города.
        fields['city'] = fields['city'].strip()
        fields['publisher'] = fields['publisher'].strip()
    else:
        year = re.search(r'(?:(?:,\s*|\.\s*(?:—\s*)?|\s—\s*)(' + YEAR + r'))(?=[.,; ]|$)', body)
        if year:
            fields['year'] = year[1]
    standard = STANDARD.match(body)
    if standard:
        fields['standard_designation'] = standard[1]
        fields['standard_title'] = re.split(r' — | / ', body[standard.end():])[0].rstrip('.')
        extract('approval_info', r' / (.+?)(?:\. — |$)', body)
        extract('enactment_date', r'введ\.\s*(' + DATE + ')', body)
        return fields
    law = LAW.search(body)
    if law:
        fields['law_title'] = body[:law.start()].strip(' .:')
        fields['adoption_date'], fields['law_number'] = law.groups()
        fields.pop('number', None)
        if fields['law_title'].startswith('Российская Федерация. '):
            fields['jurisdiction'], fields['law_title'] = fields['law_title'].split('. ', 1)
        return fields

    if double_slash:
        source = CONTAINER_END.split(container, maxsplit=1)[0].rstrip(' .,;—')
        # Для ЭБС выходные данные находятся ДО названия платформы.
        platform = re.search(r'\b(?:ЭБС|платформа|электронно-библиотечная система)\b', source, re.I)
        if imprint and imprint.start() < len(prefix) and (url or platform or fields.get('content_type')):
            fields['platform'] = source
        else:
            fields['container_title'] = source
            if 'volume' in fields:
                fields['volume_number'] = fields.pop('volume')
            fields['journal'] = source
            fields['newspaper'] = source
            extract('publication_date', '(' + DATE + r'|\d{1,2} [а-яё]+ \d{4})', container)
            if 'publication_date' not in fields and 'year' in fields:
                day = re.search(r'\b(\d{1,2}\s+[а-яё]+)\.', container, re.I)
                if day:
                    fields['publication_date'] = day[1] + ' ' + fields['year']
            details = body[:imprint.start()].partition('//')[2] if imprint else container
            extract('editors', r' / (.+?)(?:\. — |$)', details)
    if imprint and imprint.start() < len(prefix):
        prefix = prefix[:imprint.start()]
    head = re.split(r' — |\. (?=URL:|https?://)', prefix, maxsplit=1)[0].strip()
    head, slash, responsibility = head.partition(' / ')
    if slash:
        # Последняя точка может принадлежать инициалу автора.
        _responsibility(fields, re.sub(r'(?<!\b[А-ЯЁA-Z])\.$', '', responsibility))
    _head(fields, head)
    if 'volumes_total' in fields and re.fullmatch(r'в \d+ т\.?', fields.get('subtitle', ''), re.I):
        fields.pop('subtitle')
    if 'volume' in fields and 'title' in fields:
        fields['title'] = re.sub(r'\. Т\. \d+$', '', fields['title'])
    if re.search(r'\b(?:автореф|дис\.|диссертаци)', head, re.I):
        if 'subtitle' in fields:
            kind, _, detail = fields.pop('subtitle').partition(' : ')
            fields['thesis_type'] = kind
            if detail:
                fields['specialty_code'] = detail
        if slash:
            fields['institution'] = fields.pop('authors_full', responsibility.rstrip('.'))
        extract('city', r'—\s*([^:,]+),\s*' + YEAR, body)
        extract('bibliography_note', r'(библиогр\..+?)(?:$| — )', body)
    if re.search(r'конф(?:\.|еренц)', body, re.I):
        extract('conference_place', r'(?:\(| — )([А-ЯЁ][А-Яа-яЁё -]+),\s*\d', body)
        extract('conference_date', r'((?:\d{1,2}[-–])?\d{1,2} [а-яё]+ \d{4})', body)
        if 'conference_place' in fields and 'conference_date' in fields:
            fields['title'] = re.sub(r'\s*\([^()]+\)$', '', fields.get('title', ''))
    if (not fields.get('first_author') and url and 'subtitle' in fields and not imprint
            and not re.search('конференц|издание|сборник', body, re.I)):
        fields.setdefault('container_title', fields.pop('subtitle'))
    return fields
