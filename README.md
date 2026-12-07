# Exam Management System

A responsive **Flask + SQLite** web application for managing college examinations, classroom seating layouts, student records, and class test marks across **laptop and mobile** devices.

---

## Features

### Admin Portal
- **Two-Step OTP Authentication:** Admin login, signup, and password reset protected by time-limited 6-digit email OTP verification (`Flask-Mail` + `itsdangerous`).
- **Classroom Setup & 4-Row Layout Designer:**
  - Configure classrooms by floor with a strict maximum capacity of **30 students per classroom**.
  - Customize the number of benches in each of the **4 fixed rows** per classroom with a live visual preview.
- **Exam Arrangement & Zigzag (Snake Pattern) Seat Allocation:**
  - Select available classrooms with live capacity validation against entered roll/ERP numbers.
  - Roll numbers are sorted in continuous ascending order and allocated sequentially across classrooms in a **4-row vertical zigzag pattern**:
    - **Row 1 (↓):** Front to Back
    - **Row 2 (↑):** Back to Front
    - **Row 3 (↓):** Front to Back
    - **Row 4 (↑):** Back to Front
- **Exam Allocations & Printable Seating Plans:**
  - View, edit, or delete exam allocations (deleting an exam restores its classrooms back to **Classroom Setup** and **Choose Classrooms for This Exam**).
  - Print / Save PDF seating plans with print-optimized CSS that preserves the exact 4-row classroom layout.
- **Student Records & Class Test Marks:**
  - Add, search, edit, and delete student accounts, review student-submitted profile updates, and enter/edit subject-wise class test marks.

### Student Portal
- **OTP-Verified Login:** Secure login using Student ERP number, password, and email OTP.
- **Student Dashboard:** Clean, responsive profile overview with quick access to exam allocations and marks.
- **Exam Seat Lookup & Visual Layout:** Search exam seating by exam details and ERP number, displaying the exact 4-row classroom layout with the student's assigned bench highlighted.
- **Class Test Marks:** View published subject-wise test scores.

---

## Tech Stack
- **Backend:** Python 3, Flask, Flask-Mail, SQLite
- **Frontend:** HTML5 (Jinja2 templates), CSS3 (responsive mobile & laptop UI, print styles), Vanilla JavaScript

---

## Project Structure

```text
├── app.py                  # Flask application, routes, database schema & seating logic
├── requirements.txt        # Python dependencies
├── static/
│   ├── style.css           # Responsive styles, 4-row zigzag layout & print rules
│   └── sandip-foundation-logo.png
└── templates/
    ├── base.html           # Shared layout & responsive navigation bar
    ├── index.html          # Portal landing page
    ├── adashboard.html     # Arrange an Exam
    ├── aAllocation.html    # Exam Allocations list
    ├── aclassroom.html     # Classroom Setup
    ├── classroom_layout.html # 4-row classroom bench designer
    ├── examview.html       # Printable seating plan & 4-row visual layout
    ├── studentinfo.html    # Student records & update approvals
    ├── adminmarks.html     # Marks management
    ├── studdashboard.html  # Student dashboard
    ├── studexam.html       # Student exam seat lookup & visual layout
    ├── studmarks.html      # Student marks view
    └── ...                 # Auth, OTP, and edit templates
```

---

## Setup & Run Locally

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure email OTP environment variables (PowerShell)**
   ```powershell
   $env:MAIL_SERVER = "smtp.gmail.com"
   $env:MAIL_PORT = "587"
   $env:MAIL_USE_TLS = "true"
   $env:MAIL_USERNAME = "your-email@gmail.com"
   $env:MAIL_PASSWORD = "your-16-char-app-password"
   $env:MAIL_FROM = "your-email@gmail.com"
   ```

3. **Start the application**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.
