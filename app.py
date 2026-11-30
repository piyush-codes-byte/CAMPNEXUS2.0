import os, uuid, sqlite3
from flask import Flask, render_template, request, redirect, session, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "campnexus_local_secret_key")
KINDS = ("academics", "announcements", "resources", "library", "forums")  # section details live in index.html
COLS = ("title", "description", "subject_code", "semester", "author_name", "subject_id", "parent")
os.makedirs("static/uploads", exist_ok=True)
db = sqlite3.connect("campnexus.db", check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript("create table if not exists users(username text primary key collate nocase, password, role);"
                 f"create table if not exists items(id primary key, kind, author, filename, {','.join(COLS)})")
db.execute("insert or ignore into users values('admin', ?, 'admin')", (generate_password_hash("Admin@12345"),))
db.commit()

def q(sql, *args):
    with db:  # commits automatically
        return db.execute(sql, args).fetchall()

def render(page, **kw):
    return render_template("index.html", page=page, user=session.get("user"), role=session.get("role"), **kw)

@app.route("/")
def home():
    page, s = request.args.get("page", "home"), f"%{request.args.get('search', '')}%"
    if page not in KINDS:
        return render("home")
    return render(page, replies=q("select * from items where parent != ''"),
                  data=q("select * from items where kind=? and parent='' and title||description||author_name||subject_code like ?", page, s))

@app.route("/<mode>", methods=["GET", "POST"])
def auth(mode):
    if mode not in ("login", "register"):
        abort(404)
    if request.method == "GET":
        return render(mode)
    name, pw = request.form["username"].strip(), request.form["password"]
    u = q("select * from users where username=?", name)
    if mode == "register":
        if not name or len(pw) < 8 or u:
            return "Username taken, empty, or password shorter than 8 characters."
        q("insert into users values(?, ?, 'student')", name, generate_password_hash(pw))
        return redirect("/login")
    session.clear()
    if not u or not check_password_hash(u[0]["password"], pw):
        return "Invalid username or password."
    session.update(user=u[0]["username"], role=u[0]["role"])
    return redirect("/")

@app.route("/logout")
def logout():
    return session.clear() or redirect("/")

@app.route("/subject/<sid>")
def subject(sid):
    sub = (q("select * from items where id=? and kind='academics'", sid) or abort(404))[0]
    return render("subject", subject=sub, data=q("select * from items where subject_id=?", sid))

@app.route("/add/<kind>", methods=["POST"])
def add(kind):
    if kind not in KINDS:
        abort(404)
    if "user" not in session:
        return redirect("/login")
    if kind != "forums" and session.get("role") != "admin":
        abort(403)  # students may only post in forums
    f = {c: request.form.get(c, "").strip() for c in COLS}
    if not (f["title"] or f["parent"] and f["description"]):
        return "Title is required."
    f.update(id=str(uuid.uuid4()), kind=kind, author="Anonymous" if f["parent"] else session["user"], filename="")
    if kind in ("resources", "library"):  # admin-uploaded PDFs
        doc = request.files.get("document")
        if not doc or not doc.filename.lower().endswith(".pdf") or not secure_filename(doc.filename):
            return "Please select a valid PDF file."
        f["filename"] = f"{uuid.uuid4()}_{secure_filename(doc.filename)}"
        doc.save(os.path.join("static/uploads", f["filename"]))
    q(f"insert into items({','.join(f)}) values({','.join('?' * len(f))})", *f.values())
    return redirect(f"/subject/{f['subject_id']}" if f["subject_id"] else f"/?page={kind}")

@app.route("/delete/<iid>")
def delete(iid):
    if session.get("role") != "admin":
        abort(403)
    i = (q("select * from items where id=?", iid) or abort(404))[0]
    if i["filename"] and os.path.exists(p := os.path.join("static/uploads", i["filename"])):
        os.remove(p)
    q("delete from items where id=? or parent=?", iid, iid)  # also removes replies
    return redirect(f"/subject/{i['subject_id']}" if i["subject_id"] else f"/?page={i['kind']}")

if __name__ == "__main__":
    app.run(debug=True)
