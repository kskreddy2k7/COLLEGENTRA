"""Excel & Google Sheets CSV inspection, flexible column mapping, normalization, and validation."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd

from services.curated_master_adapter import adapt_curated_master_frames, is_curated_master_workbook
from services.directory_sheet_adapter import adapt_directory_frames, is_directory_workbook
from services.excel_template import SHEET_DEFINITIONS

INFO_ONLY_SHEETS = {
    "read_me",
    "data_dictionary",
    "sync_history",
    "all_india_college_master",
    "course_categories",
}

SHEET_ALIASES: dict[str, str] = {
    "colleges": "Colleges",
    "college": "Colleges",
    "institutions": "Colleges",
    "campuses": "Campuses",
    "campus": "Campuses",
    "departments": "Departments",
    "department": "Departments",
    "universities": "Universities",
    "university": "Universities",
    "degrees": "Degrees",
    "degree": "Degrees",
    "course_families": "Course_Families",
    "families": "Course_Families",
    "courses": "Courses",
    "course": "Courses",
    "specializations": "Specializations",
    "course_relationships": "Course_Relationships",
    "relationships": "Course_Relationships",
    "learning_modules": "Learning_Modules",
    "course_eligibility": "Course_Eligibility",
    "branches": "Branches",
    "branch": "Branches",
    "college_courses": "College_Courses",
    "collegecourses": "College_Courses",
    "college_course": "College_Courses",
    "courses_offered": "College_Courses",
    "programmes": "College_Courses",
    "programme": "College_Courses",
    "eligibility": "Eligibility",
    "eligibility_rules": "Eligibility",
    "admission_routes": "Admission_Routes",
    "admissions": "Admission_Routes",
    "entrance_exams": "Entrance_Exams",
    "exams": "Entrance_Exams",
    "cutoffs": "Cutoffs",
    "cutoff": "Cutoffs",
    "fees": "Fees",
    "fee_records": "Fees",
    "hostel": "Hostel",
    "hostels": "Hostel",
    "hostel_costs": "Hostel",
    "hostel_facilities": "Hostel",
    "placements": "Placements",
    "placement_reports": "Placements",
    "placement": "Placements",
    "recruiters": "Recruiters",
    "facilities": "Facilities",
    "accreditations": "Accreditations",
    "scholarships": "Scholarships",
    "states_uts": "States_UTs",
    "states": "States_UTs",
    "subjects": "Subjects",
    "curricula": "Curricula",
    "curriculum": "Curricula",
    "careers": "Careers",
    "course_careers": "Course_Careers",
    "sources": "Sources",
    "source": "Sources",
    "sources_log": "Sources",
    "verification_log": "Verification_Log",
    "verification_records": "Verification_Log",
    "data_dictionary": "Data_Dictionary",
}

COLUMN_ALIASES: dict[str, dict[str, str]] = {
    "States_UTs": {
        "region_type": "region",
    },
    "Colleges": {
        "id": "college_id",
        "institution_id": "college_id",
        "name": "college_name",
        "institution_name": "college_name",
        "official_name": "college_name",
        "college": "college_name",
        "short_name": "short_name",
        "category": "institution_type",
        "type": "institution_type",
        "management": "management_type",
        "ownership": "management_type",
        "website": "official_website",
        "url": "official_website",
        "admission_website": "admission_website",
        "email": "contact_email",
        "phone": "contact_phone",
        "university": "affiliated_university_name",
        "affiliated_university": "affiliated_university_name",
        "estd_year": "established_year",
        "founded": "established_year",
        "hostel": "hostel_available",
        "verified_date": "last_verified_date",
        "last_reviewed": "last_verified_date",
        "ranking_category": "nirf_category",
        "state_id": "__state_id__",
        "ugc_status": "ugc_status",
        "aicte_approval": "aicte_approval",
        "naac_grade": "naac_grade",
        "nba_accreditation": "nba_accreditation",
        "collegentra_tier": "collegentra_tier",
        "tier_score": "tier_score",
        "tier_reason": "tier_reason",
        "nirf_overall_rank": "nirf_overall_rank",
        "evidence_confidence": "evidence_confidence",
        "overview": "overview",
        "map_location": "map_location",
        "indicative_fee_range": "indicative_fee_range",
        "departments_summary": "departments_summary",
        "entrance_routes_summary": "entrance_routes_summary",
        "is_featured": "is_featured",
        "featured": "is_featured",
        "featured_order": "featured_order",
        "featured_label": "featured_label",
        "featured_reason": "featured_reason",
        "course_strengths": "course_strengths",
        "image_url": "image_url",
        "campus_image": "image_url",
        "photo_url": "image_url",
    },
    "Campuses": {
        "institution_id": "college_id",
        "state_id": "__state_id__",
        "contact": "contact",
        "map_location": "map_location",
        "verification_status": "verification_status",
        "source_id": "source_id",
    },
    "Departments": {
        "department_id": "department_id",
        "college_id": "college_id",
        "campus_id": "campus_id",
        "department_name": "department_name",
        "faculty_count": "faculty_count",
        "programme_count": "programme_count",
        "labs_summary": "labs_summary",
        "description": "description",
        "source_url": "source_url",
    },
    "College_Courses": {
        "id": "college_course_id",
        "mapping_id": "college_course_id",
        "programme_id": "college_course_id",
        "institution_id": "college_id",
        "campus_id": "campus_id",
        "campus_name": "campus_name",
        "department_name": "department_name",
        "programme_name": "course_name",
        "branch": "branch_name",
        "specialisation": "specialization",
        "specialization": "specialization",
        "course": "course_name",
        "category_id": "category_id",
        "duration_years": "duration",
        "fee_group": "fee_group",
        "remarks": "remarks",
        "subject_requirements": "subject_requirements",
        "min_marks": "min_marks",
        "offered_currently": "offered_currently",
        "source_url": "source_url",
        "last_verified_date": "last_verified_date",
        "intake": "annual_intake",
        "seats": "annual_intake",
        "fee": "tuition_fee",
        "annual_fee": "tuition_fee",
        "exam": "entrance_exam",
    },
    "Fees": {
        "id": "fee_id",
        "programme_id": "college_course_id",
        "campus_name": "campus_name",
        "fee_type": "fee_type",
        "fee_category": "fee_category",
        "fee_period": "fee_period",
        "currency": "currency",
        "tuition_per_semester": "tuition_per_semester",
        "tuition_fee": "tuition_fee_annual",
        "scholarship_condition": "scholarship_condition",
        "last_verified_date": "last_verified_date",
        "tuition_per_year": "tuition_fee_annual",
        "admission_fee": "admission_fee",
        "registration_fee": "registration_fee",
        "examination_fee": "examination_fee",
        "lab_fee": "lab_fee",
        "development_fee": "development_fee",
        "hostel_fee": "hostel_fee",
        "mess_fee": "mess_fee",
        "transport_fee": "transport_fee",
        "caution_deposit": "caution_deposit",
        "other_compulsory": "other_compulsory",
        "other_fees": "other_fees_annual",
        "total_fee": "total_estimated_annual",
        "total_annual_fee_excl_hostel": "total_estimated_annual",
        "total_course_cost": "total_course_cost",
        "fee_document_url": "fee_document_url",
        "notes": "fee_notes",
        "remarks": "fee_notes",
    },
    "Hostel": {
        "institution_id": "college_id",
        "campus_id": "campus_id",
        "hostel_fee_per_year": "annual_hostel_fee",
        "mess_fee_per_year": "mess_fee_annual",
        "caution_deposit": "caution_deposit",
        "remarks": "facilities_summary",
    },
    "Entrance_Exams": {
        "exam_cycle": "exam_cycle",
        "authority": "conducting_body",
        "mode": "mode",
        "application_start": "application_start",
        "application_end": "application_end",
        "exam_start": "exam_start",
        "exam_end": "exam_end",
        "application_fee": "application_fee",
        "official_url": "official_website",
        "dates_tentative": "dates_tentative",
        "remarks": "overview",
        "verification_status": "verification_status",
    },
    "Admission_Routes": {
        "college_id": "college_id",
        "institution_id": "college_id",
        "programme_id": "programme_id",
        "programme_scope": "programme_scope",
        "route_type": "route_category",
        "eligibility": "eligibility",
        "required_subjects": "required_subjects",
        "min_marks_percent": "min_marks_percent",
        "counselling_authority": "description",
        "application_url": "application_url",
        "admission_portal_url": "admission_portal_url",
        "prospectus_url": "prospectus_url",
        "remarks": "official_rule_summary",
    },
    "Cutoffs": {
        "cutoff_id": "cutoff_id",
        "programme_id": "programme_id",
        "exam_id": "exam_id",
        "year": "year",
        "counselling_round": "counselling_round",
        "category": "category",
        "quota": "quota",
        "opening_rank": "opening_rank",
        "closing_rank": "closing_rank",
        "rank_type": "rank_type",
        "official_source_url": "official_source_url",
        "verification_status": "verification_status",
        "source_id": "source_id",
    },
    "Scholarships": {
        "institution_id": "college_id",
        "programme_id": "programme_id",
        "programme_scope": "programme_scope",
        "scholarship_type": "provider",
        "eligibility": "eligibility_summary",
        "required_exam": "required_exam",
        "rank_or_score_condition": "rank_or_score_condition",
        "family_income_limit": "family_income_limit",
        "category_requirement": "category_requirement",
        "amount": "amount",
        "tuition_waiver_percent": "tuition_waiver_percent",
        "renewal_criteria": "renewal_criteria",
        "application_deadline": "application_deadline",
        "application_url": "official_url",
        "notification_url": "notification_url",
        "remarks": "__remarks__",
    },
    "Placements": {
        "id": "placement_id",
        "institution_id": "college_id",
        "campus_id": "campus_id",
        "programme_id": "__programme_id__",
        "scope_level": "scope_level",
        "programme_name": "programme_name",
        "branch": "branch_name",
        "batch": "graduating_batch",
        "year": "reporting_year",
        "median": "median_salary",
        "average": "average_salary",
        "highest": "highest_salary",
        "median_salary_lpa": "__median_lpa__",
        "average_salary_lpa": "__average_lpa__",
        "highest_salary_lpa": "__highest_lpa__",
        "placement_rate": "placement_percentage",
        "placed_pct": "placement_percentage",
        "placement_percent": "placement_percentage",
        "eligible": "students_eligible",
        "eligible_students": "students_eligible",
        "placed": "students_placed",
        "recruiters": "recruiters_summary",
        "internship_details": "internship_details",
        "url": "report_url",
        "placement_report_url": "report_url",
        "nirf_placement_url": "nirf_placement_url",
        "remarks": "remarks",
    },
    "Accreditations": {
        "institution_id": "college_id",
        "body": "body_name",
        "category_or_scope": "category_or_scope",
        "grade_or_rank": "grade_or_status",
        "year": "year",
    },
    "Facilities": {
        "institution_id": "college_id",
        "facility_type": "facility_name",
        "description": "details",
    },
    "Recruiters": {
        "institution_id": "college_id",
        "recruiter_name": "company_name",
    },
    "Curricula": {
        "programme_id": "course_id",
        "semester": "__semester__",
        "course_code": "__course_code__",
        "course_title": "semester_summary",
    },
    "Sources": {
        "id": "source_id",
        "title": "source_title",
        "url": "source_url",
        "year": "reporting_year",
        "academic_year": "reporting_year",
        "date_accessed": "collected_date",
        "fetch_notes": "notes",
        "verification_status": "__source_verif__",
    },
    "Verification_Log": {
        "log_id": "verification_id",
        "table_name": "entity_type",
        "record_id": "entity_id",
        "status": "verification_status",
        "logged_on": "verified_date",
        "issue": "__issue__",
        "action_needed": "__action_needed__",
        "field": "__field__",
    },
}

REQUIRED_COLUMNS: dict[str, list[str]] = {
    "Colleges": ["college_id", "college_name"],
    "Campuses": ["campus_id", "college_id", "campus_name"],
    "Departments": ["department_id", "college_id", "department_name"],
    "Universities": ["university_id", "university_name"],
    "Degrees": ["degree_id", "name", "short_name"],
    "Course_Families": ["family_id", "name", "short_name"],
    "Courses": ["course_id", "course_name"],
    "Specializations": ["specialization_id", "course_id", "name"],
    "Course_Relationships": ["rel_id", "source_course_id", "target_course_id", "relationship_type"],
    "Learning_Modules": ["module_id", "course_id", "title"],
    "Course_Eligibility": ["course_elig_id", "course_id"],
    "Branches": ["branch_id", "branch_name"],
    "College_Courses": ["college_course_id", "college_id", "course_name"],
    "Eligibility": ["eligibility_id"],
    "Admission_Routes": ["route_id", "route_name"],
    "Entrance_Exams": ["exam_id", "exam_name"],
    "Cutoffs": ["cutoff_id"],
    "Fees": ["fee_id", "college_id"],
    "Hostel": ["hostel_id", "college_id"],
    "Placements": ["placement_id", "college_id"],
    "Recruiters": ["recruiter_id", "company_name"],
    "Facilities": ["facility_id", "college_id", "facility_name"],
    "Accreditations": ["accreditation_id", "college_id", "body_name"],
    "Scholarships": ["scholarship_id", "scholarship_name"],
    "States_UTs": ["state_id", "state_name"],
    "Subjects": ["subject_id", "subject_name"],
    "Curricula": ["curriculum_id"],
    "Careers": ["career_id", "title"],
    "Course_Careers": ["course_career_id", "course_id", "career_id"],
    "Sources": ["source_id", "source_title"],
    "Verification_Log": ["verification_id", "entity_type", "entity_id", "verification_status"],
}

PRIMARY_KEY_COL: dict[str, str] = {
    sheet: cols[0] for sheet, cols in REQUIRED_COLUMNS.items()
}

INT_FIELDS = {
    "established_year",
    "nirf_rank",
    "nirf_overall_rank",
    "annual_intake",
    "opening_rank",
    "closing_rank",
    "students_eligible",
    "students_placed",
    "semester",
    "faculty_count",
    "programme_count",
    "is_main_campus",
    "is_featured",
    "is_official",
    "is_official_curriculum",
    "sort_order",
    "order_index",
}

EXCLUDED_MEDICAL_KEYWORDS = (
    "mbbs",
    "bds",
    "bams",
    "bhms",
    "bums",
    "b.pharm",
    "bpharm",
    "pharm.d",
    "nursing",
    "physiotherapy",
    "bpt",
    "medical laboratory",
    "optometry",
    "clinical medicine",
    "dental surgery",
)

FLOAT_FIELDS = {
    "tuition_fee",
    "tuition_per_semester",
    "tuition_fee_annual",
    "admission_fee",
    "registration_fee",
    "examination_fee",
    "lab_fee",
    "development_fee",
    "hostel_fee",
    "mess_fee",
    "transport_fee",
    "caution_deposit",
    "other_compulsory",
    "other_fees_annual",
    "total_estimated_annual",
    "total_course_cost",
    "annual_hostel_fee",
    "mess_fee_annual",
    "application_fee",
    "amount",
    "tuition_waiver_percent",
    "tier_score",
    "median_salary",
    "average_salary",
    "highest_salary",
    "placement_percentage",
    "__median_lpa__",
    "__average_lpa__",
    "__highest_lpa__",
}

URL_FIELDS = {
    "official_website",
    "admission_website",
    "report_url",
    "nirf_placement_url",
    "source_url",
    "official_url",
    "notification_url",
    "official_portal",
    "application_url",
    "admission_portal_url",
    "prospectus_url",
    "official_source_url",
    "fee_document_url",
    "url",
}
DATE_FIELDS = {
    "last_verified_date",
    "collected_date",
    "verified_date",
    "application_start",
    "application_end",
    "exam_start",
    "exam_end",
}

PLACEHOLDER_MISSING_VALUES = {
    "nan",
    "none",
    "null",
    "na",
    "n/a",
    "not published",
    "not published in source",
    "not in source",
    "not applicable",
    "not announced",
    "not announced or not verified",
    "not available",
    "not specified",
    "not verified",
    "varies",
    "tbd",
    "tba",
    "-",
}


@dataclass
class ValidationIssue:
    severity: str  # ERROR / WARNING
    sheet: str
    row_number: int | None
    record_id: str | None
    field: str | None
    message: str


@dataclass
class ValidationResult:
    workbook_path: Path
    sheet_mappings: dict[str, str] = field(default_factory=dict)
    unmapped_sheets: list[str] = field(default_factory=list)
    skipped_info_sheets: list[str] = field(default_factory=list)
    unmapped_columns: dict[str, list[str]] = field(default_factory=dict)
    normalized_sheets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)
    invalid_row_keys: dict[str, set[int]] = field(default_factory=dict)
    duplicate_count: int = 0
    missing_relationship_count: int = 0
    total_worksheets: int = 0
    total_rows_read: int = 0

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "ERROR"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "WARNING"]

    @property
    def has_critical_structure_errors(self) -> bool:
        return any(i.severity == "ERROR" and i.row_number is None for i in self.issues)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.strip().lower())
    return cleaned.strip("-") or "item"


def normalize_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    text = str(val).strip()
    if not text or text.lower() in {"nan", "none", "null", "na"}:
        return None
    return text


def _is_placeholder_missing(val: Any) -> bool:
    text = normalize_str(val)
    if text is None:
        return True
    return text.lower() in PLACEHOLDER_MISSING_VALUES


def normalize_int(val: Any) -> tuple[int | None, bool]:
    if _is_placeholder_missing(val):
        return None, True
    text = str(val).strip()
    cleaned = text.replace(",", "")
    try:
        num = float(cleaned)
        if not num.is_integer():
            return None, False
        return int(num), True
    except ValueError:
        return None, False


def normalize_float(val: Any) -> tuple[float | None, bool]:
    if _is_placeholder_missing(val):
        return None, True
    text = str(val).strip()
    cleaned = text.replace(",", "").replace("₹", "").strip()
    try:
        num = float(cleaned)
        if math.isnan(num) or math.isinf(num):
            return None, False
        return num, True
    except ValueError:
        return None, False


def normalize_date(val: Any) -> tuple[str | None, bool]:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None, True
    if isinstance(val, (datetime, date, pd.Timestamp)):
        return val.strftime("%Y-%m-%d"), True
    text = normalize_str(val)
    if text is None or text.lower() in PLACEHOLDER_MISSING_VALUES:
        return None, True
    # Google Sheets CSV exports formatted integer years as e.g. "2,026"
    compact_year = text.replace(",", "").strip()
    if re.fullmatch(r"(19|20)\d{2}", compact_year):
        return compact_year, True
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d"), True
        except ValueError:
            continue
    return text, False


def _normalize_year_token(val: str | None) -> str | None:
    if not val:
        return None
    compact = val.replace(",", "").strip()
    if re.fullmatch(r"(19|20)\d{2}(-\d{2,4})?", compact):
        return compact
    return val


def is_valid_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class ExcelValidator:
    """Validates a COLLEGENTRA Excel workbook or CSV tab dictionary without modifying sources."""

    def __init__(self, existing_ids: dict[str, set[str]] | None = None, existing_relations: dict[str, Any] | None = None):
        self.existing_ids = existing_ids or {}
        self.existing_relations = existing_relations or {}

    @staticmethod
    def _canonical_sheet_name(raw_name: str) -> str | None:
        key = re.sub(r"[\s\-]+", "_", raw_name.strip().lower())
        if key in SHEET_ALIASES:
            return SHEET_ALIASES[key]
        for canonical in SHEET_DEFINITIONS:
            if canonical.lower() == key:
                return canonical
        return None

    @staticmethod
    def _canonical_col_name(sheet: str, raw_col: str) -> str | None:
        key = re.sub(r"[\s\-]+", "_", str(raw_col).strip().lower())
        canonical_cols = SHEET_DEFINITIONS.get(sheet, [])
        if key in canonical_cols:
            return key
        aliases = COLUMN_ALIASES.get(sheet, {})
        if key in aliases:
            return aliases[key]
        return None

    def validate(self, workbook_path: Path) -> ValidationResult:
        result = ValidationResult(workbook_path=workbook_path)
        if not workbook_path.exists():
            result.issues.append(
                ValidationIssue("ERROR", "Workbook", None, None, None, f"Workbook not found: {workbook_path}")
            )
            return result

        try:
            excel_file = pd.ExcelFile(workbook_path, engine="openpyxl")
            raw_frames = {
                raw_sheet: pd.read_excel(excel_file, sheet_name=raw_sheet, dtype=object)
                for raw_sheet in excel_file.sheet_names
            }
        except Exception as exc:
            result.issues.append(
                ValidationIssue("ERROR", "Workbook", None, None, None, f"Cannot read Excel file: {exc}")
            )
            return result

        return self.validate_frames(raw_frames, source_path=workbook_path)

    def validate_frames(self, raw_frames: dict[str, pd.DataFrame], source_path: Path | None = None) -> ValidationResult:
        result = ValidationResult(workbook_path=source_path or Path("google_sheets_source"))
        result.total_worksheets = len(raw_frames)
        result.total_rows_read = sum(len(df) for df in raw_frames.values() if df is not None)

        if is_curated_master_workbook(raw_frames):
            info_tabs = [
                k for k in raw_frames.keys()
                if str(k).strip().upper() in {
                    "START_HERE", "FEATURED_FIRST_PAGE", "COURSE_CATEGORIES",
                    "NON_ENGINEERING_GUIDE", "COMPARISON_READINESS",
                    "TIER_GUIDE", "IMPORT_AND_VALIDATION",
                }
            ]
            result.skipped_info_sheets.extend(info_tabs)
            adapted_frames, conflicts = adapt_curated_master_frames(raw_frames)
            for c in conflicts:
                result.issues.append(
                    ValidationIssue(
                        "WARNING",
                        "Colleges",
                        c.get("row"),
                        c.get("record_id"),
                        c.get("field"),
                        c.get("message", ""),
                    )
                )
            raw_frames = adapted_frames
        elif is_directory_workbook(raw_frames):
            info_tabs = [
                k for k in raw_frames.keys()
                if str(k).strip().upper() in {
                    "START_HERE", "START_HERE1", "DEPARTMENT_CATALOGUE",
                    "DEGREE_DURATION_GUIDE", "TIER_GUIDANCE", "NON_ENGINEERING_COURSES",
                    "PROFESSIONAL_DEGREES", "DATABASE_DESIGN", "ADMISSION_CHECKLIST",
                    "SOURCE_LIMITATIONS",
                }
            ]
            result.skipped_info_sheets.extend(info_tabs)
            adapted_frames, conflicts = adapt_directory_frames(
                raw_frames,
                existing_colleges=self.existing_relations.get("colleges_meta", {}),
            )
            for c in conflicts:
                result.issues.append(
                    ValidationIssue(
                        "WARNING",
                        "Colleges",
                        c.get("row"),
                        c.get("record_id"),
                        c.get("field"),
                        c.get("message", ""),
                    )
                )
            raw_frames = adapted_frames

        # Map sheets
        raw_dfs: dict[str, pd.DataFrame] = {}
        for raw_sheet, df in raw_frames.items():
            key = re.sub(r"[\s\-]+", "_", raw_sheet.strip().lower())
            if key in INFO_ONLY_SHEETS:
                result.skipped_info_sheets.append(raw_sheet)
                continue
            canonical = self._canonical_sheet_name(raw_sheet)
            if canonical is None:
                result.unmapped_sheets.append(raw_sheet)
                result.issues.append(
                    ValidationIssue(
                        "WARNING",
                        raw_sheet,
                        None,
                        None,
                        None,
                        f"Unrecognized sheet '{raw_sheet}' was skipped.",
                    )
                )
                continue
            result.sheet_mappings[raw_sheet] = canonical
            raw_dfs[canonical] = df

        # Build quick lookup maps before dependent sheets are validated
        state_id_to_name: dict[str, str] = dict(self.existing_relations.get("state_id_to_name", {}))
        programme_to_college: dict[str, str] = dict(self.existing_relations.get("programme_to_college", {}))
        programme_to_name: dict[str, str] = dict(self.existing_relations.get("programme_to_name", {}))
        college_id_to_state: dict[str, str] = dict(self.existing_relations.get("college_id_to_state", {}))

        # Pre-scan States_UTs if present so Colleges & Campuses resolve STATE_ID -> state cleanly
        if "States_UTs" in raw_dfs:
            st_df = raw_dfs["States_UTs"]
            st_cols = {self._canonical_col_name("States_UTs", str(c)): c for c in st_df.columns}
            sid_col = st_cols.get("state_id")
            sname_col = st_cols.get("state_name")
            if sid_col and sname_col:
                for _, srow in st_df.iterrows():
                    sid = normalize_str(srow.get(sid_col))
                    sname = normalize_str(srow.get(sname_col))
                    if sid and sname:
                        state_id_to_name[sid] = sname

        seen_ids: dict[str, set[str]] = {s: set() for s in set(SHEET_DEFINITIONS) | set(REQUIRED_COLUMNS)}
        seen_college_signatures: set[tuple[str, str, str]] = set()
        seen_college_slugs: set[str] = set()
        seen_cc_signatures: set[tuple[str, str, str, str, str, str]] = set()

        # Process independent sheets first so College_Courses maps programmes before Fees/Cutoffs/Routes
        ordered_candidates = [
            "States_UTs",
            "Sources",
            "Universities",
            "Degrees",
            "Course_Families",
            "Courses",
            "Colleges",
            "Campuses",
            "Departments",
            "College_Courses",
            "Entrance_Exams",
        ]
        process_order = [s for s in ordered_candidates if s in raw_dfs] + [
            s for s in raw_dfs if s not in ordered_candidates
        ]

        for sheet in process_order:
            df = raw_dfs[sheet]
            result.invalid_row_keys.setdefault(sheet, set())

            col_map: dict[Any, str] = {}
            unmapped_cols: list[str] = []
            for raw_col in df.columns:
                mapped = self._canonical_col_name(sheet, str(raw_col))
                if mapped:
                    col_map[raw_col] = mapped
                else:
                    unmapped_cols.append(str(raw_col))
            if unmapped_cols:
                result.unmapped_columns[sheet] = unmapped_cols

            present_canonical = set(col_map.values())
            # Allow deferred resolution columns (e.g. programme_id resolves college_id on Fees,
            # or route_type + programme_scope builds route_name on Admission_Routes)
            for req in REQUIRED_COLUMNS.get(sheet, []):
                if req == "college_id" and sheet == "Fees" and "college_course_id" in present_canonical:
                    continue
                if req == "route_name" and sheet == "Admission_Routes" and (
                    "route_category" in present_canonical or "programme_scope" in present_canonical
                ):
                    continue
                if req not in present_canonical:
                    result.issues.append(
                        ValidationIssue(
                            "ERROR",
                            sheet,
                            None,
                            None,
                            req,
                            f"Missing required column '{req}' in sheet '{sheet}'.",
                        )
                    )

            if any(i.severity == "ERROR" and i.sheet == sheet and i.row_number is None for i in result.issues):
                continue

            rows_out: list[dict[str, Any]] = []
            pk_col = PRIMARY_KEY_COL.get(sheet)

            for idx, raw_row in df.iterrows():
                row_num = int(idx) + 2
                row_dict: dict[str, Any] = {"__row_number__": row_num}
                extra_meta: dict[str, Any] = {}
                is_empty_row = True

                for raw_col, val in raw_row.items():
                    norm_val = normalize_str(val)
                    if norm_val is not None:
                        is_empty_row = False
                    if raw_col in col_map:
                        c_name = col_map[raw_col]
                        row_dict[c_name] = val
                    elif norm_val is not None:
                        extra_meta[str(raw_col)] = norm_val

                if is_empty_row:
                    continue

                if extra_meta:
                    row_dict["__extra_meta__"] = extra_meta

                # Pre-normalize types first so derived cross-sheet lookups work cleanly
                row_has_error = False
                rec_id = normalize_str(row_dict.get(pk_col)) if pk_col else None

                for key, raw_val in list(row_dict.items()):
                    if key.startswith("__") and key not in {"__median_lpa__", "__average_lpa__", "__highest_lpa__"}:
                        if key in {"__state_id__", "__programme_id__", "__remarks__", "__issue__", "__action_needed__", "__field__", "__source_verif__", "__course_code__", "__semester__"}:
                            row_dict[key] = normalize_str(raw_val)
                        continue
                    if key in INT_FIELDS:
                        parsed_int, ok = normalize_int(raw_val)
                        if not ok:
                            result.issues.append(
                                ValidationIssue(
                                    "ERROR", sheet, row_num, rec_id, key,
                                    f"Invalid integer value '{raw_val}' for '{key}'.",
                                )
                            )
                            row_has_error = True
                        row_dict[key] = parsed_int
                    elif key in FLOAT_FIELDS:
                        parsed_float, ok = normalize_float(raw_val)
                        if not ok:
                            if sheet == "Scholarships" and key == "amount":
                                desc_amount = normalize_str(raw_val)
                                if desc_amount:
                                    row_dict["__amount_text__"] = desc_amount
                                result.issues.append(
                                    ValidationIssue(
                                        "WARNING", sheet, row_num, rec_id, key,
                                        f"Descriptive text '{raw_val}' found in Scholarships.amount; preserved in benefit_summary.",
                                    )
                                )
                            else:
                                result.issues.append(
                                    ValidationIssue(
                                        "ERROR", sheet, row_num, rec_id, key,
                                        f"Invalid numeric value '{raw_val}' for '{key}'.",
                                    )
                                )
                                row_has_error = True
                        row_dict[key] = parsed_float
                    elif key in DATE_FIELDS:
                        parsed_date, ok = normalize_date(raw_val)
                        if not ok:
                            result.issues.append(
                                ValidationIssue(
                                    "WARNING", sheet, row_num, rec_id, key,
                                    f"Unrecognized date format '{raw_val}' for '{key}' (kept as text).",
                                )
                            )
                        row_dict[key] = parsed_date
                    else:
                        cleaned_str = normalize_str(raw_val)
                        if key in {"reporting_year", "year", "nirf_year"}:
                            cleaned_str = _normalize_year_token(cleaned_str)
                        row_dict[key] = cleaned_str

                    if key in URL_FIELDS and row_dict.get(key) is not None:
                        if not is_valid_url(row_dict[key]):
                            result.issues.append(
                                ValidationIssue(
                                    "ERROR", sheet, row_num, rec_id, key,
                                    f"Invalid URL '{row_dict[key]}' (must start with http:// or https://).",
                                )
                            )
                            row_has_error = True

                # Sheet-specific enrichments & adaptations for 22-sheet workbook
                if sheet in {"Colleges", "Campuses"}:
                    sid_ref = row_dict.get("__state_id__")
                    if not row_dict.get("state") and sid_ref:
                        row_dict["state"] = state_id_to_name.get(sid_ref, sid_ref)
                    if sheet == "Colleges":
                        if not row_dict.get("institution_type") and row_dict.get("management_type"):
                            row_dict["institution_type"] = row_dict["management_type"]
                        # Combine NAAC/NBA/ACCREDITATION cleanly if accreditation is blank
                        if not row_dict.get("accreditation"):
                            acc_bits = [
                                b for b in (
                                    row_dict.get("naac_grade"),
                                    row_dict.get("nba_accreditation"),
                                ) if b and b.lower() not in PLACEHOLDER_MISSING_VALUES
                            ]
                            if acc_bits:
                                row_dict["accreditation"] = " · ".join(acc_bits)
                        if row_dict.get("college_id") and row_dict.get("state"):
                            college_id_to_state[row_dict["college_id"]] = row_dict["state"]

                elif sheet == "College_Courses":
                    dur = row_dict.get("duration")
                    if dur and re.fullmatch(r"\d+(\.0+)?", dur):
                        yrs = int(float(dur))
                        row_dict["duration"] = f"{yrs} Year{'s' if yrs != 1 else ''}"
                    if rec_id and row_dict.get("college_id"):
                        programme_to_college[rec_id] = row_dict["college_id"]
                    if rec_id and row_dict.get("course_name"):
                        programme_to_name[rec_id] = row_dict["course_name"]

                elif sheet == "Fees":
                    prog_id = row_dict.get("college_course_id")
                    if not row_dict.get("college_id") and prog_id:
                        resolved_cid = programme_to_college.get(prog_id)
                        if resolved_cid:
                            row_dict["college_id"] = resolved_cid
                    if not row_dict.get("course_name") and prog_id:
                        resolved_cname = programme_to_name.get(prog_id)
                        if resolved_cname:
                            row_dict["course_name"] = resolved_cname
                    if row_dict.get("other_fees_annual") is None:
                        parts = [
                            row_dict.get(f)
                            for f in ("admission_fee", "registration_fee", "examination_fee", "lab_fee", "development_fee", "other_compulsory")
                            if row_dict.get(f) is not None
                        ]
                        if parts:
                            row_dict["other_fees_annual"] = sum(parts)
                    if row_dict.get("total_estimated_annual") is None and row_dict.get("tuition_fee_annual") is not None:
                        tuition = row_dict["tuition_fee_annual"]
                        other = row_dict.get("other_fees_annual") or 0.0
                        if row_dict.get("other_fees_annual") is not None:
                            row_dict["total_estimated_annual"] = tuition + other

                elif sheet == "Hostel":
                    if not row_dict.get("hostel_available"):
                        row_dict["hostel_available"] = "Yes"

                elif sheet == "Entrance_Exams":
                    if not row_dict.get("academic_year") and row_dict.get("exam_cycle"):
                        row_dict["academic_year"] = row_dict["exam_cycle"]

                elif sheet == "Admission_Routes":
                    if not row_dict.get("route_name"):
                        rt = row_dict.get("route_category") or "Admission Route"
                        scope = row_dict.get("programme_scope") or row_dict.get("description") or row_dict.get("route_id") or ""
                        row_dict["route_name"] = f"{rt}: {scope}".strip(": ")
                    if not row_dict.get("state") and row_dict.get("college_id"):
                        row_dict["state"] = college_id_to_state.get(row_dict["college_id"])

                elif sheet == "Cutoffs":
                    prog_id = row_dict.get("programme_id")
                    if not row_dict.get("college_id") and prog_id:
                        resolved_cid = programme_to_college.get(prog_id)
                        if resolved_cid:
                            row_dict["college_id"] = resolved_cid

                elif sheet == "Scholarships":
                    if not row_dict.get("state") and row_dict.get("college_id"):
                        row_dict["state"] = college_id_to_state.get(row_dict["college_id"])
                    if not row_dict.get("benefit_summary"):
                        parts = []
                        if row_dict.get("tuition_waiver_percent") is not None:
                            parts.append(f"{row_dict['tuition_waiver_percent']:g}% tuition waiver")
                        if row_dict.get("amount") is not None:
                            parts.append(f"₹{int(row_dict['amount']):,}")
                        elif row_dict.get("__amount_text__"):
                            parts.append(row_dict["__amount_text__"])
                        if row_dict.get("__remarks__"):
                            parts.append(row_dict["__remarks__"])
                        if parts:
                            row_dict["benefit_summary"] = " · ".join(parts)
                    elif row_dict.get("tuition_waiver_percent") is not None and not row_dict.get("benefit_summary"):
                        row_dict["benefit_summary"] = f"{row_dict['tuition_waiver_percent']:g}% tuition waiver"
                    if row_dict.get("rank_or_score_condition") and row_dict.get("eligibility_summary"):
                        if row_dict["rank_or_score_condition"] not in row_dict["eligibility_summary"]:
                            row_dict["eligibility_summary"] = f"{row_dict['eligibility_summary']} ({row_dict['rank_or_score_condition']})"

                elif sheet == "Placements":
                    prog_id = row_dict.get("__programme_id__")
                    if not row_dict.get("college_id") and prog_id:
                        row_dict["college_id"] = programme_to_college.get(prog_id)
                    for lpa_key, inr_key in (
                        ("__median_lpa__", "median_salary"),
                        ("__average_lpa__", "average_salary"),
                        ("__highest_lpa__", "highest_salary"),
                    ):
                        if row_dict.get(inr_key) is None and row_dict.get(lpa_key) is not None:
                            row_dict[inr_key] = round(float(row_dict[lpa_key]) * 100000.0, 2)
                    for ph_field in ("programme_name", "branch_name", "graduating_batch"):
                        if row_dict.get(ph_field) and row_dict[ph_field].lower() in PLACEHOLDER_MISSING_VALUES:
                            row_dict[ph_field] = None

                elif sheet == "Verification_Log":
                    if not row_dict.get("notes"):
                        note_parts = [p for p in (row_dict.get("__field__"), row_dict.get("__issue__"), row_dict.get("__action_needed__")) if p]
                        if note_parts:
                            row_dict["notes"] = " | ".join(note_parts)

                # Validate required fields AFTER adaptation
                for req in REQUIRED_COLUMNS.get(sheet, []):
                    if normalize_str(row_dict.get(req)) is None:
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, req,
                                f"Required field '{req}' is blank.",
                            )
                        )
                        row_has_error = True

                # Validate unique primary key within sheet
                if pk_col and rec_id:
                    if rec_id in seen_ids[sheet]:
                        result.duplicate_count += 1
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, pk_col,
                                f"Duplicate primary key '{rec_id}' in sheet '{sheet}'.",
                            )
                        )
                        row_has_error = True
                    else:
                        seen_ids[sheet].add(rec_id)

                # Sheet-specific uniqueness & integrity checks
                if sheet == "Colleges" and not row_has_error:
                    cname = row_dict.get("college_name") or ""
                    slug = row_dict.get("slug") or slugify(cname + "-" + (rec_id or ""))
                    row_dict["slug"] = slug.lower()
                    if row_dict["slug"] in seen_college_slugs:
                        result.duplicate_count += 1
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, "slug",
                                f"Duplicate college slug '{row_dict['slug']}'.",
                            )
                        )
                        row_has_error = True
                    else:
                        seen_college_slugs.add(row_dict["slug"])

                    sig = (
                        cname.lower(),
                        (row_dict.get("state") or "").lower(),
                        (row_dict.get("city") or "").lower(),
                    )
                    if sig in seen_college_signatures:
                        result.duplicate_count += 1
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, "college_name",
                                f"Duplicate college detected: '{cname}' in {row_dict.get('city') or ''}, {row_dict.get('state') or ''}.",
                            )
                        )
                        row_has_error = True
                    else:
                        seen_college_signatures.add(sig)

                    if not row_dict.get("official_website"):
                        result.issues.append(
                            ValidationIssue(
                                "WARNING", sheet, row_num, rec_id, "official_website",
                                "Missing official website; will display as Not published.",
                            )
                        )

                if sheet == "College_Courses" and not row_has_error:
                    cc_sig = (
                        (row_dict.get("college_id") or "").lower(),
                        (row_dict.get("campus_id") or "").lower(),
                        (row_dict.get("degree") or "").lower(),
                        (row_dict.get("course_name") or "").lower(),
                        (row_dict.get("branch_name") or "").lower(),
                        (row_dict.get("specialization") or "").lower(),
                    )
                    if cc_sig in seen_cc_signatures:
                        result.duplicate_count += 1
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, "course_name",
                                f"Duplicate college-course mapping for college '{row_dict.get('college_id')}' and course '{row_dict.get('course_name')}'.",
                            )
                        )
                        row_has_error = True
                    else:
                        seen_cc_signatures.add(cc_sig)

                if sheet == "Placements" and not row_has_error:
                    has_metrics = any(
                        row_dict.get(m) is not None
                        for m in ("median_salary", "average_salary", "highest_salary", "placement_percentage")
                    )
                    if has_metrics:
                        ryear = row_dict.get("reporting_year")
                        if not ryear or not re.match(r"^(19|20)\d{2}(-\d{2,4})?$", str(ryear)):
                            result.issues.append(
                                ValidationIssue(
                                    "ERROR", sheet, row_num, rec_id, "reporting_year",
                                    "Placement metrics provided without a valid reporting_year (e.g. 2025 or 2024-25).",
                                )
                            )
                            row_has_error = True
                        if not row_dict.get("source_id"):
                            result.issues.append(
                                ValidationIssue(
                                    "ERROR", sheet, row_num, rec_id, "source_id",
                                    "Placement metrics provided without a source_id reference.",
                                )
                            )
                            row_has_error = True

                if sheet in {"Courses", "Degrees", "College_Courses"} and not row_has_error:
                    text_check = " ".join(
                        str(row_dict.get(k) or "")
                        for k in ("course_name", "name", "short_name", "degree", "category")
                    ).lower()
                    if any(re.search(rf"\b{re.escape(kw)}\b", text_check) for kw in EXCLUDED_MEDICAL_KEYWORDS):
                        result.issues.append(
                            ValidationIssue(
                                "ERROR", sheet, row_num, rec_id, "course_name",
                                "Medical and clinical healthcare courses are excluded from COLLEGENTRA's non-medical catalogue.",
                            )
                        )
                        row_has_error = True

                if row_has_error:
                    result.invalid_row_keys[sheet].add(row_num)
                else:
                    rows_out.append(row_dict)

            result.normalized_sheets[sheet] = rows_out

        # Backfill Colleges city/district/address from primary Campuses + hostel flag from Hostel rows
        campuses_by_college: dict[str, dict[str, Any]] = {}
        for camp in result.normalized_sheets.get("Campuses", []):
            cid = camp.get("college_id")
            if cid and cid not in campuses_by_college:
                campuses_by_college[cid] = camp
        hostel_colleges = {h.get("college_id") for h in result.normalized_sheets.get("Hostel", []) if h.get("college_id")}

        for col_row in result.normalized_sheets.get("Colleges", []):
            cid = col_row.get("college_id")
            if cid and cid in campuses_by_college:
                prim = campuses_by_college[cid]
                if not col_row.get("city") and prim.get("city"):
                    col_row["city"] = prim["city"]
                if not col_row.get("district") and prim.get("district"):
                    col_row["district"] = prim["district"]
                if not col_row.get("address") and prim.get("address"):
                    col_row["address"] = prim["address"]
            if cid in hostel_colleges and not col_row.get("hostel_available"):
                col_row["hostel_available"] = "Yes"

        # Cross-sheet & existing-DB foreign key checks
        valid_ids: dict[str, set[str]] = {}
        for s in set(SHEET_DEFINITIONS) | set(REQUIRED_COLUMNS):
            valid_ids[s] = set(self.existing_ids.get(s, set())) | seen_ids.get(s, set())

        fk_rules: list[tuple[str, str, str, bool]] = [
            ("Colleges", "university_id", "Universities", True),
            ("Colleges", "source_id", "Sources", True),
            ("Campuses", "college_id", "Colleges", True),
            ("Campuses", "source_id", "Sources", True),
            ("Departments", "college_id", "Colleges", True),
            ("Departments", "campus_id", "Campuses", True),
            ("Courses", "family_id", "Course_Families", True),
            ("Courses", "degree_id", "Degrees", True),
            ("Specializations", "course_id", "Courses", True),
            ("Course_Relationships", "source_course_id", "Courses", True),
            ("Course_Relationships", "target_course_id", "Courses", True),
            ("Learning_Modules", "course_id", "Courses", True),
            ("Course_Eligibility", "course_id", "Courses", True),
            ("Branches", "course_id", "Courses", True),
            ("College_Courses", "college_id", "Colleges", True),
            ("College_Courses", "campus_id", "Campuses", True),
            ("College_Courses", "course_id", "Courses", True),
            ("College_Courses", "branch_id", "Branches", True),
            ("College_Courses", "source_id", "Sources", True),
            ("Admission_Routes", "college_id", "Colleges", True),
            ("Admission_Routes", "exam_id", "Entrance_Exams", True),
            ("Admission_Routes", "source_id", "Sources", True),
            ("Entrance_Exams", "source_id", "Sources", True),
            ("Cutoffs", "college_id", "Colleges", True),
            ("Cutoffs", "programme_id", "College_Courses", True),
            ("Cutoffs", "exam_id", "Entrance_Exams", True),
            ("Cutoffs", "source_id", "Sources", True),
            ("Fees", "college_id", "Colleges", True),
            ("Fees", "college_course_id", "College_Courses", True),
            ("Fees", "source_id", "Sources", True),
            ("Hostel", "college_id", "Colleges", True),
            ("Hostel", "campus_id", "Campuses", True),
            ("Hostel", "source_id", "Sources", True),
            ("Placements", "college_id", "Colleges", True),
            ("Placements", "campus_id", "Campuses", True),
            ("Placements", "course_id", "Courses", True),
            ("Placements", "branch_id", "Branches", True),
            ("Placements", "source_id", "Sources", True),
            ("Recruiters", "college_id", "Colleges", True),
            ("Recruiters", "source_id", "Sources", True),
            ("Facilities", "college_id", "Colleges", True),
            ("Accreditations", "college_id", "Colleges", True),
            ("Accreditations", "source_id", "Sources", True),
            ("Scholarships", "college_id", "Colleges", True),
            ("Scholarships", "source_id", "Sources", True),
            ("Course_Careers", "course_id", "Courses", True),
            ("Course_Careers", "career_id", "Careers", True),
        ]

        for sheet, fk_col, target_sheet, is_error in fk_rules:
            valid_rows = []
            for row in result.normalized_sheets.get(sheet, []):
                fk_val = row.get(fk_col)
                if fk_val is not None and fk_val not in valid_ids.get(target_sheet, set()):
                    result.missing_relationship_count += 1
                    severity = "ERROR" if is_error else "WARNING"
                    result.issues.append(
                        ValidationIssue(
                            severity,
                            sheet,
                            row["__row_number__"],
                            row.get(PRIMARY_KEY_COL.get(sheet, "")),
                            fk_col,
                            f"Foreign key '{fk_col}={fk_val}' does not exist in '{target_sheet}' or database.",
                        )
                    )
                    if is_error:
                        result.invalid_row_keys[sheet].add(row["__row_number__"])
                        continue
                valid_rows.append(row)
            result.normalized_sheets[sheet] = valid_rows

        return result
