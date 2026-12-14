import os
import sys
import uuid
from datetime import date
from pathlib import Path

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from graphviz import Digraph
from graphviz.backend.execute import ExecutableNotFound
from werkzeug.utils import secure_filename

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

GRAPHVIZ_WIN_BIN = Path(r"C:\Program Files\Graphviz\bin")
if GRAPHVIZ_WIN_BIN.exists() and str(GRAPHVIZ_WIN_BIN) not in os.environ.get("PATH", ""):
    os.environ["PATH"] += os.pathsep + str(GRAPHVIZ_WIN_BIN)

from db import (
    DatabaseError,
    DatabaseManager,
    PedigreeRepository,
    upgrade_database,
)

UPLOAD_DIR = Path(__file__).resolve().parent / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-me")

upgrade_database()
db_manager = DatabaseManager()
repo = PedigreeRepository(db_manager)


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return repo.get_user_by_id(user_id)


@app.context_processor
def inject_user():
    return {"current_user": get_current_user()}


def save_uploaded_photo(file_storage) -> str | None:
    if not file_storage or not file_storage.filename:
        return None
    filename = secure_filename(file_storage.filename)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise DatabaseError("Допустимы только изображения: png, jpg, jpeg, gif, webp.")
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(UPLOAD_DIR / unique_name)
    return url_for("static", filename=f"uploads/{unique_name}")


def parse_optional_int(value: str | None) -> int | None:
    if not value or not value.strip():
        return None
    return int(value)


def parse_optional_date(value: str | None) -> date | None:
    if not value or not value.strip():
        return None
    return date.fromisoformat(value.strip())


def build_pedigree_svg(dog_id: int, children: list) -> tuple[str | None, str | None]:
    # строит интерактивное дерево родословной с помощью Graphviz
    pedigree_rows = repo.get_pedigree(dog_id, max_depth=4)
    dot = Digraph(comment="Pedigree", format="svg")
    dot.attr(rankdir="TB", bgcolor="transparent")
    dot.attr("node", shape="box", style="rounded,filled", fontname="Arial", fontsize="11")
    dot.attr("edge", color="#6c757d", arrowsize="0.8")

    known_ids = set()
    for row in pedigree_rows:
        nid = str(row["id"])
        known_ids.add(row["id"])
        sex_label = "♂" if row["sex"] == "M" else "♀"
        fill = "#dbeafe" if row["sex"] == "M" else "#fce7f3"
        border = "#f59e0b" if row["id"] == dog_id else "#94a3b8"
        penwidth = "2.5" if row["id"] == dog_id else "1.2"
        label = f"{row['full_name']}\n«{row['nickname']}» ({sex_label})"
        dot.node(
            nid,
            label=label,
            fillcolor=fill,
            color=border,
            penwidth=penwidth,
            URL=url_for("dog_detail", dog_id=row["id"]),
        )

    for row in pedigree_rows:
        if row["father_id"] in known_ids:
            dot.edge(str(row["father_id"]), str(row["id"]), label="отец", fontsize="9")
        if row["mother_id"] in known_ids:
            dot.edge(str(row["mother_id"]), str(row["id"]), label="мать", fontsize="9")

    # добавляет прямых потомков вниз по дереву
    for child in children:
        cid = str(child.id)
        sex_label = "♂" if child.sex == "M" else "♀"
        fill = "#e0f2fe" if child.sex == "M" else "#fdf2f8"
        dot.node(
            cid,
            label=f"{child.full_name}\n«{child.nickname}» ({sex_label})",
            fillcolor=fill,
            color="#94a3b8",
            style="rounded,filled,dashed",
            URL=url_for("dog_detail", dog_id=child.id),
        )
        dot.edge(str(dog_id), cid, label="потомок", fontsize="9", style="dashed")

    try:
        svg_bytes = dot.pipe(format="svg")
        svg_text = svg_bytes.decode("utf-8")
        # убирает заголовок, чтобы вставить SVG в HTML
        svg_start = svg_text.find("<svg")
        return (svg_text[svg_start:] if svg_start != -1 else svg_text), None
    except ExecutableNotFound:
        return None, (
            "Программа Graphviz не установлена "
            "Установите её и перезапустите сервер."
        )


# маршруты
@app.route("/")
def index():
    breeds = repo.list_breeds()
    return render_template("index.html", breeds=breeds)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        try:
            user = repo.register_user(username, password)
            session["user_id"] = user.id
            flash(f"Добро пожаловать, {user.username}!", "success")
            return redirect(url_for("index"))
        except DatabaseError as e:
            flash(str(e), "danger")
    return render_template("auth.html", mode="register")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = repo.authenticate_user(username, password)
        if user:
            session["user_id"] = user.id
            flash(f"Вы вошли как {user.username}.", "success")
            return redirect(url_for("index"))
        flash("Неверный логин или пароль.", "danger")
    return render_template("auth.html", mode="login")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("index"))


@app.route("/breeds/new", methods=["POST"])
def create_breed():
    user = get_current_user()
    if not user:
        flash("Добавлять породы могут только зарегистрированные пользователи.", "warning")
        return redirect(url_for("login"))

    try:
        breed = repo.create_breed(
            user_id=user.id,
            name=request.form.get("name", ""),
            description=request.form.get("description", ""),
        )
        flash(f"Порода «{breed.name}» добавлена.", "success")
        return redirect(url_for("breed_detail", breed_id=breed.id))
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("index"))


@app.route("/breeds/<int:breed_id>")
def breed_detail(breed_id: int):
    try:
        breed = repo.get_breed(breed_id)
        dogs = repo.list_dogs_by_breed(breed_id)
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("index"))
    return render_template("breed.html", breed=breed, dogs=dogs)


@app.route("/breeds/<int:breed_id>/dogs/new", methods=["GET", "POST"])
def create_dog(breed_id: int):
    user = get_current_user()
    if not user:
        flash("Добавлять собак могут только зарегистрированные пользователи.", "warning")
        return redirect(url_for("login"))

    try:
        breed = repo.get_breed(breed_id)
        breed_dogs = repo.list_dogs_by_breed(breed_id)
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("index"))

    if request.method == "POST":
        try:
            uploaded_url = save_uploaded_photo(request.files.get("photo_file"))
            photo_url = uploaded_url or request.form.get("photo_url", "").strip() or None

            dog = repo.create_dog(
                user_id=user.id,
                breed_id=breed_id,
                full_name=request.form.get("full_name", ""),
                nickname=request.form.get("nickname", ""),
                sex=request.form.get("sex", "M"),
                birth_date=parse_optional_date(request.form.get("birth_date")),
                father_id=parse_optional_int(request.form.get("father_id")),
                mother_id=parse_optional_int(request.form.get("mother_id")),
                photo_url=photo_url,
            )
            flash(f"Собака «{dog.full_name}» добавлена!", "success")
            return redirect(url_for("dog_detail", dog_id=dog.id))
        except (DatabaseError, ValueError) as e:
            flash(str(e), "danger")

    males = [d for d in breed_dogs if d.sex == "M"]
    females = [d for d in breed_dogs if d.sex == "F"]
    return render_template(
        "dog_form.html",
        breed=breed,
        dog=None,
        males=males,
        females=females,
    )


@app.route("/dogs/<int:dog_id>")
def dog_detail(dog_id: int):
    try:
        details = repo.get_dog_details(dog_id)
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("index"))

    pedigree_svg, graphviz_error = build_pedigree_svg(dog_id, details["children"])
    return render_template(
        "dog_detail.html",
        dog=details["dog"],
        breed=details["breed"],
        father=details["father"],
        mother=details["mother"],
        children=details["children"],
        pedigree_svg=pedigree_svg,
        graphviz_error=graphviz_error,
    )


@app.route("/dogs/<int:dog_id>/edit", methods=["GET", "POST"])
def edit_dog(dog_id: int):
    user = get_current_user()
    if not user:
        flash("Войдите в аккаунт для редактирования.", "warning")
        return redirect(url_for("login"))

    try:
        details = repo.get_dog_details(dog_id)
        dog = details["dog"]
        breed = details["breed"]
        breed_dogs = repo.list_dogs_by_breed(breed.id)
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("index"))

    if user.id not in (dog.created_by, breed.created_by):
        flash("У вас нет прав на редактирование этой собаки.", "danger")
        return redirect(url_for("dog_detail", dog_id=dog_id))

    if request.method == "POST":
        try:
            uploaded_url = save_uploaded_photo(request.files.get("photo_file"))
            form_url = request.form.get("photo_url", "").strip()
            photo_url = uploaded_url if uploaded_url else (form_url or None)

            repo.update_dog(
                user_id=user.id,
                dog_id=dog_id,
                full_name=request.form.get("full_name", ""),
                nickname=request.form.get("nickname", ""),
                sex=request.form.get("sex", dog.sex),
                birth_date=parse_optional_date(request.form.get("birth_date")),
                father_id=parse_optional_int(request.form.get("father_id")),
                mother_id=parse_optional_int(request.form.get("mother_id")),
                photo_url=photo_url,
            )
            flash("Данные собаки обновлены.", "success")
            return redirect(url_for("dog_detail", dog_id=dog_id))
        except (DatabaseError, ValueError) as e:
            flash(str(e), "danger")

    males = [d for d in breed_dogs if d.sex == "M" and d.id != dog.id]
    females = [d for d in breed_dogs if d.sex == "F" and d.id != dog.id]
    return render_template(
        "dog_form.html",
        breed=breed,
        dog=dog,
        males=males,
        females=females,
    )


@app.route("/dogs/<int:dog_id>/delete", methods=["POST"])
def delete_dog(dog_id: int):
    user = get_current_user()
    if not user:
        flash("Войдите в аккаунт.", "warning")
        return redirect(url_for("login"))

    try:
        details = repo.get_dog_details(dog_id)
        breed_id = details["breed"].id
        repo.delete_dog(user.id, dog_id)
        flash("Собака удалена.", "info")
        return redirect(url_for("breed_detail", breed_id=breed_id))
    except DatabaseError as e:
        flash(str(e), "danger")
        return redirect(url_for("dog_detail", dog_id=dog_id))


if __name__ == "__main__":
    app.run(debug=True)
