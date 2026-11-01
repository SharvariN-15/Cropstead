from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from database.db import get_db_connection
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from decimal import Decimal, InvalidOperation
from functools import wraps
import os

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key")


# ------------------------- HELPERS -------------------------

def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id") or (role and session.get("role") != role):
                flash("Please log in to continue.")
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def db_connection():
    connection = get_db_connection()
    if connection is None:
        raise RuntimeError("Database connection failed.")
    return connection


def form_price(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount <= 0:
            raise InvalidOperation
        return amount
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid price greater than zero.")


def form_quantity(value, allow_zero=True):
    try:
        quantity = int(value)
        if quantity < (0 if allow_zero else 1):
            raise ValueError
        return quantity
    except (TypeError, ValueError):
        raise ValueError("Enter a valid whole-number quantity.")


def get_customer_cart(cursor, customer_id, create=False):
    cursor.execute(
        "SELECT cart_id FROM carts WHERE customer_id = %s",
        (customer_id,)
    )
    cart = cursor.fetchone()
    if cart:
        return cart["cart_id"]
    if not create:
        return None
    cursor.execute("INSERT INTO carts (customer_id) VALUES (%s)", (customer_id,))
    return cursor.lastrowid


def owner_guard_product(cursor, product_id, admin_id):
    cursor.execute(
        "SELECT product_id FROM products WHERE product_id=%s AND admin_id=%s",
        (product_id, admin_id)
    )
    return cursor.fetchone()


# ------------------------- HOME / AUTH -------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        role = request.form.get("role", "")

        if not name or not email or not password or role not in ("farmer", "shop_owner"):
            flash("Please complete all required fields.")
            return redirect(url_for("register"))
        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("register"))

        connection = db_connection()
        cursor = connection.cursor()
        try:
            cursor.execute(
                "SELECT customer_id FROM customers WHERE email=%s", (email,)
            )
            customer_exists = cursor.fetchone()
            cursor.execute(
                "SELECT admin_id FROM admins WHERE email=%s", (email,)
            )
            admin_exists = cursor.fetchone()
            if customer_exists or admin_exists:
                flash("That email address is already registered.")
                return redirect(url_for("register"))

            password_hash = generate_password_hash(password)
            if role == "farmer":
                cursor.execute("""
                    INSERT INTO customers (name,email,phone,address,password_hash)
                    VALUES (%s,%s,%s,%s,%s)
                """, (name, email, phone, address, password_hash))
            else:
                cursor.execute("""
                    INSERT INTO admins (name,email,password_hash)
                    VALUES (%s,%s,%s)
                """, (name, email, password_hash))
            connection.commit()
            flash("Registration successful. Please log in.")
            return redirect(url_for("login"))
        except Exception as error:
            connection.rollback()
            app.logger.exception("Registration failed: %s", error)
            flash("Registration failed. Please check your details.")
        finally:
            cursor.close()
            connection.close()
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        if not email or not password or role not in ("farmer", "shop_owner"):
            flash("Enter your email, password and account type.")
            return redirect(url_for("login"))

        connection = db_connection()
        cursor = connection.cursor()
        try:
            if role == "farmer":
                cursor.execute("SELECT * FROM customers WHERE email=%s", (email,))
                user = cursor.fetchone()
                id_key, role_name = "customer_id", "farmer"
            else:
                cursor.execute("SELECT * FROM admins WHERE email=%s", (email,))
                user = cursor.fetchone()
                id_key, role_name = "admin_id", "shop_owner"

            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user[id_key]
                session["user_name"] = user["name"]
                session["role"] = role_name
                flash("Login successful.")
                return redirect(url_for("dashboard"))
            flash("Incorrect email or password.")
        except Exception as error:
            app.logger.exception("Login failed: %s", error)
            flash("Unable to log in right now.")
        finally:
            cursor.close()
            connection.close()
    return render_template("login.html")


@app.route("/dashboard")
@login_required()
def dashboard():
    return render_template(
        "dashboard.html",
        user_name=session.get("user_name", ""),
        role=session.get("role", "")
    )


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("home"))


# ------------------------- SHOP OWNER PRODUCTS -------------------------

@app.route("/manage-products")
@login_required("shop_owner")
def manage_products():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT p.product_id AS Product_ID,
                   p.product_name AS Product_Name,
                   p.price AS Price,
                   p.unit AS Unit,
                   p.description AS Description,
                   p.category_id AS Category_ID,
                   c.category_name AS Category_Name,
                   COALESCE(i.quantity,0) AS Quantity
            FROM products p
            LEFT JOIN categories c ON c.category_id=p.category_id
            LEFT JOIN inventory i ON i.product_id=p.product_id
            WHERE p.admin_id=%s
            ORDER BY p.product_id DESC
        """, (session["user_id"],))
        return render_template("manage_products.html", products=cursor.fetchall())
    except Exception as error:
        app.logger.exception("Manage products failed: %s", error)
        flash("Unable to load products.")
        return redirect(url_for("dashboard"))
    finally:
        cursor.close()
        connection.close()


@app.route("/products/add", methods=["GET", "POST"])
@login_required("shop_owner")
def add_product():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT category_id AS Category_ID, category_name AS Category_Name
            FROM categories ORDER BY category_name
        """)
        categories = cursor.fetchall()

        if request.method == "POST":
            name = request.form.get("product_name", "").strip()
            description = request.form.get("description", "").strip()
            unit = request.form.get("unit", "piece").strip() or "piece"
            category_id = int(request.form.get("category_id", ""))
            price = form_price(request.form.get("price"))
            quantity = form_quantity(request.form.get("quantity", "0"))
            if not name or not any(c["Category_ID"] == category_id for c in categories):
                raise ValueError("Enter a product name and select a valid category.")

            cursor.execute("""
                INSERT INTO products
                    (category_id,product_name,description,price,unit,admin_id,is_active)
                VALUES (%s,%s,%s,%s,%s,%s,TRUE)
            """, (category_id, name, description, price, unit, session["user_id"]))
            product_id = cursor.lastrowid
            cursor.execute("""
                INSERT INTO inventory (product_id,quantity)
                VALUES (%s,%s)
            """, (product_id, quantity))
            connection.commit()
            flash("Product added successfully.")
            return redirect(url_for("manage_products"))

        return render_template(
            "product_form.html", categories=categories, product=None,
            page_title="Add Product"
        )
    except (ValueError, TypeError) as error:
        connection.rollback()
        flash(str(error))
        return redirect(url_for("add_product"))
    except Exception as error:
        connection.rollback()
        app.logger.exception("Add product failed: %s", error)
        flash("Unable to add product.")
        return redirect(url_for("manage_products"))
    finally:
        cursor.close()
        connection.close()


@app.route("/products/edit/<int:product_id>", methods=["GET", "POST"])
@login_required("shop_owner")
def edit_product(product_id):
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT p.product_id AS Product_ID,
                   p.product_name AS Product_Name,
                   p.price AS Price,
                   p.unit AS Unit,
                   p.description AS Description,
                   p.category_id AS Category_ID,
                   COALESCE(i.quantity,0) AS Quantity
            FROM products p
            LEFT JOIN inventory i ON i.product_id=p.product_id
            WHERE p.product_id=%s AND p.admin_id=%s
        """, (product_id, session["user_id"]))
        product = cursor.fetchone()
        if not product:
            flash("Product not found.")
            return redirect(url_for("manage_products"))

        cursor.execute("""
            SELECT category_id AS Category_ID, category_name AS Category_Name
            FROM categories ORDER BY category_name
        """)
        categories = cursor.fetchall()

        if request.method == "POST":
            name = request.form.get("product_name", "").strip()
            description = request.form.get("description", "").strip()
            unit = request.form.get("unit", "piece").strip() or "piece"
            category_id = int(request.form.get("category_id", ""))
            price = form_price(request.form.get("price"))
            quantity = form_quantity(request.form.get("quantity", "0"))
            if not name or not any(c["Category_ID"] == category_id for c in categories):
                raise ValueError("Enter a product name and select a valid category.")

            cursor.execute("""
                UPDATE products
                SET product_name=%s,description=%s,category_id=%s,
                    price=%s,unit=%s
                WHERE product_id=%s AND admin_id=%s
            """, (name, description, category_id, price, unit,
                  product_id, session["user_id"]))
            cursor.execute("""
                INSERT INTO inventory (product_id,quantity)
                VALUES (%s,%s)
                ON DUPLICATE KEY UPDATE quantity=VALUES(quantity)
            """, (product_id, quantity))
            connection.commit()
            flash("Product updated successfully.")
            return redirect(url_for("manage_products"))

        return render_template(
            "product_form.html", categories=categories, product=product,
            page_title="Edit Product"
        )
    except (ValueError, TypeError) as error:
        connection.rollback()
        flash(str(error))
        return redirect(url_for("edit_product", product_id=product_id))
    except Exception as error:
        connection.rollback()
        app.logger.exception("Edit product failed: %s", error)
        flash("Unable to update product.")
        return redirect(url_for("manage_products"))
    finally:
        cursor.close()
        connection.close()


@app.route("/products/delete/<int:product_id>", methods=["POST"])
@login_required("shop_owner")
def delete_product(product_id):
    connection = db_connection()
    cursor = connection.cursor()
    try:
        if not owner_guard_product(cursor, product_id, session["user_id"]):
            flash("Product not found.")
            return redirect(url_for("manage_products"))

        # Keep historical order references intact; hide the product instead.
        cursor.execute("""
            UPDATE products SET is_active=FALSE
            WHERE product_id=%s AND admin_id=%s
        """, (product_id, session["user_id"]))
        connection.commit()
        flash("Product has been removed from the shop.")
    except Exception as error:
        connection.rollback()
        app.logger.exception("Product removal failed: %s", error)
        flash("Unable to remove this product.")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("manage_products"))


# ------------------------- FARMER PRODUCT BROWSING -------------------------

@app.route("/products")
def products():
    search = request.args.get("search", "").strip()
    category_id = request.args.get("category", "").strip()
    sort = request.args.get("sort", "name")
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT category_id AS Category_ID, category_name AS Category_Name
            FROM categories ORDER BY category_name
        """)
        categories = cursor.fetchall()

        query = """
            SELECT p.product_id AS Product_ID,
                   p.product_name AS Product_Name,
                   p.price AS Price,
                   p.unit AS Unit,
                   p.description AS Description,
                   p.category_id AS Category_ID,
                   c.category_name AS Category_Name,
                   a.name AS Shop_Name,
                   COALESCE(i.quantity,0) AS Quantity
            FROM products p
            LEFT JOIN categories c ON c.category_id=p.category_id
            LEFT JOIN admins a ON a.admin_id=p.admin_id
            LEFT JOIN inventory i ON i.product_id=p.product_id
            WHERE p.is_active=TRUE
        """
        params = []
        if search:
            query += " AND p.product_name LIKE %s"
            params.append("%" + search + "%")
        if category_id:
            try:
                query += " AND p.category_id=%s"
                params.append(int(category_id))
            except ValueError:
                category_id = ""

        ordering = {
            "price_low": "p.price ASC",
            "price_high": "p.price DESC",
            "stock": "Quantity DESC",
            "name": "p.product_name ASC"
        }.get(sort, "p.product_name ASC")
        query += " ORDER BY " + ordering
        cursor.execute(query, tuple(params))
        product_list = cursor.fetchall()
        return render_template(
            "products.html", products=product_list, categories=categories,
            search=search, selected_category=category_id, selected_sort=sort
        )
    except Exception as error:
        app.logger.exception("Product browsing failed: %s", error)
        flash("Unable to load products.")
        return render_template(
            "products.html", products=[], categories=[], search=search,
            selected_category=category_id, selected_sort=sort
        )
    finally:
        cursor.close()
        connection.close()


# ------------------------- SHOPPING CART -------------------------

@app.route("/cart/add/<int:product_id>", methods=["POST"])
@login_required("farmer")
def add_to_cart(product_id):
    try:
        quantity = form_quantity(request.form.get("quantity", "1"), allow_zero=False)
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("products"))

    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT p.product_id,p.product_name,COALESCE(i.quantity,0) AS stock
            FROM products p
            LEFT JOIN inventory i ON i.product_id=p.product_id
            WHERE p.product_id=%s AND p.is_active=TRUE
        """, (product_id,))
        product = cursor.fetchone()
        if not product:
            flash("Product is unavailable.")
            return redirect(url_for("products"))

        cart_id = get_customer_cart(cursor, session["user_id"], create=True)
        cursor.execute("""
            SELECT cart_item_id,quantity FROM cart_items
            WHERE cart_id=%s AND product_id=%s
        """, (cart_id, product_id))
        existing = cursor.fetchone()
        new_quantity = quantity + (existing["quantity"] if existing else 0)
        if new_quantity > product["stock"]:
            flash("Requested quantity exceeds available stock.")
            return redirect(url_for("products"))

        if existing:
            cursor.execute("""
                UPDATE cart_items SET quantity=%s WHERE cart_item_id=%s
            """, (new_quantity, existing["cart_item_id"]))
        else:
            cursor.execute("""
                INSERT INTO cart_items (cart_id,product_id,quantity)
                VALUES (%s,%s,%s)
            """, (cart_id, product_id, quantity))
        connection.commit()
        flash("Product added to cart.")
    except Exception as error:
        connection.rollback()
        app.logger.exception("Add to cart failed: %s", error)
        flash("Unable to add this product to your cart.")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("products"))


@app.route("/cart")
@login_required("farmer")
def view_cart():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cart_id = get_customer_cart(cursor, session["user_id"])
        items, total = [], Decimal("0.00")
        if cart_id:
            cursor.execute("""
                SELECT ci.cart_item_id AS Cart_Item_ID,
                       ci.product_id AS Product_ID,
                       ci.quantity AS Quantity,
                       p.product_name AS Product_Name,
                       p.price AS Price,
                       p.unit AS Unit,
                       COALESCE(i.quantity,0) AS Stock,
                       (ci.quantity*p.price) AS Subtotal
                FROM cart_items ci
                JOIN products p ON p.product_id=ci.product_id
                LEFT JOIN inventory i ON i.product_id=p.product_id
                WHERE ci.cart_id=%s ORDER BY p.product_name
            """, (cart_id,))
            items = cursor.fetchall()
            total = sum((Decimal(str(item["Subtotal"])) for item in items), Decimal("0.00"))
        return render_template("cart.html", items=items, total=total)
    except Exception as error:
        app.logger.exception("View cart failed: %s", error)
        flash("Unable to load your cart.")
        return render_template("cart.html", items=[], total=0)
    finally:
        cursor.close()
        connection.close()


@app.route("/cart/update/<int:item_id>", methods=["POST"])
@login_required("farmer")
def update_cart(item_id):
    try:
        quantity = form_quantity(request.form.get("quantity", "1"), allow_zero=False)
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("view_cart"))

    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT ci.product_id,COALESCE(i.quantity,0) AS stock
            FROM cart_items ci
            JOIN carts c ON c.cart_id=ci.cart_id
            LEFT JOIN inventory i ON i.product_id=ci.product_id
            WHERE ci.cart_item_id=%s AND c.customer_id=%s
        """, (item_id, session["user_id"]))
        item = cursor.fetchone()
        if not item:
            flash("Cart item not found.")
        elif quantity > item["stock"]:
            flash("Requested quantity exceeds available stock.")
        else:
            cursor.execute(
                "UPDATE cart_items SET quantity=%s WHERE cart_item_id=%s",
                (quantity, item_id)
            )
            connection.commit()
            flash("Cart updated.")
    except Exception as error:
        connection.rollback()
        app.logger.exception("Cart update failed: %s", error)
        flash("Unable to update cart.")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("view_cart"))


@app.route("/cart/remove/<int:item_id>", methods=["POST"])
@login_required("farmer")
def remove_cart_item(item_id):
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            DELETE ci FROM cart_items ci
            JOIN carts c ON c.cart_id=ci.cart_id
            WHERE ci.cart_item_id=%s AND c.customer_id=%s
        """, (item_id, session["user_id"]))
        connection.commit()
        flash("Item removed from cart.")
    except Exception as error:
        connection.rollback()
        app.logger.exception("Remove cart item failed: %s", error)
        flash("Unable to remove item.")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("view_cart"))


# ------------------------- CHECKOUT / ORDERS -------------------------

@app.route("/checkout", methods=["GET", "POST"])
@login_required("farmer")
def checkout():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cart_id = get_customer_cart(cursor, session["user_id"])
        if not cart_id:
            flash("Your cart is empty.")
            return redirect(url_for("view_cart"))

        cursor.execute("""
            SELECT ci.product_id AS Product_ID,ci.quantity AS Quantity,
                   p.product_name AS Product_Name,p.price AS Price,
                   COALESCE(i.quantity,0) AS Stock,
                   (ci.quantity*p.price) AS Subtotal
            FROM cart_items ci
            JOIN products p ON p.product_id=ci.product_id
            LEFT JOIN inventory i ON i.product_id=p.product_id
            WHERE ci.cart_id=%s AND p.is_active=TRUE
        """, (cart_id,))
        items = cursor.fetchall()
        if not items:
            flash("Your cart is empty.")
            return redirect(url_for("view_cart"))

        total = sum((Decimal(str(item["Subtotal"])) for item in items), Decimal("0.00"))
        cursor.execute(
            "SELECT address FROM customers WHERE customer_id=%s",
            (session["user_id"],)
        )
        customer = cursor.fetchone() or {}
        if request.method == "GET":
            return render_template(
                "checkout.html", items=items, total=total,
                shipping_address=customer.get("address", "")
            )

        shipping_address = request.form.get(
            "shipping_address", customer.get("address") or ""
        ).strip()
        raw_method = request.form.get(
            "payment_method", request.form.get("payment_mode", "")
        )
        method_map = {
            "COD": "Cash on Delivery",
            "Online": "UPI",
            "Pay at Shop": "Cash on Delivery",
            "Cash on Delivery": "Cash on Delivery",
            "UPI": "UPI",
            "Card": "Card",
            "Net Banking": "Net Banking"
        }
        payment_method = method_map.get(raw_method)
        if not shipping_address:
            flash("Please enter a delivery address.")
            return redirect(url_for("checkout"))
        if not payment_method:
            flash("Please select a valid payment method.")
            return redirect(url_for("checkout"))

        connection.begin()
        # Lock and validate stock immediately before placing the order.
        for item in items:
            cursor.execute("""
                SELECT quantity FROM inventory
                WHERE product_id=%s FOR UPDATE
            """, (item["Product_ID"],))
            stock = cursor.fetchone()
            if not stock or stock["quantity"] < item["Quantity"]:
                raise ValueError("Insufficient stock for " + item["Product_Name"])

        cursor.execute("""
            INSERT INTO orders
                (customer_id,total_amount,status,shipping_address)
            VALUES (%s,%s,'Pending',%s)
        """, (session["user_id"], total, shipping_address))
        order_id = cursor.lastrowid

        for item in items:
            price = Decimal(str(item["Price"]))
            subtotal = price * item["Quantity"]
            cursor.execute("""
                INSERT INTO order_items
                    (order_id,product_id,quantity,unit_price,subtotal)
                VALUES (%s,%s,%s,%s,%s)
            """, (order_id, item["Product_ID"], item["Quantity"], price, subtotal))
            cursor.execute("""
                UPDATE inventory SET quantity=quantity-%s
                WHERE product_id=%s
            """, (item["Quantity"], item["Product_ID"]))

        cursor.execute("""
            INSERT INTO payments
                (order_id,payment_method,amount,payment_status)
            VALUES (%s,%s,%s,'Pending')
        """, (order_id, payment_method, total))

        cursor.execute("DELETE FROM cart_items WHERE cart_id=%s", (cart_id,))
        connection.commit()
        return render_template(
            "order_success.html", order_id=order_id, total=total,
            payment_mode=payment_method, payment_method=payment_method
        )
    except ValueError as error:
        connection.rollback()
        flash(str(error))
        return redirect(url_for("view_cart"))
    except Exception as error:
        connection.rollback()
        app.logger.exception("Checkout failed: %s", error)
        flash("Unable to place your order. Please try again.")
        return redirect(url_for("view_cart"))
    finally:
        cursor.close()
        connection.close()


@app.route("/my-orders")
@login_required("farmer")
def my_orders():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT o.order_id AS Order_ID,o.order_date AS Order_Date,
                   o.total_amount AS Total_Amount,o.status AS Order_Status,
                   o.shipping_address AS Shipping_Address,
                   pay.payment_method AS Payment_Mode,
                   pay.payment_status AS Payment_Status
            FROM orders o
            LEFT JOIN payments pay ON pay.order_id=o.order_id
            WHERE o.customer_id=%s
            ORDER BY o.order_date DESC
        """, (session["user_id"],))
        orders = cursor.fetchall()
        for order in orders:
            cursor.execute("""
                SELECT p.product_name AS Product_Name,
                       oi.quantity AS Quantity,
                       oi.unit_price AS Price,
                       oi.subtotal AS Subtotal
                FROM order_items oi
                JOIN products p ON p.product_id=oi.product_id
                WHERE oi.order_id=%s
            """, (order["Order_ID"],))
            order["items"] = cursor.fetchall()
        return render_template("my_orders.html", orders=orders)
    except Exception as error:
        app.logger.exception("Order history failed: %s", error)
        flash("Unable to load your orders.")
        return render_template("my_orders.html", orders=[])
    finally:
        cursor.close()
        connection.close()


# ------------------------- SHOP OWNER ORDER MANAGEMENT -------------------------

@app.route("/shop-orders")
@login_required("shop_owner")
def shop_orders():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT DISTINCT o.order_id AS Order_ID,
                   o.order_date AS Order_Date,
                   o.total_amount AS Total_Amount,
                   o.status AS Order_Status,
                   c.name AS Customer_Name,
                   c.phone AS Customer_Phone,
                   c.address AS Customer_Address,
                   o.shipping_address AS Shipping_Address
            FROM orders o
            JOIN customers c ON c.customer_id=o.customer_id
            JOIN order_items oi ON oi.order_id=o.order_id
            JOIN products p ON p.product_id=oi.product_id
            WHERE p.admin_id=%s
            ORDER BY o.order_date DESC
        """, (session["user_id"],))
        orders = cursor.fetchall()
        for order in orders:
            cursor.execute("""
                SELECT p.product_name AS Product_Name,
                       oi.quantity AS Quantity,
                       oi.unit_price AS Price,
                       oi.subtotal AS Subtotal
                FROM order_items oi
                JOIN products p ON p.product_id=oi.product_id
                WHERE oi.order_id=%s AND p.admin_id=%s
            """, (order["Order_ID"], session["user_id"]))
            order["items"] = cursor.fetchall()
        return render_template("shop_orders.html", orders=orders)
    except Exception as error:
        app.logger.exception("Shop orders failed: %s", error)
        flash("Unable to load shop orders.")
        return render_template("shop_orders.html", orders=[])
    finally:
        cursor.close()
        connection.close()


@app.route("/shop-orders/update/<int:order_id>", methods=["POST"])
@login_required("shop_owner")
def update_order_status(order_id):
    new_status = request.form.get("order_status", "")
    allowed = ("Pending", "Confirmed", "Packed", "Shipped", "Delivered", "Cancelled")
    if new_status not in allowed:
        flash("Invalid order status.")
        return redirect(url_for("shop_orders"))

    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT COUNT(*) AS owned_count
            FROM order_items oi
            JOIN products p ON p.product_id=oi.product_id
            WHERE oi.order_id=%s AND p.admin_id=%s
        """, (order_id, session["user_id"]))
        result = cursor.fetchone()
        if not result or result["owned_count"] == 0:
            flash("Order not found for your shop.")
            return redirect(url_for("shop_orders"))

        # Order status belongs to the whole order in this schema.
        cursor.execute(
            "UPDATE orders SET status=%s WHERE order_id=%s",
            (new_status, order_id)
        )
        connection.commit()
        flash("Order status updated.")
    except Exception as error:
        connection.rollback()
        app.logger.exception("Order status update failed: %s", error)
        flash("Unable to update order status.")
    finally:
        cursor.close()
        connection.close()
    return redirect(url_for("shop_orders"))


# ------------------------- ADMIN -------------------------

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if (email == os.getenv("ADMIN_EMAIL")
                and password == os.getenv("ADMIN_PASSWORD")
                and os.getenv("ADMIN_EMAIL")
                and os.getenv("ADMIN_PASSWORD")):
            session.clear()
            session["role"] = "admin"
            session["user_name"] = "Administrator"
            flash("Administrator login successful.")
            return redirect(url_for("admin_dashboard"))
        flash("Invalid administrator email or password.")
    return render_template("admin_login.html")


@app.route("/admin/dashboard")
def admin_dashboard():
    if session.get("role") != "admin":
        flash("Please log in as administrator.")
        return redirect(url_for("admin_login"))

    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM customers) AS total_farmers,
                (SELECT COUNT(*) FROM admins) AS total_shop_owners,
                (SELECT COUNT(*) FROM products) AS total_products,
                (SELECT COUNT(*) FROM orders) AS total_orders,
                (SELECT COALESCE(SUM(total_amount),0) FROM orders
                 WHERE status <> 'Cancelled') AS total_order_value,
                (SELECT COALESCE(SUM(amount),0) FROM payments
                 WHERE payment_status='Paid') AS completed_payments
        """)
        stats = cursor.fetchone()

        cursor.execute("""
            SELECT o.order_id AS Order_ID,o.order_date AS Order_Date,
                   o.total_amount AS Total_Amount,o.status AS Order_Status,
                   c.name AS Customer_Name
            FROM orders o
            JOIN customers c ON c.customer_id=o.customer_id
            ORDER BY o.order_date DESC LIMIT 10
        """)
        recent_orders = cursor.fetchall()

        cursor.execute("""
            SELECT payment_method AS Payment_Mode,
                   COUNT(*) AS payment_count,
                   COALESCE(SUM(amount),0) AS total_amount
            FROM payments GROUP BY payment_method ORDER BY payment_method
        """)
        payment_reports = cursor.fetchall()
        return render_template(
            "admin_dashboard.html", stats=stats,
            recent_orders=recent_orders, payment_reports=payment_reports
        )
    except Exception as error:
        app.logger.exception("Admin dashboard failed: %s", error)
        flash("Unable to load administrator dashboard.")
        return render_template(
            "admin_dashboard.html", stats={},
            recent_orders=[], payment_reports=[]
        )
    finally:
        cursor.close()
        connection.close()


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("Administrator logged out.")
    return redirect(url_for("admin_login"))


# ------------------------- DATABASE TEST -------------------------

@app.route("/database-test")
def database_test():
    connection = db_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("SHOW TABLES")
        tables = cursor.fetchall()
        return f"<h1>Cropstead database connected</h1><p>Tables found: {len(tables)}</p>"
    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    app.run(debug=True)
