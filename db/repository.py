from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from db.engine import DatabaseManager
from db.exceptions import (
    DatabaseError,
    DuplicateError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from db.models import Breed, Dog, User


class PedigreeRepository:
    # Главный класс: аккаунты, породы, собаки, права, транзакции и процедуры

    def __init__(self, db_manager: DatabaseManager | None = None):
        self.db = db_manager or DatabaseManager()

    # система аккаунтов
    def register_user(self, username: str, password: str) -> User:
        username = username.strip()
        if not username:
            raise ValidationError("Логин не может быть пустым.")
        if len(password) < 4:
            raise ValidationError("Пароль должен содержать минимум 4 символа.")

        password_hash = generate_password_hash(password)
        try:
            with self.db.session_scope() as session:
                user = User(username=username, password_hash=password_hash)
                session.add(user)
                session.flush()
                return user
        except IntegrityError as exc:
            self._handle_integrity_error(exc, "Пользователь с таким логином уже существует.")

    def authenticate_user(self, username: str, password: str) -> User | None:
        with self.db.session_scope() as session:
            stmt = select(User).where(User.username == username.strip())
            user = session.scalar(stmt)
            if user and check_password_hash(user.password_hash, password):
                return user
            return None

    def get_user_by_id(self, user_id: int) -> User | None:
        with self.db.session_scope() as session:
            return session.get(User, user_id)

    # система пород
    def create_breed(self, user_id: int, name: str, description: str) -> Breed:
        name = name.strip()
        description = description.strip()
        if not name:
            raise ValidationError("Название породы не может быть пустым.")
        if not description:
            raise ValidationError("Описание характерных особенностей не может быть пустым.")

        try:
            with self.db.session_scope() as session:
                if not session.get(User, user_id):
                    raise NotFoundError("Пользователь не найден.")
                breed = Breed(name=name, description=description, created_by=user_id)
                session.add(breed)
                session.flush()
                return breed
        except IntegrityError as exc:
            self._handle_integrity_error(exc, "Порода с таким названием уже существует.")

    def list_breeds(self) -> list[Breed]:
        with self.db.session_scope() as session:
            stmt = select(Breed).options(joinedload(Breed.creator)).order_by(Breed.name)
            return list(session.scalars(stmt).all())

    def get_breed(self, breed_id: int) -> Breed:
        with self.db.session_scope() as session:
            stmt = (
                select(Breed)
                .options(joinedload(Breed.creator))
                .where(Breed.id == breed_id)
            )
            breed = session.scalar(stmt)
            if not breed:
                raise NotFoundError("Порода не найдена.")
            return breed

    # система собак
    def create_dog(
        self,
        user_id: int,
        breed_id: int,
        full_name: str,
        nickname: str,
        sex: str,
        birth_date: date | None = None,
        father_id: int | None = None,
        mother_id: int | None = None,
        photo_url: str | None = None,
    ) -> Dog:
        full_name = full_name.strip()
        nickname = nickname.strip()
        sex = sex.strip().upper()

        if not full_name:
            raise ValidationError("Полное имя собаки не может быть пустым.")
        if not nickname:
            raise ValidationError("Кличка собаки не может быть пустой.")
        if sex not in ("M", "F"):
            raise ValidationError("Пол собаки должен быть 'M' (кобель) или 'F' (сука).")

        try:
            with self.db.session_scope() as session:
                if not session.get(User, user_id):
                    raise NotFoundError("Пользователь не найден.")
                if not session.get(Breed, breed_id):
                    raise NotFoundError("Порода не найдена.")

                self._validate_parents(
                    session=session,
                    breed_id=breed_id,
                    birth_date=birth_date,
                    father_id=father_id,
                    mother_id=mother_id,
                    dog_id=None,
                )

                dog = Dog(
                    full_name=full_name,
                    nickname=nickname,
                    sex=sex,
                    birth_date=birth_date,
                    photo_url=photo_url.strip() if photo_url else None,
                    breed_id=breed_id,
                    father_id=father_id,
                    mother_id=mother_id,
                    created_by=user_id,
                )
                session.add(dog)
                session.flush()
                return dog
        except IntegrityError as exc:
            self._handle_integrity_error(exc, "Собака с таким полным именем уже существует.")

    def list_dogs_by_breed(self, breed_id: int) -> list[Dog]:
        with self.db.session_scope() as session:
            if not session.get(Breed, breed_id):
                raise NotFoundError("Порода не найдена.")
            stmt = (
                select(Dog)
                .options(
                    joinedload(Dog.breed),
                    joinedload(Dog.creator),
                    joinedload(Dog.father),
                    joinedload(Dog.mother),
                )
                .where(Dog.breed_id == breed_id)
                .order_by(Dog.full_name)
            )
            return list(session.scalars(stmt).all())

    def get_dog_details(self, dog_id: int) -> dict[str, Any]:
        # возвращает собаку, её породу, родителей и всех потомков
        with self.db.session_scope() as session:
            stmt = (
                select(Dog)
                .options(
                    joinedload(Dog.breed),
                    joinedload(Dog.creator),
                    joinedload(Dog.father),
                    joinedload(Dog.mother),
                )
                .where(Dog.id == dog_id)
            )
            dog = session.scalar(stmt)
            if not dog:
                raise NotFoundError("Собака не найдена.")

            children_stmt = (
                select(Dog)
                .where(or_(Dog.father_id == dog_id, Dog.mother_id == dog_id))
                .order_by(Dog.birth_date, Dog.full_name)
            )
            children = list(session.scalars(children_stmt).all())

            return {
                "dog": dog,
                "breed": dog.breed,
                "father": dog.father,
                "mother": dog.mother,
                "children": children,
            }

    def update_dog(
        self,
        user_id: int,
        dog_id: int,
        full_name: str | None = None,
        nickname: str | None = None,
        sex: str | None = None,
        birth_date: date | None = ...,  # type: ignore[assignment]
        father_id: int | None = ...,  # type: ignore[assignment]
        mother_id: int | None = ...,  # type: ignore[assignment]
        photo_url: str | None = ...,  # type: ignore[assignment]
    ) -> Dog:
        try:
            with self.db.session_scope() as session:
                stmt = select(Dog).options(joinedload(Dog.breed)).where(Dog.id == dog_id)
                dog = session.scalar(stmt)
                if not dog:
                    raise NotFoundError("Собака не найдена.")

                if user_id not in (dog.created_by, dog.breed.created_by):
                    raise PermissionDeniedError(
                        "Редактировать собаку может только её автор или создатель породы."
                    )

                new_full_name = dog.full_name if full_name is None else full_name.strip()
                new_nickname = dog.nickname if nickname is None else nickname.strip()
                new_sex = dog.sex if sex is None else sex.strip().upper()
                new_birth_date = dog.birth_date if birth_date is ... else birth_date
                new_father_id = dog.father_id if father_id is ... else father_id
                new_mother_id = dog.mother_id if mother_id is ... else mother_id
                new_photo_url = (
                    dog.photo_url
                    if photo_url is ...
                    else (photo_url.strip() if photo_url else None)
                )

                if not new_full_name:
                    raise ValidationError("Полное имя собаки не может быть пустым.")
                if not new_nickname:
                    raise ValidationError("Кличка собаки не может быть пустой.")
                if new_sex not in ("M", "F"):
                    raise ValidationError("Пол собаки должен быть 'M' или 'F'.")

                self._validate_parents(
                    session=session,
                    breed_id=dog.breed_id,
                    birth_date=new_birth_date,
                    father_id=new_father_id,
                    mother_id=new_mother_id,
                    dog_id=dog.id,
                )

                dog.full_name = new_full_name
                dog.nickname = new_nickname
                dog.sex = new_sex
                dog.birth_date = new_birth_date
                dog.father_id = new_father_id
                dog.mother_id = new_mother_id
                dog.photo_url = new_photo_url
                session.flush()
                return dog
        except IntegrityError as exc:
            self._handle_integrity_error(exc, "Собака с таким полным именем уже существует.")
        except OperationalError as exc:
            raise ValidationError(str(exc.orig)) from exc

    def delete_dog(self, user_id: int, dog_id: int) -> None:
        # удалить собаку может только автор породы (через хранимую процедуру в транзакции)
        with self.db.session_scope() as session:
            stmt = select(Dog).options(joinedload(Dog.breed)).where(Dog.id == dog_id)
            dog = session.scalar(stmt)
            if not dog:
                raise NotFoundError("Собака не найдена.")

            if dog.breed.created_by != user_id:
                raise PermissionDeniedError(
                    "Удалять собак этой породы может только создатель породы."
                )

            raw_conn = session.connection().connection
            with raw_conn.cursor() as cursor:
                cursor.callproc("delete_dog_safe", (dog_id,))
                while cursor.nextset():
                    pass

    def get_pedigree(self, dog_id: int, max_depth: int = 4) -> list[dict[str, Any]]:
        # вызывает хранимую процедуру get_pedigree на сервере MariaDB
        if max_depth < 0:
            raise ValidationError("Глубина родословной не может быть отрицательной.")

        with self.db.session_scope() as session:
            if not session.get(Dog, dog_id):
                raise NotFoundError("Собака не найдена.")

            raw_conn = session.connection().connection
            with raw_conn.cursor() as cursor:
                cursor.callproc("get_pedigree", (dog_id, max_depth))
                columns = [col[0] for col in cursor.description]
                rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
                while cursor.nextset():
                    pass
                return rows

    def _validate_parents(
        self,
        session: Session,
        breed_id: int,
        birth_date: date | None,
        father_id: int | None,
        mother_id: int | None,
        dog_id: int | None,
    ) -> None:
        if father_id is not None and mother_id is not None and father_id == mother_id:
            raise ValidationError("Отец и мать не могут быть одной и той же собакой.")

        if father_id is not None:
            if dog_id is not None and father_id == dog_id:
                raise ValidationError("Собака не может быть отцом самой себе.")
            father = session.get(Dog, father_id)
            if not father:
                raise NotFoundError("Указанный отец не найден.")
            if father.sex != "M":
                raise ValidationError("Отцом может быть только кобель (sex='M').")
            if father.breed_id != breed_id:
                raise ValidationError("Отец должен принадлежать к той же породе.")
            if birth_date and father.birth_date and father.birth_date >= birth_date:
                raise ValidationError("Отец должен быть старше потомка.")

        if mother_id is not None:
            if dog_id is not None and mother_id == dog_id:
                raise ValidationError("Собака не может быть матерью самой себе.")
            mother = session.get(Dog, mother_id)
            if not mother:
                raise NotFoundError("Указанная мать не найдена.")
            if mother.sex != "F":
                raise ValidationError("Матерью может быть только сука (sex='F').")
            if mother.breed_id != breed_id:
                raise ValidationError("Мать должна принадлежать к той же породе.")
            if birth_date and mother.birth_date and mother.birth_date >= birth_date:
                raise ValidationError("Мать должна быть старше потомка.")

    @staticmethod
    def _handle_integrity_error(exc: IntegrityError, duplicate_message: str) -> None:
        orig_args = getattr(exc.orig, "args", ())
        if orig_args and orig_args[0] == 1062:
            raise DuplicateError(duplicate_message) from exc
        raise DatabaseError(f"Ошибка целостности базы данных: {exc.orig}") from exc
