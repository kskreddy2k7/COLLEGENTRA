"""Adapter that normalizes curated 2026-27 India Directory & MASTER_DATA_ENTRY sheets into COLLEGENTRA tables."""
from __future__ import annotations

import hashlib
import re
from typing import Any

import pandas as pd

# Canonical college alias map: normalized directory name -> existing DB college_id
CANONICAL_COLLEGE_ALIASES: dict[str, str] = {
    "bits pilani": "INST-0006",
    "vit vellore": "INST-0001",
    "vit chennai": "INST-0001",  # Linked as second campus under INST-0001
    "srmist kattankulathur": "INST-0002",
    "amrita vishwa vidyapeetham coimbatore": "INST-0003",
    "lpu": "INST-0004",
    "manipal institute of technology": "INST-0005",
    "chandigarh university": "INST-0007",
    "thapar institute": "INST-0008",
    "kiit": "INST-0009",
    "upes": "INST-0010",
    "shiv nadar university": "INST-0011",
    "graphic era university": "INST-0016",
    "sastra deemed university": "INST-0017",
    "kl university": "INST-0018",
}

MULTI_CAMPUS_HOST_NAMES = {"vit chennai"}

SHORT_NAME_MAP: dict[str, str] = {
    "Amrita Vishwa Vidyapeetham – Coimbatore": "Amrita",
    "Amrita Vishwa Vidyapeetham - Coimbatore": "Amrita",
    "Anil Neerukonda Institute of Technology": "ANITS",
    "Aditya University / Aditya Engineering colleges": "Aditya University",
    "BMS College of Engineering": "BMSCE",
    "Gayatri Vidya Parishad College of Engineering": "GVPCE",
    "GL Bajaj Institute of Technology & Management": "GL Bajaj",
    "Heritage Institute of Technology": "HITK",
    "Jaypee Institute of Information Technology": "JIIT Noida",
    "KIET Group of Institutions": "KIET Ghaziabad",
    "Kalinga Institute of Industrial Technology": "KIIT",
    "Manipal Institute of Technology": "MIT Manipal",
    "PSG College of Technology": "PSG Tech",
    "RV College of Engineering": "RVCE",
    "RVR & JC College of Engineering": "RVR & JC",
    "Rajagiri School of Engineering & Technology": "RSET Kochi",
    "Ramaiah Institute of Technology": "MSRIT",
    "SRKR Engineering College": "SRKR",
    "SRMIST Kattankulathur": "SRMIST",
    "SSN College of Engineering": "SSN",
    "Sikkim Manipal Institute of Technology": "SMIT",
    "Vasavi College of Engineering": "Vasavi",
    "Vignan's Foundation": "VFSTR",
}

BRANCH_EXPANSIONS: dict[str, str] = {
    "cse": "Computer Science & Engineering",
    "cs": "Computer Science",
    "it": "Information Technology",
    "ece": "Electronics & Communication Engineering",
    "eee": "Electrical & Electronics Engineering",
    "ise": "Information Science & Engineering",
    "ict": "Information & Communication Technology",
    "ai/ml": "Artificial Intelligence & Machine Learning",
    "ai & ml": "Artificial Intelligence & Machine Learning",
    "ai/ds": "Artificial Intelligence & Data Science",
    "ai & ds": "Artificial Intelligence & Data Science",
    "ai": "Artificial Intelligence",
    "data": "Data Science",
    "cyber": "Cyber Security",
}

DEPARTMENT_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("Computing", "FAM-COMP", ("cse", "computer", "software", "it", "information", "ai", "ml", "data", "cyber", "cloud", "bca", "ict", "computing")),
    ("Electronics", "FAM-ELEC", ("ece", "eee", "vlsi", "semiconductor", "microelectronics", "embedded", "electronics", "electrical", "instrumentation", "biomedical")),
    ("Machines & Robotics", "FAM-MECH", ("mechanical", "mechatronics", "robotics", "automation", "aerospace", "aeronautical", "production", "automobile", "manufacturing")),
    ("Infrastructure", "FAM-CIVIL", ("civil", "construction", "structural", "environmental engineering", "water")),
    ("Materials & Process", "FAM-CHEM", ("chemical", "petroleum", "metallurgy", "materials", "biotechnology", "biotech", "textile", "food technology", "pharmacy", "pharm")),
    ("Design & Built Space", "FAM-DES", ("b.des", "b.arch", "architecture", "design", "ux", "fashion", "planning")),
    ("Business & Finance", "FAM-BIZ", ("bba", "b.com", "bms", "management", "finance", "commerce", "economics", "business")),
    ("Agriculture & Earth", "FAM-AGRI", ("agriculture", "horticulture", "forestry", "agribusiness", "earth", "geology")),
    ("Pure Science", "FAM-SCI", ("b.sc", "m.sc", "physics", "chemistry", "mathematics", "statistics", "biology")),
    ("Law, Media & Society", "FAM-HUM", ("law", "llb", "media", "journalism", "arts", "humanities", "liberal", "education", "ba")),
]

COURSE_KEYWORD_LINKS: list[tuple[tuple[str, ...], str]] = [
    (("artificial intelligence", "ai/ml", "ai & ml", "machine learning"), "CRS-AIML"),
    (("ai & ds", "ai/ds", "data science", "data analytics"), "CRS-AIDS"),
    (("computer engineering",), "CRS-CE"),
    (("computer science", "cse", "ict", "computing"), "CRS-CSE"),
    (("information technology", "ise"), "CRS-IT"),
    (("cyber",), "CRS-CYBER"),
    (("bca", "computer applications"), "CRS-BCA"),
    (("microelectronics",), "CRS-MICRO"),
    (("vlsi",), "CRS-VLSI"),
    (("electronics & communication", "ece"), "CRS-ECE"),
    (("instrumentation",), "CRS-ICE"),
    (("electrical", "eee"), "CRS-EEE"),
    (("biomedical",), "CRS-BIOMED"),
    (("mechatronics",), "CRS-MECHATRONICS"),
    (("robotics",), "CRS-ROBOTICS"),
    (("aerospace", "aeronautical"), "CRS-AERO"),
    (("manufacturing",), "CRS-MFG"),
    (("production",), "CRS-PROD"),
    (("mechanical",), "CRS-MECH"),
    (("civil",), "CRS-CIVIL"),
    (("petroleum",), "CRS-PETRO"),
    (("textile",), "CRS-TEXTILE"),
    (("chemical",), "CRS-CHEM"),
    (("biotech", "biotechnology"), "CRS-BIOTECH"),
    (("food technology",), "CRS-FOOD"),
    (("agriculture",), "CRS-AGRI"),
    (("b.arch", "architecture"), "CRS-BARCH"),
    (("b.des", "design"), "CRS-BDES"),
    (("economics",), "CRS-ECON"),
    (("bba", "management", "bms"), "CRS-BBA"),
    (("b.com", "commerce", "finance"), "CRS-BCOM"),
    (("law", "llb"), "CRS-LAW"),
    (("media", "journalism"), "CRS-MEDIA"),
    (("physics",), "CRS-BSCPHY"),
    (("chemistry",), "CRS-BSCCHEM"),
    (("mathematics",), "CRS-BSCMATH"),
    (("b.sc",), "CRS-BSCCS"),
]

DEEMED_OR_PRIVATE_TYPES: dict[str, tuple[str, str]] = {
    "BITS Pilani": ("Deemed University", "Deemed-to-be University"),
    "VIT Vellore": ("Deemed University", "Deemed-to-be University"),
    "VIT-AP": ("Private University", "Private University"),
    "VIT Bhopal": ("Private University", "Private University"),
    "SRMIST Kattankulathur": ("Deemed University", "Deemed-to-be University"),
    "SRM University-AP": ("Private University", "Private University"),
    "Amrita Vishwa Vidyapeetham – Coimbatore": ("Deemed University", "Deemed-to-be University"),
    "Thapar Institute": ("Deemed University", "Deemed-to-be University"),
    "KIIT": ("Deemed University", "Deemed-to-be University"),
    "SOA – ITER": ("Deemed University", "Deemed-to-be University"),
    "Manipal Institute of Technology": ("Deemed University", "Deemed-to-be University"),
    "PES University": ("Private University", "Private University"),
    "RV College of Engineering": ("Autonomous", "Private Aided / Unaided"),
    "BMS College of Engineering": ("Autonomous", "Private Aided / Unaided"),
    "Ramaiah Institute of Technology": ("Autonomous", "Private"),
    "SASTRA Deemed University": ("Deemed University", "Deemed-to-be University"),
    "PSG College of Technology": ("Autonomous", "Private Aided / Unaided"),
    "SSN College of Engineering": ("Autonomous", "Private"),
    "KL University": ("Deemed University", "Deemed-to-be University"),
    "GITAM": ("Deemed University", "Deemed-to-be University"),
    "Vignan's Foundation": ("Deemed University", "Deemed-to-be University"),
    "DA-IICT": ("Private University", "Private University"),
    "Parul University": ("Private University", "Private University"),
    "Charusat": ("Private University", "Private University"),
    "Shoolini University": ("Private University", "Private University"),
    "Galgotias University": ("Private University", "Private University"),
    "JECRC University": ("Private University", "Private University"),
    "MIT-WPU": ("Private University", "Private University"),
    "Bennett University": ("Private University", "Private University"),
    "PDEU": ("Private University", "Private University"),
    "Nirma University": ("Private University", "Private University"),
    "Shiv Nadar University": ("Private University", "Private University"),
    "Jaypee Institute of Information Technology": ("Deemed University", "Deemed-to-be University"),
    "Sikkim Manipal Institute of Technology": ("Private University", "Private University"),
}


def _slug_id(prefix: str, text: str) -> str:
    raw = (text or "").strip().upper()
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8].upper()
    cleaned = re.sub(r"[^A-Z0-9]+", "-", raw).strip("-")
    head = cleaned[:28].rstrip("-") if cleaned else "ITEM"
    return f"{prefix}-{head}-{digest}"


def _norm_key(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _clean_cell(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null", "n/a", "-", "—"}:
        return None
    return s


def is_directory_workbook(raw_frames: dict[str, pd.DataFrame]) -> bool:
    """Return True when the incoming workbook uses the 2026-27 Directory / MASTER_DATA_ENTRY layout."""
    upper_keys = {str(k).strip().upper() for k in raw_frames.keys()}
    return bool(upper_keys & {"COLLEGE_DIRECTORY", "VERIFIED_FEE_EXAMPLES", "MASTER_DATA_ENTRY"})


def _get_frame(raw_frames: dict[str, pd.DataFrame], target_name: str) -> pd.DataFrame | None:
    target = target_name.strip().upper()
    for name, df in raw_frames.items():
        if str(name).strip().upper() == target:
            return df
    return None


def _split_district_state(raw_val: str | None) -> tuple[str | None, str | None]:
    if not raw_val:
        return None, None
    parts = [p.strip() for p in str(raw_val).split(",") if p.strip()]
    if len(parts) >= 2:
        district = re.sub(r"\s+district$", "", parts[0], flags=re.IGNORECASE).strip()
        state = parts[-1].strip()
        return district or None, state or None
    return None, parts[0] if parts else None


def _map_department_and_family(text: str) -> tuple[str, str]:
    low = text.lower()
    for dept_name, fam_id, keywords in DEPARTMENT_RULES:
        if any(re.search(rf"\b{re.escape(kw)}\b", low) if len(kw) <= 3 else (kw in low) for kw in keywords):
            return dept_name, fam_id
    return "Engineering & Applied Sciences", "FAM-COMP"


def _match_course_id(course_text: str) -> str | None:
    low = course_text.lower()
    for keywords, cid in COURSE_KEYWORD_LINKS:
        if any(re.search(rf"\b{re.escape(kw)}\b", low) if len(kw) <= 3 else (kw in low) for kw in keywords):
            return cid
    return None


def _parse_courses_and_departments(
    raw_text: str | None,
    college_id: str,
    campus_id: str,
    campus_name: str,
    entrance_route: str | None,
    source_id: str | None,
    source_url: str | None,
    academic_year: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Extract normalized Department and College_Course rows from directory summary text."""
    if not raw_text:
        return [], [], ""

    clauses = [c.strip() for c in str(raw_text).split(";") if c.strip()]
    departments_seen: dict[str, dict[str, Any]] = {}
    course_rows: list[dict[str, Any]] = []
    seen_course_keys: set[str] = set()

    degree_pattern = re.compile(
        r"^((?:B\.E\.\/B\.Tech|B\.Tech|B\.E\.|M\.Sc|B\.Sc|B\.Des|B\.Arch|BBA|B\.Com|BCA|BMS)(?:\s+(?:programmes?|options?))?)\s*:?\s*(.*)$",
        flags=re.IGNORECASE,
    )

    for clause in clauses:
        # Skip meta phrases that only say "other campus-listed programmes"
        clean_clause = re.sub(r"\(.*?\)", "", clause).strip()
        m = degree_pattern.match(clean_clause)
        degree_label = "UG Programme"
        items_text = clean_clause
        if m:
            raw_deg = m.group(1).strip()
            candidate_tail = (m.group(2) or "").strip()
            # Guard when multiple standalone degrees sit comma-separated (e.g. "B.Sc, BBA, B.Com")
            if candidate_tail.startswith(","):
                degree_label = "UG Programme"
                items_text = clean_clause
            else:
                degree_label = re.sub(r"\s+(programmes?|options?)$", "", raw_deg, flags=re.IGNORECASE)
                items_text = candidate_tail or degree_label

        # Split comma-separated tokens cleanly
        tokens: list[str] = []
        for chunk in re.split(r",|\band\b", items_text):
            tok = chunk.strip(" .")
            if not tok or any(skip in tok.lower() for skip in ("other ", "selected ", "campus-listed", "confirm ", "various", "across ")):
                continue
            tokens.append(tok)

        if not tokens and degree_label != "UG Programme":
            tokens = [degree_label]

        for tok in tokens[:18]:
            tok_low = tok.lower().strip()
            if any(med in tok_low for med in ("pharm", "nursing", "mbbs", "bds", "physiotherapy", "health programmes")):
                continue
            expanded = BRANCH_EXPANSIONS.get(tok_low)
            if expanded:
                course_name = expanded
                branch_name = tok.upper() if len(tok) <= 6 else expanded
            elif tok_low in {"bba", "b.com", "bca", "b.des", "b.arch", "b.sc", "m.sc", "b.pharm"}:
                course_name = tok.upper() if tok_low in {"bba", "bca"} else tok.title()
                branch_name = course_name
                if degree_label == "UG Programme":
                    degree_label = course_name
            elif tok_low in {"law", "design", "agriculture", "media", "pharmacy", "health"}:
                course_name = tok.title()
                branch_name = course_name
            else:
                course_name = tok if tok[0].isupper() else tok.title()
                branch_name = course_name

            dept_name, fam_id = _map_department_and_family(f"{degree_label} {course_name}")
            if dept_name not in departments_seen:
                departments_seen[dept_name] = {
                    "department_id": _slug_id("DEPT", f"{college_id}-{dept_name}"),
                    "college_id": college_id,
                    "campus_id": campus_id,
                    "department_name": dept_name,
                    "programme_count": 0,
                    "description": f"Curated 2026-27 directory offerings under {dept_name}.",
                    "source_url": source_url,
                }
            departments_seen[dept_name]["programme_count"] += 1

            dedup_key = f"{campus_id}:{degree_label.lower()}:{course_name.lower()}"
            if dedup_key in seen_course_keys:
                continue
            seen_course_keys.add(dedup_key)

            course_rows.append(
                {
                    "college_course_id": _slug_id("CCDIR", f"{college_id}-{campus_name}-{degree_label}-{course_name}"),
                    "college_id": college_id,
                    "campus_id": campus_id,
                    "campus_name": campus_name,
                    "course_id": _match_course_id(f"{degree_label} {course_name}"),
                    "degree": degree_label,
                    "course_name": course_name,
                    "department_name": dept_name,
                    "branch_name": branch_name,
                    "category_id": fam_id,
                    "entrance_exam": entrance_route,
                    "admission_route": entrance_route,
                    "offered_currently": "Listed in 2026-27 Directory",
                    "academic_year": academic_year,
                    "source_id": source_id,
                    "source_url": source_url,
                    "verification_status": "Partially verified",
                }
            )

    dept_list = sorted(departments_seen.keys())
    return list(departments_seen.values()), course_rows, ", ".join(dept_list)


def _parse_indicative_fee_range(raw_fee: str | None) -> tuple[float | None, float | None]:
    if not raw_fee:
        return None, None
    text = str(raw_fee).replace(",", "")
    if "lakh" not in text.lower() and "lpa" not in text.lower():
        # Handle explicit INR values like 2,50,000
        nums = [float(x) for x in re.findall(r"₹\s*([0-9]+(?:\.[0-9]+)?)", text)]
        if nums:
            return nums[0], nums[-1]
        return None, None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*[–\-to]+\s*([0-9]+(?:\.[0-9]+)?)\s*lakh", text, flags=re.IGNORECASE)
    if m:
        return round(float(m.group(1)) * 100000, 2), round(float(m.group(2)) * 100000, 2)
    single = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*lakh", text, flags=re.IGNORECASE)
    if single:
        val = round(float(single.group(1)) * 100000, 2)
        return val, val
    return None, None


def _normalize_tier_label(raw_tier: str | None) -> str | None:
    if not raw_tier:
        return None
    m = re.search(r"(\d+)", str(raw_tier))
    return f"TIER {m.group(1)}" if m else str(raw_tier).strip().upper()


def adapt_directory_frames(
    raw_frames: dict[str, pd.DataFrame],
    existing_colleges: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, pd.DataFrame], list[dict[str, Any]]]:
    """
    Transform curated Google Sheet workbook frames into canonical COLLEGENTRA DataFrames.

    Returns `(canonical_frames_by_sheet, conflict_notes)`.
    """
    existing_colleges = existing_colleges or {}
    conflicts: list[dict[str, Any]] = []

    sources_rows: list[dict[str, Any]] = []
    source_by_keyword: dict[str, tuple[str, str]] = {}
    exams_rows: list[dict[str, Any]] = []
    colleges_by_id: dict[str, dict[str, Any]] = {}
    campuses_rows: list[dict[str, Any]] = []
    departments_rows: list[dict[str, Any]] = []
    cc_rows: list[dict[str, Any]] = []
    routes_rows: list[dict[str, Any]] = []
    fees_rows: list[dict[str, Any]] = []
    accred_rows: list[dict[str, Any]] = []
    placement_rows: list[dict[str, Any]] = []

    # 1. OFFICIAL_SOURCES
    df_sources = _get_frame(raw_frames, "OFFICIAL_SOURCES")
    if df_sources is not None and not df_sources.empty:
        for idx, rec in df_sources.iterrows():
            title = _clean_cell(rec.get("Source"))
            url = _clean_cell(rec.get("URL"))
            notes = _clean_cell(rec.get("Use in verification"))
            if not title or title.lower() in {"source", "topic"}:
                continue
            sid = _slug_id("SRC-DIR", title)
            sources_rows.append(
                {
                    "source_id": sid,
                    "source_title": title,
                    "source_url": url,
                    "publisher": title.split()[0],
                    "reporting_year": "2026-27",
                    "source_type": "Official Directory Source",
                    "notes": notes,
                }
            )
            if url:
                source_by_keyword[title.lower()] = (sid, url)

    def _lookup_official_source(name: str) -> tuple[str | None, str | None]:
        low = name.lower()
        checks = [
            ("vit", ("vit",)),
            ("srm university-ap", ("srm-ap", "srm ap", "srm university-ap")),
            ("kiit", ("kiit",)),
            ("sathyabama", ("sathyabama",)),
            ("amrita", ("amrita",)),
            ("bits", ("bits",)),
        ]
        for token, source_hints in checks:
            if token in low:
                for src_title, pair in source_by_keyword.items():
                    if any(h in src_title for h in source_hints):
                        return pair
        # Exact/partial keyword lookup for exam portals
        for src_title, pair in source_by_keyword.items():
            key_words = [w for w in low.split() if len(w) > 3]
            if any(w in src_title for w in key_words):
                return pair
        return None, None

    # 2. ENTRANCE_EXAMS
    df_exams = _get_frame(raw_frames, "ENTRANCE_EXAMS")
    if df_exams is not None and not df_exams.empty:
        for _, rec in df_exams.iterrows():
            exam_name = _clean_cell(rec.get("Exam / admission route"))
            used_for = _clean_cell(rec.get("Used for (examples)"))
            should_know = _clean_cell(rec.get("Student should know"))
            if not exam_name:
                continue
            sid, official_url = _lookup_official_source(exam_name)
            level = "National" if any(k in exam_name.upper() for k in ("JEE", "BITSAT", "CLAT", "NATA", "UCEED", "CUET")) else (
                "State" if any(k in exam_name.upper() for k in ("EAPCET", "MHT", "KCET", "TNEA", "GUJCET", "WBJEE", "COMEDK")) else "University"
            )
            exams_rows.append(
                {
                    "exam_id": _slug_id("EXM-DIR", exam_name),
                    "exam_name": exam_name,
                    "short_name": exam_name.split("/")[0].strip(),
                    "level": level,
                    "applicable_degrees": used_for,
                    "official_website": official_url,
                    "overview": should_know,
                    "academic_year": "2026-27",
                    "verification_status": "Verified" if official_url else "Partially verified",
                    "source_id": sid,
                }
            )

    # Helper to match existing DB college without creating duplicates
    norm_existing_by_name: dict[str, str] = {}
    for cid, meta in existing_colleges.items():
        norm_existing_by_name[_norm_key(meta.get("college_name"))] = cid
        if meta.get("short_name"):
            norm_existing_by_name[_norm_key(meta.get("short_name"))] = cid

    # 3. COLLEGE_DIRECTORY (54 curated records)
    df_dir = _get_frame(raw_frames, "COLLEGE_DIRECTORY")
    if df_dir is not None and not df_dir.empty:
        for row_idx, rec in df_dir.iterrows():
            raw_name = _clean_cell(rec.get("College / university"))
            if not raw_name:
                continue
            raw_tier = _clean_cell(rec.get("Tier"))
            tier_label = _normalize_tier_label(raw_tier)
            city_campus = _clean_cell(rec.get("City / campus")) or ""
            dist_state = _clean_cell(rec.get("District + state"))
            district, state = _split_district_state(dist_state)
            depts_text = _clean_cell(rec.get("Departments / course examples"))
            entrance_route = _clean_cell(rec.get("Entrance route"))
            indicative_tuition = _clean_cell(rec.get("Indicative tuition"))

            norm_dir_name = _norm_key(raw_name)
            matched_cid = CANONICAL_COLLEGE_ALIASES.get(norm_dir_name) or norm_existing_by_name.get(norm_dir_name)
            college_id = matched_cid or _slug_id("DIR", raw_name)
            is_multi_campus_host = norm_dir_name in MULTI_CAMPUS_HOST_NAMES

            sid, official_url = _lookup_official_source(raw_name)
            min_ind_fee, _ = _parse_indicative_fee_range(indicative_tuition)

            # Conflict check against existing DB metadata
            if college_id in existing_colleges:
                ex = existing_colleges[college_id]
                if ex.get("collegentra_tier") and tier_label and ex["collegentra_tier"] != tier_label:
                    conflicts.append(
                        {
                            "row": int(row_idx) + 2,
                            "record_id": college_id,
                            "field": "collegentra_tier",
                            "message": (
                                f"Conflict for {raw_name} ({college_id}): existing DB tier is '{ex['collegentra_tier']}' "
                                f"while COLLEGE_DIRECTORY specifies '{tier_label}'. Preserved '{tier_label}' from primary sheet and flagged for review."
                            ),
                        }
                    )

            inst_type, mgmt_type = DEEMED_OR_PRIVATE_TYPES.get(
                raw_name, ("Private / Affiliated", "Private")
            )
            short_name = SHORT_NAME_MAP.get(raw_name, raw_name if len(raw_name) <= 22 else None)

            campus_id = _slug_id("CMP", f"{college_id}-{city_campus or raw_name}")
            campus_label = f"{raw_name} ({city_campus})" if city_campus else raw_name

            if not is_multi_campus_host:
                colleges_by_id[college_id] = {
                    "college_id": college_id,
                    "college_name": existing_colleges[college_id]["college_name"] if college_id in existing_colleges else raw_name,
                    "short_name": existing_colleges.get(college_id, {}).get("short_name") or short_name,
                    "institution_type": existing_colleges.get(college_id, {}).get("institution_type") or inst_type,
                    "management_type": existing_colleges.get(college_id, {}).get("management_type") or mgmt_type,
                    "state": existing_colleges.get(college_id, {}).get("state") or state,
                    "district": existing_colleges.get(college_id, {}).get("district") or district,
                    "city": existing_colleges.get(college_id, {}).get("city") or (city_campus or district),
                    "official_website": existing_colleges.get(college_id, {}).get("official_website") or official_url,
                    "collegentra_tier": tier_label,
                    "indicative_fee_range": indicative_tuition,
                    "entrance_routes_summary": entrance_route,
                    "hostel_available": existing_colleges.get(college_id, {}).get("hostel_available") or "Not published",
                    "source_id": sid,
                    "verification_status": "Partially verified",
                }

            campuses_rows.append(
                {
                    "campus_id": campus_id,
                    "college_id": college_id,
                    "campus_name": campus_label,
                    "state": state,
                    "district": district,
                    "city": city_campus or district,
                    "is_main_campus": 0 if is_multi_campus_host else 1,
                    "verification_status": "Partially verified",
                    "source_id": sid,
                }
            )

            depts, ccs, dept_summary = _parse_courses_and_departments(
                depts_text,
                college_id=college_id,
                campus_id=campus_id,
                campus_name=campus_label,
                entrance_route=entrance_route,
                source_id=sid,
                source_url=official_url,
                academic_year="2026-27",
            )
            departments_rows.extend(depts)
            cc_rows.extend(ccs)

            if college_id in colleges_by_id and dept_summary:
                colleges_by_id[college_id]["departments_summary"] = dept_summary

            if entrance_route:
                routes_rows.append(
                    {
                        "route_id": _slug_id("RT-DIR", f"{college_id}-{city_campus}"),
                        "college_id": college_id,
                        "programme_scope": "All Listed UG Programmes",
                        "route_name": f"{raw_name} — {entrance_route}",
                        "route_category": "Counselling & Institutional Admission Route",
                        "state": state,
                        "application_url": official_url,
                        "academic_year": "2026-27",
                        "description": f"Entrance/admission routes listed in the 2026-27 directory for {raw_name}: {entrance_route}.",
                        "source_id": sid,
                        "verification_status": "Partially verified",
                    }
                )

            if indicative_tuition:
                fees_rows.append(
                    {
                        "fee_id": _slug_id("FEE-IND", f"{college_id}-{city_campus or 'MAIN'}"),
                        "college_id": college_id,
                        "campus_name": campus_label,
                        "course_name": "Indicative UG Tuition Range",
                        "fee_type": "Indicative Tuition Estimate",
                        "fee_category": "Directory Planning Estimate",
                        "fee_period": "Annual",
                        "currency": "INR",
                        "tuition_fee_annual": min_ind_fee,
                        "fee_document_url": official_url,
                        "academic_year": "2026-27",
                        "fee_notes": f"Indicative estimate (verify exact branch/category schedule officially): {indicative_tuition}",
                        "source_id": sid,
                        "verification_status": "Indicative estimate",
                    }
                )

    # 4. VERIFIED_FEE_EXAMPLES (Official published snapshots from prospectus/portals)
    df_vfee = _get_frame(raw_frames, "VERIFIED_FEE_EXAMPLES")
    if df_vfee is not None and not df_vfee.empty:
        for _, rec in df_vfee.iterrows():
            inst = _clean_cell(rec.get("Institution"))
            prog_group = _clean_cell(rec.get("Department / programme group"))
            pub_info = _clean_cell(rec.get("Published tuition information"))
            notes = _clean_cell(rec.get("Notes"))
            if not inst or not pub_info:
                continue

            low = inst.lower()
            target_cid = "INST-0001" if "vit" in low else (
                _slug_id("DIR", "SRM University-AP") if "srm" in low else (
                    "INST-0009" if "kiit" in low else _slug_id("DIR", inst)
                )
            )
            sid, url = _lookup_official_source(inst)
            ann_fee: float | None = None
            sem_fee: float | None = None
            reg_fee: float | None = None

            clean_num_text = pub_info.replace(",", "")
            if "/sem" in low or "/semester" in pub_info.lower() or "/sem" in pub_info.lower():
                m_sem = re.search(r"₹\s*([0-9]+(?:\.[0-9]+)?)", clean_num_text)
                if m_sem:
                    sem_fee = float(m_sem.group(1))
                    ann_fee = sem_fee * 2.0
            else:
                m_yr = re.search(r"₹\s*([0-9]+(?:\.[0-9]+)?)", clean_num_text)
                if m_yr:
                    ann_fee = float(m_yr.group(1))
            m_reg = re.search(r"one-?time.*?₹\s*([0-9]+(?:\.[0-9]+)?)|₹\s*([0-9]+(?:\.[0-9]+)?)\s*one-?time", clean_num_text, flags=re.IGNORECASE)
            if m_reg:
                reg_fee = float(m_reg.group(1) or m_reg.group(2))

            fees_rows.append(
                {
                    "fee_id": _slug_id("FEE-VER", f"{inst}-{prog_group}"),
                    "college_id": target_cid,
                    "campus_name": inst,
                    "course_name": prog_group or "Published UG Fee Schedule",
                    "fee_type": "Official Published Fee",
                    "fee_category": prog_group or "Published Tuition",
                    "fee_period": "Semester" if sem_fee else "Annual",
                    "currency": "INR",
                    "tuition_per_semester": sem_fee,
                    "tuition_fee_annual": ann_fee,
                    "registration_fee": reg_fee,
                    "fee_document_url": url,
                    "academic_year": "2026-27",
                    "fee_notes": f"{pub_info}" + (f" — {notes}" if notes else ""),
                    "source_id": sid,
                    "verification_status": "Verified" if url else "Partially verified",
                }
            )

    # 5. MASTER_DATA_ENTRY (56 canonical columns when populated in future edits)
    df_master = _get_frame(raw_frames, "MASTER_DATA_ENTRY")
    if df_master is not None and not df_master.empty:
        for row_idx, rec in df_master.iterrows():
            legal_name = _clean_cell(rec.get("legal_name")) or _clean_cell(rec.get("brand_name"))
            if not legal_name:
                continue
            raw_inst_id = _clean_cell(rec.get("institution_id"))
            norm_m = _norm_key(legal_name)
            cid = raw_inst_id or CANONICAL_COLLEGE_ALIASES.get(norm_m) or _slug_id("INST", legal_name)
            src_url = _clean_cell(rec.get("source_url"))
            last_ver = _clean_cell(rec.get("last_verified_date"))
            acad_year = _clean_cell(rec.get("academic_year")) or "2026-27"
            tier_label = _normalize_tier_label(_clean_cell(rec.get("tier_label")))

            colleges_by_id[cid] = {
                "college_id": cid,
                "college_name": legal_name,
                "short_name": _clean_cell(rec.get("brand_name")),
                "institution_type": _clean_cell(rec.get("university_type")) or _clean_cell(rec.get("ownership_type")),
                "management_type": _clean_cell(rec.get("ownership_type")),
                "state": _clean_cell(rec.get("state_ut")),
                "district": _clean_cell(rec.get("district")),
                "city": _clean_cell(rec.get("city")),
                "address": _clean_cell(rec.get("official_address")),
                "pincode": _clean_cell(rec.get("PIN")),
                "map_location": _clean_cell(rec.get("map_location")),
                "official_website": _clean_cell(rec.get("official_website")),
                "admission_website": _clean_cell(rec.get("admission_official_url")),
                "collegentra_tier": tier_label,
                "nirf_year": _clean_cell(rec.get("nirf_rank_year")),
                "approval_status": _clean_cell(rec.get("approval_status")),
                "accreditation": _clean_cell(rec.get("accreditation")),
                "verification_status": "Verified" if src_url and last_ver else "Partially verified",
                "last_verified_date": last_ver,
            }

            camp_id = _clean_cell(rec.get("campus_id")) or _slug_id("CMP", f"{cid}-{_clean_cell(rec.get('campus_name')) or 'MAIN'}")
            camp_name = _clean_cell(rec.get("campus_name")) or _clean_cell(rec.get("city")) or legal_name
            campuses_rows.append(
                {
                    "campus_id": camp_id,
                    "college_id": cid,
                    "campus_name": camp_name,
                    "state": _clean_cell(rec.get("state_ut")),
                    "district": _clean_cell(rec.get("district")),
                    "city": _clean_cell(rec.get("city")),
                    "address": _clean_cell(rec.get("official_address")),
                    "pincode": _clean_cell(rec.get("PIN")),
                    "map_location": _clean_cell(rec.get("map_location")),
                }
            )

            dept_name = _clean_cell(rec.get("department_name"))
            if dept_name:
                dept_id = _clean_cell(rec.get("department_id")) or _slug_id("DEPT", f"{cid}-{dept_name}")
                prog_cnt_raw = _clean_cell(rec.get("programme_count_from_site"))
                departments_rows.append(
                    {
                        "department_id": dept_id,
                        "college_id": cid,
                        "campus_id": camp_id,
                        "department_name": dept_name,
                        "programme_count": int(float(prog_cnt_raw)) if prog_cnt_raw and prog_cnt_raw.replace(".", "", 1).isdigit() else None,
                        "source_url": src_url,
                    }
                )

            course_name = _clean_cell(rec.get("course_name"))
            if course_name:
                cc_id = _clean_cell(rec.get("course_id")) or _slug_id("CC", f"{cid}-{camp_name}-{course_name}")
                intake_raw = _clean_cell(rec.get("intake"))
                cc_rows.append(
                    {
                        "college_course_id": cc_id,
                        "college_id": cid,
                        "campus_id": camp_id,
                        "campus_name": camp_name,
                        "department_name": dept_name,
                        "course_id": _match_course_id(course_name),
                        "course_name": course_name,
                        "degree": _clean_cell(rec.get("degree_awarded")),
                        "duration": _clean_cell(rec.get("duration_years")),
                        "eligibility": _clean_cell(rec.get("stream_eligibility")),
                        "subject_requirements": _clean_cell(rec.get("subject_requirements")),
                        "min_marks": _clean_cell(rec.get("minimum_marks")),
                        "offered_currently": _clean_cell(rec.get("offered_currently")),
                        "annual_intake": int(float(intake_raw)) if intake_raw and intake_raw.replace(".", "", 1).isdigit() else None,
                        "entrance_exam": _clean_cell(rec.get("exam_name")),
                        "admission_route": _clean_cell(rec.get("counselling_authority")) or _clean_cell(rec.get("accepted_alternative")),
                        "academic_year": acad_year,
                        "source_url": src_url,
                        "last_verified_date": last_ver,
                        "verification_status": "Verified" if src_url else "Partially verified",
                    }
                )

                fee_amt_raw = _clean_cell(rec.get("fee_amount_inr"))
                if fee_amt_raw and fee_amt_raw.replace(",", "").replace(".", "", 1).isdigit():
                    amt = float(fee_amt_raw.replace(",", ""))
                    period = (_clean_cell(rec.get("fee_period")) or "Annual").lower()
                    fees_rows.append(
                        {
                            "fee_id": _slug_id("FEE-M", f"{cid}-{course_name}-{_clean_cell(rec.get('category_quota')) or 'GEN'}"),
                            "college_id": cid,
                            "college_course_id": cc_id,
                            "campus_name": camp_name,
                            "course_name": course_name,
                            "fee_type": _clean_cell(rec.get("fee_type")) or "Published Tuition",
                            "fee_category": _clean_cell(rec.get("category_quota")),
                            "fee_period": _clean_cell(rec.get("fee_period")),
                            "currency": _clean_cell(rec.get("currency")) or "INR",
                            "tuition_per_semester": amt if "sem" in period else None,
                            "tuition_fee_annual": amt * 2 if "sem" in period else amt,
                            "scholarship_condition": _clean_cell(rec.get("scholarship_condition")),
                            "fee_document_url": _clean_cell(rec.get("fee_source_url")) or src_url,
                            "academic_year": acad_year,
                            "last_verified_date": last_ver,
                            "verification_status": "Verified" if (_clean_cell(rec.get("fee_source_url")) or src_url) else "Partially verified",
                        }
                    )

            reg = _clean_cell(rec.get("regulator"))
            acc_val = _clean_cell(rec.get("accreditation"))
            if reg or acc_val:
                accred_rows.append(
                    {
                        "accreditation_id": _slug_id("ACC-M", f"{cid}-{reg or acc_val}"),
                        "college_id": cid,
                        "body_name": reg or acc_val or "Regulatory Body",
                        "grade_or_status": _clean_cell(rec.get("approval_status")) or acc_val,
                        "year": _clean_cell(rec.get("approval_year")),
                        "verification_status": "Verified" if _clean_cell(rec.get("recognition_evidence_url")) else "Partially verified",
                    }
                )

            med = _clean_cell(rec.get("median_salary_lpa"))
            avg = _clean_cell(rec.get("average_salary_lpa"))
            if med or avg:
                placement_rows.append(
                    {
                        "placement_id": _slug_id("PLC-M", f"{cid}-{_clean_cell(rec.get('placement_year')) or acad_year}"),
                        "college_id": cid,
                        "campus_id": camp_id,
                        "scope_level": "Course" if course_name else "Institution",
                        "programme_name": course_name,
                        "academic_year": _clean_cell(rec.get("placement_year")) or acad_year,
                        "median_salary": float(med) * 100000 if med and med.replace(".", "", 1).isdigit() else None,
                        "average_salary": float(avg) * 100000 if avg and avg.replace(".", "", 1).isdigit() else None,
                        "nirf_placement_url": _clean_cell(rec.get("placement_report_url")),
                        "verification_status": "Verified" if _clean_cell(rec.get("placement_report_url")) else "Partially verified",
                    }
                )

    # Deduplicate departments merged across multi-campus institutions (e.g. VIT Vellore + VIT Chennai)
    dedup_depts: dict[str, dict[str, Any]] = {}
    for d in departments_rows:
        did = d["department_id"]
        if did in dedup_depts:
            dedup_depts[did]["programme_count"] = (dedup_depts[did].get("programme_count") or 0) + (d.get("programme_count") or 0)
        else:
            dedup_depts[did] = d
    departments_rows = list(dedup_depts.values())

    def _to_df(rows: list[dict[str, Any]]) -> pd.DataFrame:
        return pd.DataFrame(rows, dtype=object) if rows else pd.DataFrame()

    out: dict[str, pd.DataFrame] = {}
    if sources_rows:
        out["Sources"] = _to_df(sources_rows)
    if exams_rows:
        out["Entrance_Exams"] = _to_df(exams_rows)
    if colleges_by_id:
        out["Colleges"] = _to_df(list(colleges_by_id.values()))
    if campuses_rows:
        out["Campuses"] = _to_df(campuses_rows)
    if departments_rows:
        out["Departments"] = _to_df(departments_rows)
    if cc_rows:
        out["College_Courses"] = _to_df(cc_rows)
    if routes_rows:
        out["Admission_Routes"] = _to_df(routes_rows)
    if fees_rows:
        out["Fees"] = _to_df(fees_rows)
    if accred_rows:
        out["Accreditations"] = _to_df(accred_rows)
    if placement_rows:
        out["Placements"] = _to_df(placement_rows)

    return out, conflicts
