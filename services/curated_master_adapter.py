"""Adapter for the official 17-sheet COLLEGENTRA Google Sheets Master Workbook (1ps0eu9SYDx_dzwWwnq32oIdg9ZpiVwVw)."""
from __future__ import annotations

import hashlib
import re
from typing import Any

import pandas as pd

from services.directory_sheet_adapter import (
    _clean_cell,
    _map_department_and_family,
    _match_course_id,
    _norm_key,
    _slug_id,
)

SENTINEL_PREFIXES = (
    "not published",
    "not verified",
    "not in source",
    "not applicable",
    "not announced",
    "not re-verified",
    "not individually verified",
    "no matched",
    "no scholarship",
    "varies",
    "tba",
    "tbd",
    "n/a",
    "check official",
    "confirm ",
)

AREA_DEPARTMENT_MAP: list[tuple[tuple[str, ...], str, str, str, str]] = [
    (("engineering", "b.tech", "b.e"), "Engineering & Applied Sciences", "B.Tech CSE / Core Engineering", "B.Tech", "CRS-CSE"),
    (("computing", "software", "ai", "data science", "bca"), "Computing", "Computer Science & Engineering", "B.Tech / BCA", "CRS-CSE"),
    (("electronics", "vlsi", "semiconductor"), "Electronics", "Electronics & Communication Engineering", "B.Tech", "CRS-ECE"),
    (("mechanical", "robotics", "mechatronics"), "Machines & Robotics", "Mechanical Engineering", "B.Tech", "CRS-MECH"),
    (("civil", "infrastructure"), "Infrastructure", "Civil Engineering", "B.Tech", "CRS-CIVIL"),
    (("architecture", "planning"), "Design & Built Space", "Architecture (B.Arch)", "B.Arch", "CRS-BARCH"),
    (("design", "ux", "fashion"), "Design & Built Space", "Design (B.Des)", "B.Des", "CRS-BDES"),
    (("science", "physics", "chemistry", "math", "biology", "biotech"), "Pure Science", "Bachelor of Science (B.Sc)", "B.Sc", "CRS-BSCCS"),
    (("management", "business", "bba", "bms", "finance", "commerce", "economics"), "Business & Finance", "Business & Commerce (BBA / B.Com)", "BBA / B.Com", "CRS-BBA"),
    (("law", "llb"), "Law, Media & Society", "Integrated Law (BA LLB / BBA LLB)", "BA LLB", "CRS-LAW"),
    (("media", "journalism", "humanities", "arts", "liberal", "psychology"), "Law, Media & Society", "Media, Humanities & Social Sciences", "BA / BJMC", "CRS-MEDIA"),
    (("agriculture", "agri"), "Agriculture & Earth", "Agricultural Sciences", "B.Sc Agri", "CRS-AGRI"),
]

# Explicit institution-name alias mapping to COL-XXXX IDs in COLLEGE_MASTER
INSTITUTION_NAME_ALIASES: dict[str, str] = {
    "bits pilani": "COL-0001",
    "birla institute of technology and science bits pilani": "COL-0001",
    "bits pilani pilani": "COL-0001",
    "vellore institute of technology vit": "COL-0002",
    "vit": "COL-0002",
    "s r m institute of science and technology srmist": "COL-0003",
    "srmist": "COL-0003",
    "amrita vishwa vidyapeetham": "COL-0004",
    "mahe": "COL-0005",
    "manipal academy of higher education": "COL-0005",
    "manipal institute of technology": "COL-0006",
    "manipal institute of technology mit bengaluru": "COL-0006",
    "thapar institute of engineering and technology": "COL-0007",
    "delhi technological university": "COL-0008",
    "jadavpur university": "COL-0009",
    "university of delhi": "COL-0010",
    "banaras hindu university": "COL-0011",
    "aligarh muslim university": "COL-0012",
    "jamia millia islamia": "COL-0013",
    "anna university": "COL-0014",
    "atma ram sanatan dharma college": "COL-0015",
    "hans raj college": "COL-0018",
    "hansraj college": "COL-0018",
    "hindu college": "COL-0019",
    "indian institute of science iisc": "COL-0020",
    "jawaharlal nehru university jnu": "COL-0021",
    "kirori mal college": "COL-0022",
    "miranda house": "COL-0023",
    "psg college of arts and science": "COL-0024",
    "psg college of technology": "COL-0025",
    "psgr krishnammal college for women": "COL-0026",
    "ramakrishna mission vivekananda centenary college": "COL-0027",
    "sastra": "COL-0028",
    "st stephen s college": "COL-0029",
    "vit chennai": "COL-0030",
    "vit ap": "COL-0031",
    "lovely professional university lpu": "COL-0032",
    "kiit": "COL-0033",
    "kalinga institute of industrial technology kiit": "COL-0033",
    "chandigarh university": "COL-0034",
    "pes university": "COL-0035",
    "graphic era": "COL-0046",
    "klef koneru lakshmaiah education foundation": "COL-0049",
    "m s ramaiah institute of technology": "COL-0052",
    "srm university ap": "COL-0064",
    "st xavier s college kolkata": "COL-0066",
    "upes": "COL-0069",
}


def is_curated_master_workbook(raw_frames: dict[str, pd.DataFrame]) -> bool:
    keys = {str(k).strip().upper() for k in raw_frames.keys()}
    return "COLLEGE_MASTER" in keys and bool(
        {"FEE_RECORDS_2026_27", "PLACEMENT_HISTORY", "NIRF_2025_RANKS", "SOURCE_REGISTER"} & keys
    )


def _is_sentinel_text(val: Any) -> bool:
    txt = _clean_cell(val)
    if txt is None:
        return True
    low = txt.lower()
    return any(low.startswith(pref) for pref in SENTINEL_PREFIXES)


def _parse_numeric_clean(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if pd.isna(val):
            return None
        return float(val)
    txt = _clean_cell(val)
    if not txt or _is_sentinel_text(txt):
        return None
    cleaned = txt.replace(",", "").replace("₹", "").replace("%", "").strip()
    try:
        num = float(cleaned)
        return None if pd.isna(num) else num
    except ValueError:
        return None


def _parse_int_clean(val: Any) -> int | None:
    num = _parse_numeric_clean(val)
    if num is None or not float(num).is_integer():
        return None
    return int(num)


def _extract_year_token(val: Any) -> str | None:
    txt = _clean_cell(val)
    if not txt or _is_sentinel_text(txt):
        return None
    m = re.search(r"((?:19|20)\d{2}(?:-\d{2,4})?)", txt)
    return m.group(1) if m else None


def _normalize_overall_verification(raw: str | None) -> str:
    low = (raw or "").lower()
    if low.startswith("verified"):
        return "Verified"
    if "partially" in low:
        return "Partially verified"
    if not low or "pending" in low or "not verified" in low:
        return "Awaiting verification"
    return "Partially verified"


def _normalize_row_verification(raw: str | None, fallback_url: str | None = None) -> str:
    low = (raw or "").lower()
    if low.startswith("verified"):
        return "Verified"
    if "indicative" in low or "estimate" in low:
        return "Indicative estimate"
    if "partially" in low:
        return "Partially verified"
    return "Verified" if fallback_url else "Awaiting verification"


def _resolve_institution_id(
    inst_name: str | None,
    campus_hint: str | None,
    name_to_id: dict[str, str],
) -> str | None:
    if not inst_name:
        return None
    n_inst = _norm_key(inst_name)
    n_camp = _norm_key(campus_hint)

    # Campus-specific split for BITS Pilani & VIT
    if "bits pilani" in n_inst or "birla institute of technology and science" in n_inst:
        if "goa" in n_camp:
            return name_to_id.get(_norm_key("BITS Pilani – Goa Campus")) or "COL-0016"
        if "hyderabad" in n_camp:
            return name_to_id.get(_norm_key("BITS Pilani – Hyderabad Campus")) or "COL-0017"
        return "COL-0001"
    if "vit" in n_inst and "ap" not in n_inst and "chennai" not in n_inst:
        if "chennai" in n_camp:
            return "COL-0030"
        if "amaravati" in n_camp or "vit ap" in n_camp:
            return "COL-0031"
        return "COL-0002"

    if n_inst in INSTITUTION_NAME_ALIASES:
        cand = INSTITUTION_NAME_ALIASES[n_inst]
        if cand in set(name_to_id.values()):
            return cand
    if n_inst in name_to_id:
        return name_to_id[n_inst]

    # Prefix / containment match fallback across official COLLEGE_MASTER rows
    for known_norm, cid in name_to_id.items():
        if len(n_inst) >= 6 and (n_inst in known_norm or known_norm in n_inst):
            return cid
    return None


def _clean_slug_for_college(name: str, inst_id: str) -> str:
    raw = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    if not raw:
        raw = inst_id.lower()
    return raw


def adapt_curated_master_frames(
    raw_frames: dict[str, pd.DataFrame],
) -> tuple[dict[str, pd.DataFrame], list[dict[str, Any]]]:
    """Transform the 17-sheet Google Sheets Master Workbook into canonical COLLEGENTRA tables."""
    frames_upper = {str(k).strip().upper(): v for k, v in raw_frames.items()}
    warnings: list[dict[str, Any]] = []

    def _rows(sheet_key: str) -> list[dict[str, Any]]:
        df = frames_upper.get(sheet_key)
        if df is None or df.empty:
            return []
        return [
            {str(k).strip().lower(): v for k, v in row.items()}
            for row in df.to_dict(orient="records")
        ]

    # 1. Sources (SOURCE_REGISTER)
    sources_rows: list[dict[str, Any]] = []
    url_to_source_id: dict[str, str] = {}
    for rec in _rows("SOURCE_REGISTER"):
        sid = _clean_cell(rec.get("source_id"))
        if not sid:
            continue
        surl = _clean_cell(rec.get("official_url"))
        surl_clean = surl if surl and surl.startswith(("http://", "https://")) else None
        sources_rows.append(
            {
                "source_id": sid,
                "source_title": _clean_cell(rec.get("authority_or_institution")) or sid,
                "source_type": _clean_cell(rec.get("topic")) or "Official Portal",
                "source_url": surl_clean,
                "reporting_year": _clean_cell(rec.get("academic_or_reporting_year")),
                "collected_date": _clean_cell(rec.get("checked_on")),
                "notes": _clean_cell(rec.get("usage_note")),
            }
        )
        if surl_clean and surl_clean not in url_to_source_id:
            url_to_source_id[surl_clean] = sid

    def _ensure_source_for_url(url: str | None, label: str = "Official Institutional Page") -> str | None:
        if not url or not str(url).strip().startswith(("http://", "https://")):
            return None
        clean_u = str(url).strip()
        if clean_u in url_to_source_id:
            return url_to_source_id[clean_u]
        sid = _slug_id("SRC", clean_u)
        url_to_source_id[clean_u] = sid
        sources_rows.append(
            {
                "source_id": sid,
                "source_title": label[:180],
                "source_type": "Official Institutional Source",
                "source_url": clean_u,
                "collected_date": "2026-12-02",
            }
        )
        return sid

    # 2. Tier meanings (TIER_GUIDE)
    tier_meanings: dict[str, str] = {}
    for rec in _rows("TIER_GUIDE"):
        t_name = (_clean_cell(rec.get("collegentra_tier")) or "").upper()
        if t_name:
            meaning = _clean_cell(rec.get("meaning")) or ""
            parent_tip = _clean_cell(rec.get("how_parents_should_use_it")) or ""
            tier_meanings[t_name] = f"{meaning} {parent_tip}".strip()

    # 3. Featured first-page priorities (FEATURED_FIRST_PAGE)
    featured_by_id: dict[str, dict[str, Any]] = {}
    for rec in _rows("FEATURED_FIRST_PAGE"):
        iid = _clean_cell(rec.get("institution_id"))
        if iid:
            featured_by_id[iid] = rec

    # 4. Comparison readiness summaries (COMPARISON_READINESS)
    readiness_by_id: dict[str, dict[str, Any]] = {}
    for rec in _rows("COMPARISON_READINESS"):
        iid = _clean_cell(rec.get("institution_id"))
        if iid:
            readiness_by_id[iid] = rec

    # 5. States & UTs (STATE_UT_COVERAGE)
    states_rows: list[dict[str, Any]] = []
    for rec in _rows("STATE_UT_COVERAGE"):
        sname = _clean_cell(rec.get("state_or_union_territory"))
        if not sname:
            continue
        is_ut = any(u in sname.lower() for u in ("delhi", "chandigarh", "puducherry", "ladakh", "jammu", "lakshadweep", "andaman", "dadra"))
        states_rows.append(
            {
                "state_id": _slug_id("ST", sname),
                "state_name": sname,
                "type": "Union Territory" if is_ut else "State",
                "counselling_body": _clean_cell(rec.get("note")),
            }
        )

    # 6. Entrance Exams (ENTRANCE_EXAMS)
    exams_rows: list[dict[str, Any]] = []
    exam_name_to_id: dict[str, str] = {}
    for rec in _rows("ENTRANCE_EXAMS"):
        ename = _clean_cell(rec.get("exam_or_admission_route"))
        if not ename:
            continue
        ex_id = _slug_id("EXM", ename)
        short = ename.split("(")[0].strip()[:40]
        portal = _clean_cell(rec.get("official_portal_url"))
        if portal and not portal.startswith(("http://", "https://")):
            portal = None
        src_id = _ensure_source_for_url(portal, f"{ename} Official Portal")
        examples = _clean_cell(rec.get("used_for_examples")) or ""
        note = _clean_cell(rec.get("student_note")) or ""
        overview = f"{note} Used for: {examples}".strip() if examples else note
        exams_rows.append(
            {
                "exam_id": ex_id,
                "exam_name": ename,
                "short_name": short,
                "level": "National" if any(k in ename.lower() for k in ("jee", "cuet", "bitsat", "nata", "clat")) else "State / University",
                "overview": overview or ename,
                "exam_cycle": _clean_cell(rec.get("cycle_note")),
                "official_website": portal,
                "source_id": src_id,
                "verification_status": "Verified" if portal else "Partially verified",
            }
        )
        exam_name_to_id[_norm_key(short)] = ex_id
        exam_name_to_id[_norm_key(ename)] = ex_id

    # 7. Institutions (COLLEGE_MASTER) + Campuses + inferred Departments / Programmes
    colleges_rows: list[dict[str, Any]] = []
    campuses_rows: list[dict[str, Any]] = []
    departments_rows: list[dict[str, Any]] = []
    cc_rows: list[dict[str, Any]] = []
    routes_rows: list[dict[str, Any]] = []
    seen_dept_ids: set[str] = set()
    seen_cc_ids: set[str] = set()
    seen_slugs: set[str] = set()
    name_to_id: dict[str, str] = {}
    id_to_meta: dict[str, dict[str, Any]] = {}

    for row_idx, rec in enumerate(_rows("COLLEGE_MASTER"), start=2):
        cid = _clean_cell(rec.get("institution_id"))
        cname = _clean_cell(rec.get("institution_name"))
        if not cid or not cname:
            continue
        name_to_id[_norm_key(cname)] = cid

        tier = (_clean_cell(rec.get("collegentra_tier")) or "").upper() or None
        tier_score = {"TIER 1": 1.0, "TIER 2": 2.0, "TIER 3": 3.0}.get(tier or "", None)
        tier_reason_parts = [
            _clean_cell(rec.get("tier_classification_reason")),
            tier_meanings.get(tier or ""),
        ]
        tier_reason = " ".join(p for p in tier_reason_parts if p) or None

        city = _clean_cell(rec.get("city_or_campus"))
        state = _clean_cell(rec.get("state_ut"))
        areas_raw = _clean_cell(rec.get("main_nonmedical_ug_areas_to_explore"))
        nirf_summary = _clean_cell(rec.get("nirf_2025_rank_and_category"))
        official_url = _clean_cell(rec.get("official_website"))
        admission_url = _clean_cell(rec.get("admissions_website"))
        if official_url and not official_url.startswith(("http://", "https://")):
            official_url = None
        if admission_url and not admission_url.startswith(("http://", "https://")):
            admission_url = None
        prim_url = _clean_cell(rec.get("primary_source_url")) or official_url or admission_url
        src_id = _ensure_source_for_url(prim_url, f"{cname} Primary Source")

        nirf_match = re.search(r"#(\d+)", nirf_summary or "")
        nirf_rank = int(nirf_match.group(1)) if nirf_match else None
        nirf_cat = nirf_summary if nirf_summary and not _is_sentinel_text(nirf_summary) else None

        feat = featured_by_id.get(cid, {})
        readiness = readiness_by_id.get(cid, {})

        # Resolve featured status cleanly from FEATURED_FIRST_PAGE or optional COLLEGE_MASTER columns
        raw_is_feat = _clean_cell(rec.get("is_featured")) or _clean_cell(rec.get("featured"))
        feat_order = _parse_int_clean(rec.get("featured_order")) or _parse_int_clean(feat.get("featured_order"))
        if raw_is_feat is not None:
            is_featured_val = 1 if raw_is_feat.lower() in {"1", "true", "yes", "y", "featured"} else 0
        else:
            is_featured_val = 1 if (cid in featured_by_id or feat_order is not None) else 0
        if not is_featured_val:
            feat_order = None

        feat_label = (
            _clean_cell(rec.get("featured_label"))
            or _clean_cell(feat.get("collegentra_tier"))
            or ("Featured National Institution" if is_featured_val else None)
        )
        feat_reason = (
            _clean_cell(rec.get("featured_reason"))
            or _clean_cell(feat.get("why_featured"))
            or _clean_cell(feat.get("ranking_or_demand_note"))
        )
        course_strengths = (
            _clean_cell(rec.get("course_strengths"))
            or _clean_cell(feat.get("main_ug_areas_to_explore"))
            or areas_raw
        )

        overview_parts = [
            _clean_cell(feat.get("why_featured")),
            _clean_cell(rec.get("research_note")),
            _clean_cell(rec.get("programme_catalogue_status")),
        ]
        overview = " ".join(p for p in overview_parts if p) or None

        # Preserve honest status markers for accreditation & hostel without fabricating "Yes"
        accred_status = _clean_cell(rec.get("accreditation_status"))
        hostel_status = _clean_cell(rec.get("hostel_and_facilities_status"))
        overall_verif = _normalize_overall_verification(_clean_cell(rec.get("overall_verification_status")))

        base_slug = _clean_slug_for_college(cname, cid)
        slug = base_slug if base_slug not in seen_slugs else f"{base_slug}-{cid.lower()}"
        seen_slugs.add(slug)

        extra_meta = {
            "featured_order": feat_order,
            "is_featured": bool(is_featured_val),
            "featured_label": feat_label,
            "featured_reason": feat_reason,
            "discovery_band": _clean_cell(rec.get("discovery_band")),
            "fee_coverage_status": _clean_cell(rec.get("fee_coverage_status")),
            "placement_coverage_status": _clean_cell(rec.get("placement_coverage_status")),
            "scholarship_coverage_status": _clean_cell(rec.get("scholarship_coverage_status")),
            "nirf_coverage_status": _clean_cell(rec.get("nirf_coverage_status")),
            "admission_status_2026_27": _clean_cell(rec.get("admission_status_2026_27")),
            "admission_status_2027_28": _clean_cell(rec.get("admission_status_2027_28")),
            "overall_verification_detail": _clean_cell(rec.get("overall_verification_status")),
            "comparison_readiness": _clean_cell(readiness.get("overall_comparison_readiness")),
        }

        id_to_meta[cid] = {
            "college_name": cname,
            "state": state,
            "city": city,
            "source_id": src_id,
            "official_url": official_url or admission_url,
        }

        colleges_rows.append(
            {
                "college_id": cid,
                "slug": slug,
                "college_name": cname,
                "short_name": cname.split("–")[0].split("(")[0].strip()[:45],
                "institution_type": _clean_cell(rec.get("institution_type")),
                "management_type": _clean_cell(rec.get("ownership")),
                "collegentra_tier": tier,
                "tier_score": tier_score,
                "tier_reason": tier_reason,
                "city": city,
                "state": state,
                "official_website": official_url,
                "admission_website": admission_url,
                "nirf_rank": nirf_rank,
                "nirf_overall_rank": nirf_rank,
                "nirf_category": nirf_cat,
                "nirf_year": "2025" if nirf_cat else None,
                "accreditation": accred_status,
                "hostel_available": hostel_status,
                "departments_summary": areas_raw,
                "overview": overview,
                "evidence_confidence": _clean_cell(readiness.get("overall_comparison_readiness")),
                "is_featured": is_featured_val,
                "featured_order": feat_order,
                "featured_label": feat_label,
                "featured_reason": feat_reason,
                "course_strengths": course_strengths,
                "image_url": _clean_cell(rec.get("image_url")) if (_clean_cell(rec.get("image_url")) or "").startswith(("http://", "https://", "/static/")) else None,
                "source_id": src_id,
                "verification_status": overall_verif,
                "last_verified_date": _clean_cell(rec.get("last_checked_date")) or "2026-12-02",
                "__extra_meta__": extra_meta,
            }
        )

        # Primary Campus row (distinct per COL-XXXX; never merges separate campus rows!)
        camp_id = f"CAMP-{cid}"
        campuses_rows.append(
            {
                "campus_id": camp_id,
                "college_id": cid,
                "campus_name": f"{cname} ({city or state or 'Main'})",
                "is_main_campus": 1,
                "city": city,
                "state": state,
                "source_id": src_id,
                "verification_status": overall_verif,
            }
        )

        # Parse main_nonmedical_ug_areas_to_explore into structured Departments + College_Courses
        areas_lower = (areas_raw or "").lower()
        matched_depts = False
        for keywords, dept_label, course_label, deg_label, crs_id in AREA_DEPARTMENT_MAP:
            if any(kw in areas_lower for kw in keywords):
                matched_depts = True
                dept_id = _slug_id("DEPT", f"{cid}-{dept_label}")
                if dept_id not in seen_dept_ids:
                    seen_dept_ids.add(dept_id)
                    departments_rows.append(
                        {
                            "department_id": dept_id,
                            "college_id": cid,
                            "campus_id": camp_id,
                            "department_name": dept_label,
                            "source_url": official_url,
                        }
                    )
                cc_id = _slug_id("CC", f"{cid}-{course_label}")
                if cc_id not in seen_cc_ids:
                    seen_cc_ids.add(cc_id)
                    cc_rows.append(
                        {
                            "college_course_id": cc_id,
                            "college_id": cid,
                            "campus_id": camp_id,
                            "campus_name": city or cname,
                            "department_name": dept_label,
                            "course_id": crs_id,
                            "course_name": course_label,
                            "degree": deg_label,
                            "offered_currently": _clean_cell(rec.get("programme_catalogue_status")),
                            "source_url": admission_url or official_url,
                            "source_id": src_id,
                            "last_verified_date": _clean_cell(rec.get("last_checked_date")) or "2026-12-02",
                            "verification_status": overall_verif,
                        }
                    )
        if not matched_depts and areas_raw:
            dept_id = _slug_id("DEPT", f"{cid}-General")
            if dept_id not in seen_dept_ids:
                seen_dept_ids.add(dept_id)
                departments_rows.append(
                    {
                        "department_id": dept_id,
                        "college_id": cid,
                        "campus_id": camp_id,
                        "department_name": "Multidisciplinary UG Studies",
                        "source_url": official_url,
                    }
                )

    # Link ENTRANCE_EXAMS -> matching colleges via Admission_Routes & entrance_routes_summary
    college_exam_tags: dict[str, set[str]] = {}
    for ex in exams_rows:
        ename = ex["exam_name"]
        ex_short = ex["short_name"]
        examples_text = (ex.get("overview") or "").lower()
        for cname_norm, cid in name_to_id.items():
            # Match college short names / keywords mentioned in ENTRANCE_EXAMS examples
            col_short = _norm_key(id_to_meta[cid]["college_name"].split("–")[0].split("(")[0])
            if (col_short and len(col_short) >= 4 and col_short in examples_text) or (
                "vit" in examples_text and "vit" in cname_norm.split()
            ) or (
                "bits" in examples_text and "bits" in cname_norm
            ) or (
                "srm" in examples_text and "srm" in cname_norm
            ):
                college_exam_tags.setdefault(cid, set()).add(ex_short)
                routes_rows.append(
                    {
                        "route_id": _slug_id("RT", f"{cid}-{ex_short}"),
                        "college_id": cid,
                        "exam_id": ex["exam_id"],
                        "route_name": ename,
                        "route_category": ex["level"],
                        "description": ex["overview"],
                        "admission_portal_url": ex["official_website"],
                        "source_id": ex["source_id"],
                    }
                )
    for col_row in colleges_rows:
        tags = sorted(college_exam_tags.get(col_row["college_id"], set()))
        if tags:
            col_row["entrance_routes_summary"] = ", ".join(tags)

    # 8. Fee Records (FEE_RECORDS_2026_27 + FEE_UPDATES_2027_28) — NEVER merge academic years!
    fees_rows: list[dict[str, Any]] = []
    fee_key_counts: dict[str, int] = {}
    extra_campuses_seen: set[str] = {c["campus_id"] for c in campuses_rows}

    def _ingest_fee_row(rec: dict[str, Any], is_2027_sheet: bool) -> None:
        inst_name = _clean_cell(rec.get("institution"))
        camp_scope = _clean_cell(rec.get("campus_scope" if is_2027_sheet else "campus"))
        cid = _resolve_institution_id(inst_name, camp_scope, name_to_id)
        if not cid or cid not in id_to_meta:
            warnings.append({"sheet": "Fees", "field": "institution", "message": f"Unmatched fee institution '{inst_name}'."})
            return

        acad_year = _clean_cell(rec.get("academic_year")) or ("2027-28" if is_2027_sheet else "2026-27")
        prog = _clean_cell(rec.get("programme_or_branch" if is_2027_sheet else "programme_or_fee_group")) or "UG Programme"
        branch_cat = _clean_cell(rec.get("admission_quota" if is_2027_sheet else "branch_or_category")) or ""
        fee_type = _clean_cell(rec.get("fee_type")) or "Tuition"
        amount = _parse_numeric_clean(rec.get("amount_inr"))
        period = _clean_cell(rec.get("fee_period")) or "Per annum"
        one_or_rec = _clean_cell(rec.get("one_time_or_recurring"))
        notes = _clean_cell(rec.get("notes" if is_2027_sheet else "additional_conditions"))
        src_url = _clean_cell(rec.get("official_source_url"))
        src_id = _ensure_source_for_url(src_url, f"{inst_name} Official Fee Schedule")
        verif = _normalize_row_verification(_clean_cell(rec.get("verification_status")), src_url)
        last_ver = _clean_cell(rec.get("last_verified"))

        is_sem = "sem" in period.lower()
        ft_low = fee_type.lower()
        tuition_sem = amount if (amount is not None and is_sem and "tuition" in ft_low) else None
        tuition_annual = (
            (amount * 2 if is_sem else amount)
            if (amount is not None and "tuition" in ft_low)
            else None
        )
        hostel_annual = (
            (amount * 2 if is_sem else amount)
            if (amount is not None and "hostel" in ft_low)
            else None
        )
        mess_annual = (
            (amount * 2 if is_sem else amount)
            if (amount is not None and "mess" in ft_low)
            else None
        )
        admission_val = amount if (amount is not None and "admission" in ft_low) else None
        caution_dep = amount if (amount is not None and "caution" in ft_low) else None
        other_val = (
            (amount * 2 if is_sem else amount)
            if (
                amount is not None
                and not any(k in ft_low for k in ("tuition", "hostel", "mess", "admission", "caution"))
            )
            else None
        )

        # Create explicit multi-campus Campus entry when a named city/campus scope differs from default
        if camp_scope and len(camp_scope) <= 45 and not any(w in camp_scope.lower() for w in ("not specified", "to be matched", "confirm")):
            sub_camp_id = _slug_id("CAMP", f"{cid}-{camp_scope}")
            if sub_camp_id not in extra_campuses_seen:
                extra_campuses_seen.add(sub_camp_id)
                campuses_rows.append(
                    {
                        "campus_id": sub_camp_id,
                        "college_id": cid,
                        "campus_name": f"{id_to_meta[cid]['college_name'].split('–')[0].strip()} ({camp_scope})",
                        "is_main_campus": 0,
                        "city": camp_scope.split(",")[0].strip(),
                        "state": id_to_meta[cid]["state"],
                        "source_id": src_id,
                        "verification_status": verif,
                    }
                )

        # Strip non-medical parenthetical fee-schedule remarks (e.g. 'also covers M.Sc./B.Pharm.') when naming College_Course
        prog_course_name = re.sub(r"\s*\(fee schedule also covers[^)]+\)", "", prog, flags=re.I).strip() or prog
        # Ensure course row exists in College_Courses for specific branch fee lines
        course_label = f"{prog_course_name} — {branch_cat}".strip(" —") if branch_cat else prog_course_name
        cc_id = _slug_id("CC", f"{cid}-{prog_course_name}-{branch_cat}")
        if cc_id not in seen_cc_ids:
            seen_cc_ids.add(cc_id)
            dept_name, _fam = _map_department_and_family(course_label)
            cc_rows.append(
                {
                    "college_course_id": cc_id,
                    "college_id": cid,
                    "campus_id": f"CAMP-{cid}",
                    "campus_name": camp_scope or id_to_meta[cid]["city"],
                    "department_name": dept_name,
                    "course_id": _match_course_id(course_label),
                    "course_name": prog_course_name[:160],
                    "specialization": branch_cat[:160] if branch_cat else None,
                    "fee_group": prog_course_name,
                    "source_url": src_url,
                    "source_id": src_id,
                    "academic_year": acad_year,
                    "last_verified_date": last_ver,
                    "verification_status": verif,
                }
            )

        base_sig = f"{cid}|{acad_year}|{camp_scope}|{prog}|{branch_cat}|{fee_type}|{period}"
        occ = fee_key_counts.get(base_sig, 0) + 1
        fee_key_counts[base_sig] = occ
        sig = f"{base_sig}|#{occ}"
        fee_id = _slug_id("FEE", sig)

        fees_rows.append(
            {
                "fee_id": fee_id,
                "college_id": cid,
                "college_course_id": cc_id,
                "campus_name": camp_scope or id_to_meta[cid]["city"],
                "course_name": prog,
                "fee_type": fee_type,
                "fee_category": f"{branch_cat} ({one_or_rec})" if (branch_cat and one_or_rec) else (branch_cat or one_or_rec or None),
                "fee_period": period,
                "currency": "INR",
                "tuition_per_semester": tuition_sem,
                "tuition_fee_annual": tuition_annual,
                "admission_fee": admission_val,
                "hostel_fee": hostel_annual,
                "mess_fee": mess_annual,
                "caution_deposit": caution_dep,
                "other_fees_annual": other_val,
                "fee_notes": notes,
                "fee_document_url": src_url,
                "academic_year": acad_year,
                "last_verified_date": last_ver,
                "source_id": src_id,
                "verification_status": verif,
            }
        )

    for rec in _rows("FEE_RECORDS_2026_27"):
        _ingest_fee_row(rec, is_2027_sheet=False)
    for rec in _rows("FEE_UPDATES_2027_28"):
        _ingest_fee_row(rec, is_2027_sheet=True)

    # 9. Placements (PLACEMENT_HISTORY) — preserve exact batch & reporting year
    placements_rows: list[dict[str, Any]] = []
    for rec in _rows("PLACEMENT_HISTORY"):
        inst_name = _clean_cell(rec.get("institution"))
        camp_scope = _clean_cell(rec.get("campus_scope"))
        cid = _resolve_institution_id(inst_name, camp_scope, name_to_id)
        if not cid:
            continue
        batch = _clean_cell(rec.get("graduating_batch"))
        ryear = _extract_year_token(rec.get("reporting_source_year")) or _extract_year_token(batch) or "2026"
        med_inr = _parse_numeric_clean(rec.get("median_salary_inr"))
        if med_inr is None:
            med_lpa = _parse_numeric_clean(rec.get("median_salary_lpa"))
            if med_lpa is not None:
                med_inr = round(med_lpa * 100000.0, 2)
        src_url = _clean_cell(rec.get("official_source_url"))
        src_id = _ensure_source_for_url(src_url, f"{inst_name} NIRF / Official Placement Report")
        verif = _normalize_row_verification(_clean_cell(rec.get("verification_status")), src_url)
        prog_scope = _clean_cell(rec.get("programme_scope"))
        note_parts = [
            _clean_cell(rec.get("metric_definition")),
            _clean_cell(rec.get("reporting_source_year")),
            _clean_cell(rec.get("notes")),
            camp_scope,
        ]
        placements_rows.append(
            {
                "placement_id": _slug_id("PLC", f"{cid}-{batch}-{prog_scope}"),
                "college_id": cid,
                "campus_id": f"CAMP-{cid}",
                "scope_level": prog_scope or "Institution",
                "programme_name": prog_scope,
                "graduating_batch": batch,
                "reporting_year": ryear,
                "students_eligible": _parse_int_clean(rec.get("graduated_in_minimum_time")),
                "students_placed": _parse_int_clean(rec.get("students_placed")),
                "placement_percentage": _parse_numeric_clean(rec.get("placed_as_share_of_minimum_time_graduates_pct")),
                "median_salary": med_inr,
                "nirf_placement_url": src_url,
                "source_id": src_id,
                "verification_status": verif,
                "remarks": " | ".join(p for p in note_parts if p),
            }
        )

    # 10. NIRF 2025 Ranks (NIRF_2025_RANKS) -> Accreditations (multiple categories preserved per college!)
    accreds_rows: list[dict[str, Any]] = []
    seen_accred_ids: set[str] = set()
    for idx, rec in enumerate(_rows("NIRF_2025_RANKS"), start=2):
        inst_name = _clean_cell(rec.get("institution"))
        cid = _resolve_institution_id(inst_name, _clean_cell(rec.get("city")), name_to_id)
        if not cid:
            continue
        cat = _clean_cell(rec.get("nirf_category")) or "General"
        year_str = str(_parse_int_clean(rec.get("rank_year")) or 2025)
        acc_id = _slug_id("NIRF", f"{cid}-{cat}-{year_str}")
        if acc_id in seen_accred_ids:
            warnings.append(
                {
                    "row": idx,
                    "record_id": acc_id,
                    "field": "nirf_category",
                    "message": f"Duplicate NIRF_2025_RANKS row for '{inst_name}' ({cat} {year_str}) deduplicated cleanly.",
                }
            )
            continue
        seen_accred_ids.add(acc_id)
        rank_val = _parse_int_clean(rec.get("rank"))
        score_val = _parse_numeric_clean(rec.get("score_if_published"))
        src_url = _clean_cell(rec.get("official_rank_source"))
        src_id = _ensure_source_for_url(src_url, f"NIRF 2025 {cat} Ranking")
        rank_str = f"Rank #{rank_val}" if rank_val is not None else "Not published"
        if score_val is not None:
            rank_str += f" (Score: {score_val:g})"
        accreds_rows.append(
            {
                "accreditation_id": acc_id,
                "college_id": cid,
                "body_name": f"NIRF 2025 ({cat})",
                "grade_or_status": rank_str,
                "year": year_str,
                "source_id": src_id,
                "verification_status": "Verified" if src_url else "Partially verified",
            }
        )

    # 11. Scholarships (SCHOLARSHIPS)
    scholarships_rows: list[dict[str, Any]] = []
    for rec in _rows("SCHOLARSHIPS"):
        inst_name = _clean_cell(rec.get("institution"))
        camp_scope = _clean_cell(rec.get("campus_scope"))
        cid = _resolve_institution_id(inst_name, camp_scope, name_to_id)
        if not cid:
            continue
        sname = _clean_cell(rec.get("scholarship_name")) or "Merit Scholarship"
        acad_yr = _clean_cell(rec.get("academic_year"))
        pct = _parse_numeric_clean(rec.get("scholarship_percent"))
        waiver_fee = _parse_numeric_clean(rec.get("published_yearly_tuition_after_waiver_inr"))
        benefit_parts = []
        if pct is not None:
            benefit_parts.append(f"{pct:g}% tuition waiver")
        if waiver_fee is not None:
            benefit_parts.append(f"Tuition after waiver: ₹{int(waiver_fee):,}/yr")
        elif _clean_cell(rec.get("published_yearly_tuition_after_waiver_inr")):
            benefit_parts.append(f"Post-waiver fee: {_clean_cell(rec.get('published_yearly_tuition_after_waiver_inr'))}")
        if _clean_cell(rec.get("benefit_scope")):
            benefit_parts.append(_clean_cell(rec.get("benefit_scope")))

        elig_parts = [
            _clean_cell(rec.get("qualifying_rank_or_score")),
            _clean_cell(rec.get("eligibility_and_conditions")),
            _clean_cell(rec.get("renewal_conditions")),
        ]
        src_url = _clean_cell(rec.get("official_source_url"))
        src_id = _ensure_source_for_url(src_url, f"{inst_name} {sname}")
        scholarships_rows.append(
            {
                "scholarship_id": _slug_id("SCH", f"{cid}-{sname}-{rec.get('qualifying_rank_or_score') or ''}-{acad_yr}"),
                "college_id": cid,
                "provider": id_to_meta[cid]["college_name"],
                "state": id_to_meta[cid]["state"],
                "scholarship_name": sname,
                "programme_scope": _clean_cell(rec.get("programme_scope")),
                "required_exam": _clean_cell(rec.get("exam_or_merit_basis")),
                "rank_or_score_condition": _clean_cell(rec.get("qualifying_rank_or_score")),
                "eligibility_summary": " | ".join(p for p in elig_parts if p),
                "tuition_waiver_percent": pct,
                "amount": waiver_fee,
                "benefit_summary": " · ".join(p for p in benefit_parts if p) or "Check official notice",
                "academic_year": acad_yr,
                "official_url": src_url,
                "source_id": src_id,
                "verification_status": _normalize_row_verification(_clean_cell(rec.get("verification_status")), src_url),
            }
        )

    # 12. Research Updates (RESEARCH_UPDATES) -> Verification_Log
    verif_rows: list[dict[str, Any]] = []
    for idx, rec in enumerate(_rows("RESEARCH_UPDATES"), start=1):
        auth = _clean_cell(rec.get("institution_or_authority")) or "COLLEGENTRA Research"
        cid = _resolve_institution_id(auth, None, name_to_id) or "ALL"
        finding = _clean_cell(rec.get("researched_finding")) or ""
        caution = _clean_cell(rec.get("scope_and_caution")) or ""
        verif_rows.append(
            {
                "verification_id": _slug_id("VER", f"{cid}-{idx}-{rec.get('data_topic') or 'note'}"),
                "entity_type": "Institution" if cid != "ALL" else "Directory",
                "entity_id": cid,
                "status": "Verified research note",
                "verified_date": "2026-12-02",
                "notes": f"[{_clean_cell(rec.get('data_topic')) or 'Update'} · {_clean_cell(rec.get('academic_or_reporting_year')) or ''}] {finding} ({caution})".strip(),
            }
        )

    def _to_df(rows: list[dict[str, Any]]) -> pd.DataFrame:
        return pd.DataFrame(rows, dtype=object) if rows else pd.DataFrame()

    out: dict[str, pd.DataFrame] = {}
    if states_rows:
        out["States_UTs"] = _to_df(states_rows)
    if sources_rows:
        out["Sources"] = _to_df(sources_rows)
    if colleges_rows:
        out["Colleges"] = _to_df(colleges_rows)
    if campuses_rows:
        out["Campuses"] = _to_df(campuses_rows)
    if departments_rows:
        out["Departments"] = _to_df(departments_rows)
    if cc_rows:
        out["College_Courses"] = _to_df(cc_rows)
    if exams_rows:
        out["Entrance_Exams"] = _to_df(exams_rows)
    if routes_rows:
        out["Admission_Routes"] = _to_df(routes_rows)
    if fees_rows:
        out["Fees"] = _to_df(fees_rows)
    if placements_rows:
        out["Placements"] = _to_df(placements_rows)
    if accreds_rows:
        out["Accreditations"] = _to_df(accreds_rows)
    if scholarships_rows:
        out["Scholarships"] = _to_df(scholarships_rows)
    if verif_rows:
        out["Verification_Log"] = _to_df(verif_rows)

    return out, warnings
