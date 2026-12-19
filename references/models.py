from django.conf import settings
from django.db import models


STATUS_NEW = 'new'
STATUS_CLEANED = 'cleaned'
STATUS_ERROR = 'error'
REFERENCE_RAW_STATUS_CHOICES = [
    (STATUS_NEW, 'Новая'),
    (STATUS_CLEANED, 'Очищена'),
    (STATUS_ERROR, 'Ошибка'),
]

PARSE_NOT_PARSED = 'not_parsed'
PARSE_PARSED = 'parsed'
PARSE_ERROR = 'parse_error'
PARSE_STATUS_CHOICES = [
    (PARSE_NOT_PARSED, 'Не разобран'),
    (PARSE_PARSED, 'Разобран'),
    (PARSE_ERROR, 'Ошибка разбора'),
]

FIELD_SOURCE_AUTO = 'auto'
FIELD_SOURCE_MANUAL = 'manual'
FIELD_SOURCE_CHOICES = [
    (FIELD_SOURCE_AUTO, 'Авто'),
    (FIELD_SOURCE_MANUAL, 'Вручную'),
]


class ReferenceList(models.Model):
    """Сохранённый список литературы пользователя."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reference_lists',
        verbose_name='Владелец',
    )
    title = models.CharField(max_length=255, blank=True, verbose_name='Название')
    source_text = models.TextField(verbose_name='Исходный текст')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлён')

    class Meta:
        verbose_name = 'Список литературы'
        verbose_name_plural = 'Списки литературы'
        ordering = ['-created_at']

    def __str__(self):
        return self.title or f'Список от {self.created_at.strftime("%d.%m.%Y %H:%M")}'


class ReferenceRaw(models.Model):
    """Сырая запись списка литературы (до разбора и типизации)."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='references',
        verbose_name='Владелец',
    )
    reference_list = models.ForeignKey(
        'ReferenceList',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name='Список',
    )
    publication_type = models.ForeignKey(
        'PublicationType', on_delete=models.SET_NULL, blank=True, null=True, verbose_name='Тип источника',
    )
    type_locked = models.BooleanField(default=False, verbose_name='Тип выбран вручную')
    revised_text = models.TextField(blank=True, verbose_name='Исправленный текст')
    formatted_text = models.TextField(blank=True, verbose_name='Вариант оформления')
    issues = models.JSONField(default=list, blank=True, verbose_name='Замечания')
    rule_version = models.CharField(max_length=64, blank=True, verbose_name='Версия правил')
    origin = models.CharField(
        max_length=12, default='list', verbose_name='Происхождение',
        choices=[('list', 'Ввод списка'), ('generator', 'Генератор'), ('legacy', 'Архив без источника')],
    )
    raw_text = models.TextField(verbose_name='Исходная строка')
    cleaned_text = models.TextField(blank=True, verbose_name='Очищенная строка')
    status = models.CharField(
        max_length=30,
        choices=REFERENCE_RAW_STATUS_CHOICES,
        default=STATUS_NEW,
        verbose_name='Статус',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлён')
    parsed_at = models.DateTimeField(null=True, blank=True, verbose_name='Разобрано')
    parse_status = models.CharField(
        max_length=30,
        choices=PARSE_STATUS_CHOICES,
        default=PARSE_NOT_PARSED,
        verbose_name='Статус разбора',
    )
    parse_error = models.TextField(null=True, blank=True, verbose_name='Ошибка разбора')

    class Meta:
        verbose_name = 'Сырая ссылка'
        verbose_name_plural = 'Сырые ссылки'
        ordering = ['-created_at']

    def __str__(self):
        return (self.raw_text[:50] + '…') if len(self.raw_text) > 50 else self.raw_text

    @property
    def ready(self):
        return self.parse_status == PARSE_PARSED and bool(self.formatted_text and self.rule_version)

    @property
    def check_label(self):
        if not self.rule_version:
            return 'Ожидает проверки'
        if not self.ready:
            return 'Нужны данные'
        return 'Есть замечания' if self.issues else 'Готово'


class ReferenceParsedField(models.Model):
    """Извлечённое поле библиографической записи (результат чернового парсера)."""

    reference_item = models.ForeignKey(
        'ReferenceRaw',
        on_delete=models.CASCADE,
        related_name='parsed_fields',
        verbose_name='Ссылка',
    )
    field_code = models.CharField(max_length=100, verbose_name='Код поля')
    value = models.TextField(verbose_name='Значение')
    source = models.CharField(
        max_length=10,
        choices=FIELD_SOURCE_CHOICES,
        default=FIELD_SOURCE_AUTO,
        verbose_name='Источник',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')

    class Meta:
        verbose_name = 'Распознанное поле'
        verbose_name_plural = 'Распознанные поля'
        constraints = [
            models.UniqueConstraint(
                fields=['reference_item', 'field_code'],
                name='references_refparsedfield_item_field_unique',
            ),
        ]

    def __str__(self):
        return f'{self.reference_item_id}: {self.field_code}'


class PublicationType(models.Model):
    """Тип публикации по классификации ГОСТ (одночастные, многочастные, электронные, составные)."""

    code = models.CharField(max_length=100, unique=True, verbose_name='Код')
    name = models.CharField(max_length=255, verbose_name='Название')
    category = models.CharField(max_length=100, verbose_name='Категория')
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='children',
        verbose_name='Родительский раздел',
    )
    is_active = models.BooleanField(default=True, verbose_name='Активен')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлён')

    class Meta:
        verbose_name = 'тип публикации'
        verbose_name_plural = 'Типы публикаций'
        ordering = ['category', 'id']

    def __str__(self):
        return self.name


class PublicationTypeField(models.Model):
    """Обязательные/допустимые ключи полей для типа публикации (по правилам ГОСТ)."""

    publication_type = models.ForeignKey(
        'PublicationType',
        on_delete=models.CASCADE,
        related_name='type_fields',
        verbose_name='Тип публикации',
    )
    field_code = models.CharField(max_length=100, verbose_name='Код поля')
    is_required = models.BooleanField(default=True, verbose_name='Обязательное')
    display_order = models.PositiveIntegerField(default=0, verbose_name='Порядок отображения')
    position = models.PositiveIntegerField(default=0, verbose_name='Порядок в мастере')
    is_active = models.BooleanField(default=True, verbose_name='Активен')

    class Meta:
        verbose_name = 'элемент библиографического описания'
        verbose_name_plural = 'Элементы библиографического описания'
        ordering = ['publication_type', 'position']
        constraints = [
            models.UniqueConstraint(
                fields=['publication_type', 'field_code'],
                name='references_publicationtypefield_type_field_unique',
            ),
        ]

    def __str__(self):
        return f'{self.publication_type.code}: {self.field_code}'


class PublicationExample(models.Model):
    """Пример оформления библиографической записи для типа публикации."""

    publication_type = models.ForeignKey(
        'PublicationType',
        on_delete=models.CASCADE,
        related_name='examples',
        verbose_name='Тип публикации',
    )
    variant_title = models.CharField(max_length=255, verbose_name='Название варианта')
    example_text = models.TextField(verbose_name='Текст примера')
    notes = models.TextField(null=True, blank=True, verbose_name='Примечания')
    display_order = models.PositiveIntegerField(default=0, verbose_name='Порядок отображения')
    is_active = models.BooleanField(default=True, verbose_name='Активен')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлён')

    class Meta:
        verbose_name = 'Пример оформления'
        verbose_name_plural = 'Примеры оформления'
        ordering = ['publication_type', 'display_order']
        constraints = [
            models.UniqueConstraint(
                fields=['publication_type', 'variant_title'],
                name='references_publicationexample_type_variant_unique',
            ),
        ]

    def __str__(self):
        return f'{self.publication_type.code}: {self.variant_title}'


# --- Генератор (мастер вопросов) ---

SESSION_DRAFT = 'draft'
SESSION_DONE = 'done'
GENERATOR_SESSION_STATUS_CHOICES = [
    (SESSION_DRAFT, 'Черновик'),
    (SESSION_DONE, 'Завершена'),
]


class GeneratorSession(models.Model):
    """Сессия мастера генерации библиографической записи."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='generator_sessions',
        verbose_name='Владелец',
    )
    publication_type = models.ForeignKey(
        'PublicationType',
        on_delete=models.CASCADE,
        related_name='generator_sessions',
        verbose_name='Тип публикации',
    )
    status = models.CharField(
        max_length=20,
        choices=GENERATOR_SESSION_STATUS_CHOICES,
        default=SESSION_DRAFT,
        verbose_name='Статус',
    )
    current_step = models.PositiveIntegerField(default=0, verbose_name='Текущий шаг')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Обновлён')

    class Meta:
        verbose_name = 'Сессия генератора'
        verbose_name_plural = 'Сессии генератора'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.publication_type.code} #{self.pk} ({self.get_status_display()})'


class GeneratorAnswer(models.Model):
    """Ответ пользователя в рамках сессии генератора."""

    session = models.ForeignKey(
        GeneratorSession,
        on_delete=models.CASCADE,
        related_name='answers',
        verbose_name='Сессия',
    )
    field_code = models.CharField(max_length=100, verbose_name='Код поля')
    value = models.TextField(blank=True, verbose_name='Значение')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Создан')

    class Meta:
        verbose_name = 'Ответ генератора'
        verbose_name_plural = 'Ответы генератора'
        ordering = ['session', 'field_code']
        constraints = [
            models.UniqueConstraint(
                fields=['session', 'field_code'],
                name='references_generatoranswer_session_field_unique',
            ),
        ]

    def __str__(self):
        return f'{self.session_id}: {self.field_code}'


class PublicationTypeTemplate(models.Model):
    """Шаблон подстановки полей для типа публикации (генератор)."""

    publication_type = models.OneToOneField(
        'PublicationType',
        on_delete=models.CASCADE,
        related_name='template',
        verbose_name='Тип публикации',
    )
    template_text = models.TextField(verbose_name='Текст шаблона')

    class Meta:
        verbose_name = 'шаблон оформления'
        verbose_name_plural = 'Шаблоны оформления'

    def __str__(self):
        return f'Шаблон: {self.publication_type.code}'
