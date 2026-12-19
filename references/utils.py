"""Первичная очистка сохраняет смысловые цифры в начале названия."""
import re

MAX_LINES = 500
MAX_LINE_LENGTH = 3000

# Убираем только номер с разделителем и пробелом, например «1. », «2) », «[3] ».
# Начало заглавия «1984», «3D» или «100 лет» при этом сохраняется.
LIST_NUMBER = re.compile(r'^(?:\d{1,3}[.)]|\[\d{1,3}\])\s+')
# При вставке из редактора встречаются «URL : URL: » и лишние пробелы.
URL_LABEL = re.compile(r'\bURL\s*:\s*(?:URL\s*:\s*)*', re.IGNORECASE)
# Между частями описания ставим длинное тире, внутри диапазона чисел — короткое.
DESCRIPTION_DASH = re.compile(r'(?<=\s)[—–-](?=\s)')
NUMERIC_RANGE_DASH = re.compile(r'(?<=\d)[—–](?=\d)')
# Те же границы строк, что у str.splitlines(), включая переводы строк из Word.
# finditer позволяет прекратить чтение сразу при превышении лимита.
LINE_CONTENT = re.compile(r'[^\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+')


def clean_line(line):
    """Подготовить строку для разбора, сохранив дефисы внутри слов и ISBN."""
    s = ' '.join(line.split())
    s = LIST_NUMBER.sub('', s)
    s = URL_LABEL.sub('URL: ', s)
    s = DESCRIPTION_DASH.sub('—', s)
    s = NUMERIC_RANGE_DASH.sub('–', s)
    # Неразрывный дефис и типографский дефис приводим к обычному символу «-».
    return s.replace('\u2011', '-').replace('\u2010', '-')


def split_and_clean_lines(text):
    """Для каждой непустой строки вернуть пару из оригинала и очищенного текста."""
    lines = []
    for match in LINE_CONTENT.finditer(text or ''):
        line = match[0]
        if not line.strip():
            continue
        if len(lines) == MAX_LINES or len(line) > MAX_LINE_LENGTH:
            raise ValueError(f'Допустимо до {MAX_LINES} записей по {MAX_LINE_LENGTH} символов.')
        lines.append((line, clean_line(line)))
    return lines
