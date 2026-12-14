from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from db import (
    DatabaseManager,
    DuplicateError,
    NotFoundError,
    PedigreeRepository,
    PermissionDeniedError,
    TEST_DB_NAME,
    ValidationError,
    get_database_url,
    upgrade_database,
)


@pytest.fixture(scope="session")
def test_db_manager() -> DatabaseManager:
    test_url = get_database_url(TEST_DB_NAME)
    upgrade_database(test_url)
    manager = DatabaseManager(database_url=test_url, pool_size=10, max_overflow=10)
    yield manager
    manager.dispose()


@pytest.fixture()
def repo(test_db_manager: DatabaseManager) -> PedigreeRepository:
    with test_db_manager.session_scope() as session:
        session.execute(text("UPDATE dogs SET father_id = NULL, mother_id = NULL"))
        session.execute(text("DELETE FROM dogs"))
        session.execute(text("DELETE FROM breeds"))
        session.execute(text("DELETE FROM users"))
    return PedigreeRepository(test_db_manager)


def test_user_registration_and_login(repo: PedigreeRepository) -> None:
    user = repo.register_user("alice", "secret123")
    assert user.id is not None
    assert user.password_hash != "secret123"

    logged_in = repo.authenticate_user("alice", "secret123")
    assert logged_in is not None
    assert logged_in.id == user.id

    assert repo.authenticate_user("alice", "wrong_pass") is None

    with pytest.raises(DuplicateError):
        repo.register_user("alice", "another123")


def test_breed_creation_and_listing(repo: PedigreeRepository) -> None:
    user = repo.register_user("breeder1", "pass1234")
    b1 = repo.create_breed(user.id, "Корги Пемброк", "Короткие лапы, лисья морда")
    b2 = repo.create_breed(user.id, "Акита-ину", "Густая шерсть, закрученный хвост")

    breeds = repo.list_breeds()
    assert [b.name for b in breeds] == [b2.name, b1.name]

    with pytest.raises(DuplicateError):
        repo.create_breed(user.id, "Корги Пемброк", "Дубль")


def test_dog_unique_full_name_and_duplicate_nickname(repo: PedigreeRepository) -> None:
    user = repo.register_user("breeder1", "pass1234")
    breed = repo.create_breed(user.id, "Лабрадор", "Дружелюбный ретривер")

    d1 = repo.create_dog(user.id, breed.id, "Golden Star Alpha", "Рекс", "M")
    d2 = repo.create_dog(user.id, breed.id, "Golden Star Beta", "Рекс", "M")
    assert d1.nickname == d2.nickname == "Рекс"

    with pytest.raises(DuplicateError):
        repo.create_dog(user.id, breed.id, "Golden Star Alpha", "Шарик", "M")


def test_parent_validation_and_anomaly_protection(repo: PedigreeRepository) -> None:
    user = repo.register_user("breeder1", "pass1234")
    breed1 = repo.create_breed(user.id, "Хаски", "Голубые глаза")
    breed2 = repo.create_breed(user.id, "Мопс", "Компактный компаньон")

    male = repo.create_dog(user.id, breed1.id, "North King", "Кинг", "M", date(2020, 1, 1))
    female = repo.create_dog(user.id, breed1.id, "North Queen", "Куин", "F", date(2020, 5, 1))
    other_breed = repo.create_dog(user.id, breed2.id, "Tiny Pug", "Пуг", "M", date(2019, 1, 1))

    # нельзя указать самку отцом
    with pytest.raises(ValidationError):
        repo.create_dog(user.id, breed1.id, "Bad Pup 1", "Пуп", "M", father_id=female.id)

    # нельзя указать самца матерю
    with pytest.raises(ValidationError):
        repo.create_dog(user.id, breed1.id, "Bad Pup 2", "Пуп", "F", mother_id=male.id)

    # нельзя указать родителя другой породы
    with pytest.raises(ValidationError):
        repo.create_dog(user.id, breed1.id, "Bad Pup 3", "Пуп", "M", father_id=other_breed.id)

    # родитель не может быть младше щенка
    with pytest.raises(ValidationError):
        repo.create_dog(
            user.id, breed1.id, "Time Traveler", "Тайм", "M", date(2019, 1, 1), father_id=male.id
        )


def test_database_level_constraints_and_trigger(
    repo: PedigreeRepository, test_db_manager: DatabaseManager
) -> None:
    # проверка что даже прямой SQL-запрос в обход блокируется БД
    user = repo.register_user("u1", "pass1234")
    breed = repo.create_breed(user.id, "Бигль", "Охотничья порода")
    dog = repo.create_dog(user.id, breed.id, "Beagle One", "Бим", "M")

    # CHECK constraint на пол
    with pytest.raises((IntegrityError, OperationalError)):
        with test_db_manager.session_scope() as session:
            session.execute(text("UPDATE dogs SET sex = 'X' WHERE id = :id"), {"id": dog.id})

    # trg_dogs_before_update запрещает делать собаку родителем самой себе
    with pytest.raises(OperationalError):
        with test_db_manager.session_scope() as session:
            session.execute(
                text("UPDATE dogs SET father_id = :id WHERE id = :id"), {"id": dog.id}
            )


def test_permissions_for_edit_and_delete(repo: PedigreeRepository) -> None:
    breed_owner = repo.register_user("breed_owner", "pass1234")
    dog_owner = repo.register_user("dog_owner", "pass1234")
    stranger = repo.register_user("stranger", "pass1234")

    breed = repo.create_breed(breed_owner.id, "Шпиц", "Пушистый комочек")
    dog = repo.create_dog(dog_owner.id, breed.id, "Fluffy Cloud One", "Пушок", "M")

    # чужой пользователь не может ни редактировать ни удалять
    with pytest.raises(PermissionDeniedError):
        repo.update_dog(stranger.id, dog.id, nickname="Взлом")
    with pytest.raises(PermissionDeniedError):
        repo.delete_dog(stranger.id, dog.id)

    # автор собаки может редактировать но не может удалять
    updated = repo.update_dog(dog_owner.id, dog.id, nickname="Пушистик")
    assert updated.nickname == "Пушистик"
    with pytest.raises(PermissionDeniedError):
        repo.delete_dog(dog_owner.id, dog.id)

    # автор породы может редактировать и удалять
    updated_by_breed_owner = repo.update_dog(breed_owner.id, dog.id, nickname="Облачко")
    assert updated_by_breed_owner.nickname == "Облачко"

    repo.delete_dog(breed_owner.id, dog.id)
    with pytest.raises(NotFoundError):
        repo.get_dog_details(dog.id)


def test_pedigree_and_safe_delete_stored_procedures(repo: PedigreeRepository) -> None:
    user = repo.register_user("breeder", "pass1234")
    breed = repo.create_breed(user.id, "Овчарка", "Служебная порода")

    grandpa = repo.create_dog(user.id, breed.id, "Grandpa Rex", "Дед", "M", date(2015, 1, 1))
    grandma = repo.create_dog(user.id, breed.id, "Grandma Nora", "Баба", "F", date(2015, 2, 1))
    father = repo.create_dog(
        user.id, breed.id, "Father Max", "Макс", "M", date(2018, 3, 1), grandpa.id, grandma.id
    )
    mother = repo.create_dog(user.id, breed.id, "Mother Bella", "Белла", "F", date(2018, 4, 1))
    puppy = repo.create_dog(
        user.id, breed.id, "Puppy Leo", "Лео", "M", date(2022, 5, 1), father.id, mother.id
    )

    # проверяем родителей и потомков
    details = repo.get_dog_details(father.id)
    assert details["father"].id == grandpa.id
    assert details["mother"].id == grandma.id
    assert [c.id for c in details["children"]] == [puppy.id]

    # вызов рекурсивной хранимой процедуры get_pedigree
    pedigree = repo.get_pedigree(puppy.id, max_depth=3)
    by_gen = {row["full_name"]: row["generation"] for row in pedigree}
    assert by_gen == {
        "Puppy Leo": 0,
        "Father Max": 1,
        "Mother Bella": 1,
        "Grandpa Rex": 2,
        "Grandma Nora": 2,
    }

    # удаление отца через хранимую процедуру delete_dog_safe
    repo.delete_dog(user.id, father.id)
    puppy_details = repo.get_dog_details(puppy.id)
    assert puppy_details["father"] is None
    assert puppy_details["mother"].id == mother.id


def test_sql_injection_protection(repo: PedigreeRepository) -> None:
    user = repo.register_user("admin", "supersecret")
    payload = "admin' OR '1'='1"

    assert repo.authenticate_user(payload, "anything") is None

    breed = repo.create_breed(user.id, "Такса'; DROP TABLE dogs; --", "Длинная спина")
    dog = repo.create_dog(user.id, breed.id, "Dog'; DELETE FROM users; --", "Сосиска", "M")
    assert repo.get_dog_details(dog.id)["dog"].full_name == "Dog'; DELETE FROM users; --"
    assert repo.get_user_by_id(user.id) is not None


def test_transaction_rollback_on_error(
    repo: PedigreeRepository, test_db_manager: DatabaseManager
) -> None:
    user = repo.register_user("tx_user", "pass1234")

    with pytest.raises(RuntimeError):
        with test_db_manager.session_scope() as session:
            session.execute(
                text(
                    "INSERT INTO breeds (name, description, created_by) "
                    "VALUES (:name, :desc, :uid)"
                ),
                {"name": "Временная порода", "desc": "Должна откатиться", "uid": user.id},
            )
            raise RuntimeError("Искусственный сбой внутри транзакции")

    assert repo.list_breeds() == []


def test_multithreaded_concurrent_access(repo: PedigreeRepository) -> None:
    user = repo.register_user("mt_user", "pass1234")
    breed = repo.create_breed(user.id, "Пудель", "Умная кудрявая порода")

    def worker(idx: int) -> int:
        dog = repo.create_dog(
            user_id=user.id,
            breed_id=breed.id,
            full_name=f"Concurrent Poodle #{idx}",
            nickname="Пудель",
            sex="M" if idx % 2 == 0 else "F",
        )
        details = repo.get_dog_details(dog.id)
        return details["dog"].id

    with ThreadPoolExecutor(max_workers=10) as executor:
        ids = list(executor.map(worker, range(20)))

    assert len(set(ids)) == 20
    assert len(repo.list_dogs_by_breed(breed.id)) == 20
