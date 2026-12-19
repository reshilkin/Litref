"""Состав поставляемых профилей. Рабочие настройки читаются из базы данных."""
import re

from references.default_profiles import PROFILES

TYPE_TEMPLATES = {code: spec[0] for code, spec in PROFILES.items()}
TYPE_FIELDS = {
    code: list(dict.fromkeys(re.findall(r'\{(\w+)\}', template)))
    for code, template in TYPE_TEMPLATES.items()
}
