"""
Seminar Hall Booking System  -  pure Python (Streamlit + SQLite + Plotly)
Features: booking, overlap detection, cancel, day view, monthly usage chart,
          HOD approval workflow.
Run:  streamlit run app.py
"""
import calendar
import random
import sqlite3
import hashlib
import hmac
import secrets
from datetime import date, datetime, time, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

# ----------------------------------------------------------------- config
DB = "seminar.db"
HALLS = ["Main Seminar Hall", "Mini Seminar Hall"]
DEPTS = ["CSE", "IT", "AIML", "ECE", "EEE", "MECH", "CIVIL", "MBA"]
OPEN_T, CLOSE_T = time(8, 0), time(20, 0)
ACTIVE = ("Pending", "Approved")
COLORS = {"Approved": "#2ECC71", "Pending": "#F5B041",
          "Rejected": "#EF5350", "Cancelled": "#8D99AE"}
ICON = {"Approved": "🟢 Approved", "Pending": "🟡 Pending",
        "Rejected": "🔴 Rejected", "Cancelled": "⚪ Cancelled"}

st.set_page_config(page_title="Seminar Hall Booking", page_icon="🏛️", layout="wide")


# --------------------------------------------------------------- database
def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS bookings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            requester TEXT, department TEXT, hall TEXT, purpose TEXT,
            date TEXT, start_time TEXT, end_time TEXT,
            status TEXT DEFAULT 'Pending', remark TEXT DEFAULT '',
            created_at TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('Student','Faculty','HOD')),
            department TEXT NOT NULL)""")


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000)
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def create_user(username, password, full_name, role, department):
    with db() as c:
        c.execute("INSERT INTO users(username,password_hash,full_name,role,department) VALUES(?,?,?,?,?)",
                  (username.strip().lower(), hash_password(password), full_name.strip(), role, department))


def ensure_demo_users():
    demos = [("student", "student123", "Demo Student", "Student", "CSE"),
             ("faculty", "faculty123", "Demo Faculty", "Faculty", "CSE")]
    demos += [(f"hod_{d.lower()}", "hod123", f"HOD - {d}", "HOD", d) for d in DEPTS]
    with db() as c:
        for username, password, full_name, role, department in demos:
            if not c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                c.execute("INSERT INTO users(username,password_hash,full_name,role,department) VALUES(?,?,?,?,?)",
                          (username, hash_password(password), full_name, role, department))


def authenticate(username, password, role):
    with db() as c:
        user = c.execute("SELECT * FROM users WHERE username=? AND role=?",
                         (username.strip().lower(), role)).fetchone()
    return dict(user) if user and verify_password(password, user["password_hash"]) else None


def load(where="1=1", params=()):
    with db() as c:
        df = pd.read_sql(f"SELECT * FROM bookings WHERE {where} ORDER BY date, start_time",
                         c, params=params)
    if not df.empty:
        s = pd.to_datetime(df["date"] + " " + df["start_time"])
        e = pd.to_datetime(df["date"] + " " + df["end_time"])
        df["start"], df["end"] = s, e
        df["hours"] = (e - s).dt.total_seconds() / 3600
    return df


def conflicts(hall, d, start, end):
    """Overlap rule: new_start < old_end AND new_end > old_start (same hall + day)."""
    return load("hall=? AND date=? AND status IN ('Pending','Approved') "
                "AND start_time < ? AND end_time > ?",
                (hall, d.isoformat(), end.strftime("%H:%M"), start.strftime("%H:%M")))


def insert(name, dept, hall, purpose, d, start, end, status="Pending"):
    with db() as c:
        c.execute("INSERT INTO bookings(requester,department,hall,purpose,date,start_time,"
                  "end_time,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                  (name, dept, hall, purpose, d.isoformat(), start.strftime("%H:%M"),
                   end.strftime("%H:%M"), status, datetime.now().isoformat(timespec="seconds")))


def set_status(bid, status, remark=""):
    with db() as c:
        c.execute("UPDATE bookings SET status=?, remark=? WHERE id=?", (status, remark, bid))


def seed():
    rnd = random.Random(7)
    names = ["Dr. Rao", "Prof. Meena", "Dr. Kiran", "Ms. Anitha", "Mr. Suresh", "Dr. Fatima",
             "Prof. Naveen", "Ms. Divya"]
    purposes = ["Guest Lecture", "Workshop", "Project Review", "Placement Talk", "Alumni Meet",
                "Faculty Development Program", "Student Symposium", "Industry Interaction"]
    today = date.today()
    for off in range(-60, 15):
        d = today + timedelta(days=off)
        if d.weekday() == 6:
            continue
        for _ in range(rnd.choice([0, 1, 1, 2])):
            hall = rnd.choice(HALLS)
            s = time(rnd.randint(8, 16), rnd.choice([0, 30]))
            e = (datetime.combine(d, s) + timedelta(hours=rnd.choice([1, 2, 2, 3]))).time()
            if e > CLOSE_T or not conflicts(hall, d, s, e).empty:
                continue
            status = (rnd.choices(["Approved", "Rejected", "Cancelled"], [8, 1, 1])[0] if off < 0
                      else rnd.choices(["Approved", "Pending"], [1, 2])[0])
            insert(rnd.choice(names), rnd.choice(DEPTS), hall, rnd.choice(purposes), d, s, e, status)


def free_slots(day_df):
    cur, out = datetime.combine(date.today(), OPEN_T), []
    end_of_day = datetime.combine(date.today(), CLOSE_T)
    for _, r in day_df.sort_values("start_time").iterrows():
        s = datetime.combine(date.today(), datetime.strptime(r.start_time, "%H:%M").time())
        e = datetime.combine(date.today(), datetime.strptime(r.end_time, "%H:%M").time())
        if s > cur:
            out.append(f"{cur:%H:%M} – {s:%H:%M}")
        cur = max(cur, e)
    if cur < end_of_day:
        out.append(f"{cur:%H:%M} – {end_of_day:%H:%M}")
    return out


def flash(msg):
    st.session_state["flash"] = msg


init_db()
ensure_demo_users()

# -------------------------------------------------------------- authentication
if "user" not in st.session_state:
    st.session_state.user = None

if st.session_state.user is None:
    st.title("🏛️ Seminar Hall Booking System")
    st.caption("Choose your portal and sign in to continue.")
    _, center, _ = st.columns([1, 2, 1])
    with center:
        with st.container(border=True):
            portal = st.radio("Login portal", ["Student", "Faculty", "HOD"], horizontal=True)
            login_tab, register_tab = st.tabs(["Login", "Create student/faculty account"])
            with login_tab:
                with st.form("login_form"):
                    username = st.text_input("Username")
                    password = st.text_input("Password", type="password")
                    submitted = st.form_submit_button("Login", type="primary", width="stretch")
                if submitted:
                    user = authenticate(username, password, portal)
                    if user:
                        st.session_state.user = user
                        st.rerun()
                    else:
                        st.error(f"Invalid {portal.lower()} username or password.")
            with register_tab:
                if portal == "HOD":
                    st.info("HOD accounts are created by the system administrator.")
                else:
                    with st.form("register_form"):
                        new_name = st.text_input("Full name")
                        new_username = st.text_input("Choose username")
                        new_password = st.text_input("Choose password", type="password")
                        confirm_password = st.text_input("Confirm password", type="password")
                        new_dept = st.selectbox("Department", DEPTS)
                        create = st.form_submit_button("Create account", width="stretch")
                    if create:
                        if not all([new_name.strip(), new_username.strip(), new_password, confirm_password]):
                            st.warning("Please complete all fields.")
                        elif len(new_password) < 6:
                            st.warning("Password must contain at least 6 characters.")
                        elif new_password != confirm_password:
                            st.error("Passwords do not match.")
                        else:
                            try:
                                create_user(new_username, new_password, new_name, portal, new_dept)
                                st.success("Account created. Open the Login tab to sign in.")
                            except sqlite3.IntegrityError:
                                st.error("That username is already taken.")
        st.caption("Demo accounts")
        st.code("Student: student / student123\\nFaculty: faculty / faculty123\\nHOD CSE: hod_cse / hod123\\nOther HODs: hod_<department> / hod123")
    st.stop()

current_user = st.session_state.user
is_hod = current_user["role"] == "HOD"
hod_dept = current_user["department"] if is_hod else None

# --------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🏛️ Seminar Hall")
    st.caption("Smart campus booking")
    st.success(f"{current_user['role']} • {current_user['full_name']}")
    st.caption(f"Department: {current_user['department']}")
    if st.button("Log out", width="stretch"):
        st.session_state.user = None
        st.rerun()
    st.divider()
    st.caption("HOD approval portal" if is_hod else f"{current_user['role']} booking portal")
    with st.expander("🧪 Demo tools"):
        if st.button("Load sample data", width="stretch"):
            seed()
            flash("Sample data loaded")
            st.rerun()
        if is_hod and st.button("Clear all bookings", width="stretch"):
            with db() as c:
                c.execute("DELETE FROM bookings")
            flash("All bookings cleared")
            st.rerun()

if "flash" in st.session_state:
    st.toast(st.session_state.pop("flash"), icon="✅")

# ------------------------------------------------------------------ header
st.title("🏛️ Seminar Hall Booking System")
st.caption("Book • Approve • Track — with automatic clash detection and live usage analytics")

alldf = load()
today = date.today()
k1, k2, k3, k4 = st.columns(4)
if alldf.empty:
    k1.metric("Total bookings", 0); k2.metric("Pending approvals", 0)
    k3.metric("Events today", 0); k4.metric("Hours booked (this month)", 0)
else:
    month_mask = (alldf.start.dt.month == today.month) & (alldf.start.dt.year == today.year)
    k1.metric("Total bookings", len(alldf))
    k2.metric("Pending approvals", int((alldf.status == "Pending").sum()))
    k3.metric("Events today", int(((alldf.date == today.isoformat()) &
                                   (alldf.status == "Approved")).sum()))
    k4.metric("Hours booked (this month)",
              f"{alldf[month_mask & (alldf.status == 'Approved')].hours.sum():.1f}")

if is_hod:
    tab_day, tab_month, tab_hod = st.tabs(["📅 Day View", "📊 Monthly Usage", "✅ HOD Approval"])
    tab_book = tab_my = None
else:
    tab_book, tab_day, tab_month, tab_my = st.tabs(
        ["📝 Book a Hall", "📅 Day View", "📊 Monthly Usage", "🗂️ My Bookings"])

# ------------------------------------------------------------- book a hall
if tab_book is not None:
  with tab_book:
      left, right = st.columns([3, 2], gap="large")
      with left:
          with st.form("book", clear_on_submit=False, border=True):
              st.subheader("New booking request")
              st.caption(f"Booking as {current_user['full_name']} ({current_user['role']})")
              name = current_user["full_name"]
              dept = current_user["department"]
              c3, c4 = st.columns(2)
              hall = c3.selectbox("Hall", HALLS)
              d = c4.date_input("Date", min_value=today, value=today)
              purpose = st.text_input("Purpose / event title")
              c5, c6 = st.columns(2)
              start = c5.time_input("Start time", value=time(10, 0), step=1800)
              end = c6.time_input("End time", value=time(12, 0), step=1800)
              go = st.form_submit_button("🚀 Submit request", type="primary",
                                         width="stretch")
          if go:
              if not name.strip() or not purpose.strip():
                  st.warning("Please enter your name and the purpose of the event.")
              elif end <= start:
                  st.error("End time must be after the start time.")
              elif start < OPEN_T or end > CLOSE_T:
                  st.error("Halls are available between 08:00 and 20:00 only.")
              else:
                  clash = conflicts(hall, d, start, end)
                  if not clash.empty:
                      st.error(f"⛔ Time overlap detected! {hall} is already taken:")
                      show = clash[["id", "department", "purpose", "start_time", "end_time", "status"]]
                      st.dataframe(show, hide_index=True, width="stretch")
                  else:
                      insert(name.strip(), dept, hall, purpose.strip(), d, start, end)
                      st.success("Request submitted! It is now waiting for HOD approval.")
                      st.toast("Booking request sent to HOD", icon="📨")
      with right:
          st.subheader("How it works")
          st.markdown(
              "1. **Request** a hall with date, time range and department\n"
              "2. **Clash check** runs instantly – no double bookings\n"
              "3. **HOD** reviews and approves / rejects\n"
              "4. **Cancel** any time before the event")
          st.info("Open hours: **08:00 – 20:00**  \nTime slots in 30-minute steps.")
          st.subheader("Today's availability")
          for h in HALLS:
              used = alldf[(alldf.hall == h) & (alldf.date == today.isoformat()) &
                           (alldf.status.isin(ACTIVE))] if not alldf.empty else alldf
              slots = free_slots(used) if not used.empty else [f"{OPEN_T:%H:%M} – {CLOSE_T:%H:%M}"]
              with st.container(border=True):
                  st.markdown(f"**{h}**")
                  st.caption("Free: " + " | ".join(slots) if slots else "Fully booked")
  
# ---------------------------------------------------------------- day view
with tab_day:
    pick = st.date_input("Choose a day", value=today, key="dayview")
    day = load("date=? AND status IN ('Pending','Approved','Rejected')", (pick.isoformat(),))
    if day.empty:
        st.success("🎉 Everything is free on this day.")
    else:
        fig = px.timeline(day, x_start="start", x_end="end", y="hall", color="status",
                          color_discrete_map=COLORS, text="department",
                          hover_data=["purpose", "requester", "start_time", "end_time"],
                          category_orders={"hall": HALLS})
        fig.update_xaxes(range=[datetime.combine(pick, OPEN_T), datetime.combine(pick, CLOSE_T)],
                         tickformat="%H:%M", dtick=3600000 * 1)
        fig.update_yaxes(title=None)
        fig.update_traces(textposition="inside", marker_line_width=0)
        fig.update_layout(template="plotly_dark", height=300, paper_bgcolor="rgba(0,0,0,0)",
                          plot_bgcolor="rgba(0,0,0,0)", legend_title_text="",
                          margin=dict(l=0, r=0, t=10, b=0), bargap=0.35)
        st.plotly_chart(fig, width="stretch")
        t = day[["id", "hall", "start_time", "end_time", "department", "purpose",
                 "requester", "status"]].copy()
        t["status"] = t["status"].map(ICON)
        st.dataframe(t, hide_index=True, width="stretch")
    cols = st.columns(len(HALLS))
    for col, h in zip(cols, HALLS):
        used = day[(day.hall == h) & day.status.isin(ACTIVE)] if not day.empty else day
        slots = free_slots(used) if not used.empty else [f"{OPEN_T:%H:%M} – {CLOSE_T:%H:%M}"]
        col.metric(f"Free slots – {h}", len(slots))
        col.caption(" | ".join(slots) if slots else "Fully booked")

# ------------------------------------------------------------ monthly usage
with tab_month:
    c1, c2 = st.columns(2)
    yr = c1.selectbox("Year", range(today.year - 2, today.year + 2), index=2)
    mo = c2.selectbox("Month", range(1, 13), index=today.month - 1,
                      format_func=lambda m: calendar.month_name[m])
    ndays = calendar.monthrange(yr, mo)[1]
    appr = alldf[(alldf.status == "Approved") & (alldf.start.dt.year == yr) &
                 (alldf.start.dt.month == mo)] if not alldf.empty else alldf
    if appr.empty:
        st.info("No approved bookings in this month yet. Use 'Demo tools' in the sidebar to load sample data.")
    else:
        total = appr.hours.sum()
        util = total / (ndays * 12 * len(HALLS)) * 100
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Approved bookings", len(appr))
        m2.metric("Hours used", f"{total:.1f}")
        m3.metric("Utilisation", f"{util:.1f}%")
        m4.metric("Top department", appr.groupby("department").hours.sum().idxmax())
        per_day = appr.groupby(appr.start.dt.day).hours.sum().reindex(range(1, ndays + 1), fill_value=0)
        f1 = px.bar(x=per_day.index, y=per_day.values, labels={"x": "Day of month", "y": "Hours"},
                    title="Hall usage per day (hours)", color=per_day.values,
                    color_continuous_scale="Purples")
        f1.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                         plot_bgcolor="rgba(0,0,0,0)", coloraxis_showscale=False,
                         margin=dict(l=0, r=0, t=40, b=0))
        st.plotly_chart(f1, width="stretch")
        a, b = st.columns(2)
        dd = appr.groupby("department").hours.sum().reset_index()
        f2 = px.pie(dd, names="department", values="hours", hole=0.55,
                    title="Share by department", color_discrete_sequence=px.colors.sequential.Purp_r)
        f3 = px.bar(appr.groupby("hall").hours.sum().reset_index(), x="hall", y="hours",
                    title="Hours by hall", color="hall",
                    color_discrete_sequence=["#8B6CFF", "#2ECC71"])
        for f in (f2, f3):
            f.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=0, r=0, t=40, b=0),
                            showlegend=(f is f2))
        a.plotly_chart(f2, width="stretch")
        b.plotly_chart(f3, width="stretch")

# --------------------------------------------------------- bookings / cancel
if tab_my is not None:
    with tab_my:
      st.subheader("My bookings")
      sf = st.multiselect("Status", list(COLORS), default=["Pending", "Approved"])
      view = (alldf[(alldf.requester == current_user["full_name"]) & alldf.status.isin(sf)]
              if not alldf.empty else alldf)
      if view.empty:
          st.info("No bookings match.")
      else:
          t = view[["id", "date", "start_time", "end_time", "hall", "department", "purpose",
                    "requester", "status", "remark"]].copy()
          t["status"] = t["status"].map(ICON)
          st.dataframe(t, hide_index=True, width="stretch")
      st.subheader("Cancel a booking")
      cancellable = load("status IN ('Pending','Approved') AND date >= ? AND requester=?",
                         (today.isoformat(), current_user["full_name"]))
      if cancellable.empty:
          st.caption("No upcoming bookings to cancel.")
      else:
          opts = {int(r.id): f"#{r.id} • {r.date} {r.start_time}-{r.end_time} • {r.hall} • "
                             f"{r.department} • {r.purpose}" for r in cancellable.itertuples()}
          sel = st.selectbox("Select booking", list(opts), format_func=opts.get)
          if st.button("🗑️ Cancel booking", type="secondary"):
              set_status(sel, "Cancelled", "Cancelled by requester")
              flash(f"Booking #{sel} cancelled – slot is free again")
              st.rerun()
  
# ------------------------------------------------------------- HOD approval
if is_hod:
  with tab_hod:
        st.subheader(f"Pending requests – {hod_dept} department")
        pend = load("status='Pending' AND department=? AND date >= ?", (hod_dept, today.isoformat()))
        if pend.empty:
            st.success("🎉 No pending requests. You're all caught up!")
        for r in pend.itertuples():
            with st.container(border=True):
                c1, c2 = st.columns([3, 2])
                c1.markdown(f"**#{r.id} · {r.purpose}**")
                c1.caption(f"👤 {r.requester}  |  🏛️ {r.hall}  |  📅 {r.date}  |  "
                           f"⏰ {r.start_time} – {r.end_time}  ({r.hours:.1f} h)")
                remark = c2.text_input("Remark (optional)", key=f"rm{r.id}")
                b1, b2 = c2.columns(2)
                if b1.button("✅ Approve", key=f"ap{r.id}", type="primary", width="stretch"):
                    others = conflicts(r.hall, datetime.strptime(r.date, "%Y-%m-%d").date(),
                                       datetime.strptime(r.start_time, "%H:%M").time(),
                                       datetime.strptime(r.end_time, "%H:%M").time())
                    if (others.id != r.id).any() and (others[others.id != r.id].status == "Approved").any():
                        st.error("Cannot approve – an approved booking now overlaps this slot.")
                    else:
                        set_status(r.id, "Approved", remark or "Approved by HOD")
                        flash(f"Booking #{r.id} approved")
                        st.rerun()
                if b2.button("❌ Reject", key=f"rj{r.id}", width="stretch"):
                    set_status(r.id, "Rejected", remark or "Rejected by HOD")
                    flash(f"Booking #{r.id} rejected")
                    st.rerun()
