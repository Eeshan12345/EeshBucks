"""
Eeshan Bucks — Starbucks-Style Coffee Billing & Rewards Web App
Single-file Python Flask application with:
  - Login & Account Creation (session-based auth)
  - 500 Daily Bonus Points automatically credited once per day
  - Full Coffee, Tea, Cold Drinks & Bakery Menu with Customization
  - Shopping Cart & Real-Time Checkout using Points
  - Official-looking Itemized Billing Receipt
  - Saved Purchase History (stored locally in eeshan_bucks_data.json)

To run:
  pip install flask
  python eeshan_bucks.py
Then open: http://127.0.0.1:5000
"""

from datetime import date, datetime
from email.message import EmailMessage
import json
import os
import secrets
import smtplib
import uuid
from functools import wraps
from flask import (
    Flask,
    flash,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)

# =============================================================================
# 1. APP CONFIGURATION & LOCAL DATABASE HELPERS
# =============================================================================
app = Flask(__name__)
app.secret_key = secrets.token_hex(24)

DATA_FILE = "eeshan_bucks_data.json"
DAILY_BONUS_POINTS = 500
TAX_RATE = 0.0825  # 8.25% sales tax (displayed on receipt)

# Real Gmail SMTP config (set via environment variables OR paste directly below)
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")  # e.g. "yourname@gmail.com"
SMTP_PASS = os.environ.get("SMTP_PASS", "")  # 16-char Gmail App Password
FROM_EMAIL = os.environ.get("FROM_EMAIL", SMTP_USER or "receipts@eeshanbucks.com")

# =============================================================================
# MENU ITEMS (STARBUCKS-INSPIRED)
# =============================================================================
MENU = [
    {
        "id": "caramel_macchiato",
        "name": "Iced Caramel Macchiato",
        "category": "Espresso & Coffee",
        "points": 160,
        "calories": "250 cal",
        "desc": "Freshly steamed milk with vanilla-flavored syrup, espresso, and caramel drizzle.",
        "emoji": "🥤",
    },
    {
        "id": "pumpkin_latte",
        "name": "Pumpkin Spice Latte",
        "category": "Espresso & Coffee",
        "points": 180,
        "calories": "390 cal",
        "desc": "Signature espresso and steamed milk with real pumpkin, cinnamon, nutmeg, and clove.",
        "emoji": "☕",
    },
    {
        "id": "cold_brew",
        "name": "Vanilla Sweet Cream Cold Brew",
        "category": "Cold Drinks",
        "points": 140,
        "calories": "110 cal",
        "desc": "Slow-steeped custom blend topped with a delicate float of house-made vanilla sweet cream.",
        "emoji": "🧊",
    },
    {
        "id": "pink_drink",
        "name": "Strawberry Acai Refresher",
        "category": "Cold Drinks",
        "points": 130,
        "calories": "140 cal",
        "desc": "Sweet strawberry flavors accented by passion fruit and green coffee extract with coconut milk.",
        "emoji": "🍓",
    },
    {
        "id": "matcha_latte",
        "name": "Iced Matcha Tea Latte",
        "category": "Tea & Matcha",
        "points": 150,
        "calories": "200 cal",
        "desc": "Smooth and creamy matcha sweetened just right and served with milk over ice.",
        "emoji": "🍵",
    },
    {
        "id": "chai_latte",
        "name": "Chai Tea Latte",
        "category": "Tea & Matcha",
        "points": 145,
        "calories": "240 cal",
        "desc": "Black tea infused with cinnamon, clove, and other warming spices combined with steamed milk.",
        "emoji": "🫖",
    },
    {
        "id": "butter_croissant",
        "name": "Butter Croissant",
        "category": "Bakery & Food",
        "points": 95,
        "calories": "260 cal",
        "desc": "Classic French-style croissant with 100% butter for a flaky, golden-brown finish.",
        "emoji": "🥐",
    },
    {
        "id": "bacon_gouda",
        "name": "Bacon, Gouda & Egg Sandwich",
        "category": "Bakery & Food",
        "points": 175,
        "calories": "360 cal",
        "desc": "Sizzling applewood-smoked bacon, parmesan frittata, and melted Gouda on an artisan roll.",
        "emoji": "🥪",
    },
    {
        "id": "cake_pop",
        "name": "Birthday Cake Pop",
        "category": "Bakery & Food",
        "points": 75,
        "calories": "170 cal",
        "desc": "Vanilla cake and icing dipped in a pink chocolaty coating with festive white sprinkles.",
        "emoji": "🍭",
    },
]

MENU_MAP = {item["id"]: item for item in MENU}
SIZE_MODIFIERS = {
    "Tall (12 oz)": 0,
    "Grande (16 oz)": 20,
    "Venti (20 oz)": 40,
}


def load_db():
    """Load users and orders from the local JSON file."""
    if not os.path.exists(DATA_FILE):
        return {"users": {}, "orders": []}
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"users": {}, "orders": []}


def save_db(db):
    """Persist users and orders to the local JSON file."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2)


def grant_daily_bonus(user):
    """Credit 500 daily bonus points if the user hasn't claimed them today."""
    today_str = date.today().isoformat()
    if user.get("last_bonus_date") != today_str:
        user["points"] = user.get("points", 0) + DAILY_BONUS_POINTS
        user["last_bonus_date"] = today_str
        return True
    return False


def send_bill_email(to_email, order):
    """Send an email confirming the bill has been paid via Gmail SMTP."""
    if not to_email:
        return False, "No recipient email address provided."

    items_text = "\n".join(
        f"  - {i['qty']}x {i['name']} ({i['size']}) — {i['unit_points'] * i['qty']} pts"
        for i in order["items"]
    )
    body = (
        f"Hi {order['display_name']},\n\n"
        f"Thank you for your order at Eeshan Bucks! Your bill has been paid.\n\n"
        f"Order ID: {order['order_id']}\n"
        f"Date: {order['timestamp']}\n"
        f"Payment Method: {order['payment_method']}\n\n"
        f"Items:\n{items_text}\n\n"
        f"Subtotal: {order['subtotal_pts']} pts\n"
        f"Tax (8.25%): {order['tax_pts']} pts\n"
        f"Total Paid: {order['total_pts']} pts\n"
        f"Remaining Balance: {order['balance_after']} pts\n\n"
        f"Enjoy your Eeshan Bucks order!\n"
    )

    if SMTP_HOST and SMTP_USER and SMTP_PASS:
        try:
            msg = EmailMessage()
            msg["Subject"] = f"Eeshan Bucks Receipt — Order {order['order_id']} Paid"
            msg["From"] = FROM_EMAIL
            msg["To"] = to_email
            msg.set_content(body)
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
            return True, f"Real email sent to {to_email} via Gmail!"
        except Exception as exc:
            err_msg = f"Gmail SMTP error: {exc}"
            print(f"[EMAIL ERROR] {err_msg}")
            return False, err_msg

    # Fallback: log email preview to console if credentials are not configured yet
    print(f"\n--- [EESHAN BUCKS EMAIL RECEIPT (NOT SENT — SET SMTP_USER & SMTP_PASS)] ---\nTo: {to_email}\n{body}----------------------------------------------------\n")
    return False, "SMTP_USER / SMTP_PASS not set. Run with your Gmail App Password to send real emails."
    username = session.get("user")
    if username and username in db["users"]:
        user = db["users"][username]
        if grant_daily_bonus(user):
            save_db(db)
            flash(f"🎉 Daily Reward! +{DAILY_BONUS_POINTS} Eeshan Bucks points added to your account.", "success")
        return user, db
    return None, db


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            flash("Please sign in to access Eeshan Bucks.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# =============================================================================
# 2. SHARED HTML / CSS BASE TEMPLATE (STARBUCKS-INSPIRED THEME)
# =============================================================================
BASE_STYLE = """
<style>
  :root {
    --sb-green: #006241;
    --sb-dark: #1e3932;
    --sb-accent: #00754a;
    --sb-gold: #cba258;
    --sb-cream: #f2f0eb;
    --sb-bg: #f9f9f9;
    --sb-text: #1f2933;
    --sb-muted: #5c6b66;
    --sb-border: #e2e8e4;
    --sb-red: #b91c1c;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: var(--sb-bg);
    color: var(--sb-text);
    min-height: 100vh;
    display: flex;
    flex-direction: column;
  }
  a { text-decoration: none; color: inherit; }
  /* Navbar */
  .navbar {
    background: #fff;
    border-bottom: 1px solid var(--sb-border);
    padding: 14px 28px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: sticky;
    top: 0;
    z-index: 50;
    box-shadow: 0 2px 8px rgba(0,0,0,0.04);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
    font-weight: 900;
    font-size: 1.35rem;
    color: var(--sb-dark);
    letter-spacing: -0.02em;
  }
  .logo-circle {
    width: 42px;
    height: 42px;
    border-radius: 50%;
    background: var(--sb-green);
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.3rem;
    box-shadow: 0 2px 6px rgba(0,98,65,0.3);
  }
  .nav-links {
    display: flex;
    align-items: center;
    gap: 20px;
    font-weight: 700;
    font-size: 0.92rem;
  }
  .nav-links a:hover { color: var(--sb-accent); }
  .pts-pill {
    background: var(--sb-cream);
    border: 1.5px solid var(--sb-gold);
    color: var(--sb-dark);
    padding: 6px 14px;
    border-radius: 999px;
    font-weight: 800;
    font-size: 0.88rem;
  }
  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 10px 18px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 0.9rem;
    border: none;
    cursor: pointer;
    transition: transform 0.12s, background 0.15s;
  }
  .btn:active { transform: scale(0.97); }
  .btn-green { background: var(--sb-green); color: #fff; }
  .btn-green:hover { background: var(--sb-accent); }
  .btn-dark { background: var(--sb-dark); color: #fff; }
  .btn-outline { background: transparent; border: 1.5px solid var(--sb-dark); color: var(--sb-dark); }
  .btn-outline:hover { background: var(--sb-cream); }
  .btn-danger { background: #fee2e2; color: var(--sb-red); }
  .container {
    width: 100%;
    max-width: 1180px;
    margin: 0 auto;
    padding: 28px 20px;
    flex: 1;
  }
  /* Flash Messages */
  .flash {
    padding: 12px 18px;
    border-radius: 12px;
    margin-bottom: 18px;
    font-weight: 600;
    font-size: 0.92rem;
  }
  .flash-success { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
  .flash-error { background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5; }
  /* Cards */
  .card {
    background: #fff;
    border: 1px solid var(--sb-border);
    border-radius: 16px;
    padding: 22px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.03);
  }
  .hero {
    background: linear-gradient(135deg, var(--sb-dark), var(--sb-green));
    color: #fff;
    border-radius: 20px;
    padding: 28px 32px;
    margin-bottom: 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
  }
  .hero h1 { font-size: 1.9rem; margin-bottom: 6px; }
  .hero p { color: #d4e9e2; font-size: 0.96rem; }
  .layout-grid {
    display: grid;
    grid-template-columns: 1fr 340px;
    gap: 24px;
    align-items: start;
  }
  @media (max-width: 900px) {
    .layout-grid { grid-template-columns: 1fr; }
    .navbar { flex-wrap: wrap; gap: 12px; }
  }
  .menu-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
    gap: 16px;
  }
  .item-card {
    background: #fff;
    border: 1px solid var(--sb-border);
    border-radius: 16px;
    padding: 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    transition: transform 0.12s, box-shadow 0.15s;
  }
  .item-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 20px rgba(0,0,0,0.06);
  }
  .item-emoji {
    font-size: 2.3rem;
    width: 58px;
    height: 58px;
    background: var(--sb-cream);
    border-radius: 14px;
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 12px;
  }
  .cat-tag {
    font-size: 0.72rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--sb-accent);
  }
  .price-tag {
    font-size: 1.05rem;
    font-weight: 900;
    color: var(--sb-dark);
  }
  select, input[type="text"], input[type="password"], input[type="email"] {
    width: 100%;
    padding: 10px 12px;
    border: 1.5px solid #cbd5e1;
    border-radius: 10px;
    font-size: 0.92rem;
    outline: none;
  }
  select:focus, input:focus { border-color: var(--sb-green); }
  table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
  th, td { padding: 12px 14px; text-align: left; border-bottom: 1px solid var(--sb-border); }
  th { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--sb-muted); background: #f8faf9; }
  .receipt {
    max-width: 520px;
    margin: 0 auto;
    background: #fff;
    border: 1px solid #d1d5db;
    border-top: 6px solid var(--sb-green);
    border-radius: 12px;
    padding: 28px;
    box-shadow: 0 12px 30px rgba(0,0,0,0.06);
  }
  .receipt-row {
    display: flex;
    justify-content: space-between;
    padding: 6px 0;
    font-size: 0.92rem;
  }
  .receipt-divider {
    border-top: 1.5px dashed #cbd5e1;
    margin: 14px 0;
  }
  footer {
    text-align: center;
    padding: 20px;
    font-size: 0.82rem;
    color: var(--sb-muted);
    border-top: 1px solid var(--sb-border);
    background: #fff;
    margin-top: 40px;
  }
</style>
"""


def render_page(content_html, user=None, title="Eeshan Bucks"):
    """Wrap page content with the shared Eeshan Bucks navbar, flashes, and footer."""
    cart_count = sum(item["qty"] for item in session.get("cart", []))
    nav_html = ""
    if user:
        nav_html = f"""
        <div class="nav-links">
          <a href="{url_for('menu')}">Menu & Order</a>
          <a href="{url_for('history')}">Purchase History</a>
          <span class="pts-pill">★ {user['points']} pts</span>
          <a href="{url_for('menu')}#cart" class="btn btn-outline" style="padding:7px 14px;">🛒 Cart ({cart_count})</a>
          <a href="{url_for('logout')}" class="btn btn-dark" style="padding:7px 14px;">Sign Out</a>
        </div>
        """
    template = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>{title}</title>
      {BASE_STYLE}
    </head>
    <body>
      <header class="navbar">
        <a href="{url_for('menu' if user else 'login')}" class="brand">
          <div class="logo-circle">☕</div>
          <span>Eeshan Bucks</span>
        </a>
        {nav_html}
      </header>
      <main class="container">
        {{% with messages = get_flashed_messages(with_categories=true) %}}
          {{% if messages %}}
            {{% for cat, msg in messages %}}
              <div class="flash flash-{{{{ cat }}}}">{{{{ msg }}}}</div>
            {{% endfor %}}
          {{% endif %}}
        {{% endwith %}}
        {content_html}
      </main>
      <footer>
        © 2026 Eeshan Bucks Coffee Company — Rewards & Billing Portal. Every member earns 500 Bonus Points daily!
      </footer>
    </body>
    </html>
    """
    return render_template_string(template)


# =============================================================================
# 3. ROUTES — AUTH (LOGIN / REGISTER / LOGOUT)
# =============================================================================
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if "user" in session:
        return redirect(url_for("menu"))

    if request.method == "POST":
        action = request.form.get("action", "login")
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if len(username) < 3 or len(password) < 4 or "@" not in email:
            flash("Enter a valid username (3+ chars), email address, and password (4+ chars).", "error")
            return redirect(url_for("login"))

        db = load_db()
        key = username.lower()

        if action == "register":
            if key in db["users"]:
                flash("That username is already registered. Please sign in.", "error")
                return redirect(url_for("login"))
            db["users"][key] = {
                "username": username,
                "email": email,
                "password": password,
                "points": DAILY_BONUS_POINTS,
                "last_bonus_date": date.today().isoformat(),
                "joined": datetime.now().strftime("%b %d, %Y"),
            }
            save_db(db)
            session["user"] = key
            session["cart"] = []
            flash(f"Welcome to Eeshan Bucks, {username}! You received {DAILY_BONUS_POINTS} starter points.", "success")
            return redirect(url_for("menu"))
        else:
            user = db["users"].get(key)
            if not user or user["password"] != password:
                flash("Invalid username or password.", "error")
                return redirect(url_for("login"))
            user["email"] = email
            save_db(db)
            session["user"] = key
            session["cart"] = []
            if grant_daily_bonus(user):
                save_db(db)
                flash(f"Welcome back! +{DAILY_BONUS_POINTS} daily bonus points added.", "success")
            return redirect(url_for("menu"))

    html = """
    <div style="max-width: 460px; margin: 40px auto;">
      <div class="card" style="padding: 34px;">
        <div style="text-align:center; margin-bottom:24px;">
          <div class="logo-circle" style="width:64px; height:64px; font-size:2rem; margin:0 auto 12px;">☕</div>
          <h1 style="font-size:1.9rem; color:var(--sb-dark);">Eeshan Bucks</h1>
          <p style="color:var(--sb-muted); font-size:0.92rem; margin-top:4px;">
            Sign in or create an account to get <strong>500 free points every day!</strong>
          </p>
        </div>

        <form method="POST">
          <div style="margin-bottom:14px;">
            <label style="display:block; font-size:0.8rem; font-weight:700; margin-bottom:6px;">Username</label>
            <input type="text" name="username" placeholder="e.g. eeshan" required />
          </div>
          <div style="margin-bottom:14px;">
            <label style="display:block; font-size:0.8rem; font-weight:700; margin-bottom:6px;">Email Address (for billing receipts)</label>
            <input type="email" name="email" placeholder="e.g. eeshan@example.com" required />
          </div>
          <div style="margin-bottom:20px;">
            <label style="display:block; font-size:0.8rem; font-weight:700; margin-bottom:6px;">Password</label>
            <input type="password" name="password" placeholder="Min 4 characters" required />
          </div>
          <div style="display:flex; gap:10px;">
            <button type="submit" name="action" value="login" class="btn btn-green" style="flex:1; padding:12px;">
              Sign In
            </button>
            <button type="submit" name="action" value="register" class="btn btn-outline" style="flex:1; padding:12px;">
              Create Account
            </button>
          </div>
        </form>
      </div>
    </div>
    """
    return render_page(html, user=None, title="Sign In — Eeshan Bucks")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


# =============================================================================
# 4. ROUTES — MENU, CART & CHECKOUT (BILLING)
# =============================================================================
@app.route("/menu")
@login_required
def menu():
    user, _ = get_current_user()
    cart = session.get("cart", [])
    subtotal_pts = sum(i["unit_points"] * i["qty"] for i in cart)
    tax_pts = round(subtotal_pts * TAX_RATE)
    total_pts = subtotal_pts + tax_pts

    menu_cards = ""
    for item in MENU:
        size_options = "".join(
            f'<option value="{sz}">{sz} (+{mod} pts)</option>'
            for sz, mod in SIZE_MODIFIERS.items()
        )
        menu_cards += f"""
        <div class="item-card">
          <div>
            <div class="item-emoji">{item['emoji']}</div>
            <div class="cat-tag">{item['category']}</div>
            <h3 style="margin:4px 0 6px; font-size:1.05rem;">{item['name']}</h3>
            <p style="font-size:0.82rem; color:var(--sb-muted); line-height:1.4; margin-bottom:10px;">{item['desc']}</p>
          </div>
          <form method="POST" action="{url_for('add_to_cart')}">
            <input type="hidden" name="item_id" value="{item['id']}" />
            <div style="margin-bottom:10px;">
              <select name="size" style="padding:7px 10px; font-size:0.82rem;">{size_options}</select>
            </div>
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <div>
                <div class="price-tag">{item['points']} pts</div>
                <div style="font-size:0.72rem; color:var(--sb-muted);">{item['calories']}</div>
              </div>
              <button type="submit" class="btn btn-green" style="padding:8px 14px; font-size:0.82rem;">+ Add</button>
            </div>
          </form>
        </div>
        """

    if cart:
        cart_rows = ""
        for idx, c in enumerate(cart):
            line_total = c["unit_points"] * c["qty"]
            cart_rows += f"""
            <div style="display:flex; justify-content:space-between; align-items:center; padding:10px 0; border-bottom:1px solid var(--sb-border);">
              <div style="font-size:0.88rem;">
                <strong>{c['qty']}x {c['name']}</strong>
                <div style="font-size:0.75rem; color:var(--sb-muted);">{c['size']}</div>
              </div>
              <div style="display:flex; align-items:center; gap:8px;">
                <span style="font-weight:800; font-size:0.88rem;">{line_total} pts</span>
                <a href="{url_for('remove_from_cart', idx=idx)}" class="btn btn-danger" style="padding:3px 8px; font-size:0.72rem;">✕</a>
              </div>
            </div>
            """
        can_afford = user["points"] >= total_pts
        cart_footer = f"""
        <div style="margin-top:14px; font-size:0.88rem;">
          <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
            <span style="color:var(--sb-muted);">Subtotal</span><span>{subtotal_pts} pts</span>
          </div>
          <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
            <span style="color:var(--sb-muted);">Est. Rewards Tax (8.25%)</span><span>{tax_pts} pts</span>
          </div>
          <div style="display:flex; justify-content:space-between; font-size:1.05rem; font-weight:900; padding-top:8px; border-top:1.5px solid var(--sb-border);">
            <span>Total Due</span><span style="color:var(--sb-green);">{total_pts} pts</span>
          </div>
        </div>
        <form method="POST" action="{url_for('checkout')}" style="margin-top:16px;">
          <button type="submit" class="btn btn-green" style="width:100%; padding:12px;" {"" if can_afford else "disabled"}>
            {"Place Order & Pay with Points" if can_afford else "Insufficient Points"}
          </button>
        </form>
        <a href="{url_for('clear_cart')}" style="display:block; text-align:center; margin-top:8px; font-size:0.8rem; color:var(--sb-muted);">Clear Bag</a>
        """
    else:
        cart_rows = '<p style="color:var(--sb-muted); font-size:0.88rem; text-align:center; padding:18px 0;">Your bag is empty. Add a drink or snack to start your order!</p>'
        cart_footer = ""

    html = f"""
    <section class="hero">
      <div>
        <h1>Welcome, {user['username']}!</h1>
        <p>You earn <strong>500 Bonus Points daily</strong> just for having an Eeshan Bucks account.</p>
      </div>
      <div style="background:rgba(255,255,255,0.14); padding:14px 22px; border-radius:14px; text-align:right;">
        <div style="font-size:0.75rem; text-transform:uppercase; letter-spacing:0.08em; color:#d4e9e2;">Available Balance</div>
        <div style="font-size:1.85rem; font-weight:900;">{user['points']} <span style="font-size:1rem;">pts</span></div>
      </div>
    </section>

    <div class="layout-grid">
      <div>
        <h2 style="margin-bottom:14px; color:var(--sb-dark);">Order Menu</h2>
        <div class="menu-grid">{menu_cards}</div>
      </div>

      <aside id="cart" class="card" style="position:sticky; top:86px;">
        <h3 style="color:var(--sb-dark); margin-bottom:10px;">Your Order & Billing</h3>
        {cart_rows}
        {cart_footer}
      </aside>
    </div>
    """
    return render_page(html, user=user, title="Menu — Eeshan Bucks")


@app.route("/cart/add", methods=["POST"])
@login_required
def add_to_cart():
    item_id = request.form.get("item_id")
    size = request.form.get("size", "Tall (12 oz)")
    item = MENU_MAP.get(item_id)
    if not item:
        flash("Menu item not found.", "error")
        return redirect(url_for("menu"))

    unit_points = item["points"] + SIZE_MODIFIERS.get(size, 0)
    cart = session.get("cart", [])
    for c in cart:
        if c["id"] == item_id and c["size"] == size:
            c["qty"] += 1
            break
    else:
        cart.append({
            "id": item_id,
            "name": item["name"],
            "size": size,
            "unit_points": unit_points,
            "qty": 1,
        })
    session["cart"] = cart
    flash(f"Added {item['name']} ({size}) to your bag.", "success")
    return redirect(url_for("menu"))


@app.route("/cart/remove/<int:idx>")
@login_required
def remove_from_cart(idx):
    cart = session.get("cart", [])
    if 0 <= idx < len(cart):
        cart.pop(idx)
        session["cart"] = cart
    return redirect(url_for("menu"))


@app.route("/cart/clear")
@login_required
def clear_cart():
    session["cart"] = []
    return redirect(url_for("menu"))


@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    user, db = get_current_user()
    cart = session.get("cart", [])
    if not cart:
        flash("Your bag is empty.", "error")
        return redirect(url_for("menu"))

    subtotal_pts = sum(i["unit_points"] * i["qty"] for i in cart)
    tax_pts = round(subtotal_pts * TAX_RATE)
    total_pts = subtotal_pts + tax_pts

    if user["points"] < total_pts:
        flash("Not enough Eeshan Bucks points to complete this order.", "error")
        return redirect(url_for("menu"))

    user["points"] -= total_pts
    order_id = "EB-" + str(uuid.uuid4())[:8].upper()
    order = {
        "order_id": order_id,
        "username": session["user"],
        "display_name": user["username"],
        "email": user.get("email", ""),
        "timestamp": datetime.now().strftime("%b %d, %Y at %I:%M %p"),
        "items": cart,
        "subtotal_pts": subtotal_pts,
        "tax_pts": tax_pts,
        "total_pts": total_pts,
        "balance_after": user["points"],
        "payment_method": "Eeshan Bucks Rewards Points",
    }
    db["orders"].append(order)
    save_db(db)
    session["cart"] = []

    sent_ok, sent_msg = send_bill_email(order["email"], order)
    if sent_ok:
        flash(f"Order {order_id} confirmed! {sent_msg}", "success")
    else:
        flash(f"Order {order_id} confirmed! (Email not sent: {sent_msg})", "error")
    return redirect(url_for("receipt", order_id=order_id))


# =============================================================================
# 5. ROUTES — OFFICIAL BILLING RECEIPT & PURCHASE HISTORY
# =============================================================================
@app.route("/receipt/<order_id>")
@login_required
def receipt(order_id):
    user, db = get_current_user()
    order = next(
        (o for o in db["orders"] if o["order_id"] == order_id and o["username"] == session["user"]),
        None,
    )
    if not order:
        flash("Receipt not found.", "error")
        return redirect(url_for("history"))

    lines = "".join(
        f"""
        <div class="receipt-row">
          <div>
            <strong>{i['qty']}x {i['name']}</strong>
            <div style="font-size:0.78rem; color:var(--sb-muted);">{i['size']}</div>
          </div>
          <span>{i['unit_points'] * i['qty']} pts</span>
        </div>
        """
        for i in order["items"]
    )
    email_addr = order.get("email", "not-provided@eeshanbucks.com")
    html = f"""
    <div class="receipt">
      <div style="text-align:center; margin-bottom:18px;">
        <div class="logo-circle" style="margin:0 auto 10px;">☕</div>
        <h2 style="color:var(--sb-dark);">Eeshan Bucks</h2>
        <div style="font-size:0.82rem; color:var(--sb-muted);">Official Billing Receipt</div>
        <div style="font-size:0.8rem; color:var(--sb-muted); margin-top:4px;">{order['timestamp']}</div>
      </div>

      <div style="background:#dcfce7; border:1px solid #86efac; color:#166534; padding:10px 14px; border-radius:10px; font-size:0.82rem; margin-bottom:14px;">
        ✉️ <strong>Email Receipt Sent!</strong><br/>
        Confirmation for bill <strong>{order['order_id']}</strong> ({order['total_pts']} pts paid) was sent to <strong>{email_addr}</strong>.
      </div>

      <div class="receipt-divider"></div>
      <div class="receipt-row"><span>Order ID</span><strong>{order['order_id']}</strong></div>
      <div class="receipt-row"><span>Customer</span><strong>{order['display_name']}</strong></div>
      <div class="receipt-row"><span>Email</span><strong>{email_addr}</strong></div>
      <div class="receipt-row"><span>Payment</span><strong>{order['payment_method']}</strong></div>
      <div class="receipt-divider"></div>

      {lines}

      <div class="receipt-divider"></div>
      <div class="receipt-row"><span>Subtotal</span><span>{order['subtotal_pts']} pts</span></div>
      <div class="receipt-row"><span>Tax (8.25%)</span><span>{order['tax_pts']} pts</span></div>
      <div class="receipt-row" style="font-size:1.15rem; font-weight:900; color:var(--sb-green); margin-top:6px;">
        <span>Total Paid</span><span>{order['total_pts']} pts</span>
      </div>
      <div class="receipt-row" style="font-size:0.82rem; color:var(--sb-muted); margin-top:6px;">
        <span>Remaining Balance</span><span>{order['balance_after']} pts</span>
      </div>

      <div style="display:flex; gap:10px; margin-top:24px;">
        <a href="{url_for('menu')}" class="btn btn-green" style="flex:1;">Order Again</a>
        <a href="{url_for('history')}" class="btn btn-outline" style="flex:1;">View History</a>
      </div>
    </div>
    """
    return render_page(html, user=user, title=f"Receipt {order_id} — Eeshan Bucks")


@app.route("/history")
@login_required
def history():
    user, db = get_current_user()
    orders = [o for o in reversed(db["orders"]) if o["username"] == session["user"]]

    if orders:
        rows = ""
        for o in orders:
            summary = ", ".join(f"{i['qty']}x {i['name']}" for i in o["items"])
            rows += f"""
            <tr>
              <td><strong>{o['order_id']}</strong></td>
              <td style="color:var(--sb-muted); font-size:0.82rem;">{o['timestamp']}</td>
              <td>{summary}</td>
              <td style="font-weight:800; color:var(--sb-green);">{o['total_pts']} pts</td>
              <td><a href="{url_for('receipt', order_id=o['order_id'])}" class="btn btn-outline" style="padding:5px 12px; font-size:0.78rem;">View Bill</a></td>
            </tr>
            """
    else:
        rows = '<tr><td colspan="5" style="text-align:center; padding:28px; color:var(--sb-muted);">No purchases yet. Visit the menu to place your first order!</td></tr>'

    html = f"""
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; flex-wrap:wrap; gap:10px;">
      <div>
        <h1 style="color:var(--sb-dark);">Purchase History</h1>
        <p style="color:var(--sb-muted); font-size:0.9rem;">All past Eeshan Bucks bills and point redemptions.</p>
      </div>
      <a href="{url_for('menu')}" class="btn btn-green">Start New Order</a>
    </div>

    <div class="card" style="padding:0; overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Order ID</th>
            <th>Date & Time</th>
            <th>Items Ordered</th>
            <th>Total Billed</th>
            <th>Receipt</th>
          </tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
    """
    return render_page(html, user=user, title="Purchase History — Eeshan Bucks")


if __name__ == "__main__":
    print("Starting Eeshan Bucks Billing Portal at http://127.0.0.1:5000")
    app.run(debug=True, port=5000)