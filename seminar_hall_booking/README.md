# 🏛️ Seminar Hall Booking System
Pure Python (Streamlit + SQLite + Plotly). No HTML / JavaScript written.

## Run
    pip install -r requirements.txt
    streamlit run app.py

## Features
- Book with date, time range, department, hall
- Automatic time-overlap detection (rule: new_start < old_end AND new_end > old_start)
- Cancel bookings (frees the slot)
- Day view: timeline chart + free-slot finder
- Monthly usage: hours/day, utilisation %, department share, hall comparison
- Separate Student, Faculty and HOD login portals
- Students and faculty can create their own accounts
- Role-based access: students/faculty submit and manage their own bookings; HODs approve/reject requests for their department
- Passwords are stored as salted PBKDF2 hashes
- Demo accounts:
  - Student: `student` / `student123`
  - Faculty: `faculty` / `faculty123`
  - HOD CSE: `hod_cse` / `hod123`
  - Other HODs: `hod_<department>` / `hod123` (for example, `hod_it`)
- Change demo passwords before using the app beyond a classroom demonstration

## Login and demo tips
Sidebar -> Demo tools -> "Load sample data" gives 2+ months of data for the charts.
