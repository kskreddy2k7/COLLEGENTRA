"""SQLAlchemy + SQLite database engine, session, and schema management."""
from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class DatabaseManager:
    """Manages SQLAlchemy engine, sessions, schema initialization, FTS rebuild, and backups."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f"sqlite:///{self.db_path.as_posix()}",
            future=True,
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False
        )

    def init_schema(self) -> None:
        """Apply schema.sql idempotently and migrate additive columns safely."""
        raw_conn = sqlite3.connect(self.db_path)
        try:
            # Fast-path for pre-built seed/active DBs on serverless cold starts
            has_core = bool(
                raw_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='guide_kb_fts'"
                ).fetchone()
            )
            if has_core:
                cs_cols = {
                    row[1]
                    for row in raw_conn.execute("PRAGMA table_info(conversation_sessions)").fetchall()
                }
                col_cols = {
                    row[1]
                    for row in raw_conn.execute("PRAGMA table_info(colleges)").fetchall()
                }
                if "context_state_json" in cs_cols and "is_featured" in col_cols and "image_url" in col_cols:
                    return

            sql = SCHEMA_PATH.read_text(encoding="utf-8")
            raw_conn.executescript(sql)
            # Additive column migration for existing databases
            migrations = {
                "courses": [
                    ("family_id", "TEXT REFERENCES course_families(family_id) ON DELETE SET NULL"),
                    ("sub_cluster", "TEXT"),
                    ("concept_hook", "TEXT"),
                    ("world_diagram_json", "TEXT"),
                    ("learning_sequence_json", "TEXT"),
                ],
                "users": [
                    ("phone_number", "TEXT"),
                    ("email_verified", "INTEGER NOT NULL DEFAULT 0"),
                    ("account_status", "TEXT NOT NULL DEFAULT 'active'"),
                    ("session_version", "INTEGER NOT NULL DEFAULT 1"),
                    ("accepted_terms_at", "TEXT"),
                    ("updated_at", "TEXT"),
                    ("last_login_at", "TEXT"),
                ],
                "student_profiles": [
                    ("class_12_year", "TEXT"),
                    ("preferred_degree", "TEXT"),
                    ("preferred_course", "TEXT"),
                    ("college_preference", "TEXT"),
                    ("hostel_preference", "TEXT"),
                    ("created_at", "TEXT"),
                ],
                "colleges": [
                    ("short_name", "TEXT"),
                    ("admission_website", "TEXT"),
                    ("collegentra_tier", "TEXT"),
                    ("tier_score", "REAL"),
                    ("tier_reason", "TEXT"),
                    ("nirf_overall_rank", "INTEGER"),
                    ("ugc_status", "TEXT"),
                    ("aicte_approval", "TEXT"),
                    ("naac_grade", "TEXT"),
                    ("nba_accreditation", "TEXT"),
                    ("overview", "TEXT"),
                    ("map_location", "TEXT"),
                    ("indicative_fee_range", "TEXT"),
                    ("departments_summary", "TEXT"),
                    ("entrance_routes_summary", "TEXT"),
                    ("evidence_confidence", "TEXT"),
                    ("is_featured", "INTEGER DEFAULT 0"),
                    ("featured_order", "INTEGER"),
                    ("featured_label", "TEXT"),
                    ("featured_reason", "TEXT"),
                    ("course_strengths", "TEXT"),
                    ("image_url", "TEXT"),
                ],
                "campuses": [
                    ("contact", "TEXT"),
                    ("map_location", "TEXT"),
                    ("verification_status", "TEXT DEFAULT 'Awaiting verification'"),
                    ("source_id", "TEXT REFERENCES sources(source_id) ON DELETE SET NULL"),
                ],
                "departments": [
                    ("campus_id", "TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL"),
                    ("programme_count", "INTEGER"),
                    ("description", "TEXT"),
                    ("source_url", "TEXT"),
                ],
                "college_courses": [
                    ("campus_id", "TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL"),
                    ("department_name", "TEXT"),
                    ("campus_name", "TEXT"),
                    ("specialization", "TEXT"),
                    ("category_id", "TEXT"),
                    ("fee_group", "TEXT"),
                    ("remarks", "TEXT"),
                    ("subject_requirements", "TEXT"),
                    ("min_marks", "TEXT"),
                    ("offered_currently", "TEXT"),
                    ("source_url", "TEXT"),
                    ("last_verified_date", "TEXT"),
                ],
                "fee_records": [
                    ("campus_name", "TEXT"),
                    ("fee_type", "TEXT"),
                    ("fee_category", "TEXT"),
                    ("fee_period", "TEXT"),
                    ("currency", "TEXT DEFAULT 'INR'"),
                    ("tuition_per_semester", "REAL"),
                    ("admission_fee", "REAL"),
                    ("registration_fee", "REAL"),
                    ("examination_fee", "REAL"),
                    ("lab_fee", "REAL"),
                    ("development_fee", "REAL"),
                    ("hostel_fee", "REAL"),
                    ("mess_fee", "REAL"),
                    ("transport_fee", "REAL"),
                    ("caution_deposit", "REAL"),
                    ("other_compulsory", "REAL"),
                    ("total_course_cost", "REAL"),
                    ("scholarship_condition", "TEXT"),
                    ("fee_document_url", "TEXT"),
                    ("last_verified_date", "TEXT"),
                ],
                "entrance_exams": [
                    ("exam_cycle", "TEXT"),
                    ("mode", "TEXT"),
                    ("application_start", "TEXT"),
                    ("application_end", "TEXT"),
                    ("exam_start", "TEXT"),
                    ("exam_end", "TEXT"),
                    ("application_fee", "REAL"),
                    ("dates_tentative", "TEXT"),
                    ("verification_status", "TEXT DEFAULT 'Awaiting verification'"),
                ],
                "admission_routes": [
                    ("college_id", "TEXT REFERENCES colleges(college_id) ON DELETE CASCADE"),
                    ("programme_id", "TEXT"),
                    ("programme_scope", "TEXT"),
                    ("eligibility", "TEXT"),
                    ("required_subjects", "TEXT"),
                    ("min_marks_percent", "TEXT"),
                    ("application_url", "TEXT"),
                    ("admission_portal_url", "TEXT"),
                    ("prospectus_url", "TEXT"),
                ],
                "scholarships": [
                    ("programme_id", "TEXT"),
                    ("programme_scope", "TEXT"),
                    ("required_exam", "TEXT"),
                    ("rank_or_score_condition", "TEXT"),
                    ("family_income_limit", "TEXT"),
                    ("category_requirement", "TEXT"),
                    ("amount", "REAL"),
                    ("tuition_waiver_percent", "REAL"),
                    ("renewal_criteria", "TEXT"),
                    ("application_deadline", "TEXT"),
                    ("notification_url", "TEXT"),
                ],
                "hostel_costs": [
                    ("campus_id", "TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL"),
                    ("caution_deposit", "REAL"),
                ],
                "accreditations": [
                    ("category_or_scope", "TEXT"),
                    ("year", "TEXT"),
                ],
                "placement_reports": [
                    ("campus_id", "TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL"),
                    ("scope_level", "TEXT"),
                    ("programme_name", "TEXT"),
                    ("branch_name", "TEXT"),
                    ("internship_details", "TEXT"),
                    ("nirf_placement_url", "TEXT"),
                    ("remarks", "TEXT"),
                ],
                "conversation_sessions": [
                    ("context_state_json", "TEXT"),
                ],
                "feedback_submissions": [
                    ("status", "TEXT NOT NULL DEFAULT 'New'"),
                    ("admin_notes", "TEXT"),
                    ("updated_at", "TEXT"),
                ],
            }
            for table_name, cols in migrations.items():
                existing_cols = {
                    row[1]
                    for row in raw_conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                }
                for col_name, col_def in cols:
                    if col_name not in existing_cols:
                        raw_conn.execute(
                            f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"
                        )
            post_migration_indexes = [
                "CREATE INDEX IF NOT EXISTS idx_colleges_district ON colleges(district)",
                "CREATE INDEX IF NOT EXISTS idx_colleges_tier ON colleges(collegentra_tier)",
                "CREATE INDEX IF NOT EXISTS idx_departments_college ON departments(college_id)",
                "CREATE INDEX IF NOT EXISTS idx_departments_name ON departments(department_name)",
                "CREATE INDEX IF NOT EXISTS idx_cc_dept ON college_courses(department_name)",
            ]
            for stmt in post_migration_indexes:
                raw_conn.execute(stmt)
            raw_conn.commit()
        finally:
            raw_conn.close()

    def session(self) -> Session:
        """Create a new SQLAlchemy Session."""
        return self.SessionLocal()

    def backup(self, backups_dir: Path, label: str = "backup") -> Path | None:
        """Create a timestamped copy of the SQLite database file if it exists."""
        if not self.db_path.exists():
            return None
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        dest = backups_dir / f"collegentra_{label}_{stamp}.db"
        shutil.copy2(self.db_path, dest)
        return dest

    def rebuild_fts(self) -> None:
        """Synchronize FTS5 indexes with the latest college, course, and career tables."""
        raw_conn = sqlite3.connect(self.db_path)
        try:
            cur = raw_conn.cursor()
            cur.execute("DELETE FROM colleges_fts")
            cur.execute(
                """
                INSERT INTO colleges_fts(
                    college_id, college_name, state, district, city,
                    institution_type, affiliated_university_name, accreditation
                )
                SELECT college_id, coalesce(college_name,''), coalesce(state,''),
                       coalesce(district,''), coalesce(city,''), coalesce(institution_type,''),
                       coalesce(affiliated_university_name,''), coalesce(accreditation,'')
                FROM colleges
                """
            )
            cur.execute("DELETE FROM courses_fts")
            cur.execute(
                """
                INSERT INTO courses_fts(
                    course_id, course_name, short_name, category,
                    simple_explanation, core_subjects, tools_and_languages
                )
                SELECT course_id, coalesce(course_name,''), coalesce(short_name,''),
                       coalesce(category,''), coalesce(simple_explanation,''),
                       coalesce(core_subjects,''), coalesce(tools_and_languages,'')
                FROM courses
                """
            )
            cur.execute("DELETE FROM careers_fts")
            cur.execute(
                """
                INSERT INTO careers_fts(
                    career_id, title, category, what_they_do, tools_and_tech, industries
                )
                SELECT career_id, coalesce(title,''), coalesce(category,''),
                       coalesce(what_they_do,''), coalesce(tools_and_tech,''),
                       coalesce(industries,'')
                FROM careers
                """
            )
            raw_conn.commit()
        finally:
            raw_conn.close()
