"""Общие проверки полей генератора и импортированных записей."""
from collections import Counter
from datetime import date
import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .generator_steps import FIELD_LABELS
from .parser import LISTED_AUTHOR, PERSON
from .parser_by_type import author_count
from .renderer import FIELD, OPTION

URL = URLValidator(schemes=['http', 'https'])
MONTHS = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()


def valid_isbn(value):
    digits = re.sub(r'[\s–-]', '', value.upper())
    if re.fullmatch(r'97[89]\d{10}', digits):
        return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(digits)) % 10 == 0
    if re.fullmatch(r'\d{9}[\dX]', digits):
        return sum((10 if c == 'X' else int(c)) * (10-i) for i, c in enumerate(digits)) % 11 == 0
    return False


def normalize_date(value, words=False):
    if re.fullmatch(r'\d{1,2}\.\d{1,2}\.\d{4}', value):
        d, m, y = map(int, value.split('.'))
    elif re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}', value):
        y, m, d = map(int, value.split('-'))
    elif words and re.fullmatch(r'\d{1,2} [а-я]+ \d{4}', value):
        d, month, y = value.split()
        d, m, y = int(d), MONTHS.index(month)+1, int(y)
    else:
        raise ValueError
    date(y, m, d)
    return f'{d:02d}.{m:02d}.{y:04d}'


def validate_field(profile, key, value):
    """Возвращает нормализованное значение и пояснение при нарушении."""
    v = ' '.join(value.split())
    if not v:
        return '', 'Заполните обязательное поле.' if key in profile.required else ''
    if len(v) > 3000:
        return v, 'Допустимо до 3000 символов.'
    if key in ('title', 'standard_title', 'law_title') and not re.search(r'[^\W_]', v):
        return v, 'Введите содержательное заглавие.'
    if key == 'first_author' and not re.fullmatch(PERSON, v):
        return v, 'Укажите фамилию и инициалы, например Иванов И. И.'
    if key == 'standard_designation' and not re.fullmatch(r'ГОСТ(?:\s+Р)?\s+\d[\d.]*[-–—]\d{4}', v, re.I):
        return v, 'Укажите номер и год стандарта, например ГОСТ Р 7.0.100–2018.'
    if key == 'authors_full':
        n = author_count(v)
        names = re.sub(r'\s*\[?(?:и др\.?|et al\.)\]?$', '', v, flags=re.I)
        if not re.fullmatch(rf'{LISTED_AUTHOR}(?:\s*,\s*{LISTED_AUTHOR})*', names):
            return v, 'Перечислите авторов через запятую, например И. И. Иванов, П. П. Петров.'
        if profile.code == 'BOOK_4' and n != 4:
            return v, 'Нужны четыре автора. Уточните тип или перечислите авторов.'
        if profile.code == 'BOOK_5_PLUS' and n < 5:
            return v, 'Нужны пять авторов или более, допустимо обозначение [и др.].'
        if profile.code == 'BOOK_1_3' and n > 3:
            return v, 'Уточните тип книги для четырёх и более авторов.'
    if key == 'year':
        years = re.split(r'[-–]', v) if profile.code == 'MULTIVOLUME' else [v]
        if (len(years) > 2 or not all(re.fullmatch(r'[12]\d{3}', y) for y in years)
                or years[0] > years[-1]):
            return v, 'Укажите год четырьмя цифрами, например 2024.'
        v = '–'.join(years)
    if key in ('publication_date', 'access_date', 'adoption_date', 'enactment_date'):
        try:
            v = normalize_date(v, words=key == 'publication_date')
        except ValueError:
            return v, 'Укажите существующую дату в формате ДД.ММ.ГГГГ или ГГГГ-ММ-ДД.'
    if key == 'url':
        try:
            URL(v)
        except ValidationError:
            return v, 'Проверьте адрес, включая http:// или https:// и имя сайта.'
    if key == 'isbn' and not valid_isbn(v):
        return v, 'Проверьте длину и контрольную цифру ISBN-10 или ISBN-13.'
    if key == 'doi' and not re.fullmatch(r'10\.\d{4,9}/\S+', v):
        return v, 'Укажите DOI в виде 10.1234/example.'
    if key == 'pages':
        parts = re.split(r'\s*[-–—]\s*', v)
        if (len(parts) > 2 or not all(re.fullmatch(r'[1-9]\d{0,6}', p) for p in parts)
                or int(parts[0]) > int(parts[-1])):
            return v, 'Укажите положительный номер или возрастающий диапазон страниц.'
        v = '–'.join(parts)
    if key in ('volume', 'volume_number', 'volumes_total', 'part', 'number'):
        if not re.fullmatch(r'[1-9]\d*(?:\s*\(\d+\))?', v):
            return v, 'Введите положительный номер без обозначения.'
    if key == 'extent' and profile.code != 'CDROM':
        extent = re.fullmatch(r'([1-9]\d*)\s*(?:с\.?|стр\.?|страниц[аы]?)?', v, re.I)
        if not extent:
            return v, 'Укажите объём, например 250 с.'
        v = extent[1] + ' с.'
    return v, ''


def issue(code, key, message, hint, severity='error'):
    return dict(code=code, field=key, label=FIELD_LABELS.get(key, key),
                message=message, hint=hint, severity=severity)


def validate_values(profile, values):
    normalized, errors = {}, []
    if profile.problem:
        errors.append(issue('profile', 'publication_type', profile.problem, 'Обратитесь к специалисту.'))
    for key in profile.keys:
        value, error = validate_field(profile, key, values.get(key, ''))
        normalized[key] = value
        if error:
            errors.append(issue('invalid' if value else 'missing', key,
                                'Некорректное значение.' if value else 'Нет обязательного значения.', error))
    for group in OPTION.findall(profile.template):
        keys = FIELD.findall(group)
        if any(normalized.get(k) for k in keys):
            for key in keys:
                if key in normalized and not normalized[key] and key not in profile.required:
                    errors.append(issue('incomplete', key, 'Группа полей заполнена частично.',
                                        'Заполните все поля фрагмента или очистите всю группу.'))
    return normalized, errors


def same_content(text, formatted, fields, profile):
    """При перестановке полей сохраняются слова, число повторов и порядок слов внутри каждого поля."""
    def words(value):
        # Сокращение единицы объёма («100 стр.» → «100 с.») проверяется отдельно.
        value = re.sub(r'(?<=\d)\s*(?:стр\.|страниц[аы]?\b)', ' с.', value, flags=re.I)
        return re.findall(r'\w+', value)

    result_words = words(formatted)
    if Counter(result_words) != Counter(words(text)):
        return False
    result = ' ' + ' '.join(result_words) + ' '
    for key in profile.keys:
        value = ' '.join(words(fields.get(key, '')))
        if value and f' {value} ' not in result:
            return False
    return True


def check_layout(text, fields, profile, formatted):
    """Диагностика исходной строки. Порядок полей определяется шаблоном."""
    warnings = []

    def warn(code, key, problem, hint):
        warnings.append(issue(code, key, problem, hint, 'warning'))

    for key in ('url', 'isbn', 'doi', 'access_date', 'platform', 'authors_full'):
        if fields.get(key) and key not in profile.keys:
            warn('outside_profile', key, 'Сведение не входит в выбранный шаблон.',
                 'Перед выгрузкой проверьте тип и сравните вариант с оригиналом.')
    # Сравниваем только надёжно локализованные фрагменты, не числа внутри ISBN или URL.
    positions = {}
    for key in ('city', 'publisher', 'year', 'extent', 'isbn', 'doi', 'url', 'access_date', 'pages'):
        value = fields.get(key)
        if not value or key not in profile.keys:
            continue
        token = re.escape(value)
        if key in ('year', 'pages'):
            token = r'(?<![\d./-])' + token + r'(?![\d/-])'
        found = list(re.finditer(token, text))
        if len(found) == 1:
            positions[key] = found[0].start()
    ordered = sorted(positions, key=lambda key: profile.template.index('{'+key+'}'))
    for left, right in zip(ordered, ordered[1:]):
        if positions[left] > positions[right]:
            warn('order', right, 'Нарушена последовательность элементов.',
                 f'Поместите поле «{FIELD_LABELS.get(right, right)}» после «{FIELD_LABELS.get(left, left)}».')
    if re.search(r'\b(?:стр\.|страниц[аы]?\b|изд-?во\b)', text, re.I):
        warn('abbreviation', 'text', 'Сокращение отличается от принятого в профиле.',
             'Для объёма используйте «с.», для страниц статьи «С.». Для издательства укажите полное название.')
    if formatted == text:
        return warnings
    if not text.endswith(('.', '?', '!')):
        warn('punctuation', 'text', 'Нет завершающего знака.', 'Поставьте точку в конце записи.')
    if 'publisher' in profile.keys and not re.search(r'\s:\s[^:;/—]+,\s+\d{4}', text) and (
            fields.get('publisher') or 'publisher' in profile.required):
        warn('punctuation', 'publisher', 'Проверьте разделители выходных данных.',
             'Используйте форму «Город : Издательство, год».')
    if 'journal' in profile.keys and ' // ' not in text:
        warn('punctuation', 'journal', 'Проверьте разделитель перед журналом.',
             'Поставьте // с пробелами между названием статьи и журналом.')
    if 'url' in fields and not re.search(r'\bURL:\s+https?://', text, re.I):
        warn('punctuation', 'url', 'Нет обозначения URL.', 'Добавьте «URL: » перед адресом.')
    # Замечания к оформлению не исключают потери сведений при разборе.
    if not formatted:
        return warnings
    if not same_content(text, formatted, fields, profile):
        warn('difference', 'text', 'Оформленная запись отличается от исходной.',
             'Проверьте, все ли сведения сохранились.')
    elif not warnings and re.sub(r'\W', '', formatted) == re.sub(r'\W', '', text):
        warn('punctuation', 'text', 'Разделители отличаются от шаблона.', 'Сравните точки, тире и пробелы с образцом.')
    return warnings
