import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
import hashlib
import io

# ==========================================
# 🗄️ DATABASE SETUP (Upgraded Schema)
# ==========================================
DB_FILE = "foodbridge_mvp1.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    # Users Table (Added Address & Phone)
    c.execute('''CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT UNIQUE,
                    password TEXT,
                    role TEXT,
                    donor_type TEXT,
                    address TEXT,
                    phone TEXT
                )''')
    
    # Food Listings Table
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
                
    # Claims Table (Added Proof Image & Rating)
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
    except sqlite3.Error as e:
        st.error(f"Database Error: {e}")
    finally:
        conn.close()
    return None

# ==========================================
# 🔐 AUTHENTICATION
# ==========================================
def login_user(email, password):
    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    user = run_query("SELECT id, role, donor_type, address FROM users WHERE email = ? AND password = ?", (email, pwd_hash), fetch=True)
    return user[0] if user else None

def signup_user(email, password, role, address, phone, donor_type=None):
    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    try:
        run_query("INSERT INTO users (email, password, role, donor_type, address, phone) VALUES (?, ?, ?, ?, ?, ?)", 
                  (email, pwd_hash, role, donor_type, address, phone))
        return True
    except:
        return False

# ==========================================
# 🍱 DONOR LOGIC
# ==========================================
def donor_dashboard(user_id, donor_type_val):
    st.header(f"🍱 Donor Dashboard ({donor_type_val})")
    
    with st.expander("➕ Add New Food Listing", expanded=True):
        with st.form("add_food_form"):
            st.write("Fill in details for pickup partner:")
            name = st.text_input("Food Item Name (e.g., 20 Packets of Biryani)")
            qty = st.number_input("Quantity (Servings)", min_value=1, step=1)
            
            c1, c2 = st.columns(2)
            cooked_date = c1.date_input("Cooked Date")
            cooked_time = c2.time_input("Cooked Time")
            
            e1, e2 = st.columns(2)
            exp_date = e1.date_input("Consume Before Date")
            exp_time = e2.time_input("Consume Before Time")
            
            submit = st.form_submit_button("Upload Listing")
            
            if submit:
                cooked_dt = datetime.combine(cooked_date, cooked_time)
                exp_dt = datetime.combine(exp_date, exp_time)
                
                if exp_dt <= datetime.now():
                    st.error("Expiry time must be in the future!")
                else:
                    run_query('''INSERT INTO food_listings 
                                (donor_id, item_name, quantity, cooked_time, expiry_time, donor_type_snapshot) 
                                VALUES (?, ?, ?, ?, ?, ?)''', 
                                (user_id, name, qty, str(cooked_dt), str(exp_dt), donor_type_val))
                    st.success("Food listed! NGOs can now see it.")
                    st.rerun()

    st.subheader("Your Active Listings")
    data = run_query("SELECT item_name, quantity, expiry_time FROM food_listings WHERE donor_id = ? AND quantity > 0", (user_id,), fetch=True)
    if data:
        df = pd.DataFrame(data, columns=["Item", "Remaining Qty", "Expires At"])
        st.dataframe(df, use_container_width=True)
    else:
        st.info("No active listings.")

# ==========================================
# 🏥 NGO LOGIC
# ==========================================
def ngo_dashboard(user_id):
    st.header("🏥 NGO Dashboard")
    
    # Fetch active food with Donor Address
    sql = '''
        SELECT f.id, f.item_name, f.quantity, f.expiry_time, u.address, u.phone 
        FROM food_listings f
        JOIN users u ON f.donor_id = u.id
        WHERE f.quantity > 0
    '''
    raw_data = run_query(sql, fetch=True)
    
    active_food = []
    if raw_data:
        for item in raw_data:
            exp_dt = datetime.strptime(item[3], "%Y-%m-%d %H:%M:%S")
            if exp_dt > datetime.now():
                active_food.append(item)
    
    if not active_food:
        st.info("No food available right now.")
        return

    st.subheader("Available Food")
    for food in active_food:
        f_id, name, qty, expiry, address, phone = food
        
        with st.container(border=True):
            c1, c2 = st.columns([3, 1])
            with c1:
                st.markdown(f"**{name}**")
                st.caption(f"📍 Pickup: {address}")
                st.caption(f"📞 Contact: {phone}")
                st.text(f"Expires: {expiry}")
            with c2:
                st.metric("Qty", qty)
            
            with st.form(key=f"claim_form_{f_id}"):
                claim_qty = st.number_input("Claim Qty", min_value=1, max_value=qty, key=f"n_{f_id}")
                btn = st.form_submit_button("✅ Claim & Request Pickup")
                
                if btn:
                    current_qty = run_query("SELECT quantity FROM food_listings WHERE id = ?", (f_id,), fetch=True)[0][0]
                    if claim_qty <= current_qty:
                        run_query("INSERT INTO claims (food_id, ngo_id, qty_claimed) VALUES (?, ?, ?)", (f_id, user_id, claim_qty))
                        run_query("UPDATE food_listings SET quantity = quantity - ? WHERE id = ?", (claim_qty, f_id))
                        st.success(f"Claimed! A Pickup Partner will see your address.")
                        st.rerun()
                    else:
                        st.error("Quantity updated by another user. Try again.")

# ==========================================
# 🚚 PICKUP PARTNER LOGIC (Enhanced)
# ==========================================
def pickup_dashboard(user_id):
    st.header("🚚 Delivery Dashboard")
    
    # Complex Join to get From (Donor) and To (NGO) addresses
    sql = '''
        SELECT c.id, f.item_name, c.qty_claimed, 
               u_donor.address as donor_addr, u_donor.phone as donor_phone,
               u_ngo.address as ngo_addr, u_ngo.phone as ngo_phone
        FROM claims c
        JOIN food_listings f ON c.food_id = f.id
        JOIN users u_donor ON f.donor_id = u_donor.id
        JOIN users u_ngo ON c.ngo_id = u_ngo.id
        WHERE c.pickup_status = 'Pending'
    '''
    pickups = run_query(sql, fetch=True)
    
    if not pickups:
        st.info("No pending deliveries assigned.")
        return

    st.subheader("Pending Deliveries")
    for p in pickups:
        c_id, f_name, qty, d_addr, d_phone, n_addr, n_phone = p
        
        with st.container(border=True):
            st.subheader(f"📦 Order #{c_id}: {f_name} (Qty: {qty})")
            
            col1, col2 = st.columns(2)
            with col1:
                st.info(f"**📍 PICKUP FROM (Donor)**\n\n{d_addr}\n\n📞 {d_phone}")
            with col2:
                st.success(f"**📍 DROP AT (NGO)**\n\n{n_addr}\n\n📞 {n_phone}")
            
            st.divider()
            
            # Proof of Delivery Form
            with st.form(key=f"delivery_form_{c_id}"):
                st.write("**Complete Delivery**")
                proof_img = st.file_uploader("Upload Delivery Photo (Required)", type=['jpg', 'png'])
                rating = st.slider("Rate Experience", 1, 5, 5)
                feedback = st.text_input("Any notes?")
                
                submit_delivery = st.form_submit_button("Mark Delivered")
                
                if submit_delivery:
                    if proof_img is None:
                        st.error("Please upload a photo proof to complete delivery.")
                    else:
                        img_bytes = proof_img.getvalue()
                        run_query('''UPDATE claims SET 
                                    pickup_status='Completed', 
                                    proof_image=?, 
                                    rating=?, 
                                    feedback=? 
                                    WHERE id=?''', 
                                    (img_bytes, rating, feedback, c_id))
                        st.success("Delivery Completed & Recorded!")
                        st.rerun()

# ==========================================
# 🔄 MAIN APP & SIGNUP UPGRADES
# ==========================================
def main():
    st.set_page_config(page_title="FoodBridge MVP-1", page_icon="🍲")
    init_db()
    
    if 'user_id' not in st.session_state:
        st.sidebar.title("🔐 FoodBridge Login")
        choice = st.sidebar.radio("Menu", ["Login", "Signup"])
        
        if choice == "Signup":
            st.sidebar.subheader("New Account")
            email = st.sidebar.text_input("Email")
            pwd = st.sidebar.text_input("Password", type="password")
            role = st.sidebar.selectbox("I am a...", ["Donor", "NGO", "Pickup Partner"])
            
            # NEW: Address & Phone Collection
            st.sidebar.markdown("---")
            st.sidebar.write("📍 **Location Details (Required)**")
            address = st.sidebar.text_area("Full Address (with Pincode)")
            phone = st.sidebar.text_input("Phone Number")
            
            d_type = None
            if role == "Donor":
                d_type = st.sidebar.selectbox("Donor Type", ["Restaurant", "Individual", "Catering", "PG"])
            
            if st.sidebar.button("Create Account"):
                if email and pwd and address and phone:
                    if signup_user(email, pwd, role, address, phone, d_type):
                        st.sidebar.success("Account created! Please Login.")
                    else:
                        st.sidebar.error("Email exists or error occurred.")
                else:
                    st.sidebar.error("All fields are required.")
                    
        else:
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
                    st.sidebar.error("Invalid Credentials")
    
    else:
        st.sidebar.title(f"👤 {st.session_state['role']}")
        if st.sidebar.button("Logout"):
            st.session_state.clear()
            st.rerun()
            
        role = st.session_state['role']
        if role == "Donor":
            donor_dashboard(st.session_state['user_id'], st.session_state['donor_type'])
        elif role == "NGO":
            ngo_dashboard(st.session_state['user_id'])
        elif role == "Pickup Partner":
            pickup_dashboard(st.session_state['user_id'])

if __name__ == "__main__":
    main()