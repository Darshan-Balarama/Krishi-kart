import os
import re
import secrets
import sqlite3
import uuid

from datetime import date
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from werkzeug.utils import secure_filename


try:
    from dotenv import load_dotenv
    load_dotenv()

except ImportError:
    pass


# ==========================================
# FLASK APPLICATION CONFIGURATION
# ==========================================

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app.config.update(
    SECRET_KEY=os.environ.get(
        "SECRET_KEY",
        "dev-only-change-this-secret"
    ),

    DATABASE=os.path.join(
        BASE_DIR,
        "krishikart.db"
    ),

    UPLOAD_FOLDER=os.path.join(
        BASE_DIR,
        "static",
        "uploads"
    ),

    MAX_CONTENT_LENGTH=5 * 1024 * 1024
)


# ==========================================
# APPLICATION CONSTANTS
# ==========================================

ALLOWED = {
    "png",
    "jpg",
    "jpeg",
    "webp"
}


STATUSES = (
    "Pending",
    "Accepted",
    "Packed",
    "Shipped",
    "Delivered",
    "Cancelled"
)


os.makedirs(
    app.config["UPLOAD_FOLDER"],
    exist_ok=True
)


# ==========================================
# DATABASE CONNECTION
# ==========================================

def db():

    if "db" not in g:

        g.db = sqlite3.connect(
            app.config["DATABASE"],
            timeout=15
        )

        g.db.row_factory = sqlite3.Row

        g.db.execute(
            "PRAGMA foreign_keys = ON"
        )

        g.db.execute(
            "PRAGMA busy_timeout = 15000"
        )

    return g.db


@app.teardown_appcontext
def close_db(_error=None):

    connection = g.pop("db", None)

    if connection is not None:
        connection.close()


# ==========================================
# DATABASE INITIALIZATION
# ==========================================

def init_db():

    connection = db()

    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT,
            location TEXT,
            role TEXT NOT NULL
                CHECK (role IN ('farmer', 'buyer', 'admin')),
            password TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL CHECK (price > 0),
            unit TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity >= 0),
            location TEXT NOT NULL,
            quality TEXT,
            image TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (farmer_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            buyer_id INTEGER NOT NULL,
            farmer_id INTEGER NOT NULL,
            quantity REAL NOT NULL CHECK (quantity > 0),
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products(id),
            FOREIGN KEY (buyer_id) REFERENCES users(id),
            FOREIGN KEY (farmer_id) REFERENCES users(id)
        );
        """
    )

    def cols(table):

        return {
            row["name"]
            for row in connection.execute(
                f"PRAGMA table_info({table})"
            )
        }

    # Product table migrations

    product_columns = cols("products")

    product_migrations = [
        ("variety", "TEXT"),
        ("harvest_date", "TEXT"),
        (
            "availability",
            "TEXT NOT NULL DEFAULT 'Available'"
        )
    ]

    for name, column_type in product_migrations:

        if name not in product_columns:

            connection.execute(
                f"ALTER TABLE products ADD COLUMN "
                f"{name} {column_type}"
            )

    # Order table migrations

    order_columns = cols("orders")

    order_migrations = [
        (
            "delivery_method",
            "TEXT NOT NULL DEFAULT 'Pickup'"
        ),
        ("delivery_address", "TEXT"),
        ("contact_phone", "TEXT"),
        ("estimated_delivery", "TEXT"),
        ("updated_at", "TIMESTAMP")
    ]

    for name, column_type in order_migrations:

        if name not in order_columns:

            connection.execute(
                f"ALTER TABLE orders ADD COLUMN "
                f"{name} {column_type}"
            )

    # Additional application tables

    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS order_status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            note TEXT,
            changed_by INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (order_id)
                REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (changed_by) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS negotiations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            buyer_id INTEGER NOT NULL,
            farmer_id INTEGER NOT NULL,
            quantity REAL NOT NULL,
            current_price REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products(id),
            FOREIGN KEY (buyer_id) REFERENCES users(id),
            FOREIGN KEY (farmer_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS negotiation_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negotiation_id INTEGER NOT NULL,
            sender_id INTEGER NOT NULL,
            offer_price REAL NOT NULL,
            message TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (negotiation_id)
                REFERENCES negotiations(id) ON DELETE CASCADE,
            FOREIGN KEY (sender_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS market_prices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crop TEXT NOT NULL,
            location TEXT NOT NULL,
            market_name TEXT NOT NULL,
            min_price REAL NOT NULL,
            max_price REAL NOT NULL,
            avg_price REAL NOT NULL,
            unit TEXT NOT NULL DEFAULT 'quintal',
            price_date TEXT NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'Admin-entered',
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER UNIQUE NOT NULL,
            method TEXT NOT NULL,
            address TEXT,
            phone TEXT,
            estimated_date TEXT,
            status TEXT NOT NULL DEFAULT 'Pending',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (order_id)
                REFERENCES orders(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            buyer_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            farmer_id INTEGER NOT NULL,
            product_rating INTEGER NOT NULL
                CHECK (product_rating BETWEEN 1 AND 5),
            farmer_rating INTEGER NOT NULL
                CHECK (farmer_rating BETWEEN 1 AND 5),
            comment TEXT,
            moderated INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (order_id),
            FOREIGN KEY (order_id) REFERENCES orders(id),
            FOREIGN KEY (buyer_id) REFERENCES users(id),
            FOREIGN KEY (product_id) REFERENCES products(id),
            FOREIGN KEY (farmer_id) REFERENCES users(id)
        );
        """
    )

    # Database indexes

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_negotiations_buyer
        ON negotiations(buyer_id, id DESC)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_negotiations_farmer
        ON negotiations(farmer_id, id DESC)
        """
    )

    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_negotiation_messages_thread
        ON negotiation_messages(negotiation_id, id)
        """
    )

    # Backfill existing order history

    old_orders = connection.execute(
        """
        SELECT id, status, farmer_id
        FROM orders
        WHERE id NOT IN (
            SELECT order_id
            FROM order_status_history
        )
        """
    ).fetchall()

    for order in old_orders:

        connection.execute(
            """
            INSERT INTO order_status_history
            (order_id, status, note, changed_by)
            VALUES (?, ?, ?, ?)
            """,
            (
                order["id"],
                order["status"],
                "Imported existing order status",
                order["farmer_id"]
            )
        )

    # Default admin account

    admin_exists = connection.execute(
        """
        SELECT id
        FROM users
        WHERE email = ?
        """,
        ("admin@farmaconnect.local",)
    ).fetchone()

    if not admin_exists:

        connection.execute(
            """
            INSERT INTO users
            (name, email, role, password)
            VALUES (?, ?, ?, ?)
            """,
            (
                "KrishiKart Admin",
                "admin@farmaconnect.local",
                "admin",
                generate_password_hash(
                    os.environ.get(
                        "ADMIN_PASSWORD",
                        "Admin@123"
                    )
                )
            )
        )

    connection.commit()


# ==========================================
# REQUEST SETUP AND CSRF PROTECTION
# ==========================================

@app.before_request
def setup():

    if not app.extensions.get(
        "krishikart_schema_ready"
    ):

        init_db()

        app.extensions[
            "krishikart_schema_ready"
        ] = True

    if "csrf" not in session:

        session["csrf"] = secrets.token_urlsafe(32)

    if request.method == "POST":

        token = (
            request.form.get("_csrf")
            or request.headers.get("X-CSRF-Token")
        )

        if not token or not secrets.compare_digest(
            token,
            session.get("csrf", "")
        ):

            abort(
                400,
                "Invalid or missing CSRF token."
            )


def csrf_field():

    token = session.get("csrf", "")

    return (
        f'<input type="hidden" '
        f'name="_csrf" value="{token}">'
    )


app.jinja_env.globals["csrf_field"] = csrf_field


@app.context_processor
def inject():

    return {
        "current_user": session,
        "STATUSES": STATUSES
    }


# ==========================================
# LOGIN REQUIRED DECORATOR
# ==========================================

def login_required(role=None):

    def decorator(function):

        @wraps(function)
        def wrapper(*args, **kwargs):

            if not session.get("user_id"):

                flash(
                    "Please log in first.",
                    "warning"
                )

                return redirect(
                    url_for("login")
                )

            if role and session.get("role") != role:
                abort(403)

            return function(*args, **kwargs)

        return wrapper

    return decorator


# ==========================================
# VALIDATION FUNCTIONS
# ==========================================

def safe_float(value, minimum=0):

    try:
        number = float(value)

    except (ValueError, TypeError):
        raise ValueError("Enter a valid number.")

    if (
        number != number
        or abs(number) == float("inf")
        or number < minimum
    ):

        raise ValueError("Enter a valid number.")

    return number


def save_image(file):

    if not file or not file.filename:
        return None

    filename = secure_filename(file.filename)

    if (
        "." not in filename
        or filename.rsplit(".", 1)[1].lower() not in ALLOWED
    ):

        raise ValueError(
            "Use JPG, PNG or WEBP images only."
        )

    extension = filename.rsplit(".", 1)[1].lower()

    new_filename = (
        uuid.uuid4().hex + "." + extension
    )

    destination = os.path.join(
        app.config["UPLOAD_FOLDER"],
        new_filename
    )

    file.save(destination)

    return new_filename


# ==========================================
# ABOUT PAGE
# ==========================================

@app.route("/about")
def about():

    return render_template("about.html")


# ==========================================
# HOME PAGE
# ==========================================

@app.route("/")
def index():

    connection = db()

    products = connection.execute(
        """
        SELECT p.*, u.name AS farmer_name
        FROM products p
        JOIN users u ON u.id = p.farmer_id
        WHERE p.quantity > 0
        ORDER BY p.id DESC
        LIMIT 6
        """
    ).fetchall()

    def count(query):

        return connection.execute(
            query
        ).fetchone()[0]

    stats = (
        count(
            "SELECT COUNT(*) FROM users "
            "WHERE role = 'farmer'"
        ),

        count(
            "SELECT COUNT(*) FROM users "
            "WHERE role = 'buyer'"
        ),

        count(
            "SELECT COUNT(*) FROM orders"
        )
    )

    return render_template(
        "index.html",
        products=products,
        stats=stats
    )


# ==========================================
# IDENTIFIER VALIDATION
# ==========================================

def clean_id(value):

    value = value.strip().lower()

    if "@" in value:

        if re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            value
        ):

            return value

        return ""

    digits = re.sub(
        r"[\s()+-]",
        "",
        value
    )

    if (
        len(digits) == 12
        and digits.startswith("91")
    ):

        digits = digits[2:]

    if re.fullmatch(
        r"[6-9][0-9]{9}",
        digits
    ):

        return digits

    return ""


# ==========================================
# USER REGISTRATION
# ==========================================

@app.route(
    "/register",
    methods=["GET", "POST"]
)
def register():

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        identifier = clean_id(
            request.form.get("identifier", "")
        )

        password = request.form.get(
            "password", ""
        )

        role = request.form.get("role", "")

        location = request.form.get(
            "location", ""
        ).strip()

        if (
            not name
            or not identifier
            or len(password) < 8
            or role not in ("farmer", "buyer")
            or not location
        ):

            flash(
                "Enter a valid mobile number or email "
                "and fill all fields. Password must be "
                "at least 8 characters.",
                "danger"
            )

        else:

            try:

                db().execute(
                    """
                    INSERT INTO users
                    (
                        name,
                        email,
                        password,
                        role,
                        phone,
                        location
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        identifier,
                        generate_password_hash(password),
                        role,
                        "" if "@" in identifier else identifier,
                        location
                    )
                )

                db().commit()

                flash(
                    "Account created. Please log in.",
                    "success"
                )

                return redirect(
                    url_for("login")
                )

            except sqlite3.IntegrityError:

                flash(
                    "That mobile number or email "
                    "is already registered.",
                    "danger"
                )

    return render_template(
        "auth/register.html"
    )


# ==========================================
# USER LOGIN
# ==========================================

@app.route(
    "/login",
    methods=["GET", "POST"]
)
def login():

    if request.method == "POST":

        identifier = clean_id(
            request.form.get("identifier", "")
        )

        password = request.form.get(
            "password", ""
        )

        if identifier:

            rows = db().execute(
                """
                SELECT *
                FROM users
                WHERE email = ? OR phone = ?
                """,
                (identifier, identifier)
            ).fetchall()

        else:
            rows = []

        user = next(
            (
                row
                for row in rows
                if check_password_hash(
                    row["password"],
                    password
                )
            ),
            None
        )

        if user:

            session.clear()

            session.update(
                user_id=user["id"],
                name=user["name"],
                role=user["role"],
                csrf=secrets.token_urlsafe(32)
            )

            return redirect(
                url_for("dashboard")
            )

        flash(
            "Incorrect mobile number, email or password.",
            "danger"
        )

    return render_template(
        "auth/login.html"
    )


# ==========================================
# LOGOUT
# ==========================================

@app.post("/logout")
def logout():

    session.clear()

    flash(
        "You have logged out.",
        "success"
    )

    return redirect(
        url_for("index")
    )


# ==========================================
# MONTHLY ANALYTICS
# ==========================================

def month_series(rows, n=6):

    """Return the last n months with missing months as zero."""

    today = date.today()

    year = today.year
    month = today.month

    keys = []

    for _ in range(n):

        keys.append(
            f"{year:04d}-{month:02d}"
        )

        month -= 1

        if month == 0:

            year -= 1
            month = 12

    keys.reverse()

    data = {
        row["m"]: row["v"]
        for row in rows
    }

    return {
        "labels": [
            date(
                int(key[:4]),
                int(key[5:]),
                1
            ).strftime("%b")
            for key in keys
        ],

        "values": [
            round(
                data.get(key) or 0,
                2
            )
            for key in keys
        ]
    }


# ==========================================
# ORDER STATUS BREAKDOWN
# ==========================================

def status_breakdown(rows):

    counts = {
        status: 0
        for status in STATUSES
    }

    for row in rows:

        if row["status"] in counts:

            counts[row["status"]] += 1

    return counts


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/dashboard")
@login_required()
def dashboard():

    connection = db()

    user_id = session["user_id"]
    role = session["role"]

    # --------------------------------------
    # FARMER DASHBOARD
    # --------------------------------------

    if role == "farmer":

        products = connection.execute(
            """
            SELECT *
            FROM products
            WHERE farmer_id = ?
            ORDER BY id DESC
            """,
            (user_id,)
        ).fetchall()

        orders = connection.execute(
            """
            SELECT
                o.*,
                p.name AS product_name,
                p.unit,
                u.name AS buyer_name
            FROM orders o
            JOIN products p ON p.id = o.product_id
            JOIN users u ON u.id = o.buyer_id
            WHERE o.farmer_id = ?
            ORDER BY o.id DESC
            """,
            (user_id,)
        ).fetchall()

        stats = {

            "products": len(products),

            "stock": sum(
                product["quantity"]
                for product in products
            ),

            "orders": len(orders),

            "pending": sum(
                order["status"] == "Pending"
                for order in orders
            ),

            "completed": sum(
                order["status"] == "Delivered"
                for order in orders
            ),

            "earnings": connection.execute(
                """
                SELECT COALESCE(SUM(total), 0) AS total
                FROM orders
                WHERE farmer_id = ?
                AND status = 'Delivered'
                """,
                (user_id,)
            ).fetchone()["total"]
        }

        sales = month_series(
            connection.execute(
                """
                SELECT
                    strftime('%Y-%m', created_at) AS m,
                    SUM(total) AS v
                FROM orders
                WHERE farmer_id = ?
                AND status != 'Cancelled'
                GROUP BY m
                """,
                (user_id,)
            ).fetchall()
        )

        open_offers = connection.execute(
            """
            SELECT COUNT(*) AS n
            FROM negotiations
            WHERE farmer_id = ?
            AND status = 'Pending'
            """,
            (user_id,)
        ).fetchone()["n"]

        low_stock = [

            product
            for product in products

            if (
                0 < product["quantity"] <= 10
                and product["availability"] != "Archived"
            )

        ]

        return render_template(
            "farmer/dashboard.html",

            products=products,
            orders=orders,
            stats=stats,
            sales=sales,

            status_counts=status_breakdown(
                orders
            ),

            open_offers=open_offers,
            low_stock=low_stock
        )

    # --------------------------------------
    # BUYER DASHBOARD
    # --------------------------------------

    if role == "buyer":

        orders = connection.execute(
            """
            SELECT
                o.*,
                p.name AS product_name,
                p.unit,
                u.name AS farmer_name
            FROM orders o
            JOIN products p ON p.id = o.product_id
            JOIN users u ON u.id = o.farmer_id
            WHERE o.buyer_id = ?
            ORDER BY o.id DESC
            """,
            (user_id,)
        ).fetchall()

        spend = month_series(
            connection.execute(
                """
                SELECT
                    strftime('%Y-%m', created_at) AS m,
                    SUM(total) AS v
                FROM orders
                WHERE buyer_id = ?
                AND status != 'Cancelled'
                GROUP BY m
                """,
                (user_id,)
            ).fetchall()
        )

        negotiation_sql = """
            SELECT
                n.*,
                p.name AS product_name,
                p.unit,
                f.name AS farmer_name
            FROM negotiations n
            JOIN products p ON p.id = n.product_id
            JOIN users f ON f.id = n.farmer_id
            WHERE n.buyer_id = ?
            AND n.status = ?
            ORDER BY n.id DESC
        """

        counters = connection.execute(
            negotiation_sql,
            (user_id, "Counter-offered")
        ).fetchall()

        accepted = connection.execute(
            negotiation_sql,
            (user_id, "Accepted")
        ).fetchall()

        to_review = connection.execute(
            """
            SELECT
                o.id,
                p.name AS product_name
            FROM orders o
            JOIN products p ON p.id = o.product_id
            WHERE o.buyer_id = ?
            AND o.status = 'Delivered'
            AND o.id NOT IN (
                SELECT order_id FROM reviews
            )
            ORDER BY o.id DESC
            """,
            (user_id,)
        ).fetchall()

        offers_open = connection.execute(
            """
            SELECT COUNT(*) AS n
            FROM negotiations
            WHERE buyer_id = ?
            AND status IN (
                'Pending',
                'Counter-offered'
            )
            """,
            (user_id,)
        ).fetchone()["n"]

        return render_template(
            "buyer/dashboard.html",

            orders=orders,
            spend=spend,

            status_counts=status_breakdown(
                orders
            ),

            counters=counters,
            accepted=accepted,
            to_review=to_review,

            reviewable={
                row["id"]
                for row in to_review
            },

            todo_count=(
                len(counters)
                + len(accepted)
                + len(to_review)
            ),

            offers_open=offers_open,

            in_progress=sum(
                order["status"] in (
                    "Pending",
                    "Accepted",
                    "Packed",
                    "Shipped"
                )
                for order in orders
            ),

            spent=sum(
                order["total"]
                for order in orders
                if order["status"] != "Cancelled"
            )
        )

    # --------------------------------------
    # ADMIN DASHBOARD
    # --------------------------------------

    stats = {

        key: connection.execute(
            query
        ).fetchone()["n"]

        for key, query in {

            "users":
                "SELECT COUNT(*) AS n FROM users",

            "products":
                "SELECT COUNT(*) AS n FROM products",

            "orders":
                "SELECT COUNT(*) AS n FROM orders",

            "reviews":
                "SELECT COUNT(*) AS n FROM reviews"

        }.items()
    }

    users = connection.execute(
        """
        SELECT id, name, email, role, location
        FROM users
        ORDER BY id DESC
        """
    ).fetchall()

    admin_orders = connection.execute(
        """
        SELECT
            o.id,
            o.status,
            o.total,
            p.name AS product_name,
            b.name AS buyer_name,
            f.name AS farmer_name
        FROM orders o
        JOIN products p ON p.id = o.product_id
        JOIN users b ON b.id = o.buyer_id
        JOIN users f ON f.id = o.farmer_id
        ORDER BY o.id DESC
        LIMIT 100
        """
    ).fetchall()

    reviews = connection.execute(
        """
        SELECT
            r.*,
            p.name AS product_name,
            u.name AS buyer_name
        FROM reviews r
        JOIN products p ON p.id = r.product_id
        JOIN users u ON u.id = r.buyer_id
        ORDER BY r.id DESC
        """
    ).fetchall()

    admin_products = connection.execute(
        """
        SELECT
            p.*,
            u.name AS farmer_name
        FROM products p
        JOIN users u ON u.id = p.farmer_id
        ORDER BY p.id DESC
        """
    ).fetchall()

    gmv = month_series(
        connection.execute(
            """
            SELECT
                strftime('%Y-%m', created_at) AS m,
                SUM(total) AS v
            FROM orders
            WHERE status != 'Cancelled'
            GROUP BY m
            """
        ).fetchall()
    )

    status_counts = status_breakdown(
        connection.execute(
            "SELECT status FROM orders"
        ).fetchall()
    )

    role_counts = {

        "Farmers": sum(
            user["role"] == "farmer"
            for user in users
        ),

        "Buyers": sum(
            user["role"] == "buyer"
            for user in users
        ),

        "Admins": sum(
            user["role"] == "admin"
            for user in users
        )
    }

    volume = connection.execute(
        """
        SELECT COALESCE(SUM(total), 0) AS n
        FROM orders
        WHERE status != 'Cancelled'
        """
    ).fetchone()["n"]

    return render_template(
        "admin/dashboard.html",

        stats=stats,
        users=users,
        admin_orders=admin_orders,
        reviews=reviews,
        admin_products=admin_products,

        prices=connection.execute(
            """
            SELECT *
            FROM market_prices
            ORDER BY price_date DESC
            """
        ).fetchall(),

        gmv=gmv,
        status_counts=status_counts,
        role_counts=role_counts,
        volume=volume
    )


# ==========================================
# MARKETPLACE
# ==========================================

@app.route("/marketplace")
def marketplace():

    query = request.args.get(
        "q", ""
    ).strip()

    category = request.args.get(
        "category", ""
    ).strip()

    location = request.args.get(
        "location", ""
    ).strip()

    quality = request.args.get(
        "quality", ""
    ).strip()

    max_price = request.args.get(
        "max_price", ""
    ).strip()

    sql = """
        SELECT
            p.*,
            u.name AS farmer_name,

            COALESCE(
                (
                    SELECT AVG(product_rating)
                    FROM reviews r
                    WHERE r.product_id = p.id
                    AND r.moderated = 0
                ),
                0
            ) AS rating

        FROM products p

        JOIN users u
        ON u.id = p.farmer_id

        WHERE p.quantity > 0
    """

    args = []

    if query:

        sql += """
            AND (
                p.name LIKE ?
                OR p.description LIKE ?
                OR p.variety LIKE ?
            )
        """

        args.extend(
            [f"%{query}%"] * 3
        )

    if category:

        sql += " AND p.category = ?"
        args.append(category)

    if location:

        sql += " AND p.location LIKE ?"
        args.append(f"%{location}%")

    if quality:

        sql += " AND p.quality LIKE ?"
        args.append(f"%{quality}%")

    if max_price:

        try:

            sql += " AND p.price <= ?"

            args.append(
                safe_float(max_price)
            )

        except ValueError:

            flash(
                "Invalid maximum price filter.",
                "warning"
            )

    products = db().execute(
        sql + " ORDER BY p.created_at DESC",
        args
    ).fetchall()

    return render_template(
        "marketplace.html",

        products=products,
        q=query,
        category=category,
        location=location,
        quality=quality,
        max_price=max_price
    )


# ==========================================
# PRODUCT DETAILS
# ==========================================

@app.route("/product/<int:pid>")
def product_detail(pid):

    product = db().execute(
        """
        SELECT
            p.*,
            u.name AS farmer_name,
            u.phone AS farmer_phone,

            COALESCE(
                (
                    SELECT AVG(product_rating)
                    FROM reviews r
                    WHERE r.product_id = p.id
                    AND r.moderated = 0
                ),
                0
            ) AS rating,

            COALESCE(
                (
                    SELECT AVG(farmer_rating)
                    FROM reviews r
                    WHERE r.farmer_id = p.farmer_id
                    AND r.moderated = 0
                ),
                0
            ) AS farmer_rating

        FROM products p

        JOIN users u
        ON u.id = p.farmer_id

        WHERE p.id = ?
        """,
        (pid,)
    ).fetchone()

    if not product:
        abort(404)

    reviews = db().execute(
        """
        SELECT
            r.*,
            u.name AS buyer_name
        FROM reviews r
        JOIN users u ON u.id = r.buyer_id
        WHERE r.product_id = ?
        AND r.moderated = 0
        ORDER BY r.id DESC
        """,
        (pid,)
    ).fetchall()

    return render_template(
        "product_detail.html",
        product=product,
        reviews=reviews
    )


# ==========================================
# PRODUCT FORM
# ==========================================

def product_form(product=None):

    name = request.form.get(
        "name", ""
    ).strip()

    category = request.form.get(
        "category", ""
    ).strip()

    location = request.form.get(
        "location", ""
    ).strip()

    price = safe_float(
        request.form.get("price"),
        0.00001
    )

    quantity = safe_float(
        request.form.get("quantity"),
        0
    )

    if not name or not category or not location:

        raise ValueError(
            "Name, category and location are required."
        )

    image = save_image(
        request.files.get("image")
    )

    return (
        name,
        category,
        request.form.get(
            "description", ""
        ).strip(),

        price,

        request.form.get(
            "unit", "kg"
        ),

        quantity,
        location,

        request.form.get(
            "quality", ""
        ).strip(),

        image,

        request.form.get(
            "variety", ""
        ).strip(),

        request.form.get(
            "harvest_date"
        ) or None
    )


# ==========================================
# ADD PRODUCT
# ==========================================

@app.route(
    "/farmer/product/new",
    methods=["GET", "POST"]
)
@login_required("farmer")
def add_product():

    if request.method == "POST":

        try:

            values = product_form()

            db().execute(
                """
                INSERT INTO products
                (
                    farmer_id,
                    name,
                    category,
                    description,
                    price,
                    unit,
                    quantity,
                    location,
                    quality,
                    image,
                    variety,
                    harvest_date
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    session["user_id"],
                    *values
                )
            )

            db().commit()

            flash(
                "Crop listing published.",
                "success"
            )

            return redirect(
                url_for("dashboard")
            )

        except ValueError as error:

            flash(
                str(error) or "Invalid product details.",
                "danger"
            )

    return render_template(
        "farmer/product_form.html",
        product=None
    )


# ==========================================
# EDIT PRODUCT
# ==========================================

@app.route(
    "/farmer/product/<int:pid>/edit",
    methods=["GET", "POST"]
)
@login_required("farmer")
def edit_product(pid):

    product = db().execute(
        """
        SELECT *
        FROM products
        WHERE id = ?
        AND farmer_id = ?
        """,
        (
            pid,
            session["user_id"]
        )
    ).fetchone()

    if not product:
        abort(404)

    if request.method == "POST":

        try:

            values = product_form(product)

            image = (
                values[8]
                or product["image"]
            )

            values = (
                values[:8]
                + (image,)
                + values[9:]
            )

            db().execute(
                """
                UPDATE products
                SET
                    name = ?,
                    category = ?,
                    description = ?,
                    price = ?,
                    unit = ?,
                    quantity = ?,
                    location = ?,
                    quality = ?,
                    image = ?,
                    variety = ?,
                    harvest_date = ?

                WHERE id = ?
                AND farmer_id = ?
                """,
                (
                    *values,
                    pid,
                    session["user_id"]
                )
            )

            db().commit()

            flash(
                "Listing updated.",
                "success"
            )

            return redirect(
                url_for("dashboard")
            )

        except ValueError as error:

            flash(
                str(error) or "Invalid product details.",
                "danger"
            )

    return render_template(
        "farmer/product_form.html",
        product=product
    )


# ==========================================
# DELETE PRODUCT
# ==========================================

@app.post(
    "/farmer/product/<int:pid>/delete"
)
@login_required("farmer")
def delete_product(pid):

    connection = db()

    used = connection.execute(
        """
        SELECT COUNT(*) AS n
        FROM orders
        WHERE product_id = ?
        """,
        (pid,)
    ).fetchone()["n"]

    if used:

        connection.execute(
            """
            UPDATE products
            SET
                quantity = 0,
                availability = 'Archived'
            WHERE id = ?
            AND farmer_id = ?
            """,
            (
                pid,
                session["user_id"]
            )
        )

        flash(
            "Product has order history and was archived instead of deleted.",
            "warning"
        )

    else:

        connection.execute(
            """
            DELETE FROM products
            WHERE id = ?
            AND farmer_id = ?
            """,
            (
                pid,
                session["user_id"]
            )
        )

        flash(
            "Product deleted.",
            "success"
        )

    connection.commit()

    return redirect(
        url_for("dashboard")
    )


# ==========================================
# PLACE ORDER
# ==========================================

@app.post("/order/<int:pid>")
@login_required("buyer")
def place_order(pid):

    connection = db()

    try:

        quantity = safe_float(
            request.form.get("quantity"),
            0.00001
        )

    except ValueError:

        flash(
            "Enter a valid quantity.",
            "danger"
        )

        return redirect(
            url_for(
                "product_detail",
                pid=pid
            )
        )

    method = request.form.get(
        "delivery_method",
        "Pickup"
    )

    address = request.form.get(
        "delivery_address",
        ""
    ).strip()

    phone = request.form.get(
        "contact_phone",
        ""
    ).strip()

    if (
        method not in ("Pickup", "Delivery")
        or (
            method == "Delivery"
            and (not address or not phone)
        )
    ):

        flash(
            "Provide delivery address and contact number for delivery.",
            "danger"
        )

        return redirect(
            url_for(
                "product_detail",
                pid=pid
            )
        )

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        product = connection.execute(
            """
            SELECT *
            FROM products
            WHERE id = ?
            """,
            (pid,)
        ).fetchone()

        if (
            not product
            or product["farmer_id"] == session["user_id"]
            or product["quantity"] < quantity
        ):

            raise ValueError(
                "Product unavailable or stock is insufficient."
            )

        connection.execute(
            """
            UPDATE products
            SET quantity = quantity - ?
            WHERE id = ?
            AND quantity >= ?
            """,
            (
                quantity,
                pid,
                quantity
            )
        )

        if connection.execute(
            "SELECT changes()"
        ).fetchone()[0] != 1:

            raise ValueError(
                "Stock changed. Please try again."
            )

        cursor = connection.execute(
            """
            INSERT INTO orders
            (
                product_id,
                buyer_id,
                farmer_id,
                quantity,
                total,
                delivery_method,
                delivery_address,
                contact_phone
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                session["user_id"],
                product["farmer_id"],
                quantity,
                quantity * product["price"],
                method,
                address or None,
                phone or None
            )
        )

        order_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO order_status_history
            (
                order_id,
                status,
                note,
                changed_by
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                order_id,
                "Pending",
                "Order placed",
                session["user_id"]
            )
        )

        connection.execute(
            """
            INSERT INTO deliveries
            (
                order_id,
                method,
                address,
                phone
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                order_id,
                method,
                address or None,
                phone or None
            )
        )

        connection.commit()

        flash(
            "Order placed successfully.",
            "success"
        )

        return redirect(
            url_for(
                "track_order",
                oid=order_id
            )
        )

    except (
        ValueError,
        sqlite3.Error
    ) as error:

        connection.rollback()

        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Could not place order. Please retry."
        )

        flash(
            message,
            "danger"
        )

        return redirect(
            url_for(
                "product_detail",
                pid=pid
            )
        )


# ==========================================
# ORDER TRACKING
# ==========================================

@app.route("/order/<int:oid>")
@login_required()
def track_order(oid):

    order = db().execute(
        """
        SELECT
            o.*,
            p.name AS product_name,
            p.unit,
            u.name AS farmer_name,
            b.name AS buyer_name

        FROM orders o

        JOIN products p
        ON p.id = o.product_id

        JOIN users u
        ON u.id = o.farmer_id

        JOIN users b
        ON b.id = o.buyer_id

        WHERE o.id = ?
        """,
        (oid,)
    ).fetchone()

    if (
        not order
        or (
            session["user_id"]
            not in (
                order["buyer_id"],
                order["farmer_id"]
            )
            and session["role"] != "admin"
        )
    ):

        abort(404)

    history = db().execute(
        """
        SELECT
            h.*,
            u.name AS actor

        FROM order_status_history h

        JOIN users u
        ON u.id = h.changed_by

        WHERE order_id = ?

        ORDER BY id
        """,
        (oid,)
    ).fetchall()

    return render_template(
        "order_tracking.html",
        order=order,
        history=history
    )


# ==========================================
# UPDATE ORDER STATUS
# ==========================================

@app.post(
    "/farmer/order/<int:oid>/status"
)
@login_required("farmer")
def update_order(oid):

    connection = db()

    new_status = request.form.get(
        "status"
    )

    note = request.form.get(
        "note", ""
    ).strip()

    if new_status not in STATUSES:
        abort(400)

    allowed = {

        "Pending": [
            "Accepted",
            "Cancelled"
        ],

        "Accepted": [
            "Packed",
            "Cancelled"
        ],

        "Packed": [
            "Shipped",
            "Cancelled"
        ],

        "Shipped": [
            "Delivered"
        ],

        "Delivered": [],

        "Cancelled": []
    }

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        order = connection.execute(
            """
            SELECT *
            FROM orders
            WHERE id = ?
            AND farmer_id = ?
            """,
            (
                oid,
                session["user_id"]
            )
        ).fetchone()

        if (
            not order
            or new_status
            not in allowed.get(
                order["status"],
                []
            )
        ):

            raise ValueError(
                "Invalid order status transition."
            )

        connection.execute(
            """
            UPDATE orders

            SET
                status = ?,
                updated_at = CURRENT_TIMESTAMP

            WHERE id = ?
            """,
            (
                new_status,
                oid
            )
        )

        connection.execute(
            """
            INSERT INTO order_status_history
            (
                order_id,
                status,
                note,
                changed_by
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                oid,
                new_status,
                note or None,
                session["user_id"]
            )
        )

        connection.execute(
            """
            UPDATE deliveries

            SET
                status = ?,
                updated_at = CURRENT_TIMESTAMP

            WHERE order_id = ?
            """,
            (
                new_status,
                oid
            )
        )

        if new_status == "Cancelled":

            connection.execute(
                """
                UPDATE products
                SET quantity = quantity + ?
                WHERE id = ?
                """,
                (
                    order["quantity"],
                    order["product_id"]
                )
            )

        connection.commit()

        flash(
            "Order status updated.",
            "success"
        )

    except (
        ValueError,
        sqlite3.Error
    ) as error:

        connection.rollback()

        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Unable to update order."
        )

        flash(
            message,
            "danger"
        )

    return redirect(
        url_for("dashboard")
    )


# ==========================================
# NEGOTIATIONS
# ==========================================

@app.route("/negotiations")
@login_required()
def negotiations():

    user_id = session["user_id"]

    column = (
        "buyer_id"
        if session["role"] == "buyer"
        else "farmer_id"
    )

    connection = db()

    rows = connection.execute(
        f"""
        SELECT
            n.*,
            p.name AS product_name,
            p.unit,
            u.name AS buyer_name,
            f.name AS farmer_name

        FROM negotiations n

        JOIN products p
        ON p.id = n.product_id

        JOIN users u
        ON u.id = n.buyer_id

        JOIN users f
        ON f.id = n.farmer_id

        WHERE n.{column} = ?

        ORDER BY n.id DESC

        LIMIT 100
        """,
        (user_id,)
    ).fetchall()

    messages = {}

    if rows:

        ids = [
            row["id"]
            for row in rows
        ]

        placeholders = ",".join(
            "?" for _ in ids
        )

        all_messages = connection.execute(
            f"""
            SELECT
                m.*,
                u.name AS sender_name

            FROM negotiation_messages m

            JOIN users u
            ON u.id = m.sender_id

            WHERE m.negotiation_id
            IN ({placeholders})

            ORDER BY
                m.negotiation_id,
                m.id
            """,
            ids
        ).fetchall()

        for message in all_messages:

            messages.setdefault(
                message["negotiation_id"],
                []
            ).append(message)

    return render_template(
        "negotiations.html",
        negotiations=rows,
        messages=messages
    )


# ==========================================
# MAKE PRICE OFFER
# ==========================================

@app.post(
    "/product/<int:pid>/offer"
)
@login_required("buyer")
def make_offer(pid):

    connection = db()

    try:

        price = safe_float(
            request.form.get("offer_price"),
            0.00001
        )

        quantity = safe_float(
            request.form.get("quantity"),
            0.00001
        )

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        product = connection.execute(
            """
            SELECT *
            FROM products
            WHERE id = ?
            AND quantity >= ?
            """,
            (
                pid,
                quantity
            )
        ).fetchone()

        if (
            not product
            or product["farmer_id"] == session["user_id"]
        ):

            raise ValueError(
                "Product unavailable or insufficient stock."
            )

        cursor = connection.execute(
            """
            INSERT INTO negotiations
            (
                product_id,
                buyer_id,
                farmer_id,
                quantity,
                current_price
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                pid,
                session["user_id"],
                product["farmer_id"],
                quantity,
                price
            )
        )

        connection.execute(
            """
            INSERT INTO negotiation_messages
            (
                negotiation_id,
                sender_id,
                offer_price,
                message
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                cursor.lastrowid,
                session["user_id"],
                price,
                request.form.get(
                    "message", ""
                ).strip()
            )
        )

        connection.commit()

        flash(
            "Your price offer was sent to the farmer. "
            "You can follow replies from Negotiations.",
            "success"
        )

    except ValueError as error:

        connection.rollback()

        flash(
            str(error),
            "danger"
        )

    except sqlite3.Error:

        connection.rollback()

        app.logger.exception(
            "Unable to save buyer price offer for product %s",
            pid
        )

        flash(
            "The offer could not be saved right now. Please try again.",
            "danger"
        )

    return redirect(
        url_for(
            "product_detail",
            pid=pid
        )
    )


# ==========================================
# DIRECT TRADE
# ==========================================

@app.post(
    "/product/<int:pid>/trade"
)
@login_required("buyer")
def trade(pid):

    """Listed price creates an order; a different price creates an offer."""

    product = db().execute(
        """
        SELECT price
        FROM products
        WHERE id = ?
        """,
        (pid,)
    ).fetchone()

    if not product:
        abort(404)

    raw_price = request.form.get(
        "offer_price", ""
    ).strip()

    try:

        offer = (
            safe_float(
                raw_price,
                0.00001
            )
            if raw_price
            else None
        )

    except ValueError:

        flash(
            "Enter a valid price.",
            "danger"
        )

        return redirect(
            url_for(
                "product_detail",
                pid=pid
            )
        )

    if (
        offer is None
        or abs(
            offer - product["price"]
        ) < 0.005
    ):

        return place_order.__wrapped__(pid)

    return make_offer.__wrapped__(pid)


# ==========================================
# RESPOND TO PRICE OFFER
# ==========================================

@app.post(
    "/negotiation/<int:nid>/respond"
)
@login_required()
def respond_offer(nid):

    connection = db()

    negotiation = connection.execute(
        """
        SELECT *
        FROM negotiations
        WHERE id = ?
        """,
        (nid,)
    ).fetchone()

    if (
        not negotiation
        or session["user_id"]
        not in (
            negotiation["buyer_id"],
            negotiation["farmer_id"]
        )
    ):

        abort(404)

    action = request.form.get(
        "action"
    )

    price = request.form.get(
        "price", ""
    )

    if negotiation["status"] not in (
        "Pending",
        "Counter-offered"
    ):

        flash(
            "Negotiation is already closed.",
            "warning"
        )

        return redirect(
            url_for("negotiations")
        )

    is_farmer = (
        session["role"] == "farmer"
    )

    if action == "counter":

        if not is_farmer:
            abort(403)

        try:

            new_price = safe_float(
                price,
                0.00001
            )

        except ValueError:

            flash(
                "Enter a valid counter price.",
                "danger"
            )

            return redirect(
                url_for("negotiations")
            )

        status = "Counter-offered"

    elif action in ("accept", "reject"):

        if (
            action == "accept"
            and negotiation["status"] == "Counter-offered"
            and is_farmer
        ):

            abort(403)

        if (
            action == "accept"
            and negotiation["status"] == "Pending"
            and not is_farmer
        ):

            abort(403)

        new_price = negotiation["current_price"]

        status = (
            "Accepted"
            if action == "accept"
            else "Rejected"
        )

    else:

        abort(400)

    connection.execute(
        """
        UPDATE negotiations

        SET
            current_price = ?,
            status = ?,
            updated_at = CURRENT_TIMESTAMP

        WHERE id = ?
        """,
        (
            new_price,
            status,
            nid
        )
    )

    connection.execute(
        """
        INSERT INTO negotiation_messages
        (
            negotiation_id,
            sender_id,
            offer_price,
            message
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            nid,
            session["user_id"],
            new_price,
            request.form.get(
                "message", ""
            ).strip() or action
        )
    )

    connection.commit()

    flash(
        "Negotiation updated.",
        "success"
    )

    return redirect(
        url_for("negotiations")
    )


# ==========================================
# ORDER FROM ACCEPTED OFFER
# ==========================================

@app.post(
    "/negotiation/<int:nid>/order"
)
@login_required("buyer")
def order_from_offer(nid):

    connection = db()

    negotiation = connection.execute(
        """
        SELECT *
        FROM negotiations
        WHERE id = ?
        AND buyer_id = ?
        AND status = 'Accepted'
        """,
        (
            nid,
            session["user_id"]
        )
    ).fetchone()

    if not negotiation:
        abort(404)

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        product = connection.execute(
            """
            SELECT *
            FROM products
            WHERE id = ?
            AND quantity >= ?
            """,
            (
                negotiation["product_id"],
                negotiation["quantity"]
            )
        ).fetchone()

        if not product:

            raise ValueError(
                "Insufficient stock."
            )

        connection.execute(
            """
            UPDATE products
            SET quantity = quantity - ?
            WHERE id = ?
            AND quantity >= ?
            """,
            (
                negotiation["quantity"],
                negotiation["product_id"],
                negotiation["quantity"]
            )
        )

        if connection.execute(
            "SELECT changes()"
        ).fetchone()[0] != 1:

            raise ValueError(
                "Stock changed. Please try again."
            )

        method = request.form.get(
            "delivery_method",
            "Pickup"
        )

        address = request.form.get(
            "delivery_address",
            ""
        ).strip()

        phone = request.form.get(
            "contact_phone",
            ""
        ).strip()

        if (
            method not in ("Pickup", "Delivery")
            or (
                method == "Delivery"
                and (not address or not phone)
            )
        ):

            raise ValueError(
                "Delivery details are required."
            )

        cursor = connection.execute(
            """
            INSERT INTO orders
            (
                product_id,
                buyer_id,
                farmer_id,
                quantity,
                total,
                delivery_method,
                delivery_address,
                contact_phone
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product["id"],
                session["user_id"],
                negotiation["farmer_id"],
                negotiation["quantity"],
                (
                    negotiation["quantity"]
                    * negotiation["current_price"]
                ),
                method,
                address or None,
                phone or None
            )
        )

        order_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO order_status_history
            (
                order_id,
                status,
                note,
                changed_by
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                order_id,
                "Pending",
                "Created from accepted negotiation",
                session["user_id"]
            )
        )

        connection.execute(
            """
            INSERT INTO deliveries
            (
                order_id,
                method,
                address,
                phone
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                order_id,
                method,
                address or None,
                phone or None
            )
        )

        connection.commit()

        flash(
            "Order created at negotiated price.",
            "success"
        )

        return redirect(
            url_for(
                "track_order",
                oid=order_id
            )
        )

    except (
        ValueError,
        sqlite3.Error
    ) as error:

        connection.rollback()

        message = (
            str(error)
            if isinstance(error, ValueError)
            else "Order could not be created."
        )

        flash(
            message,
            "danger"
        )

        return redirect(
            url_for("negotiations")
        )


# ==========================================
# MARKET PRICES
# ==========================================

@app.route("/market-prices")
def market_prices():

    crop = request.args.get(
        "crop", ""
    ).strip()

    location = request.args.get(
        "location", ""
    ).strip()

    sql = """
        SELECT *
        FROM market_prices
        WHERE 1 = 1
    """

    args = []

    if crop:

        sql += " AND crop LIKE ?"

        args.append(
            f"%{crop}%"
        )

    if location:

        sql += " AND location LIKE ?"

        args.append(
            f"%{location}%"
        )

    prices = db().execute(
        sql + " ORDER BY price_date DESC",
        args
    ).fetchall()

    return render_template(
        "market_prices.html",

        prices=prices,
        crop=crop,
        location=location
    )


# ==========================================
# ADMIN ADD MARKET PRICE
# ==========================================

@app.post("/admin/market-price")
@login_required("admin")
def add_market_price():

    try:

        crop = request.form["crop"].strip()

        location = request.form[
            "location"
        ].strip()

        market = request.form[
            "market_name"
        ].strip()

        minimum = safe_float(
            request.form["min_price"]
        )

        maximum = safe_float(
            request.form["max_price"]
        )

        average = safe_float(
            request.form["avg_price"]
        )

        price_date = request.form[
            "price_date"
        ]

        unit = request.form.get(
            "unit",
            "quintal"
        )

        if (
            not crop
            or not location
            or not market
            or not (
                minimum <= average <= maximum
            )
            or not price_date
        ):

            raise ValueError

        db().execute(
            """
            INSERT INTO market_prices
            (
                crop,
                location,
                market_name,
                min_price,
                max_price,
                avg_price,
                unit,
                price_date,
                source_type,
                notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                crop,
                location,
                market,
                minimum,
                maximum,
                average,
                unit,
                price_date,
                "Admin-entered",
                request.form.get(
                    "notes", ""
                ).strip()
            )
        )

        db().commit()

        flash(
            "Market reference price saved as admin-entered data.",
            "success"
        )

    except (
        ValueError,
        KeyError
    ):

        flash(
            "Enter valid market price details "
            "(minimum ≤ average ≤ maximum).",
            "danger"
        )

    return redirect(
        url_for("market_prices")
    )


# ==========================================
# ADD PRODUCT REVIEW
# ==========================================

@app.post(
    "/order/<int:oid>/review"
)
@login_required("buyer")
def add_review(oid):

    connection = db()

    order = connection.execute(
        """
        SELECT *
        FROM orders
        WHERE id = ?
        AND buyer_id = ?
        AND status = 'Delivered'
        """,
        (
            oid,
            session["user_id"]
        )
    ).fetchone()

    if not order:
        abort(403)

    try:

        product_rating = int(
            request.form.get(
                "product_rating"
            )
        )

        farmer_rating = int(
            request.form.get(
                "farmer_rating"
            )
        )

        if not (
            1 <= product_rating <= 5
            and 1 <= farmer_rating <= 5
        ):

            raise ValueError

    except (
        ValueError,
        TypeError
    ):

        flash(
            "Ratings must be between 1 and 5.",
            "danger"
        )

        return redirect(
            url_for(
                "track_order",
                oid=oid
            )
        )

    try:

        connection.execute(
            """
            INSERT INTO reviews
            (
                order_id,
                buyer_id,
                product_id,
                farmer_id,
                product_rating,
                farmer_rating,
                comment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                oid,
                session["user_id"],
                order["product_id"],
                order["farmer_id"],
                product_rating,
                farmer_rating,
                request.form.get(
                    "comment", ""
                ).strip()
            )
        )

        connection.commit()

        flash(
            "Thank you for reviewing your purchase.",
            "success"
        )

    except sqlite3.IntegrityError:

        flash(
            "A review already exists for this order.",
            "warning"
        )

    return redirect(
        url_for(
            "track_order",
            oid=oid
        )
    )


# ==========================================
# ADMIN MODERATE REVIEW
# ==========================================

@app.post(
    "/admin/review/<int:rid>/moderate"
)
@login_required("admin")
def moderate_review(rid):

    db().execute(
        """
        UPDATE reviews
        SET moderated = 1
        WHERE id = ?
        """,
        (rid,)
    )

    db().commit()

    flash(
        "Review hidden from public display.",
        "success"
    )

    return redirect(
        url_for("dashboard")
    )


# ==========================================
# ADMIN CHANGE USER ROLE
# ==========================================

@app.post(
    "/admin/user/<int:uid>/role"
)
@login_required("admin")
def admin_user_role(uid):

    role = request.form.get(
        "role"
    )

    if (
        role not in (
            "farmer",
            "buyer",
            "admin"
        )
        or uid == session["user_id"]
    ):

        flash(
            "Invalid role change. You cannot change your own role.",
            "danger"
        )

        return redirect(
            url_for("dashboard")
        )

    cursor = db().execute(
        """
        UPDATE users
        SET role = ?
        WHERE id = ?
        """,
        (
            role,
            uid
        )
    )

    db().commit()

    flash(
        "User role updated."
        if cursor.rowcount
        else "User not found.",

        "success"
        if cursor.rowcount
        else "warning"
    )

    return redirect(
        url_for("dashboard")
    )


# ==========================================
# ADMIN ARCHIVE PRODUCT
# ==========================================

@app.post(
    "/admin/product/<int:pid>/archive"
)
@login_required("admin")
def admin_archive_product(pid):

    cursor = db().execute(
        """
        UPDATE products

        SET
            quantity = 0,
            availability = 'Archived'

        WHERE id = ?
        """,
        (pid,)
    )

    db().commit()

    flash(
        "Product archived."
        if cursor.rowcount
        else "Product not found.",

        "success"
        if cursor.rowcount
        else "warning"
    )

    return redirect(
        url_for("dashboard")
    )


# ==========================================
# ERROR HANDLERS
# ==========================================

@app.errorhandler(403)
def forbidden(_error):

    return (
        render_template(
            "errors/404.html"
        ),
        403
    )


@app.errorhandler(404)
def missing(_error):

    return (
        render_template(
            "errors/404.html"
        ),
        404
    )


@app.errorhandler(400)
def bad_request(error):

    return (
        str(
            error.description
            or "Bad request"
        ),
        400
    )


@app.errorhandler(413)
def too_large(_error):

    return (
        "Image is too large. "
        "Maximum upload size is 5 MB.",
        413
    )


# ==========================================
# RUN FLASK APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        debug=os.environ.get(
            "FLASK_DEBUG"
        ) == "1"
    )