# Exam Management Portal

A responsive **Flask + SQLite** web application for managing college examinations, classroom seating layouts, student records, and class test marks across **laptop and mobile** devices.

---

## Features

### Admin Portal
- **Two-Step OTP Authentication:**
  - Admin login, signup, and password reset protected by styled **HTML/CSS 6-digit email OTPs** (`Flask-Mail` + `itsdangerous`, with automatic `SMTP_SSL` port 465 fallback).
  - OTPs expire in **90 seconds** with a live countdown timer and a **Resend OTP** option.
- **Classroom Setup & 4-Row Layout Designer:**
  - Configure classrooms by floor with a strict maximum capacity of **30 benches per classroom**.
  - Customize the number of benches in each of the **4 fixed rows** per classroom with a live visual preview.
- **Exam Arrangement & Zigzag (Snake Pattern) Seat Allocation:**
  - Supports two seating modes:
    - **1 Student per Bench (Single Class):** Seats up to 30 students per classroom.
    - **2 Students per Bench (Two Different Classes / Papers):** Pairs **Class A (Left Seat)** and **Class B (Right Seat)** on the same bench so students taking the same paper never share a bench.
  - Roll numbers are sorted in continuous ascending order and allocated sequentially across classrooms in a **4-row vertical zigzag pattern**:
    - **Row 1 (↓):** Front to Back
    - **Row 2 (↑):** Back to Front
    - **Row 3 (↓):** Front to Back
    - **Row 4 (↑):** Back to Front
- **Exam Allocations & Separate Printable PDF Seating Plans:**
  - View, edit, or delete exam allocations (deleting an exam restores its classrooms back to **Classroom Setup** and **Choose Classrooms for This Exam**).
  - Print / Save PDF seating plans with **separate, unmixed seating tables** for Class A and Class B, plus print-optimized CSS preserving the 4-row classroom layout.
- **Student Records & Class Test Marks:**
  - Add, search, edit, and delete student accounts, review student-submitted profile updates, and enter/edit subject-wise class test marks.

### Student Portal
- **OTP-Verified Login:** Secure login using Student ERP number, password, and 90-second email OTP with resend support.
- **Student Dashboard:** Clean, responsive profile overview with quick access to exam allocations and marks.
- **Exam Seat Lookup & Visual Layout:** Search exam seating by exam details and ERP number (supporting both 1-per-bench and 2-per-bench Left/Right seat lookups), displaying the 4-row classroom layout with the student's bench and seat side highlighted.
- **Class Test Marks:** View published subject-wise test scores.

---

## Tech Stack
- **Backend:** Python 3, Flask, Flask-Mail, SQLite
- **Frontend:** HTML5 (Jinja2 templates), CSS3 (responsive mobile & laptop UI, print styles), Vanilla JavaScript

---

## Project Structure

```text
├── app.py                    # Flask application, routes, .env loader & seating logic
├── requirements.txt          # Python dependencies
├── .gitignore                # Ignores .env and Python cache files
├── static/
│   ├── style.css             # Responsive styles, 4-row zigzag layout & print rules
│   └── sandip-foundation-logo.png
└── templates/
    ├── base.html             # Shared layout & responsive navigation bar
    ├── index.html            # Portal landing page
    ├── adashboard.html       # Arrange an Exam (1 or 2 students per bench)
    ├── aAllocation.html      # Exam Allocations list
    ├── aclassroom.html       # Classroom Setup
    ├── classroom_layout.html # 4-row classroom bench designer
    ├── examview.html         # Separate printable seating plans & 4-row layout
    ├── studentinfo.html      # Student records & update approvals
    ├── adminmarks.html       # Marks management
    ├── studdashboard.html    # Student dashboard
    ├── studexam.html         # Student exam seat lookup & visual layout
    ├── studmarks.html        # Student marks view
    └── ...                   # Auth, OTP (with 90s timer & resend), and edit templates
```

---

## Setup & Run Locally

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure email OTP in `.env`**
   Create a `.env` file in the project root (automatically loaded by `app.py` and ignored by `.gitignore`):
   ```env
   MAIL_SERVER=smtp.gmail.com
   MAIL_PORT=587
   MAIL_USE_TLS=true
   MAIL_USERNAME=your-email@gmail.com
   MAIL_PASSWORD=your16charapppassword
   MAIL_FROM=your-email@gmail.com
   ```

3. **Start the application**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.
