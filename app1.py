import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
import hashlib
import time

# ==========================================
# 🎨 CSS STYLING (The "3D" Hover Effect)
# ==========================================
def local_css():
    st.markdown("""
    <style>
    /* Card Container Style */
    .stContainer {
        border-radius: 15px;
        padding: 10px;
        transition: transform 0.3s ease, box-shadow 0.3s ease;
        background-color: #1e1e1e; /* Dark mode card bg */
    }
    /* Hover Effect - The "Highlight" */
    .stContainer:hover {
        transform: translateY(-5px) scale(1.02);
        box-shadow: 0 10px 20px rgba(0,255,150, 0.2);
        border: 1px solid #00ff96;
    }
    /* Metric Cards */
    div[data-testid="stMetric"] {
        background-color: #2b2b2b;
        padding: 15px;
        border-radius: 10px;
        border-left: 5px solid #ff4b4b;
    }
    </style>
    """, unsafe_allow_html=True)

# ==========================================
# 🗄️ DATABASE SETUP
# ==========================================
DB_FILE = "foodbridge_mvp2.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    # Users Table (Added login_count)
    c.execute('''CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE,
                    password TEXT,
                    role TEXT,
                    donor_type TEXT,
                    address TEXT,
                    phone TEXT,
                    login_count INTEGER DEFAULT 0,
                    last_login TEXT
                )''')
    
    # Food Listings
    c.execute('''CREATE TABLE IF NOT EXISTS food_listings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    donor_id INTEGER,
                    item_name TEXT,
                    quantity INTEGER,
                    cooked_time TEXT,
                    expiry_time TEXT,
                    donor_type_snapshot TEXT,
                    status TEXT DEFAULT 'Active'
                )''')
                
    # Claims
    c.execute('''CREATE TABLE IF NOT EXISTS claims (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    food_id INTEGER,
                    ngo_id INTEGER,
                    qty_claimed INTEGER,
                    pickup_status TEXT DEFAULT 'Pending',
                    proof_image BLOB,
                    rating INTEGER,
                    feedback TEXT,
                    FOREIGN KEY(food_id) REFERENCES food_listings(id)
                )''')
    
    # NEW: System Logs for Admin
    c.execute('''CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event TEXT,
                    timestamp TEXT
                )''')
                
    # Create Default Admin Account (admin@test.com / admin123)
    try:
        admin_pwd = hashlib.sha256("admin123".encode()).hexdigest()
        c.execute("INSERT INTO users (email, password, role, address) VALUES (?, ?, ?, ?)", 
                  ("admin@test.com", admin_pwd, "Admin", "HQ"))
    except sqlite3.IntegrityError:
        pass # Admin already exists

    conn.commit()
    conn.close()

def log_event(event):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("INSERT INTO logs (event, timestamp) VALUES (?, ?)", (event, str(datetime.now())))
    conn.commit()
    conn.close()

def run_query(query, params=(), fetch=False):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    try:
        c.execute(query, params)
        if fetch:
            data = c.fetchall()
            return data
        conn.commit()
    except Exception as e:
        return None
    finally:
        conn.close()
    return None

# ==========================================
# 🔐 AUTHENTICATION
# ==========================================
def login_user(email, password):
    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    user = run_query("SELECT id, role, donor_type, address FROM users WHERE email = ? AND password = ?", (email, pwd_hash), fetch=True)
    
    if user:
        # Update login stats
        run_query("UPDATE users SET login_count = login_count + 1, last_login = ? WHERE id = ?", (str(datetime.now()), user[0][0]))
        log_event(f"User Login: {email} ({user[0][1]})")
        return user[0]
    return None

def signup_user(email, password, role, address, phone, donor_type=None):
    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    try:
        run_query("INSERT INTO users (email, password, role, donor_type, address, phone) VALUES (?, ?, ?, ?, ?, ?)", 
                  (email, pwd_hash, role, donor_type, address, phone))
        log_event(f"New Signup: {email} as {role}")
        return True
    except:
        return False

# ==========================================
# 👑 ADMIN DASHBOARD (NEW!)
# ==========================================
def admin_dashboard():
    st.title("👑 Admin Control Center")
    st.markdown("---")
    
    # 1. Top Level Metrics
    col1, col2, col3 = st.columns(3)
    
    u_count = run_query("SELECT COUNT(*) FROM users", fetch=True)[0][0]
    f_count = run_query("SELECT SUM(quantity) FROM food_listings", fetch=True)[0][0]
    c_count = run_query("SELECT COUNT(*) FROM claims WHERE pickup_status='Completed'", fetch=True)[0][0]
    
    col1.metric("👥 Total Users", u_count)
    col2.metric("🍲 Meals Listed", f_count if f_count else 0)
    col3.metric("🚚 Completed Deliveries", c_count)
    
    st.markdown("---")
    
    # 2. Tabs for Management
    tab1, tab2, tab3 = st.tabs(["📊 Activity Logs", "👥 Manage Users", "📦 Food Database"])
    
    with tab1:
        st.subheader("System Traffic & Login Logs")
        logs = run_query("SELECT timestamp, event FROM logs ORDER BY id DESC LIMIT 50", fetch=True)
        if logs:
            df_logs = pd.DataFrame(logs, columns=["Time", "Event"])
            st.dataframe(df_logs, use_container_width=True)
            
    with tab2:
        st.subheader("User Database")
        users = run_query("SELECT id, email, role, login_count, last_login FROM users", fetch=True)
        df_users = pd.DataFrame(users, columns=["ID", "Email", "Role", "Total Logins", "Last Active"])
        st.dataframe(df_users, use_container_width=True)
        
    with tab3:
        st.subheader("All Food Listings")
        foods = run_query("SELECT id, item_name, quantity, status FROM food_listings", fetch=True)
        df_foods = pd.DataFrame(foods, columns=["ID", "Item", "Qty", "Status"])
        st.dataframe(df_foods, use_container_width=True)

# ==========================================
# 🍱 STANDARD ROLES (Donor, NGO, Pickup)
# ==========================================
def donor_dashboard(user_id, donor_type_val):
    st.header(f"🍱 Donor Dashboard")
    with st.expander("➕ Add New Food Listing", expanded=True):
        with st.form("add_food_form"):
            name = st.text_input("Food Item Name")
            qty = st.number_input("Quantity", min_value=1)
            c1, c2 = st.columns(2)
            cooked_dt = datetime.combine(c1.date_input("Cooked Date"), c2.time_input("Cooked Time"))
            exp_dt = datetime.combine(c1.date_input("Expiry Date"), c2.time_input("Expiry Time"))
            if st.form_submit_button("Upload"):
                run_query("INSERT INTO food_listings (donor_id, item_name, quantity, cooked_time, expiry_time, donor_type_snapshot) VALUES (?,?,?,?,?,?)", 
                          (user_id, name, qty, str(cooked_dt), str(exp_dt), donor_type_val))
                log_event(f"Food Listed: {name} by User {user_id}")
                st.success("Listed!")
                st.rerun()

def ngo_dashboard(user_id):
    st.header("🏥 NGO Dashboard")
    raw_data = run_query("SELECT f.id, f.item_name, f.quantity, f.expiry_time, u.address FROM food_listings f JOIN users u ON f.donor_id = u.id WHERE f.quantity > 0", fetch=True)
    
    if not raw_data:
        st.info("No food available.")
        return

    for item in raw_data:
        f_id, name, qty, expiry, addr = item
        # CARD UI with CSS Hover
        with st.container():
            st.subheader(f"{name}")
            st.write(f"📍 {addr} | ⏳ {expiry}")
            st.metric("Available", qty)
            if st.button(f"Claim {name}", key=f"btn_{f_id}"):
                run_query("INSERT INTO claims (food_id, ngo_id, qty_claimed) VALUES (?, ?, ?)", (f_id, user_id, qty))
                run_query("UPDATE food_listings SET quantity = 0 WHERE id = ?", (f_id,))
                log_event(f"Food Claimed: {f_id} by NGO {user_id}")
                st.success("Claimed!")
                st.rerun()

def pickup_dashboard(user_id):
    st.header("🚚 Pickup Dashboard")
    pickups = run_query("SELECT c.id, f.item_name, u.address FROM claims c JOIN food_listings f ON c.food_id=f.id JOIN users u ON f.donor_id=u.id WHERE c.pickup_status='Pending'", fetch=True)
    
    if not pickups:
        st.info("No pending deliveries.")
        return
        
    for p in pickups:
        c_id, name, addr = p
        with st.container():
            st.info(f"📦 **{name}**")
            st.write(f"📍 Pickup: {addr}")
            if st.button("Mark Delivered", key=f"d_{c_id}"):
                run_query("UPDATE claims SET pickup_status='Completed' WHERE id=?", (c_id,))
                st.success("Done!")
                st.rerun()

# ==========================================
# 🏠 HOME PAGE (Pre-Login Visuals)
# ==========================================
def home_page():
    st.title("🌍 FoodBridge")
    st.markdown("### *Connecting Surplus Food to Those in Need*")
    
    # Hero Section with Columns
    c1, c2, c3 = st.columns(3)
    c1.info("🍱 **For Restaurants**\n\nUpload surplus food in seconds.")
    c2.success("🏥 **For NGOs**\n\nGet notified and claim food instantly.")
    c3.warning("🚚 **For Drivers**\n\nRoute optimized pickup and drop.")
    
    st.image("https://images.unsplash.com/photo-1488459716781-31db52582fe9?q=80&w=2070&auto=format&fit=crop", caption="Zero Hunger, Zero Waste")

# ==========================================
# 🔄 MAIN APP ROUTING
# ==========================================
def main():
    st.set_page_config(page_title="FoodBridge Pro", page_icon="🍲", layout="wide")
    local_css() # Apply the "3D" Hover CSS
    init_db()
    
    if 'user_id' not in st.session_state:
        # SIDEBAR LOGIN
        st.sidebar.title("🔐 Login / Signup")
        choice = st.sidebar.radio("Menu", ["Home", "Login", "Signup"])
        
        if choice == "Home":
            home_page()
            
        elif choice == "Signup":
            st.sidebar.subheader("New Account")
            email = st.sidebar.text_input("Email")
            pwd = st.sidebar.text_input("Password", type="password")
            role = st.sidebar.selectbox("Role", ["Donor", "NGO", "Pickup Partner"])
            addr = st.sidebar.text_area("Address")
            phone = st.sidebar.text_input("Phone")
            
            d_type = None
            if role == "Donor":
                d_type = st.sidebar.selectbox("Type", ["Restaurant", "Individual", "PG"])
                
            if st.sidebar.button("Sign Up"):
                if signup_user(email, pwd, role, addr, phone, d_type):
                    st.sidebar.success("Account Created!")
                else:
                    st.sidebar.error("Email taken.")
                    
        elif choice == "Login":
            st.sidebar.subheader("Login")
            email = st.sidebar.text_input("Email")
            pwd = st.sidebar.text_input("Password", type="password")
            if st.sidebar.button("Login"):
                user = login_user(email, pwd)
                if user:
                    st.session_state['user_id'] = user[0]
                    st.session_state['role'] = user[1]
                    st.session_state['donor_type'] = user[2]
                    st.rerun()
                else:
                    st.sidebar.error("Invalid Login")
                    
    else:
        # LOGGED IN
        role = st.session_state['role']
        st.sidebar.markdown(f"**👤 User:** {role}")
        if st.sidebar.button("Logout"):
            st.session_state.clear()
            st.rerun()

        if role == "Admin":
            admin_dashboard()
        elif role == "Donor":
            donor_dashboard(st.session_state['user_id'], st.session_state['donor_type'])
        elif role == "NGO":
            ngo_dashboard(st.session_state['user_id'])
        elif role == "Pickup Partner":
            pickup_dashboard(st.session_state['user_id'])

if __name__ == "__main__":
    main()