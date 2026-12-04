-- COLLEGENTRA Normalized Relational Schema (SQLite 3)
PRAGMA foreign_keys = ON;

-- 1. Reference & Geographic
CREATE TABLE IF NOT EXISTS states_uts (
    state_id TEXT PRIMARY KEY,
    state_name TEXT NOT NULL UNIQUE,
    state_code TEXT,
    region TEXT,
    type TEXT, -- State / Union Territory
    counselling_body TEXT,
    official_portal TEXT
);

-- 2. Evidence & Sources
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    source_title TEXT NOT NULL,
    source_url TEXT,
    publisher TEXT,
    reporting_year TEXT,
    collected_date TEXT,
    source_type TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS data_updates (
    update_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    source_file TEXT,
    status TEXT NOT NULL, -- success / dry_run / failed / rolled_back
    records_inserted INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    records_skipped INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    report_path TEXT,
    summary TEXT
);

CREATE TABLE IF NOT EXISTS verification_records (
    verification_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    verification_status TEXT NOT NULL, -- Verified / Partially verified / Not verified / Not published / Awaiting update
    verified_by TEXT,
    verified_date TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    notes TEXT
);

-- 3. Education & Degrees
CREATE TABLE IF NOT EXISTS degree_types (
    degree_type_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    level TEXT, -- Undergraduate / Diploma / Dual
    description TEXT
);

CREATE TABLE IF NOT EXISTS degrees (
    degree_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    degree_type_id TEXT REFERENCES degree_types(degree_type_id) ON DELETE SET NULL,
    category TEXT,
    typical_duration TEXT,
    duration_varies_note TEXT,
    simple_explanation TEXT,
    what_it_teaches TEXT,
    eligibility_summary TEXT,
    entrance_exams_summary TEXT,
    subjects_summary TEXT,
    practical_learning TEXT,
    career_possibilities TEXT,
    higher_education_options TEXT,
    advantages TEXT,
    limitations TEXT,
    example_roles TEXT,
    sort_order INTEGER DEFAULT 100
);

-- 4. Course Families, Courses, Relationships, Branches, Subjects & Curricula
CREATE TABLE IF NOT EXISTS course_families (
    family_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    tagline TEXT,
    concept_hook TEXT,
    illustration_key TEXT,
    cluster_tree_json TEXT,
    learning_sequence_json TEXT,
    sort_order INTEGER DEFAULT 100
);

CREATE TABLE IF NOT EXISTS courses (
    course_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    course_name TEXT NOT NULL,
    short_name TEXT,
    degree_id TEXT REFERENCES degrees(degree_id) ON DELETE SET NULL,
    degree_label TEXT,
    family_id TEXT REFERENCES course_families(family_id) ON DELETE SET NULL,
    sub_cluster TEXT,
    category TEXT,
    concept_hook TEXT,
    simple_explanation TEXT,
    real_world_example TEXT,
    what_students_learn TEXT,
    core_subjects TEXT,
    practical_labs TEXT,
    sample_projects TEXT,
    tools_and_languages TEXT,
    equipment_and_software TEXT,
    math_physics_requirement TEXT,
    difficulty_and_challenges TEXT,
    skills_developed TEXT,
    possible_roles TEXT,
    daily_responsibilities TEXT,
    higher_education TEXT,
    advantages TEXT,
    limitations TEXT,
    who_might_enjoy TEXT,
    world_diagram_json TEXT,
    learning_sequence_json TEXT,
    roadmap_json TEXT, -- Illustrative 4-year learning roadmap (clearly separated from official curriculum)
    related_slugs TEXT,
    is_featured INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS course_relationships (
    rel_id TEXT PRIMARY KEY,
    source_course_id TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    target_course_id TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    relationship_type TEXT NOT NULL, -- Closely related / Shared foundation / Specialization of / Interdisciplinary with / Alternative study pathway
    explanation TEXT
);

CREATE TABLE IF NOT EXISTS course_eligibility (
    course_elig_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    degree_name TEXT,
    stream_requirement TEXT,
    entrance_note TEXT,
    varies_note TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS branches (
    branch_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    branch_name TEXT NOT NULL,
    branch_code TEXT,
    description TEXT
);

CREATE TABLE IF NOT EXISTS specializations (
    specialization_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    branch_id TEXT REFERENCES branches(branch_id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS subjects (
    subject_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    subject_name TEXT NOT NULL,
    subject_code TEXT,
    semester INTEGER,
    subject_type TEXT, -- Core / Lab / Elective / Foundation
    simple_summary TEXT,
    is_official_curriculum INTEGER DEFAULT 0,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS curricula (
    curriculum_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    university_or_body TEXT,
    academic_year TEXT,
    semester_summary TEXT,
    is_official INTEGER DEFAULT 0,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

-- 5. Visual Learning Modules, Lessons & Projects
CREATE TABLE IF NOT EXISTS learning_modules (
    module_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    slug TEXT NOT NULL,
    summary TEXT,
    order_index INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS lessons (
    lesson_id TEXT PRIMARY KEY,
    module_id TEXT REFERENCES learning_modules(module_id) ON DELETE CASCADE,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    topic_key TEXT,
    simple_explanation TEXT,
    visual_diagram_type TEXT, -- flowchart / layers / circuit / network / pipeline
    visual_nodes_json TEXT,
    real_life_application TEXT,
    practical_example TEXT,
    activity_question TEXT,
    activity_options_json TEXT,
    activity_answer TEXT,
    activity_explanation TEXT,
    related_career_slug TEXT,
    order_index INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    difficulty TEXT,
    description TEXT,
    tools_used TEXT
);

CREATE TABLE IF NOT EXISTS learning_resources (
    resource_id TEXT PRIMARY KEY,
    course_id TEXT REFERENCES courses(course_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    resource_type TEXT,
    url TEXT,
    notes TEXT
);

-- 6. Careers
CREATE TABLE IF NOT EXISTS careers (
    career_id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    category TEXT,
    tagline TEXT,
    what_they_do TEXT,
    daily_responsibilities TEXT,
    tools_and_tech TEXT,
    technical_skills TEXT,
    professional_skills TEXT,
    learning_pathways TEXT,
    industries TEXT,
    higher_studies TEXT,
    salary_note TEXT,
    is_featured INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS career_skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id TEXT NOT NULL REFERENCES careers(career_id) ON DELETE CASCADE,
    skill_name TEXT NOT NULL,
    skill_type TEXT -- technical / professional
);

CREATE TABLE IF NOT EXISTS career_degrees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    career_id TEXT NOT NULL REFERENCES careers(career_id) ON DELETE CASCADE,
    degree_id TEXT REFERENCES degrees(degree_id) ON DELETE CASCADE,
    degree_name TEXT NOT NULL,
    pathway_note TEXT
);

CREATE TABLE IF NOT EXISTS course_careers (
    course_career_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    career_id TEXT NOT NULL REFERENCES careers(career_id) ON DELETE CASCADE,
    relevance_note TEXT
);

CREATE TABLE IF NOT EXISTS salary_records (
    salary_id TEXT PRIMARY KEY,
    career_id TEXT NOT NULL REFERENCES careers(career_id) ON DELETE CASCADE,
    experience_level TEXT,
    salary_range_inr TEXT,
    reporting_year TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Not verified'
);

-- 7. Universities & Colleges (Populated strictly from verified Excel workbook)
CREATE TABLE IF NOT EXISTS universities (
    university_id TEXT PRIMARY KEY,
    university_name TEXT NOT NULL,
    university_type TEXT, -- State / Central / Private / Deemed / Autonomous
    state TEXT,
    city TEXT,
    official_website TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS colleges (
    college_id TEXT PRIMARY KEY,
    college_name TEXT NOT NULL,
    short_name TEXT,
    slug TEXT NOT NULL UNIQUE,
    institution_type TEXT, -- Affiliated / Autonomous / Private University / Deemed University / State Government / Central Government / Specialist / IIT / NIT / IIIT
    management_type TEXT, -- Government / Private / Aided / Public-Private / Deemed-to-be University
    state TEXT,
    district TEXT,
    city TEXT,
    address TEXT,
    pincode TEXT,
    official_website TEXT,
    admission_website TEXT,
    contact_email TEXT,
    contact_phone TEXT,
    university_id TEXT REFERENCES universities(university_id) ON DELETE SET NULL,
    affiliated_university_name TEXT,
    established_year INTEGER,
    approval_status TEXT,
    ugc_status TEXT,
    aicte_approval TEXT,
    accreditation TEXT,
    naac_grade TEXT,
    nba_accreditation TEXT,
    collegentra_tier TEXT,
    tier_score REAL,
    tier_reason TEXT,
    nirf_category TEXT,
    nirf_rank INTEGER,
    nirf_overall_rank INTEGER,
    nirf_year TEXT,
    hostel_available TEXT, -- Yes / No / Not published
    internship_exposure TEXT,
    faculty_info TEXT,
    overview TEXT,
    map_location TEXT,
    indicative_fee_range TEXT,
    departments_summary TEXT,
    entrance_routes_summary TEXT,
    evidence_confidence TEXT,
    is_featured INTEGER DEFAULT 0,
    featured_order INTEGER,
    featured_label TEXT,
    featured_reason TEXT,
    course_strengths TEXT,
    image_url TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification',
    last_verified_date TEXT,
    extra_metadata_json TEXT
);

CREATE TABLE IF NOT EXISTS campuses (
    campus_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    campus_name TEXT NOT NULL,
    state TEXT,
    district TEXT,
    city TEXT,
    address TEXT,
    pincode TEXT,
    contact TEXT,
    map_location TEXT,
    is_main_campus INTEGER DEFAULT 1,
    verification_status TEXT DEFAULT 'Awaiting verification',
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS departments (
    department_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    campus_id TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL,
    department_name TEXT NOT NULL,
    faculty_count INTEGER,
    programme_count INTEGER,
    labs_summary TEXT,
    description TEXT,
    source_url TEXT
);

CREATE TABLE IF NOT EXISTS facilities (
    facility_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    facility_name TEXT NOT NULL,
    category TEXT,
    availability TEXT,
    details TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS accreditations (
    accreditation_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    body_name TEXT NOT NULL, -- NAAC / NBA / AICTE / UGC / COA / NIRF
    category_or_scope TEXT,
    grade_or_status TEXT,
    year TEXT,
    valid_until TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

-- 8. Admissions, Entrance Exams & Eligibility
CREATE TABLE IF NOT EXISTS entrance_exams (
    exam_id TEXT PRIMARY KEY,
    exam_name TEXT NOT NULL,
    short_name TEXT,
    exam_cycle TEXT,
    conducting_body TEXT,
    level TEXT, -- National / State / University
    state_or_scope TEXT,
    applicable_degrees TEXT,
    mode TEXT,
    application_start TEXT,
    application_end TEXT,
    exam_start TEXT,
    exam_end TEXT,
    application_fee REAL,
    dates_tentative TEXT,
    academic_year TEXT,
    official_website TEXT,
    overview TEXT,
    verification_status TEXT DEFAULT 'Awaiting verification',
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS admission_routes (
    route_id TEXT PRIMARY KEY,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE CASCADE,
    programme_id TEXT,
    programme_scope TEXT,
    route_name TEXT NOT NULL,
    route_category TEXT, -- Government Counselling / University Entrance / Institutional Route / Direct Merit
    exam_id TEXT REFERENCES entrance_exams(exam_id) ON DELETE SET NULL,
    state TEXT,
    eligibility TEXT,
    required_subjects TEXT,
    min_marks_percent TEXT,
    application_url TEXT,
    admission_portal_url TEXT,
    prospectus_url TEXT,
    academic_year TEXT,
    description TEXT,
    official_rule_summary TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS eligibility_rules (
    eligibility_id TEXT PRIMARY KEY,
    degree_id TEXT REFERENCES degrees(degree_id) ON DELETE SET NULL,
    course_id TEXT REFERENCES courses(course_id) ON DELETE SET NULL,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE CASCADE,
    minimum_qualification TEXT,
    required_subjects TEXT,
    minimum_percentage TEXT,
    entrance_requirement TEXT,
    age_or_other_notes TEXT,
    academic_year TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS college_courses (
    college_course_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    campus_id TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL,
    course_id TEXT REFERENCES courses(course_id) ON DELETE SET NULL,
    branch_id TEXT REFERENCES branches(branch_id) ON DELETE SET NULL,
    degree TEXT,
    course_name TEXT NOT NULL,
    department_name TEXT,
    campus_name TEXT,
    branch_name TEXT,
    specialization TEXT,
    category_id TEXT,
    duration TEXT,
    fee_group TEXT,
    remarks TEXT,
    eligibility TEXT,
    subject_requirements TEXT,
    min_marks TEXT,
    offered_currently TEXT,
    entrance_exam TEXT,
    admission_route TEXT,
    annual_intake INTEGER,
    tuition_fee REAL,
    academic_year TEXT,
    source_url TEXT,
    last_verified_date TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS seat_information (
    seat_id TEXT PRIMARY KEY,
    college_course_id TEXT NOT NULL REFERENCES college_courses(college_course_id) ON DELETE CASCADE,
    category_or_quota TEXT,
    seat_count INTEGER,
    academic_year TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS cutoffs (
    cutoff_id TEXT PRIMARY KEY,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE CASCADE,
    programme_id TEXT REFERENCES college_courses(college_course_id) ON DELETE SET NULL,
    exam_id TEXT REFERENCES entrance_exams(exam_id) ON DELETE SET NULL,
    year TEXT,
    counselling_round TEXT,
    category TEXT,
    quota TEXT,
    opening_rank INTEGER,
    closing_rank INTEGER,
    rank_type TEXT,
    official_source_url TEXT,
    verification_status TEXT DEFAULT 'Awaiting verification',
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

-- 9. Finance & Hostel
CREATE TABLE IF NOT EXISTS fee_records (
    fee_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    college_course_id TEXT REFERENCES college_courses(college_course_id) ON DELETE SET NULL,
    campus_name TEXT,
    course_name TEXT,
    fee_type TEXT,
    fee_category TEXT,
    fee_period TEXT,
    currency TEXT DEFAULT 'INR',
    tuition_per_semester REAL,
    tuition_fee_annual REAL,
    admission_fee REAL,
    registration_fee REAL,
    examination_fee REAL,
    lab_fee REAL,
    development_fee REAL,
    hostel_fee REAL,
    mess_fee REAL,
    transport_fee REAL,
    caution_deposit REAL,
    other_compulsory REAL,
    other_fees_annual REAL,
    total_estimated_annual REAL,
    total_course_cost REAL,
    scholarship_condition TEXT,
    fee_document_url TEXT,
    academic_year TEXT,
    last_verified_date TEXT,
    fee_notes TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS hostel_costs (
    hostel_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    campus_id TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL,
    hostel_available TEXT, -- Yes / No / Not published
    gender_scope TEXT,
    annual_hostel_fee REAL,
    mess_fee_annual REAL,
    caution_deposit REAL,
    facilities_summary TEXT,
    academic_year TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS scholarships (
    scholarship_id TEXT PRIMARY KEY,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE CASCADE,
    programme_id TEXT,
    programme_scope TEXT,
    scholarship_name TEXT NOT NULL,
    provider TEXT, -- Central Government / State Government / Institution / Merit / Private Trust
    state TEXT,
    eligibility_summary TEXT,
    required_exam TEXT,
    rank_or_score_condition TEXT,
    family_income_limit TEXT,
    category_requirement TEXT,
    benefit_summary TEXT,
    amount REAL,
    tuition_waiver_percent REAL,
    renewal_criteria TEXT,
    application_deadline TEXT,
    academic_year TEXT,
    official_url TEXT,
    notification_url TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

-- 10. Placements (Strict distinction of median/average/highest & batch/reporting year)
CREATE TABLE IF NOT EXISTS placement_reports (
    placement_id TEXT PRIMARY KEY,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    campus_id TEXT REFERENCES campuses(campus_id) ON DELETE SET NULL,
    course_id TEXT REFERENCES courses(course_id) ON DELETE SET NULL,
    branch_id TEXT REFERENCES branches(branch_id) ON DELETE SET NULL,
    scope_level TEXT,
    programme_name TEXT,
    branch_name TEXT,
    graduating_batch TEXT,
    reporting_year TEXT,
    median_salary REAL,
    average_salary REAL,
    highest_salary REAL,
    placement_percentage REAL,
    students_eligible INTEGER,
    students_placed INTEGER,
    recruiters_summary TEXT,
    internship_details TEXT,
    report_url TEXT,
    nirf_placement_url TEXT,
    remarks TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    verification_status TEXT DEFAULT 'Awaiting verification'
);

CREATE TABLE IF NOT EXISTS placement_statistics (
    stat_id TEXT PRIMARY KEY,
    placement_id TEXT NOT NULL REFERENCES placement_reports(placement_id) ON DELETE CASCADE,
    metric_name TEXT NOT NULL,
    metric_value TEXT,
    unit TEXT
);

CREATE TABLE IF NOT EXISTS recruiters (
    recruiter_id TEXT PRIMARY KEY,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE CASCADE,
    company_name TEXT NOT NULL,
    sector TEXT,
    reporting_year TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL
);

-- 11. Students & Personal Journey (Protected from Excel Sync)
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone_number TEXT,
    role TEXT DEFAULT 'student', -- student / parent / admin
    email_verified INTEGER NOT NULL DEFAULT 0,
    account_status TEXT NOT NULL DEFAULT 'active', -- active / suspended / deleted
    session_version INTEGER NOT NULL DEFAULT 1,
    accepted_terms_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS student_profiles (
    profile_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    education_stage TEXT,
    stream TEXT,
    class_12_year TEXT,
    preferred_degree TEXT,
    preferred_course TEXT,
    preferred_study_area TEXT,
    preferred_state TEXT,
    preferred_city TEXT,
    budget_max_annual REAL,
    college_preference TEXT,
    hostel_preference TEXT,
    entrance_situation TEXT,
    priority_focus TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    course_id TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    notes TEXT,
    saved_at TEXT NOT NULL,
    UNIQUE(user_id, course_id)
);

CREATE TABLE IF NOT EXISTS saved_careers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    career_id TEXT NOT NULL REFERENCES careers(career_id) ON DELETE CASCADE,
    notes TEXT,
    saved_at TEXT NOT NULL,
    UNIQUE(user_id, career_id)
);

CREATE TABLE IF NOT EXISTS saved_colleges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    notes TEXT,
    saved_at TEXT NOT NULL,
    UNIQUE(user_id, college_id)
);

CREATE TABLE IF NOT EXISTS application_tracker (
    application_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    college_id TEXT REFERENCES colleges(college_id) ON DELETE SET NULL,
    college_name_custom TEXT,
    course_name TEXT,
    admission_route TEXT,
    status TEXT NOT NULL DEFAULT 'Researching', -- Researching / Shortlisted / Applied / Counselling / Decision Pending / Closed
    deadline_date TEXT,
    notes TEXT,
    updated_at TEXT NOT NULL
);

-- 12. Decision Studio & Comparisons
CREATE TABLE IF NOT EXISTS comparison_sessions (
    comparison_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    weights_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS comparison_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    comparison_id INTEGER NOT NULL REFERENCES comparison_sessions(comparison_id) ON DELETE CASCADE,
    college_id TEXT NOT NULL REFERENCES colleges(college_id) ON DELETE CASCADE,
    position INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS student_preferences (
    pref_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    weight_placements INTEGER DEFAULT 25,
    weight_fees INTEGER DEFAULT 25,
    weight_academics INTEGER DEFAULT 20,
    weight_location INTEGER DEFAULT 15,
    weight_facilities INTEGER DEFAULT 15,
    updated_at TEXT
);

-- 13. AI Guide & Knowledge
CREATE TABLE IF NOT EXISTS conversation_sessions (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER REFERENCES users(user_id) ON DELETE CASCADE,
    context_page TEXT,
    context_state_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES conversation_sessions(session_id) ON DELETE CASCADE,
    sender TEXT NOT NULL, -- user / assistant
    content TEXT NOT NULL,
    citations_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_documents (
    doc_id TEXT PRIMARY KEY,
    layer TEXT NOT NULL, -- education / college / admissions
    title TEXT NOT NULL,
    slug TEXT,
    content TEXT NOT NULL,
    source_ref TEXT
);

-- Indexes for fast search and filtering
CREATE INDEX IF NOT EXISTS idx_colleges_state ON colleges(state);
CREATE INDEX IF NOT EXISTS idx_colleges_city ON colleges(city);
CREATE INDEX IF NOT EXISTS idx_colleges_type ON colleges(institution_type);
CREATE INDEX IF NOT EXISTS idx_colleges_mgmt ON colleges(management_type);
CREATE INDEX IF NOT EXISTS idx_colleges_verif ON colleges(verification_status);
CREATE INDEX IF NOT EXISTS idx_courses_category ON courses(category);
CREATE INDEX IF NOT EXISTS idx_cc_college ON college_courses(college_id);
CREATE INDEX IF NOT EXISTS idx_cc_course ON college_courses(course_id);
CREATE INDEX IF NOT EXISTS idx_cc_fee ON college_courses(tuition_fee);
CREATE INDEX IF NOT EXISTS idx_placements_college ON placement_reports(college_id);
CREATE INDEX IF NOT EXISTS idx_fees_college ON fee_records(college_id);
CREATE INDEX IF NOT EXISTS idx_saved_colleges_user ON saved_colleges(user_id);

-- Full-text search virtual tables
CREATE VIRTUAL TABLE IF NOT EXISTS colleges_fts USING fts5(
    college_id UNINDEXED,
    college_name,
    state,
    district,
    city,
    institution_type,
    affiliated_university_name,
    accreditation
);

CREATE VIRTUAL TABLE IF NOT EXISTS courses_fts USING fts5(
    course_id UNINDEXED,
    course_name,
    short_name,
    category,
    simple_explanation,
    core_subjects,
    tools_and_languages
);

CREATE VIRTUAL TABLE IF NOT EXISTS careers_fts USING fts5(
    career_id UNINDEXED,
    title,
    category,
    what_they_do,
    tools_and_tech,
    industries
);

CREATE VIRTUAL TABLE IF NOT EXISTS guide_kb_fts USING fts5(
    faq_id UNINDEXED,
    category,
    title,
    keywords,
    body
);

-- 14. Global Student & Parent Support, Feedback, Reviews, Suggestions & Updates
CREATE TABLE IF NOT EXISTS support_requests (
    request_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    name TEXT,
    email TEXT,
    visitor_role TEXT NOT NULL DEFAULT 'Student',
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    page_url TEXT,
    page_title TEXT,
    status TEXT NOT NULL DEFAULT 'New',
    admin_notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_submissions (
    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    visitor_role TEXT NOT NULL DEFAULT 'Student',
    is_anonymous INTEGER NOT NULL DEFAULT 1,
    display_name TEXT,
    rating INTEGER,
    liked_text TEXT,
    confused_text TEXT,
    improved_text TEXT,
    feature_request_text TEXT,
    mobile_easy TEXT,
    page_context TEXT,
    status TEXT NOT NULL DEFAULT 'New',
    admin_notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS public_reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    display_name TEXT NOT NULL,
    is_anonymous INTEGER NOT NULL DEFAULT 0,
    visitor_role TEXT NOT NULL DEFAULT 'Student',
    email_private TEXT,
    rating INTEGER NOT NULL,
    experience_text TEXT NOT NULL,
    what_was_useful TEXT,
    what_could_improve TEXT,
    moderation_status TEXT NOT NULL DEFAULT 'pending', -- pending / approved / rejected / removed
    reviewed_by_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feature_suggestions (
    suggestion_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    submitter_name TEXT,
    submitter_email TEXT,
    visitor_role TEXT NOT NULL DEFAULT 'Student',
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    details TEXT NOT NULL,
    page_context TEXT,
    status TEXT NOT NULL DEFAULT 'Received', -- Received / Under Review / Planned / In Progress / Completed / Not Planned
    admin_notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_announcements (
    announcement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    optional_link TEXT,
    publication_status TEXT NOT NULL DEFAULT 'draft', -- draft / published / archived
    published_date TEXT,
    created_by_user_id INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_support_requests_status ON support_requests(status);
CREATE INDEX IF NOT EXISTS idx_reviews_moderation ON public_reviews(moderation_status);
CREATE INDEX IF NOT EXISTS idx_announcements_status ON platform_announcements(publication_status, published_date);
