# Exam Management Portal

A responsive **Flask + SQLite** web application for managing college examinations, classroom seating layouts, student records, attendance sheets, and class test marks across **laptop and mobile** devices.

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
  - Supports **Exam Date**, **Exam Time**, and **Subject** (for both Class A and Class B).
  - Supports two seating modes:
    - **1 Student per Bench (Single Class):** Seats up to 30 students per classroom.
    - **2 Students per Bench (Two Different Classes / Papers):** Pairs **Class A (Left Seat)** and **Class B (Right Seat)** on the same bench so students taking the same paper never share a bench.
  - Roll / Enrollment numbers can be entered directly or loaded from a `.csv` / `.txt` file, sorted in continuous ascending order, and allocated sequentially across classrooms in a **4-row vertical zigzag pattern**:
    - **Row 1 (↓):** Front to Back
    - **Row 2 (↑):** Back to Front
    - **Row 3 (↓):** Front to Back
    - **Row 4 (↑):** Back to Front
- **Exam Allocations, Printable Attendance Sheet & CSV Export:**
  - View, edit, or delete exam allocations (deleting an exam restores its classrooms back to **Classroom Setup** and **Choose Classrooms for This Exam**).
  - Print / Save PDF seating plans with **separate, unmixed seating & attendance tables** for Class A and Class B (including **Student Name** and **Signature** columns) and the 4-row classroom layout.
  - Export seating plans to **CSV** (`/admin/allocation/<id>/export`).
- **Student Records & Class Test Marks:**
  - Store **ERP No.** (for login), **Enrollment No.**, and **Roll No.** (for exam seating), along with course, year, caste, mobile, and email.
  - Add, search, edit, delete, and **bulk-import students via CSV** (`/admin/students/import`), and approve/reject student-submitted profile update requests.
  - Manage subject-wise class test marks **out of 30** with **Pass / Fail** status and export all marks to **CSV** (`/admin/marks/export`).

### Student Portal
- **OTP-Verified Login:** Secure login using **Student ERP No.**, password, and 90-second email OTP with resend support.
- **Student Dashboard & Profile Updates:** Clean, responsive profile overview displaying ERP, Enrollment No., Roll No., academic/contact details, and a **Request Profile Update** form for admin approval.
- **Automatic Exam Seat List & Visual Layout:** Automatically displays all exams matched to the student's **Enrollment No. / Roll No.** (plus a manual lookup option), showing Exam Date, Time, Subject, Classroom, Bench No., Seat Side (`Left` / `Right`), and the 4-row classroom layout with their seat highlighted.
- **Class Test Marks:** View published subject-wise test scores out of **30** with **Pass / Fail** status badges.

---

## Tech Stack
- **Backend:** Python 3, Flask, Flask-Mail, SQLite
- **Frontend:** HTML5 (Jinja2 templates), CSS3 (responsive mobile & laptop UI, print styles), Vanilla JavaScript

---

## Project Structure

```text
├── app.py                    # Flask application, routes, .env loader, CSV & seating logic
├── requirements.txt          # Python dependencies
├── .gitignore                # Ignores .env and Python cache files
├── static/
│   ├── style.css             # Responsive styles, 4-row zigzag layout & print rules
│   └── sandip-foundation-logo.png
└── templates/
    ├── base.html             # Shared layout & responsive navigation bar
    ├── index.html            # Portal landing page
    ├── adashboard.html       # Arrange an Exam (1 or 2 per bench, schedule, CSV loader)
    ├── aAllocation.html      # Exam Allocations list & CSV export
    ├── aclassroom.html       # Classroom Setup
    ├── classroom_layout.html # 4-row classroom bench designer
    ├── examview.html         # Separate printable attendance/seating plans & 4-row layout
    ├── studentinfo.html      # Student records, CSV import & update approvals
    ├── adminmarks.html       # Marks management & CSV export
    ├── studdashboard.html    # Student dashboard & profile update request
    ├── studexam.html         # Automatic student exam list & 4-row visual layout
    ├── studmarks.html        # Student marks view (out of 30, Pass/Fail)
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
