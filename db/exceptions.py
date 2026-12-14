class DatabaseError(Exception):
    """Базовая ошибка модуля БД"""


class DuplicateError(DatabaseError):
    """Попытка создать запись с уже существующим уникальным полем"""


class NotFoundError(DatabaseError):
    """Запрошенная сущность не найдена"""


class PermissionDeniedError(DatabaseError):
    """У пользователя нет прав на это действие"""


class ValidationError(DatabaseError):
    """Нарушение правил предметной области (пол родителя, дата рождения и тд.)"""
