# COLLEGENTRA — Google Analytics 4 (GA4) Reporting & Admin Guide

GA4 is the primary student-engagement analytics source of truth alongside Vercel Web Analytics (`/_vercel/insights/script.js`) and Speed Insights. No local visitor counters or duplicate analytics tables are stored in SQLite.

---

## 1. Where to Find Every Report in GA4 (Part C)

1. **Overall Website Traffic**:
   - **Reports → Life cycle → Acquisition → Overview** (Users, New Users, Sessions, Engagement Rate).
2. **WhatsApp, Instagram, LinkedIn, Google & Shop Poster QR Campaigns**:
   - **Reports → Acquisition → Traffic acquisition** (change primary dimension to **Session source / medium** or **Session campaign**).
   - Recommended UTM format:
     - WhatsApp: `?utm_source=whatsapp&utm_medium=social&utm_campaign=admissions_2026`
     - Instagram: `?utm_source=instagram&utm_medium=bio&utm_campaign=admissions_2026`
     - LinkedIn: `?utm_source=linkedin&utm_medium=social&utm_campaign=launch`
     - Poster QR: `?utm_source=poster&utm_medium=qr&utm_campaign=campus_drive`
3. **Most Visited Pages**:
   - **Reports → Engagement → Pages and screens** (Path: `Page path and screen class`).
4. **Most Viewed College Profiles**:
   - **Explore → Free form** (Dimension: `college_id`, `college_tier`, `state`; Metric: `Event count`; Filter: `event_name = college_profile_view`).
5. **Most Explored Course Categories**:
   - **Explore → Free form** (Dimension: `course_category`, `degree_type`; Metric: `Event count`; Filter: `event_name = course_view`).
6. **College Search Activity**:
   - **Reports → Engagement → Events → `search`** (or **Explore** with `search_term` and `search_scope`).
7. **College Comparison Activity**:
   - **Reports → Engagement → Events → `compare_college`** (shows `comparison_count` and `course_category`).
8. **Official Admission-Link Clicks**:
   - **Reports → Engagement → Events → `official_admission_link_click`** (breakdown by `college_id`, `exam_name`, `admission_route`, `destination_domain`).
9. **Scholarship Interest**:
   - **Reports → Engagement → Events → `scholarship_view`** (`scholarship_category`, `college_id`).
10. **Guided-Tour Completion**:
    - **Explore → Funnel exploration**: Step 1 `tutorial_begin` → Step 2 `tutorial_complete` (`tutorial_name = collegentra_beginner_tour`).
11. **Preferred Languages**:
    - **Reports → Engagement → Events → `language_selected`** (Dimension: `language_code` / `language_name`).
12. **Mobile vs Desktop Activity**:
    - **Reports → User → Tech → Overview** (or **Tech details** → **Device category**).

---

## 2. Custom Dimensions to Register (Part D)

**IMPORTANT:** Wait until each event parameter has been sent by the live website at least once, then register them in **GA4 Admin → Data display → Custom definitions → Create custom dimension** (Scope: **Event**):

| Dimension Name | Scope | Event Parameter |
| --- | --- | --- |
| College ID | Event | `college_id` |
| College Tier | Event | `college_tier` |
| Course Category | Event | `course_category` |
| Degree Type | Event | `degree_type` |
| Admission Route | Event | `admission_route` |
| Exam Name | Event | `exam_name` |
| Language Code | Event | `language_code` |
| Scholarship Category | Event | `scholarship_category` |

---

## 3. Recommended Key Events (Part E)

After verifying these events appear in **Reports → Realtime** and **Admin → Data display → Events**, mark **only** these 4 high-intent actions as Key Events:

- `compare_college`
- `official_admission_link_click`
- `tutorial_complete`
- `generate_lead` (triggered only when a support/enquiry form succeeds)

---

## 4. Privacy & Data Quality Guarantees (Part F)

- Zero PII transmitted: emails, names, passwords, phone numbers, and raw AI Guide chat messages are never sent to GA4.
- Sensitive query keys (`email`, `token`, `password`, `code`, `name`, `phone`, `question`, `message`) are scrubbed from URLs and parameters.
- Search terms containing `@` or 6+ consecutive digits are automatically filtered out.
- Respects Do Not Track (`navigator.doNotTrack === "1"`) and the user opt-out toggle in `/settings`.
- Duplicate `page_view` and double-fired events on the same screen are prevented.
