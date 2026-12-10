import os
import secrets
import hmac
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

database_path = Path(__file__).resolve().parent / "reservations.db"

app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{database_path}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


class Reservation(db.Model):
    __tablename__ = "reservations"

    id = db.Column(db.Integer, primary_key=True)
    passengerName = db.Column(db.Text, nullable=False)
    seatRow = db.Column(db.Integer, nullable=False)
    seatColumn = db.Column(db.Integer, nullable=False)
    eTicketNumber = db.Column(db.Text, nullable=False)
    created = db.Column(db.DateTime, server_default=db.func.current_timestamp())


class Admin(db.Model):
    __tablename__ = "admins"

    username = db.Column(db.Text, primary_key=True)
    password = db.Column(db.Text, nullable=False)


def get_cost_matrix():
    cost_matrix = [[100, 75, 50, 100] for row in range(12)]
    return cost_matrix


def get_seating_chart():
    seating_chart = [["Available" for column in range(4)]
                     for row in range(12)]

    reservations = Reservation.query.all()

    for reservation in reservations:
        seating_chart[reservation.seatRow][reservation.seatColumn] = "Reserved"

    return seating_chart


def get_total_sales():
    cost_matrix = get_cost_matrix()
    total = 0

    for reservation in Reservation.query.all():
        total += cost_matrix[reservation.seatRow][reservation.seatColumn]

    return total


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/reserve", methods=["GET", "POST"])
def reserve():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()

        try:
            row = int(request.form["row"]) - 1
            column = int(request.form["column"]) - 1
        except (ValueError, KeyError):
            flash("Please select a valid seat.")
            return redirect(url_for("reserve"))

        if not first_name or not last_name:
            flash("Please enter your first and last name.")
            return redirect(url_for("reserve"))

        if not (0 <= row < 12 and 0 <= column < 4):
            flash("Invalid seat selection.")
            return redirect(url_for("reserve"))

        existing = Reservation.query.filter_by(
            seatRow=row, seatColumn=column
        ).first()

        if existing:
            flash("This seat is already reserved.")
            return redirect(url_for("reserve"))

        code = secrets.token_hex(8).upper()
        passenger = first_name + " " + last_name

        reservation = Reservation(
            passengerName=passenger,
            seatRow=row,
            seatColumn=column,
            eTicketNumber=code
        )

        db.session.add(reservation)

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Unable to reserve this seat. Please try again.")
            return redirect(url_for("reserve"))

        return render_template(
            "confirmation.html",
            name=passenger,
            code=code,
            row=row + 1,
            column="ABCD"[column],
            price=get_cost_matrix()[row][column]
        )

    return render_template(
        "reserve.html",
        seating_chart=get_seating_chart(),
        cost_matrix=get_cost_matrix()
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        admin = db.session.get(Admin, username)

        if admin:
            if admin.password.startswith(("scrypt:", "pbkdf2:")):
                valid = check_password_hash(admin.password, password)
            else:
                valid = hmac.compare_digest(
                    admin.password.encode(), password.encode()
                )

                if valid:
                    admin.password = generate_password_hash(password)
                    db.session.commit()

            if valid:
                session.clear()
                session["admin"] = username
                return redirect(url_for("admin_dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


@app.route("/admin")
def admin_dashboard():
    if "admin" not in session:
        return redirect(url_for("login"))

    return render_template(
        "admin.html",
        seating_chart=get_seating_chart(),
        reservations=Reservation.query.order_by(
            Reservation.seatRow, Reservation.seatColumn
        ).all(),
        total_sales=get_total_sales(),
        cost_matrix=get_cost_matrix()
    )


@app.route("/delete/<int:reservation_id>", methods=["POST"])
def delete_reservation(reservation_id):
    if "admin" not in session:
        return redirect(url_for("login"))

    reservation = db.session.get(Reservation, reservation_id)

    if reservation:
        db.session.delete(reservation)
        db.session.commit()
        flash("Reservation deleted successfully.")

    return redirect(url_for("admin_dashboard"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    with app.app_context():
        db.session.execute(db.text(
            "CREATE UNIQUE INDEX IF NOT EXISTS unique_seat "
            "ON reservations (seatRow, seatColumn)"
        ))
        db.session.commit()

    app.run(host="0.0.0.0", port=5000)