# COLLEGENTRA — Your Future. Your Choice. Your College.

**Core philosophy:** *Understand before you choose. Choose without regret.*

COLLEGENTRA is a full-stack, student-first Indian undergraduate education discovery and college decision platform built with Python, Flask, SQLAlchemy, SQLite, pandas, and openpyxl.

---

## Key Modules Implemented

1. **Homepage & Starter Discovery (`/`, `/api/guidance`)**
   - Official warm editorial brand identity: Warm Ivory (`#FFF9F0`), Soft Sand (`#F1E5D2`), Champagne Gold (`#E9B64F`), Royal Amber (`#F5A623`), Burnt Saffron (`#C96719`), Rich Cocoa (`#71391F`), Olive Green (`#747B25`), White (`#FFFFFF`), and Dark Text (`#38281F`).
   - Responsive sticky header (`templates/components/_navbar.html`), rich footer (`templates/components/_footer.html`), sunlit editorial hero with custom campus illustrations (`static/illustrations/`), modular CSS (`theme.css`, `hero.css`, `components.css`, `responsive.css`), modular JS (`navigation.js`, `interactions.js`, `main.js`), and interactive starter journey widget.
   - To activate the supplied square graduation-cap/university emblem across the desktop header, mobile nav, hero centerpiece, and favicons, place it at `static/images/collegentra-logo.png` (or run `python scripts/process_brand_logo.py <path>`).
2. **Education Hub (`/degrees`, `/degrees/<slug>`)**
   - Plain-language guides for **B.Tech, B.E., B.Sc, BCA, BBA, B.Com, B.Arch, B.Plan, B.Des, Technical Diploma, and B.Sc Agriculture**.
   - Explains duration variations, eligibility, entrance routes, subjects, labs, higher studies, and pros/limitations.
3. **Visual Future Explorer & Course Worlds (`/explore`, `/courses`, `/courses/<slug>`, `/compare/courses`)**
   - Interactive visual course taxonomy map (`/explore`) connecting **90+ non-medical Indian undergraduate programmes** across **10 families** (Computers & Digital Tech; Electronics, Electrical & Semiconductors; Mechanical, Automotive & Robotics; Civil, Infrastructure & Environment; Chemical, Materials & Industrial; Pure Science & Mathematics; Business, Management & Commerce; Architecture, Planning & Design; Agriculture & Allied; Law, Humanities, Media, Hospitality & Education).
   - Explicitly excludes medical and clinical healthcare courses (MBBS, BDS, nursing, pharmacy, physiotherapy).
   - Every course page functions as an interactive learning world: concept hook, family-specific system diagram, interactive topic lessons, 8-level discovery order, real-world projects, typed course relationships (`Closely related`, `Shared foundation`, `Specialization of`, `Interdisciplinary with`, `Alternative study pathway`), and clear separation between official university curricula and illustrative 4-year journeys.
4. **Career Explorer (`/careers`, `/careers/<slug>`)**
   - Daily responsibilities, tools, technical & communication skills, degree pathways, and linked courses without promising jobs or salaries.
5. **All-India Excel-Driven College Directory (`/colleges`, `/colleges/<slug>`)**
   - Reads strictly from SQLite (`database/collegentra.db`), synchronized from Excel (`data/collegentra_master.xlsx`).
   - Never fabricates college records, fees, placements, or rankings; missing fields display explicitly as `Not published`, `Not verified`, or `Awaiting verification`.
   - Configurable exclusion of `IIT`, `NIT`, and `IIIT` from the main directory (`EXCLUDED_COLLEGE_TYPES`).
6. **Guided College Discovery (`/discover`)**
   - 5-step calm student journey (study area, location, budget, entrance situation, priority) with explicit eligibility labels (`Eligible`, `Conditional`, `Not eligible`, `Not verified`).
7. **College Decision Studio (`/compare/colleges`)**
   - Side-by-side comparison of up to 4 colleges with customizable priority weights and plain-language trade-offs.
8. **Admissions & Scholarships (`/admissions`, `/scholarships`)**
   - EAPCET, JEE Main, CUET, NATA, UCEED, state counselling vs university/institutional routes, all-India State/UT counselling directory, and NSP/PM-Vidyalaxmi scholarships.
9. **Student Account & My Future Space (`/login`, `/register`, `/my-future/*`)**
   - Secure password hashing (`Werkzeug`), CSRF protection, saved courses/careers/colleges/comparisons, preferences, and application tracker—completely preserved across Excel re-imports.
10. **COLLEGENTRA AI Guide (`/ai-guide`, `/api/ai-guide/ask`)**
    - 3-layer RAG retrieval (Educational knowledge + SQLite verified college records + anonymized student context).
    - Works offline with the built-in grounded local RAG engine, or connects to Gemini / OpenAI via environment variables.

---

## Setup & Installation

### 1. Prerequisites
- Python **3.10+** (tested on Python 3.11)
- Git

### 2. Install Dependencies
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `.env` and set a strong `SECRET_KEY`:
```bash
cp .env.example .env
```
Key variables in `.env`:
- `SECRET_KEY`: Long random secret key for sessions and CSRF.
- `DATABASE_PATH`: Path to runtime SQLite database (default `database/collegentra.db`).
- `EXCEL_MASTER_PATH`: Path to verified Excel master workbook (default `data/collegentra_master.xlsx`).
- `EXCLUDED_COLLEGE_TYPES`: Comma-separated types excluded from main college directory (default `IIT,NIT,IIIT`).
- `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL` *(optional)*: Set `AI_PROVIDER=gemini` or `openai` with your API key. Leave blank to use the built-in grounded local RAG guide.

---

## Excel Master Workbook & Synchronization Workflow

COLLEGENTRA uses **Excel as the source of truth** and **SQLite as the runtime database**.

1. **Template Location:**
   An empty 24-sheet import template (with `Data_Dictionary` and all 36 Indian `States_UTs`) is available at:
   `data/templates/collegentra_master_template.xlsx`
   You can regenerate it anytime via:
   ```bash
   python sync_excel.py --create-template
   ```
2. **Place Your Verified Workbook:**
   Copy your populated workbook to:
   `data/collegentra_master.xlsx`
3. **Validate & Preview (Dry Run):**
   ```bash
   python sync_excel.py --dry-run
   ```
   Or generate a validation report only:
   ```bash
   python sync_excel.py --report
   ```
4. **Synchronize to SQLite:**
   ```bash
   python sync_excel.py
   ```
   - Creates a timestamped SQLite backup in `database/backups/` before modifying data.
   - Maps flexible sheet/column aliases and preserves unmapped metadata.
   - Detects duplicate colleges, duplicate college-course mappings, invalid URLs, missing placement reporting years/sources, and broken foreign keys.
   - Runs inside a transaction and rolls back on critical errors.
   - Preserves all student accounts, saved items, comparisons, and application trackers.
   - Outputs reports to `data/sync_reports/sync_report.txt`, `data/sync_reports/sync_errors.xlsx`, and `data/sync_reports/sync_history.csv`.

---

## Running the Application

### Development
```bash
python run.py
```
Open `http://127.0.0.1:5000` in your browser.

### Production (WSGI)
Set `FLASK_DEBUG=0`, `SESSION_COOKIE_SECURE=1` (behind HTTPS), and a strong `SECRET_KEY`, then serve `app:app` with Gunicorn or Waitress:
```bash
gunicorn -w 4 -b 0.0.0.0:8000 app:app
```

---

## Running Automated Tests

```bash
pytest -v
```
All tests use isolated temporary SQLite databases and Excel fixtures via `tests/conftest.py`.
