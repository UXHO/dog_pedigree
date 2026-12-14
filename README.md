# DogPedigree - модуль работы с БД для учёта пород и родословных собак

Модуль работы с БД MariaDB для веб-приложения заводчиков породистых собак.

## Что использовалось
* Python 3.11, SQLAlchemy 2, PyMySQL
* MariaDB (схема в 3НФ, ограничения CHECK, триггер, хранимые процедуры)
* Alembic (миграции схемы БД)
* Pytest (модульные тесты)
* Flask + Bootstrap + Graphviz (демонстрационный веб-интерфейс и визуализация родословной)

## Установка и запуск

1. Создать базу данных в MariaDB:
   ```sql
   CREATE DATABASE dogs_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE DATABASE dogs_test_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Установить зависимости:
   ```bash
   pip install -r requirements.txt
   ```
3. Если надо заможно задать параметры подключения через переменные окружения (`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_NAME`) или в `db/config.py`.
4. Применение миграций:
   ```bash
   alembic upgrade head
   ```
5. Запустить тесты:
   ```bash
   python -m pytest -v
   ```
6. Запуститб веб-интерфейс (для родословной нужен Graphviz):
   ```bash
   python web/app.py
   ```