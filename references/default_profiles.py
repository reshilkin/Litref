"""Стандартные шаблоны и обязательные поля для заполнения справочника."""
import re

AUTHOR = "[[{first_author} ]]"
TITLE = "{title}[[ : {subtitle}]]"
RESPONSIBILITY = "[[ / {authors_full}]][[ ; {editors}]]"
PUBLISH = "[[. — {edition}]]. — {city} : {publisher}, {year}[[. — {extent}]][[ : {illustrations}]]"
SERIES = "[[. — ({series})]][[. — ISBN {isbn}]]"
ACCESS = ". — URL: {url} (дата обращения: {access_date})[[. — Режим доступа: {access_mode}]]"
MEDIA = "[[. — {content_type}]]"
BOOK = AUTHOR + TITLE + RESPONSIBILITY
JOURNAL = (AUTHOR + "{title}[[ / {authors_full}]] // {journal}. — {year}"
           "[[. — Т. {volume_number}]][[. — № {number}]]. — С. {pages}[[. — DOI: {doi}]]")
PART = AUTHOR + "{title} // {container_title}"
CONFERENCE = "[[. — {conference_place}]][[, {conference_date}]]"
CONFERENCE_DETAILS = CONFERENCE + "[[, {year}]]. — С. {pages}"
CONFERENCE_ARTICLE = AUTHOR + "{title}[[ / {authors_full}]] // {container_title}" + CONFERENCE_DETAILS
THESIS = ("{first_author} {title} : {thesis_type}[[ {degree}]][[ : {specialty_code}]]"
          "[[ / {institution}]]. — {city}, {year}[[. — {extent}]][[. — {bibliography_note}]]")
SITE = "[[{corporate_author}. ]]{title}" + MEDIA + ACCESS + "[[. — {update_info}]]"
VOLUMES = "[[. — В {volumes_total} т]]"
VOLUME = "[[. — Т. {volume}]][[. Ч. {part}]]"

# Обязательность является свойством профиля, а не каждого упоминания поля.
BOOK_KEYS = "title city publisher year"
WEB_KEYS = "title url access_date"
JOURNAL_KEYS = "title journal year pages"
THESIS_KEYS = "first_author title thesis_type city year"
PROFILES = {
    "BOOK_1_3": (BOOK + PUBLISH + SERIES, "first_author " + BOOK_KEYS),
    "BOOK_4": (TITLE + RESPONSIBILITY + PUBLISH + SERIES, BOOK_KEYS + " authors_full"),
    "BOOK_5_PLUS": (TITLE + RESPONSIBILITY + PUBLISH + SERIES, BOOK_KEYS + " authors_full"),
    "TEXTBOOK": (BOOK + PUBLISH + SERIES, BOOK_KEYS),
    "STUDY_GUIDE": (BOOK + PUBLISH + SERIES, BOOK_KEYS),
    "MONOGRAPH": (BOOK + PUBLISH + SERIES, BOOK_KEYS),
    "DICTIONARY": (BOOK + PUBLISH + SERIES, BOOK_KEYS),
    "CONFERENCE": (TITLE + RESPONSIBILITY + CONFERENCE + PUBLISH + SERIES, BOOK_KEYS),
    "GOST": ("{standard_designation}. {standard_title}[[ / {approval_info}]]" + PUBLISH
             + "[[. — Введ. {enactment_date}]]", "standard_designation standard_title city publisher year"),
    "LEGISLATION": ("[[{jurisdiction}. ]]{law_title} : федер. закон от {adoption_date} № {law_number}"
                    "[[. — {city} : {publisher}, {year}]][[. — {extent}]]",
                    "law_title adoption_date law_number"),
    "DISSERTATION_ABSTRACT": (THESIS, THESIS_KEYS),
    "DISSERTATION": (THESIS, THESIS_KEYS),
    "MULTIVOLUME": (BOOK + VOLUMES + PUBLISH + SERIES, BOOK_KEYS + " volumes_total"),
    "VOLUME": (BOOK + VOLUME + PUBLISH + SERIES, BOOK_KEYS + " volume"),
    "E_MONOGRAPH": (BOOK + PUBLISH + SERIES + MEDIA + ACCESS, BOOK_KEYS + " url access_date"),
    "E_TEXTBOOK": (BOOK + PUBLISH + SERIES + MEDIA + ACCESS, BOOK_KEYS + " url access_date"),
    "E_STUDY_GUIDE": (BOOK + PUBLISH + SERIES + MEDIA + ACCESS, BOOK_KEYS + " url access_date"),
    "E_EBS_BOOK": (BOOK + PUBLISH + SERIES + MEDIA + " // {platform}" + ACCESS,
                   BOOK_KEYS + " platform url access_date"),
    "E_CONFERENCE": (TITLE + RESPONSIBILITY + CONFERENCE + PUBLISH + SERIES + MEDIA + ACCESS,
                     BOOK_KEYS + " url access_date"),
    "E_COLLECTION": (TITLE + RESPONSIBILITY + PUBLISH + SERIES + MEDIA + ACCESS,
                     BOOK_KEYS + " url access_date"),
    "E_JOURNAL_ARTICLE": (JOURNAL + MEDIA + ACCESS, JOURNAL_KEYS + " url access_date"),
    "CDROM": (BOOK + PUBLISH + SERIES + MEDIA, BOOK_KEYS + " extent"),
    "OFFICIAL_SITE": (SITE, WEB_KEYS),
    "ORG_SITE": (SITE, WEB_KEYS),
    "PORTAL": (SITE, WEB_KEYS),
    "E_LIBRARY": ("{title}" + MEDIA + ACCESS, WEB_KEYS),
    "E_JOURNAL": ("{title}" + MEDIA + ACCESS, WEB_KEYS),
    "JOURNAL_ARTICLE": (JOURNAL, JOURNAL_KEYS),
    "NEWSPAPER_ARTICLE": (AUTHOR + "{title} // {newspaper}. — {publication_date}"
                          "[[. — № {number}]][[. — С. {pages}]]", "title newspaper publication_date"),
    "SERIAL_ARTICLE": (PART + ". — {year}[[. — № {number}]]. — С. {pages}",
                       "title container_title year pages"),
    "MONOGRAPH_ARTICLE": (PART + "[[ / {editors}]]. — {city} : {publisher}, {year}. — С. {pages}",
                          "title container_title city publisher year pages"),
    "TEXTBOOK_SECTION": (PART + "[[ / {editors}]]. — {city} : {publisher}, {year}. — С. {pages}",
                         "title container_title city publisher year pages"),
    "CONFERENCE_ARTICLE": (CONFERENCE_ARTICLE, "title container_title pages"),
    "SITE_ARTICLE": (AUTHOR + "{title}[[ // {container_title}]]" + MEDIA + ACCESS, WEB_KEYS),
}


# До миграции 0017 в шаблоне статьи не было списка авторов.
LEGACY_CONFERENCE_TEMPLATE = PART + CONFERENCE_DETAILS


def install(apps, alias, *, initial=False):
    """Миграция 0015 устанавливает исходные настройки, команда дополняет действующие."""
    types = apps.get_model('references', 'PublicationType').objects.using(alias)
    fields = apps.get_model('references', 'PublicationTypeField').objects.using(alias)
    templates = apps.get_model('references', 'PublicationTypeTemplate').objects.using(alias)
    for code, (template, required) in PROFILES.items():
        if initial and code == 'CONFERENCE_ARTICLE':
            template = LEGACY_CONFERENCE_TEMPLATE
        pt = types.get(code=code)
        stored, _ = templates.get_or_create(publication_type=pt, defaults={'template_text': template})
        keys = list(dict.fromkeys(re.findall(r'\{(\w+)\}', template)))
        method = fields.update_or_create if initial else fields.get_or_create
        for position, key in enumerate(keys, 1):
            # Не возвращаем поля, которые специалист исключил из своего шаблона.
            if not initial and '{' + key + '}' not in stored.template_text:
                continue
            defaults = dict(is_required=key in required.split(), display_order=position, position=position)
            method(publication_type=pt, field_code=key, defaults=defaults)
        if initial:
            fields.filter(publication_type=pt).exclude(field_code__in=keys).update(is_active=False)
    if initial:
        # Старые дубли из seed_examples остаются в БД для истории.
        types.filter(code__in=['BOOK', 'WEB', 'ARTICLE']).update(is_active=False)
