# VTU M.Tech Data Science Student & Admin Portal

Flask application with student accounts, branch-wise curriculum mapping, elective selection, internal/external mark entry, SGPA/CGPA, and a separate administrator portal.

## Academic curriculum vs internship pathway

These are two independent settings:

- **Academic curriculum:** `2024` or `2026`. This controls the Semester I/II catalogue and electives shown to the student.
- **Internship/project pathway:** `A` or `B`. This controls the existing Semester III/IV internship and project assessment structure. It is not the same as the 2024/2026 curriculum selection.

Students choose both during registration. They can change the academic curriculum from the dashboard. Changing from 2024 to 2026 (or vice versa) clears only that student's Semester I/II marks and elective selections to prevent records from different curricula being mixed. Semester III/IV pathway remains independent.

## Administrator setup

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m flask --app app create-superadmin
python app.py
```

Create the first SuperAdmin using the interactive `create-superadmin` command. There is no public administrator signup. The SuperAdmin creates regular Admin accounts from the protected Admin accounts page.

- Student portal: `http://127.0.0.1:5000/login`
- Admin login: `http://127.0.0.1:5000/admin/login` (or the exact path configured by `ADMIN_LOGIN_PATH`)

Set a strong `SECRET_KEY` and use a production WSGI server before public deployment. Set `COOKIE_SECURE=1` behind HTTPS.

## Admin subject mapping workflow

1. Sign in to `/admin/login`.
2. Open **Subject mapping**.
3. Select the academic curriculum (`2024` or `2026`), branch, and semester.
4. Add each approved subject with its code, title, credits, CIE maximum and SEE maximum.
5. Leave **Elective group** blank for a core/compulsory subject.
6. For an elective, enter a group label such as `PEC-I`, `PEC-II`, `PE-1`, or another short label.
   - Put all alternative subjects that a student may choose **between** into the same group.
   - Use separate group labels when a student must choose one subject from **each** group.
7. Repeat the mapping for every branch and each academic curriculum. A 2026 catalogue is intentionally not copied from 2024; the administrator must map the approved 2026 subjects.

For the 2024 Data Science mapping, `MCS104A – Python for Data Science` and `MCS105F – Data Mining & Business Intelligence` are marked as elective slots (`PEC-I` and `PEC-II`) in the seeded SDS catalogue. The administrator can change the grouping if the department's approved structure requires a different choice arrangement. For SCS and other branches, create the corresponding branch mappings from the admin panel; do not reuse SDS mappings automatically.

## Student elective workflow

Students see only active subjects mapped for their own branch and selected academic curriculum. Core subjects are displayed automatically. For every elective group configured by the administrator, the student must select one active option. Students cannot create or edit catalogue subjects.

## Database and migration

The application uses SQLite (`portal.db`). On startup, schema migration adds the academic curriculum field and upgrades the course catalogue uniqueness to `(branch_code, academic_scheme, semester, course_code)`, preserving existing course rows and elective selections. Existing users are assigned to the `2024` curriculum by default; existing course mappings are assigned to `2024` by default.

**Back up `portal.db` before upgrading an existing deployment.** Do not delete it: it contains student accounts, marks, mappings, and administrator records.

## Important academic configuration note

The existing Semester III/IV internship/project pathway A/B calculations are retained separately. Verify all curriculum-specific course codes, credits, CIE/SEE maximums, and elective grouping with the department before official use. This application does not independently verify a student's admission-year scheme against VTU records.

## Run

```powershell
python app.py
```

Open `http://127.0.0.1:5000`.

## Latest UI and subject-mapping updates

- Student login and signup use a split-screen layout with a blue information panel and a white form panel, following the supplied reference image. The student login identifier remains the VTU USN (not email), because student authentication is USN-based.
- Administrator pages use a persistent desktop sidebar and an off-canvas sidebar with backdrop on mobile. The menu opens from the header menu button and closes on navigation, backdrop click, or Escape.
- Admin subject mapping uses a classification dropdown: Core / compulsory, PEC-I, PEC-II, Open Elective, Department Elective, Program Elective, or Professional Elective. Leave Core / compulsory selected for non-elective subjects. Students see one choice selector per elective group and can only select among active subjects mapped to their own branch and academic curriculum.
- The two 2024 SDS Semester-I courses Python for Data Science (MCS104A) and Data Mining & Business Intelligence (MCS105F) are mapped to the same PEC-I choice group so they are presented as alternatives. Confirm this grouping with the department before opening student selection.
- Admin catalogue mapping is limited to Semesters I and II. Semesters III and IV in the 2024 curriculum are internship / project pathway semesters and have no elective mapping.
- Standard body text, labels and form controls use a 14px Arial/Calibri-style font. Student and admin auth layouts adapt to mobile screens.


## Authentication layout

The student login, student signup and administrator login use a full-viewport split layout at normal browser zoom. On desktop the blue identity panel and white form panel fill the browser width; on narrow screens they stack vertically and remain scrollable without forcing browser zoom. Typography uses the 14px Arial/Calibri document-style base.



## Student performance for Admin and SuperAdmin
Both Admin and SuperAdmin can open **SGPA / CGPA** in the admin sidebar or dashboard. The overview lists each student's Semester I–IV SGPA and overall CGPA. Open a student record to inspect course-level credits, CIE/internal marks, SEE/external marks, total, grade and grade point. CGPA is calculated as total completed credit points divided by total completed credits. A course is counted only when all of its required assessment components have been entered.

## SuperAdmin login
There is no hard-coded default SuperAdmin username or password. Create the first SuperAdmin from the project directory using:

```powershell
python -m flask --app app create-superadmin
```

The command prompts for a username and password (minimum 12 characters), and creates or resets that SuperAdmin account. Sign in at `/admin/login` (or the configured `ADMIN_LOGIN_PATH`). Keep the credentials private.



## Semester-focused scope (current version)

The portal is intentionally limited to semester-based academic management. Students use the four semester pages, curriculum selection, internship/project pathway selection, SGPA/CGPA calculations, and their existing profile page. Admins manage branch-wise Semester I and II subject mappings and review student semester performance. SuperAdmins additionally manage administrator accounts.

Document-library uploads, academic-note creation, note attachments, and their student-facing pages are disabled and removed from the navigation. Existing legacy database tables and previously stored resource files are not deleted during upgrade; they are retained only to avoid destructive changes to an existing installation. They are not accessible through the current application routes. Profile editing and profile-photo upload are unchanged.

The application request-size limit is set for profile-photo uploads (3 MB photo limit plus multipart overhead). Back up `portal.db` before upgrading and preserve the profile upload directory.


## Render deployment

See [DEPLOY_RENDER.md](DEPLOY_RENDER.md) for the existing-service deployment configuration, Gunicorn start command, persistent disk requirements, database/photo migration precautions, and smoke-test checklist. Do not change the database path to a new disk until the current live database and profile photos have been backed up and copied to that disk.
