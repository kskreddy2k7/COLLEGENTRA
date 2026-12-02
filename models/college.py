"""College, university, finance, placement, admission, and evidence ORM models."""
from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database.db import Base


class StateUT(Base):
    __tablename__ = "states_uts"

    state_id: Mapped[str] = mapped_column(String, primary_key=True)
    state_name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    state_code: Mapped[str | None] = mapped_column(String)
    region: Mapped[str | None] = mapped_column(String)
    type: Mapped[str | None] = mapped_column(String)
    counselling_body: Mapped[str | None] = mapped_column(String)
    official_portal: Mapped[str | None] = mapped_column(String)


class Source(Base):
    __tablename__ = "sources"

    source_id: Mapped[str] = mapped_column(String, primary_key=True)
    source_title: Mapped[str] = mapped_column(String, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String)
    publisher: Mapped[str | None] = mapped_column(String)
    reporting_year: Mapped[str | None] = mapped_column(String)
    collected_date: Mapped[str | None] = mapped_column(String)
    source_type: Mapped[str | None] = mapped_column(String)
    notes: Mapped[str | None] = mapped_column(Text)


class DataUpdate(Base):
    __tablename__ = "data_updates"

    update_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String, nullable=False)
    started_at: Mapped[str] = mapped_column(String, nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String)
    source_file: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False)
    records_inserted: Mapped[int] = mapped_column(Integer, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, default=0)
    records_skipped: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    report_path: Mapped[str | None] = mapped_column(String)
    summary: Mapped[str | None] = mapped_column(Text)


class VerificationRecord(Base):
    __tablename__ = "verification_records"

    verification_id: Mapped[str] = mapped_column(String, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String, nullable=False)
    entity_id: Mapped[str] = mapped_column(String, nullable=False)
    verification_status: Mapped[str] = mapped_column(String, nullable=False)
    verified_by: Mapped[str | None] = mapped_column(String)
    verified_date: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    notes: Mapped[str | None] = mapped_column(Text)


class University(Base):
    __tablename__ = "universities"

    university_id: Mapped[str] = mapped_column(String, primary_key=True)
    university_name: Mapped[str] = mapped_column(String, nullable=False)
    university_type: Mapped[str | None] = mapped_column(String)
    state: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    official_website: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class College(Base):
    __tablename__ = "colleges"

    college_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str | None] = mapped_column(String)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    institution_type: Mapped[str | None] = mapped_column(String)
    management_type: Mapped[str | None] = mapped_column(String)
    state: Mapped[str | None] = mapped_column(String)
    district: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    address: Mapped[str | None] = mapped_column(Text)
    pincode: Mapped[str | None] = mapped_column(String)
    official_website: Mapped[str | None] = mapped_column(String)
    admission_website: Mapped[str | None] = mapped_column(String)
    contact_email: Mapped[str | None] = mapped_column(String)
    contact_phone: Mapped[str | None] = mapped_column(String)
    university_id: Mapped[str | None] = mapped_column(ForeignKey("universities.university_id"))
    affiliated_university_name: Mapped[str | None] = mapped_column(String)
    established_year: Mapped[int | None] = mapped_column(Integer)
    approval_status: Mapped[str | None] = mapped_column(String)
    ugc_status: Mapped[str | None] = mapped_column(String)
    aicte_approval: Mapped[str | None] = mapped_column(String)
    accreditation: Mapped[str | None] = mapped_column(String)
    naac_grade: Mapped[str | None] = mapped_column(String)
    nba_accreditation: Mapped[str | None] = mapped_column(String)
    collegentra_tier: Mapped[str | None] = mapped_column(String)
    tier_score: Mapped[float | None] = mapped_column(Float)
    tier_reason: Mapped[str | None] = mapped_column(Text)
    nirf_category: Mapped[str | None] = mapped_column(String)
    nirf_rank: Mapped[int | None] = mapped_column(Integer)
    nirf_overall_rank: Mapped[int | None] = mapped_column(Integer)
    nirf_year: Mapped[str | None] = mapped_column(String)
    hostel_available: Mapped[str | None] = mapped_column(String)
    internship_exposure: Mapped[str | None] = mapped_column(Text)
    faculty_info: Mapped[str | None] = mapped_column(Text)
    overview: Mapped[str | None] = mapped_column(Text)
    map_location: Mapped[str | None] = mapped_column(String)
    indicative_fee_range: Mapped[str | None] = mapped_column(String)
    departments_summary: Mapped[str | None] = mapped_column(Text)
    entrance_routes_summary: Mapped[str | None] = mapped_column(Text)
    evidence_confidence: Mapped[str | None] = mapped_column(String)
    is_featured: Mapped[int] = mapped_column(Integer, default=0)
    featured_order: Mapped[int | None] = mapped_column(Integer)
    featured_label: Mapped[str | None] = mapped_column(String)
    featured_reason: Mapped[str | None] = mapped_column(Text)
    course_strengths: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")
    last_verified_date: Mapped[str | None] = mapped_column(String)
    extra_metadata_json: Mapped[str | None] = mapped_column(Text)


class Campus(Base):
    __tablename__ = "campuses"

    campus_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    campus_name: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str | None] = mapped_column(String)
    district: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    address: Mapped[str | None] = mapped_column(Text)
    pincode: Mapped[str | None] = mapped_column(String)
    contact: Mapped[str | None] = mapped_column(String)
    map_location: Mapped[str | None] = mapped_column(String)
    is_main_campus: Mapped[int] = mapped_column(Integer, default=1)
    verification_status: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class Department(Base):
    __tablename__ = "departments"

    department_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    campus_id: Mapped[str | None] = mapped_column(ForeignKey("campuses.campus_id"))
    department_name: Mapped[str] = mapped_column(String, nullable=False)
    faculty_count: Mapped[int | None] = mapped_column(Integer)
    programme_count: Mapped[int | None] = mapped_column(Integer)
    labs_summary: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String)


class Facility(Base):
    __tablename__ = "facilities"

    facility_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    facility_name: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str | None] = mapped_column(String)
    availability: Mapped[str | None] = mapped_column(String)
    details: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class Accreditation(Base):
    __tablename__ = "accreditations"

    accreditation_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    body_name: Mapped[str] = mapped_column(String, nullable=False)
    category_or_scope: Mapped[str | None] = mapped_column(String)
    grade_or_status: Mapped[str | None] = mapped_column(String)
    year: Mapped[str | None] = mapped_column(String)
    valid_until: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class EntranceExam(Base):
    __tablename__ = "entrance_exams"

    exam_id: Mapped[str] = mapped_column(String, primary_key=True)
    exam_name: Mapped[str] = mapped_column(String, nullable=False)
    short_name: Mapped[str | None] = mapped_column(String)
    exam_cycle: Mapped[str | None] = mapped_column(String)
    conducting_body: Mapped[str | None] = mapped_column(String)
    level: Mapped[str | None] = mapped_column(String)
    state_or_scope: Mapped[str | None] = mapped_column(String)
    applicable_degrees: Mapped[str | None] = mapped_column(String)
    mode: Mapped[str | None] = mapped_column(String)
    application_start: Mapped[str | None] = mapped_column(String)
    application_end: Mapped[str | None] = mapped_column(String)
    exam_start: Mapped[str | None] = mapped_column(String)
    exam_end: Mapped[str | None] = mapped_column(String)
    application_fee: Mapped[float | None] = mapped_column(Float)
    dates_tentative: Mapped[str | None] = mapped_column(String)
    academic_year: Mapped[str | None] = mapped_column(String)
    official_website: Mapped[str | None] = mapped_column(String)
    overview: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class AdmissionRoute(Base):
    __tablename__ = "admission_routes"

    route_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str | None] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    programme_id: Mapped[str | None] = mapped_column(String)
    programme_scope: Mapped[str | None] = mapped_column(String)
    route_name: Mapped[str] = mapped_column(String, nullable=False)
    route_category: Mapped[str | None] = mapped_column(String)
    exam_id: Mapped[str | None] = mapped_column(ForeignKey("entrance_exams.exam_id"))
    state: Mapped[str | None] = mapped_column(String)
    eligibility: Mapped[str | None] = mapped_column(Text)
    required_subjects: Mapped[str | None] = mapped_column(Text)
    min_marks_percent: Mapped[str | None] = mapped_column(String)
    application_url: Mapped[str | None] = mapped_column(String)
    admission_portal_url: Mapped[str | None] = mapped_column(String)
    prospectus_url: Mapped[str | None] = mapped_column(String)
    academic_year: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)
    official_rule_summary: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class EligibilityRule(Base):
    __tablename__ = "eligibility_rules"

    eligibility_id: Mapped[str] = mapped_column(String, primary_key=True)
    degree_id: Mapped[str | None] = mapped_column(ForeignKey("degrees.degree_id"))
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id"))
    college_id: Mapped[str | None] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    minimum_qualification: Mapped[str | None] = mapped_column(String)
    required_subjects: Mapped[str | None] = mapped_column(String)
    minimum_percentage: Mapped[str | None] = mapped_column(String)
    entrance_requirement: Mapped[str | None] = mapped_column(String)
    age_or_other_notes: Mapped[str | None] = mapped_column(Text)
    academic_year: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class SeatInformation(Base):
    __tablename__ = "seat_information"

    seat_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_course_id: Mapped[str] = mapped_column(
        ForeignKey("college_courses.college_course_id", ondelete="CASCADE")
    )
    category_or_quota: Mapped[str | None] = mapped_column(String)
    seat_count: Mapped[int | None] = mapped_column(Integer)
    academic_year: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class CutoffRecord(Base):
    __tablename__ = "cutoffs"

    cutoff_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str | None] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    programme_id: Mapped[str | None] = mapped_column(ForeignKey("college_courses.college_course_id"))
    exam_id: Mapped[str | None] = mapped_column(ForeignKey("entrance_exams.exam_id"))
    year: Mapped[str | None] = mapped_column(String)
    counselling_round: Mapped[str | None] = mapped_column(String)
    category: Mapped[str | None] = mapped_column(String)
    quota: Mapped[str | None] = mapped_column(String)
    opening_rank: Mapped[int | None] = mapped_column(Integer)
    closing_rank: Mapped[int | None] = mapped_column(Integer)
    rank_type: Mapped[str | None] = mapped_column(String)
    official_source_url: Mapped[str | None] = mapped_column(String)
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))


class FeeRecord(Base):
    __tablename__ = "fee_records"

    fee_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    college_course_id: Mapped[str | None] = mapped_column(
        ForeignKey("college_courses.college_course_id")
    )
    campus_name: Mapped[str | None] = mapped_column(String)
    course_name: Mapped[str | None] = mapped_column(String)
    fee_type: Mapped[str | None] = mapped_column(String)
    fee_category: Mapped[str | None] = mapped_column(String)
    fee_period: Mapped[str | None] = mapped_column(String)
    currency: Mapped[str | None] = mapped_column(String, default="INR")
    tuition_per_semester: Mapped[float | None] = mapped_column(Float)
    tuition_fee_annual: Mapped[float | None] = mapped_column(Float)
    admission_fee: Mapped[float | None] = mapped_column(Float)
    registration_fee: Mapped[float | None] = mapped_column(Float)
    examination_fee: Mapped[float | None] = mapped_column(Float)
    lab_fee: Mapped[float | None] = mapped_column(Float)
    development_fee: Mapped[float | None] = mapped_column(Float)
    hostel_fee: Mapped[float | None] = mapped_column(Float)
    mess_fee: Mapped[float | None] = mapped_column(Float)
    transport_fee: Mapped[float | None] = mapped_column(Float)
    caution_deposit: Mapped[float | None] = mapped_column(Float)
    other_compulsory: Mapped[float | None] = mapped_column(Float)
    other_fees_annual: Mapped[float | None] = mapped_column(Float)
    total_estimated_annual: Mapped[float | None] = mapped_column(Float)
    total_course_cost: Mapped[float | None] = mapped_column(Float)
    scholarship_condition: Mapped[str | None] = mapped_column(Text)
    fee_document_url: Mapped[str | None] = mapped_column(String)
    academic_year: Mapped[str | None] = mapped_column(String)
    last_verified_date: Mapped[str | None] = mapped_column(String)
    fee_notes: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class HostelCost(Base):
    __tablename__ = "hostel_costs"

    hostel_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    campus_id: Mapped[str | None] = mapped_column(ForeignKey("campuses.campus_id"))
    hostel_available: Mapped[str | None] = mapped_column(String)
    gender_scope: Mapped[str | None] = mapped_column(String)
    annual_hostel_fee: Mapped[float | None] = mapped_column(Float)
    mess_fee_annual: Mapped[float | None] = mapped_column(Float)
    caution_deposit: Mapped[float | None] = mapped_column(Float)
    facilities_summary: Mapped[str | None] = mapped_column(Text)
    academic_year: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class Scholarship(Base):
    __tablename__ = "scholarships"

    scholarship_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str | None] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    programme_id: Mapped[str | None] = mapped_column(String)
    programme_scope: Mapped[str | None] = mapped_column(String)
    scholarship_name: Mapped[str] = mapped_column(String, nullable=False)
    provider: Mapped[str | None] = mapped_column(String)
    state: Mapped[str | None] = mapped_column(String)
    eligibility_summary: Mapped[str | None] = mapped_column(Text)
    required_exam: Mapped[str | None] = mapped_column(String)
    rank_or_score_condition: Mapped[str | None] = mapped_column(Text)
    family_income_limit: Mapped[str | None] = mapped_column(String)
    category_requirement: Mapped[str | None] = mapped_column(String)
    benefit_summary: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Float)
    tuition_waiver_percent: Mapped[float | None] = mapped_column(Float)
    renewal_criteria: Mapped[str | None] = mapped_column(Text)
    application_deadline: Mapped[str | None] = mapped_column(String)
    academic_year: Mapped[str | None] = mapped_column(String)
    official_url: Mapped[str | None] = mapped_column(String)
    notification_url: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class PlacementReport(Base):
    __tablename__ = "placement_reports"

    placement_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    campus_id: Mapped[str | None] = mapped_column(ForeignKey("campuses.campus_id"))
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.course_id"))
    branch_id: Mapped[str | None] = mapped_column(ForeignKey("branches.branch_id"))
    scope_level: Mapped[str | None] = mapped_column(String)
    programme_name: Mapped[str | None] = mapped_column(String)
    branch_name: Mapped[str | None] = mapped_column(String)
    graduating_batch: Mapped[str | None] = mapped_column(String)
    reporting_year: Mapped[str | None] = mapped_column(String)
    median_salary: Mapped[float | None] = mapped_column(Float)
    average_salary: Mapped[float | None] = mapped_column(Float)
    highest_salary: Mapped[float | None] = mapped_column(Float)
    placement_percentage: Mapped[float | None] = mapped_column(Float)
    students_eligible: Mapped[int | None] = mapped_column(Integer)
    students_placed: Mapped[int | None] = mapped_column(Integer)
    recruiters_summary: Mapped[str | None] = mapped_column(Text)
    internship_details: Mapped[str | None] = mapped_column(Text)
    report_url: Mapped[str | None] = mapped_column(String)
    nirf_placement_url: Mapped[str | None] = mapped_column(String)
    remarks: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
    verification_status: Mapped[str] = mapped_column(String, default="Awaiting verification")


class PlacementStatistic(Base):
    __tablename__ = "placement_statistics"

    stat_id: Mapped[str] = mapped_column(String, primary_key=True)
    placement_id: Mapped[str] = mapped_column(
        ForeignKey("placement_reports.placement_id", ondelete="CASCADE")
    )
    metric_name: Mapped[str] = mapped_column(String, nullable=False)
    metric_value: Mapped[str | None] = mapped_column(String)
    unit: Mapped[str | None] = mapped_column(String)


class Recruiter(Base):
    __tablename__ = "recruiters"

    recruiter_id: Mapped[str] = mapped_column(String, primary_key=True)
    college_id: Mapped[str | None] = mapped_column(ForeignKey("colleges.college_id", ondelete="CASCADE"))
    company_name: Mapped[str] = mapped_column(String, nullable=False)
    sector: Mapped[str | None] = mapped_column(String)
    reporting_year: Mapped[str | None] = mapped_column(String)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.source_id"))
