
from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from database.db import get_db_connection
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
import os
from functools import wraps

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")


# HOME PAGE
@app.route("/")
def home():
    return render_template("index.html")


# REGISTRATION PAGE
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        role = request.form.get("role", "")

        if not all([name, email, password, role]):
            flash("Please fill all required fields.")
            return redirect(url_for("register"))

        if role not in ["farmer", "shop_owner"]:
            flash("Invalid account type.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("register"))

        connection = get_db_connection()

        if not connection:
            flash("Database connection failed.")
            return redirect(url_for("register"))

        cursor = connection.cursor(dictionary=True)

        try:
            if role == "farmer":

                cursor.execute(
                    "SELECT Customer_ID FROM Customer WHERE Email = %s",
                    (email,)
                )

                if cursor.fetchone():
                    flash("Email already registered.")
                    return redirect(url_for("register"))

                hashed_password = generate_password_hash(password)

                cursor.execute(
                    """INSERT INTO Customer
                    (Name, Email, Password, Phone, Address)
                    VALUES (%s, %s, %s, %s, %s)""",
                    (name, email, hashed_password, phone, address)
                )

                connection.commit()

            else:

                cursor.execute(
                    "SELECT Admin_ID FROM Admin WHERE Email = %s",
                    (email,)
                )

                if cursor.fetchone():
                    flash("Email already registered.")
                    return redirect(url_for("register"))

                hashed_password = generate_password_hash(password)

                cursor.execute(
                    """INSERT INTO Admin
                    (Admin_Name, Email, Password)
                    VALUES (%s, %s, %s)""",
                    (name, email, hashed_password)
                )

                connection.commit()

            flash("Registration successful! Please login.")
            return redirect(url_for("login"))

        except Exception as error:
            connection.rollback()
            print("Registration error:", error)
            flash("Registration failed. Please check your details.")

        finally:
            cursor.close()
            connection.close()

    return render_template("register.html")


# LOGIN PAGE
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        if not email or not password or role not in ["farmer", "shop_owner"]:
            flash("Please enter valid login details.")
            return redirect(url_for("login"))

        connection = get_db_connection()

        if not connection:
            flash("Database connection failed.")
            return redirect(url_for("login"))

        cursor = connection.cursor(dictionary=True)

        try:
            if role == "farmer":

                cursor.execute(
                    "SELECT * FROM Customer WHERE Email = %s",
                    (email,)
                )
                user = cursor.fetchone()

            else:

                cursor.execute(
                    "SELECT * FROM Admin WHERE Email = %s",
                    (email,)
                )
                user = cursor.fetchone()

            if user and check_password_hash(user["Password"], password):

                session.clear()

                if role == "farmer":
                    session["user_id"] = user["Customer_ID"]
                    session["user_name"] = user["Name"]
                    session["role"] = "farmer"

                else:
                    session["user_id"] = user["Admin_ID"]
                    session["user_name"] = user["Admin_Name"]
                    session["role"] = "shop_owner"

                flash("Login successful!")
                return redirect(url_for("dashboard"))

            flash("Incorrect email or password.")

        except Exception as error:
            print("Login error:", error)
            flash("Unable to login. Please try again.")

        finally:
            cursor.close()
            connection.close()

    return render_template("login.html")


# DASHBOARD
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        user_name=session["user_name"],
        role=session["role"]
    )


# LOGOUT
@app.route("/logout")
def logout():

    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("home"))


# ==========================================
# STEP 7: SHOP OWNER PRODUCT MANAGEMENT
# ==========================================

# VIEW ALL PRODUCTS BELONGING TO LOGGED-IN SHOP OWNER
@app.route("/manage-products")
def manage_products():

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                p.Product_ID,
                p.Product_Name,
                p.Price,
                p.Description,
                c.Category_Name,
                COALESCE(i.Quantity, 0) AS Quantity
            FROM Products p
            LEFT JOIN Category c ON p.Category_ID = c.Category_ID
            LEFT JOIN Inventory i ON p.Product_ID = i.Product_ID
            WHERE p.Admin_ID = %s
            ORDER BY p.Product_ID DESC
        """, (session["user_id"],))

        products = cursor.fetchall()

        return render_template(
            "manage_products.html",
            products=products
        )

    except Exception as error:
        print("Product loading error:", error)
        flash("Unable to load products.")
        return redirect(url_for("dashboard"))

    finally:
        cursor.close()
        connection.close()


# ADD NEW PRODUCT
@app.route("/products/add", methods=["GET", "POST"])
def add_product():

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT Category_ID, Category_Name FROM Category ORDER BY Category_Name"
        )
        categories = cursor.fetchall()

        if request.method == "POST":

            name = request.form.get("product_name", "").strip()
            description = request.form.get("description", "").strip()
            category_id = request.form.get("category_id", "")
            price = request.form.get("price", "")
            quantity = request.form.get("quantity", "")

            try:
                price = float(price)
                quantity = int(quantity)
                category_id = int(category_id)

                if not name or price <= 0 or quantity < 0:
                    raise ValueError("Invalid product details.")

                if not any(
                    category["Category_ID"] == category_id
                    for category in categories
                ):
                    raise ValueError("Invalid category.")

            except (ValueError, TypeError):
                flash("Enter valid product details, price and quantity.")
                return render_template(
                    "product_form.html",
                    categories=categories,
                    product=None,
                    page_title="Add Product"
                )

            cursor.execute("""
                INSERT INTO Products
                (Product_Name, Price, Description, Category_ID, Admin_ID)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                name,
                price,
                description,
                category_id,
                session["user_id"]
            ))

            product_id = cursor.lastrowid

            cursor.execute("""
                INSERT INTO Inventory
                (Product_ID, Quantity, Last_Updated)
                VALUES (%s, %s, NOW())
            """, (product_id, quantity))

            connection.commit()

            flash("Product added successfully!")
            return redirect(url_for("manage_products"))

        return render_template(
            "product_form.html",
            categories=categories,
            product=None,
            page_title="Add Product"
        )

    except Exception as error:
        connection.rollback()
        print("Add product error:", error)
        flash("Unable to add product. Please check your database.")
        return redirect(url_for("manage_products"))

    finally:
        cursor.close()
        connection.close()


# EDIT PRODUCT AND UPDATE STOCK
@app.route("/products/edit/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("dashboard"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                p.Product_ID,
                p.Product_Name,
                p.Price,
                p.Description,
                p.Category_ID,
                COALESCE(i.Quantity, 0) AS Quantity
            FROM Products p
            LEFT JOIN Inventory i ON p.Product_ID = i.Product_ID
            WHERE p.Product_ID = %s AND p.Admin_ID = %s
        """, (product_id, session["user_id"]))

        product = cursor.fetchone()

        if not product:
            flash("Product not found or you do not own it.")
            return redirect(url_for("manage_products"))

        cursor.execute(
            "SELECT Category_ID, Category_Name FROM Category ORDER BY Category_Name"
        )
        categories = cursor.fetchall()

        if request.method == "POST":

            name = request.form.get("product_name", "").strip()
            description = request.form.get("description", "").strip()
            category_id = request.form.get("category_id", "")
            price = request.form.get("price", "")
            quantity = request.form.get("quantity", "")

            try:
                price = float(price)
                quantity = int(quantity)
                category_id = int(category_id)

                if not name or price <= 0 or quantity < 0:
                    raise ValueError("Invalid product details.")

                if not any(
                    category["Category_ID"] == category_id
                    for category in categories
                ):
                    raise ValueError("Invalid category.")

            except (ValueError, TypeError):
                flash("Enter valid product details, price and quantity.")
                return render_template(
                    "product_form.html",
                    categories=categories,
                    product=product,
                    page_title="Edit Product"
                )

            cursor.execute("""
                UPDATE Products
                SET Product_Name = %s,
                    Price = %s,
                    Description = %s,
                    Category_ID = %s
                WHERE Product_ID = %s AND Admin_ID = %s
            """, (
                name,
                price,
                description,
                category_id,
                product_id,
                session["user_id"]
            ))

            cursor.execute("""
                INSERT INTO Inventory
                (Product_ID, Quantity, Last_Updated)
                VALUES (%s, %s, NOW())
                ON DUPLICATE KEY UPDATE
                    Quantity = VALUES(Quantity),
                    Last_Updated = NOW()
            """, (product_id, quantity))

            connection.commit()

            flash("Product updated successfully!")
            return redirect(url_for("manage_products"))

        return render_template(
            "product_form.html",
            categories=categories,
            product=product,
            page_title="Edit Product"
        )

    except Exception as error:
        connection.rollback()
        print("Edit product error:", error)
        flash("Unable to update product.")
        return redirect(url_for("manage_products"))

    finally:
        cursor.close()
        connection.close()


# DELETE PRODUCT
@app.route("/products/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("manage_products"))

    cursor = connection.cursor()

    try:
        cursor.execute("""
            DELETE FROM Inventory
            WHERE Product_ID = %s
            AND Product_ID IN (
                SELECT Product_ID FROM Products
                WHERE Product_ID = %s AND Admin_ID = %s
            )
        """, (product_id, product_id, session["user_id"]))

        cursor.execute("""
            DELETE FROM Products
            WHERE Product_ID = %s AND Admin_ID = %s
        """, (product_id, session["user_id"]))

        if cursor.rowcount == 0:
            connection.rollback()
            flash("Product not found.")
        else:
            connection.commit()
            flash("Product deleted successfully!")

    except Exception as error:
        connection.rollback()
        print("Delete product error:", error)
        flash(
            "This product cannot be deleted because it may be used "
            "in an existing cart or order."
        )

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("manage_products"))

# ==========================================
# STEP 8: FARMER PRODUCT BROWSING
# ==========================================

@app.route("/products")
def products():

    search = request.args.get("search", "").strip()
    category_id = request.args.get("category", "").strip()
    sort = request.args.get("sort", "name")

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return render_template(
            "products.html",
            products=[],
            categories=[],
            search=search,
            selected_category=category_id,
            selected_sort=sort
        )

    cursor = connection.cursor(dictionary=True)

    try:
        # Get all product categories
        cursor.execute("""
            SELECT Category_ID, Category_Name
            FROM Category
            ORDER BY Category_Name
        """)
        categories = cursor.fetchall()

        # Build product search query
        query = """
            SELECT
                p.Product_ID,
                p.Product_Name,
                p.Price,
                p.Description,
                c.Category_Name,
                a.Admin_Name AS Shop_Name,
                COALESCE(i.Quantity, 0) AS Quantity
            FROM Products p
            LEFT JOIN Category c
                ON p.Category_ID = c.Category_ID
            LEFT JOIN Admin a
                ON p.Admin_ID = a.Admin_ID
            LEFT JOIN Inventory i
                ON p.Product_ID = i.Product_ID
            WHERE 1 = 1
        """

        parameters = []

        # Search by product name
        if search:
            query += " AND p.Product_Name LIKE %s"
            parameters.append("%" + search + "%")

        # Filter by category
        if category_id:
            try:
                category_number = int(category_id)
                query += " AND p.Category_ID = %s"
                parameters.append(category_number)
            except ValueError:
                category_id = ""

        # Sort products
        if sort == "price_low":
            query += " ORDER BY p.Price ASC"
        elif sort == "price_high":
            query += " ORDER BY p.Price DESC"
        elif sort == "stock":
            query += " ORDER BY Quantity DESC"
        else:
            query += " ORDER BY p.Product_Name ASC"

        cursor.execute(query, tuple(parameters))
        product_list = cursor.fetchall()

        return render_template(
            "products.html",
            products=product_list,
            categories=categories,
            search=search,
            selected_category=category_id,
            selected_sort=sort
        )

    except Exception as error:
        print("Product browsing error:", error)
        flash("Unable to load products.")
        return render_template(
            "products.html",
            products=[],
            categories=[],
            search=search,
            selected_category=category_id,
            selected_sort=sort
        )

    finally:
        cursor.close()
        connection.close()

# STEP 9: SHOPPING CART

@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):

    if "user_id" not in session or session.get("role") != "farmer":
        flash("Please login as a farmer to add products.")
        return redirect(url_for("login"))

    try:
        quantity = int(request.form.get("quantity", 1))
        if quantity < 1:
            flash("Quantity must be at least 1.")
            return redirect(url_for("products"))
    except ValueError:
        flash("Please enter a valid quantity.")
        return redirect(url_for("products"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("products"))

    cursor = connection.cursor(dictionary=True)

    try:
        # Check product and available stock
        cursor.execute("""
            SELECT p.Product_ID, p.Product_Name,
                   COALESCE(i.Quantity, 0) AS Stock
            FROM Products p
            LEFT JOIN Inventory i ON p.Product_ID = i.Product_ID
            WHERE p.Product_ID = %s
        """, (product_id,))

        product = cursor.fetchone()

        if not product:
            flash("Product not found.")
            return redirect(url_for("products"))

        if product["Stock"] < quantity:
            flash("Not enough stock available.")
            return redirect(url_for("products"))

        # Find active cart for this farmer
        cursor.execute("""
            SELECT Cart_ID
            FROM Cart
            WHERE Customer_ID = %s AND Cart_Status = 'Active'
            ORDER BY Cart_ID DESC
            LIMIT 1
        """, (session["user_id"],))

        cart = cursor.fetchone()

        # Create a cart if one does not exist
        if not cart:
            cursor.execute("""
                INSERT INTO Cart (Customer_ID, Cart_Date, Cart_Status)
                VALUES (%s, CURDATE(), 'Active')
            """, (session["user_id"],))

            cart_id = cursor.lastrowid
        else:
            cart_id = cart["Cart_ID"]

        # Check whether product is already in cart
        cursor.execute("""
            SELECT Cart_Item_ID, Quantity
            FROM Cart_Item
            WHERE Cart_ID = %s AND Product_ID = %s
        """, (cart_id, product_id))

        existing_item = cursor.fetchone()

        if existing_item:
            new_quantity = existing_item["Quantity"] + quantity

            if new_quantity > product["Stock"]:
                flash("Requested quantity exceeds available stock.")
                return redirect(url_for("products"))

            cursor.execute("""
                UPDATE Cart_Item
                SET Quantity = %s
                WHERE Cart_Item_ID = %s
            """, (new_quantity, existing_item["Cart_Item_ID"]))

        else:
            cursor.execute("""
                INSERT INTO Cart_Item (Cart_ID, Product_ID, Quantity)
                VALUES (%s, %s, %s)
            """, (cart_id, product_id, quantity))

        connection.commit()
        flash("Product added to cart successfully!")

    except Exception as error:
        connection.rollback()
        print("Add to cart error:", error)
        flash("Unable to add product to cart.")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("products"))


# VIEW CART
@app.route("/cart")
def view_cart():

    if "user_id" not in session or session.get("role") != "farmer":
        flash("Please login as a farmer to view your cart.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return render_template("cart.html", items=[], total=0)

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT Cart_ID
            FROM Cart
            WHERE Customer_ID = %s AND Cart_Status = 'Active'
            ORDER BY Cart_ID DESC
            LIMIT 1
        """, (session["user_id"],))

        cart = cursor.fetchone()
        items = []
        total = 0

        if cart:
            cursor.execute("""
                SELECT
                    ci.Cart_Item_ID,
                    ci.Product_ID,
                    ci.Quantity,
                    p.Product_Name,
                    p.Price,
                    COALESCE(i.Quantity, 0) AS Stock,
                    (ci.Quantity * p.Price) AS Subtotal
                FROM Cart_Item ci
                JOIN Products p ON ci.Product_ID = p.Product_ID
                LEFT JOIN Inventory i ON p.Product_ID = i.Product_ID
                WHERE ci.Cart_ID = %s
                ORDER BY p.Product_Name
            """, (cart["Cart_ID"],))

            items = cursor.fetchall()
            total = sum(float(item["Subtotal"]) for item in items)

        return render_template("cart.html", items=items, total=total)

    except Exception as error:
        print("View cart error:", error)
        flash("Unable to load your cart.")
        return render_template("cart.html", items=[], total=0)

    finally:
        cursor.close()
        connection.close()


# UPDATE CART QUANTITY
@app.route("/cart/update/<int:item_id>", methods=["POST"])
def update_cart(item_id):

    if "user_id" not in session or session.get("role") != "farmer":
        return redirect(url_for("login"))

    try:
        quantity = int(request.form.get("quantity", 1))
        if quantity < 1:
            flash("Quantity must be at least 1.")
            return redirect(url_for("view_cart"))
    except ValueError:
        flash("Enter a valid quantity.")
        return redirect(url_for("view_cart"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("view_cart"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT ci.Cart_Item_ID, ci.Product_ID, c.Cart_ID
            FROM Cart_Item ci
            JOIN Cart c ON ci.Cart_ID = c.Cart_ID
            WHERE ci.Cart_Item_ID = %s
              AND c.Customer_ID = %s
              AND c.Cart_Status = 'Active'
        """, (item_id, session["user_id"]))

        item = cursor.fetchone()

        if not item:
            flash("Cart item not found.")
            return redirect(url_for("view_cart"))

        cursor.execute("""
            SELECT Quantity
            FROM Inventory
            WHERE Product_ID = %s
        """, (item["Product_ID"],))

        stock = cursor.fetchone()

        if not stock or quantity > stock["Quantity"]:
            flash("Requested quantity exceeds available stock.")
            return redirect(url_for("view_cart"))

        cursor.execute("""
            UPDATE Cart_Item
            SET Quantity = %s
            WHERE Cart_Item_ID = %s
        """, (quantity, item_id))

        connection.commit()
        flash("Cart quantity updated.")

    except Exception as error:
        connection.rollback()
        print("Update cart error:", error)
        flash("Unable to update cart.")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("view_cart"))


# REMOVE CART ITEM
@app.route("/cart/remove/<int:item_id>", methods=["POST"])
def remove_cart_item(item_id):

    if "user_id" not in session or session.get("role") != "farmer":
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("view_cart"))

    cursor = connection.cursor()

    try:
        cursor.execute("""
            DELETE ci FROM Cart_Item ci
            JOIN Cart c ON ci.Cart_ID = c.Cart_ID
            WHERE ci.Cart_Item_ID = %s
              AND c.Customer_ID = %s
              AND c.Cart_Status = 'Active'
        """, (item_id, session["user_id"]))

        connection.commit()
        flash("Product removed from cart.")

    except Exception as error:
        connection.rollback()
        print("Remove cart item error:", error)
        flash("Unable to remove product.")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("view_cart"))

# STEP 10: CHECKOUT AND PLACE ORDER

@app.route("/checkout", methods=["GET", "POST"])
def checkout():

    if "user_id" not in session or session.get("role") != "farmer":
        flash("Please login as a farmer.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("view_cart"))

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT Cart_ID
            FROM Cart
            WHERE Customer_ID = %s AND Cart_Status = 'Active'
            ORDER BY Cart_ID DESC
            LIMIT 1
        """, (session["user_id"],))

        cart = cursor.fetchone()

        if not cart:
            flash("Your cart is empty.")
            return redirect(url_for("view_cart"))

        cursor.execute("""
            SELECT
                ci.Product_ID,
                ci.Quantity,
                p.Product_Name,
                p.Price,
                COALESCE(i.Quantity, 0) AS Stock,
                (ci.Quantity * p.Price) AS Subtotal
            FROM Cart_Item ci
            JOIN Products p ON ci.Product_ID = p.Product_ID
            LEFT JOIN Inventory i ON p.Product_ID = i.Product_ID
            WHERE ci.Cart_ID = %s
        """, (cart["Cart_ID"],))

        items = cursor.fetchall()

        if not items:
            flash("Your cart is empty.")
            return redirect(url_for("view_cart"))

        total = sum(float(item["Subtotal"]) for item in items)

        if request.method == "GET":
            return render_template(
                "checkout.html",
                items=items,
                total=total
            )

        payment_mode = request.form.get("payment_mode")

        if payment_mode not in ["Online", "COD", "Pay at Shop"]:
            flash("Please select a valid payment method.")
            return redirect(url_for("checkout"))

        # Start database transaction
        connection.start_transaction()

        # Lock inventory rows and verify stock
        for item in items:
            cursor.execute("""
                SELECT Quantity
                FROM Inventory
                WHERE Product_ID = %s
                FOR UPDATE
            """, (item["Product_ID"],))

            stock_record = cursor.fetchone()

            if not stock_record or stock_record["Quantity"] < item["Quantity"]:
                raise ValueError(
                    "Insufficient stock for " + item["Product_Name"]
                )

        # Create order
        cursor.execute("""
            INSERT INTO Orders
            (Customer_ID, Order_Date, Total_Amount, Order_Status)
            VALUES (%s, NOW(), %s, 'Pending')
        """, (session["user_id"], total))

        order_id = cursor.lastrowid

        # Save order items and reduce inventory
        for item in items:

            cursor.execute("""
                INSERT INTO Order_Item
                (Order_ID, Product_ID, Quantity, Price)
                VALUES (%s, %s, %s, %s)
            """, (
                order_id,
                item["Product_ID"],
                item["Quantity"],
                item["Price"]
            ))

            cursor.execute("""
                UPDATE Inventory
                SET Quantity = Quantity - %s,
                    Last_Updated = NOW()
                WHERE Product_ID = %s
            """, (
                item["Quantity"],
                item["Product_ID"]
            ))

        # Save payment record
        cursor.execute("""
            INSERT INTO Payment
            (Order_ID, Payment_Date, Amount, Payment_Mode, Payment_Status)
            VALUES (%s, NOW(), %s, %s, 'Pending')
        """, (order_id, total, payment_mode))

        # Mark cart as ordered
        cursor.execute("""
            UPDATE Cart
            SET Cart_Status = 'Ordered'
            WHERE Cart_ID = %s
        """, (cart["Cart_ID"],))

        connection.commit()

        return render_template(
            "order_success.html",
            order_id=order_id,
            total=total,
            payment_mode=payment_mode
        )

    except ValueError as error:
        connection.rollback()
        flash(str(error))
        return redirect(url_for("view_cart"))

    except Exception as error:
        connection.rollback()
        print("Checkout error:", error)
        flash("Unable to place your order. Please try again.")
        return redirect(url_for("view_cart"))

    finally:
        cursor.close()
        connection.close()

# STEP 11: FARMER ORDER HISTORY

@app.route("/my-orders")
def my_orders():

    if "user_id" not in session or session.get("role") != "farmer":
        flash("Please login as a farmer to view your orders.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return render_template("my_orders.html", orders=[])

    cursor = connection.cursor(dictionary=True)

    try:
        # Get all orders placed by the logged-in farmer
        cursor.execute("""
            SELECT
                o.Order_ID,
                o.Order_Date,
                o.Total_Amount,
                o.Order_Status,
                (
                    SELECT p.Payment_Mode
                    FROM Payment p
                    WHERE p.Order_ID = o.Order_ID
                    ORDER BY p.Payment_ID DESC
                    LIMIT 1
                ) AS Payment_Mode,
                (
                    SELECT p.Payment_Status
                    FROM Payment p
                    WHERE p.Order_ID = o.Order_ID
                    ORDER BY p.Payment_ID DESC
                    LIMIT 1
                ) AS Payment_Status
            FROM Orders o
            WHERE o.Customer_ID = %s
            ORDER BY o.Order_Date DESC
        """, (session["user_id"],))

        orders = cursor.fetchall()

        # Get products belonging to each order
        for order in orders:
            cursor.execute("""
                SELECT
                    p.Product_Name,
                    oi.Quantity,
                    oi.Price,
                    (oi.Quantity * oi.Price) AS Subtotal
                FROM Order_Item oi
                JOIN Products p ON oi.Product_ID = p.Product_ID
                WHERE oi.Order_ID = %s
            """, (order["Order_ID"],))

            order["items"] = cursor.fetchall()

        return render_template("my_orders.html", orders=orders)

    except Exception as error:
        print("Order history error:", error)
        flash("Unable to load your orders.")
        return render_template("my_orders.html", orders=[])

    finally:
        cursor.close()
        connection.close()

# STEP 12: SHOP OWNER ORDER MANAGEMENT

@app.route("/shop-orders")
def shop_orders():

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return render_template("shop_orders.html", orders=[])

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT DISTINCT
                o.Order_ID,
                o.Order_Date,
                o.Total_Amount,
                o.Order_Status,
                c.Name AS Customer_Name,
                c.Phone AS Customer_Phone,
                c.Address AS Customer_Address
            FROM Orders o
            JOIN Customer c ON o.Customer_ID = c.Customer_ID
            JOIN Order_Item oi ON o.Order_ID = oi.Order_ID
            JOIN Products p ON oi.Product_ID = p.Product_ID
            WHERE p.Admin_ID = %s
            ORDER BY o.Order_Date DESC
        """, (session["user_id"],))

        orders = cursor.fetchall()

        for order in orders:
            cursor.execute("""
                SELECT
                    p.Product_Name,
                    oi.Quantity,
                    oi.Price,
                    (oi.Quantity * oi.Price) AS Subtotal
                FROM Order_Item oi
                JOIN Products p ON oi.Product_ID = p.Product_ID
                WHERE oi.Order_ID = %s
                  AND p.Admin_ID = %s
            """, (order["Order_ID"], session["user_id"]))

            order["items"] = cursor.fetchall()

        return render_template("shop_orders.html", orders=orders)

    except Exception as error:
        print("Shop orders error:", error)
        flash("Unable to load orders.")
        return render_template("shop_orders.html", orders=[])

    finally:
        cursor.close()
        connection.close()


# UPDATE ORDER STATUS
@app.route("/shop-orders/update/<int:order_id>", methods=["POST"])
def update_order_status(order_id):

    if "user_id" not in session or session.get("role") != "shop_owner":
        flash("Please login as a Shop Owner.")
        return redirect(url_for("login"))

    new_status = request.form.get("order_status")

    allowed_statuses = [
        "Pending",
        "Confirmed",
        "Shipped",
        "Delivered",
        "Cancelled"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid order status.")
        return redirect(url_for("shop_orders"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return redirect(url_for("shop_orders"))

    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT o.Order_ID
            FROM Orders o
            JOIN Order_Item oi ON o.Order_ID = oi.Order_ID
            JOIN Products p ON oi.Product_ID = p.Product_ID
            WHERE o.Order_ID = %s
              AND p.Admin_ID = %s
            LIMIT 1
        """, (order_id, session["user_id"]))

        owned_order = cursor.fetchone()

        if not owned_order:
            flash("Order not found or you do not manage its products.")
            return redirect(url_for("shop_orders"))

        cursor.execute("""
            UPDATE Orders
            SET Order_Status = %s
            WHERE Order_ID = %s
        """, (new_status, order_id))

        connection.commit()
        flash("Order status updated successfully.")

    except Exception as error:
        connection.rollback()
        print("Order status update error:", error)
        flash("Unable to update order status.")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("shop_orders"))

# STEP 13: ADMIN LOGIN

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if (
            email == os.getenv("ADMIN_EMAIL")
            and password == os.getenv("ADMIN_PASSWORD")
        ):
            session.clear()
            session["role"] = "admin"
            session["user_name"] = "Administrator"

            return redirect(url_for("admin_dashboard"))

        flash("Invalid administrator email or password.")

    return render_template("admin_login.html")


# ADMIN DASHBOARD

@app.route("/admin/dashboard")
def admin_dashboard():

    if session.get("role") != "admin":
        flash("Please login as administrator.")
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

    if not connection:
        flash("Database connection failed.")
        return render_template(
            "admin_dashboard.html",
            stats={},
            recent_orders=[],
            payment_reports=[]
        )

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM Customer) AS total_farmers,
                (SELECT COUNT(*) FROM Admin) AS total_shop_owners,
                (SELECT COUNT(*) FROM Products) AS total_products,
                (SELECT COUNT(*) FROM Orders) AS total_orders,
                (
                    SELECT COALESCE(SUM(Total_Amount), 0)
                    FROM Orders
                    WHERE Order_Status != 'Cancelled'
                ) AS total_order_value,
                (
                    SELECT COALESCE(SUM(Amount), 0)
                    FROM Payment
                    WHERE Payment_Status = 'Success'
                ) AS completed_payments
        """)

        stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                o.Order_ID,
                o.Order_Date,
                o.Total_Amount,
                o.Order_Status,
                c.Name AS Customer_Name
            FROM Orders o
            JOIN Customer c ON o.Customer_ID = c.Customer_ID
            ORDER BY o.Order_Date DESC
            LIMIT 10
        """)

        recent_orders = cursor.fetchall()

        cursor.execute("""
            SELECT
                Payment_Mode,
                COUNT(*) AS payment_count,
                COALESCE(SUM(Amount), 0) AS total_amount
            FROM Payment
            GROUP BY Payment_Mode
            ORDER BY Payment_Mode
        """)

        payment_reports = cursor.fetchall()

        return render_template(
            "admin_dashboard.html",
            stats=stats,
            recent_orders=recent_orders,
            payment_reports=payment_reports
        )

    except Exception as error:
        print("Admin dashboard error:", error)
        flash("Unable to load administrator dashboard.")

        return render_template(
            "admin_dashboard.html",
            stats={},
            recent_orders=[],
            payment_reports=[]
        )

    finally:
        cursor.close()
        connection.close()


# ADMIN LOGOUT

@app.route("/admin/logout")
def admin_logout():

    session.clear()
    flash("Administrator logged out successfully.")

    return redirect(url_for("admin_login"))

# DATABASE TEST
@app.route("/database-test")
def database_test():

    connection = get_db_connection()

    if connection:
        cursor = connection.cursor()
        cursor.execute("SHOW TABLES")
        tables = cursor.fetchall()

        cursor.close()
        connection.close()

        return (
            "<h1>Cropstead Database Connected!</h1>"
            f"<p>Total Tables: {len(tables)}</p>"
        )

    return "<h1>Database Connection Failed!</h1>", 500


if __name__ == "__main__":
    app.run(debug=True)
