"""Минимальный язык шаблонов. Значения полей не интерпретируются как шаблон."""
import re

FIELD = re.compile(r'\{([a-z][a-z0-9_]*)\}')
OPTION = re.compile(r'\[\[([^\[\]]+)\]\]')


def template_problem(template, keys, required):
    """Проверяем также конфигурацию, изменённую напрямую в Django admin."""
    names = FIELD.findall(template)
    if not names or not keys:
        return 'Нужны поля и шаблон оформления.'
    remainder = FIELD.sub('', OPTION.sub(r'\1', template))
    if any(mark in remainder for mark in ('{', '}', '[[', ']]')):
        return 'Проверьте скобки в шаблоне.'
    if any(not FIELD.search(group) for group in OPTION.findall(template)):
        return 'В каждом условном фрагменте должно быть поле.'
    if len(set(names)) != len(names):
        return 'Одно поле нельзя выводить дважды.'
    if set(names) != set(keys):
        return 'Состав полей шаблона и профиля различается. Проверьте ' + ', '.join(sorted(set(names) ^ set(keys)))
    unguarded = set(FIELD.findall(OPTION.sub('', template))) - set(required)
    if unguarded:
        return 'Заключите необязательные поля с разделителями в [[…]] — ' + ', '.join(sorted(unguarded))
    return ''


def render_template(template_text, values):
    """[[…]] включается при заполнении всех полей внутри фрагмента."""
    def condition(match):
        group = match[1]
        return group if all(values.get(k, '').strip() for k in FIELD.findall(group)) else ''

    result = OPTION.sub(condition, template_text)
    # После исключения пустого фрагмента перед «. —» может остаться пробел.
    # Исправляем только сам шаблон, до подстановки пользовательского текста.
    result = re.sub(r'\s+\.(?=\s*—|$)', '.', result)
    if '{authors_full}' not in result:
        result = result.replace(' ; {editors}', ' / {editors}')
    # Убираем повторную точку только на границе поля и разделителя.
    pieces = []
    start = 0
    for field in FIELD.finditer(result):
        pieces.append(result[start:field.start()])
        value = values.get(field[1], '').strip()
        pieces.append(value)
        start = field.end()
        if value.endswith(('.', '!', '?')) and result[start:].startswith('.'):
            start += 1
    pieces.append(result[start:])
    text = ' '.join(''.join(pieces).split())
    return text + '.' if text and text[-1] not in '.!?' else text
