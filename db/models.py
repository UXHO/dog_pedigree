from datetime import date, datetime
from typing import Optional

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass

# привязка питон классов к таблицам, классы оьбьясняют SQLAlchemy какой класс соотв-т какой таблице в базе
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    breeds: Mapped[list["Breed"]] = relationship(back_populates="creator")
    dogs: Mapped[list["Dog"]] = relationship(back_populates="creator")


class Breed(Base):
    __tablename__ = "breeds"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    creator: Mapped["User"] = relationship(back_populates="breeds")
    dogs: Mapped[list["Dog"]] = relationship(back_populates="breed")


class Dog(Base):
    __tablename__ = "dogs"
    __table_args__ = (
        CheckConstraint("sex IN ('M', 'F')", name="ck_dogs_sex"),
        CheckConstraint(
            "father_id IS NULL OR mother_id IS NULL OR father_id <> mother_id",
            name="ck_dogs_distinct_parents",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    nickname: Mapped[str] = mapped_column(String(100), nullable=False)
    sex: Mapped[str] = mapped_column(String(1), nullable=False)  # 'M' или 'F'
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    breed_id: Mapped[int] = mapped_column(ForeignKey("breeds.id"), nullable=False)
    father_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dogs.id"), nullable=True)
    mother_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dogs.id"), nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    breed: Mapped["Breed"] = relationship(back_populates="dogs")
    creator: Mapped["User"] = relationship(back_populates="dogs")

    father: Mapped[Optional["Dog"]] = relationship(
        "Dog",
        remote_side="Dog.id",
        foreign_keys=[father_id],
        back_populates="children_as_father",
    )
    mother: Mapped[Optional["Dog"]] = relationship(
        "Dog",
        remote_side="Dog.id",
        foreign_keys=[mother_id],
        back_populates="children_as_mother",
    )
    children_as_father: Mapped[list["Dog"]] = relationship(
        "Dog", foreign_keys=[father_id], back_populates="father"
    )
    children_as_mother: Mapped[list["Dog"]] = relationship(
        "Dog", foreign_keys=[mother_id], back_populates="mother"
    )
