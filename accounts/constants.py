# Роли системы (для choices и проверок доступа)
ROLE_SUPERADMIN = 'superadmin'
ROLE_SPECIALIST = 'specialist'
ROLE_EMPLOYEE = 'employee'
ROLE_STUDENT = 'student'

ROLE_CHOICES = [
    (ROLE_SUPERADMIN, 'СуперАдминистратор'),
    (ROLE_SPECIALIST, 'Специалист'),
    (ROLE_EMPLOYEE, 'Сотрудник'),
    (ROLE_STUDENT, 'Студент'),
]

# Порядок «выше по иерархии» (для проверки «роль не выше X»)
ROLE_ORDER = {
    ROLE_SUPERADMIN: 4,
    ROLE_SPECIALIST: 3,
    ROLE_EMPLOYEE: 2,
    ROLE_STUDENT: 1,
}
