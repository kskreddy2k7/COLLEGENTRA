# COLLEGENTRA
### Your Future. Your Choice. Your College.

**An India-focused higher-education discovery, college comparison and student guidance platform.**

<p align="center">
  <a href="https://collegentra.vercel.app/">Live Application</a> ·
  <a href="https://github.com/kskreddy2k7/COLLEGENTRA">Public Repository · Portfolio Review</a> ·
  <a href="https://www.instagram.com/i2flow.ai/">i2flow</a>
</p>

---

## 1. Project Overview

COLLEGENTRA is a web-based higher-education discovery platform designed to simplify the college and course selection process for students and parents across India.

Choosing an undergraduate programme involves evaluating multiple factors, including academic interests, course structures, institutional reputation, admission requirements, education costs, scholarships and career opportunities. This information is often distributed across different institutional websites and admission portals.

COLLEGENTRA aims to organise these details into a structured and accessible platform that supports informed education decisions.

The application brings together college discovery, degree exploration, course information, career guidance, admission resources and institution comparison within a unified interface.

**Core principle:**

> Understand before you choose. Choose without regret.

## Project Ownership and Usage Notice

**COLLEGENTRA is a proprietary project. Copyright © 2026 COLLEGENTRA. All rights reserved.**

This repository is public so that visitors, recruiters and reviewers can inspect the project as part of its development portfolio. Public visibility does not mean that the project is open source or that permission is granted to reuse it.

Unless written permission is obtained from the project owner, you may not:

- Reproduce or redistribute the application or substantial portions of its source code.
- Modify, rebrand, republish or create a competing or derivative version of the project.
- Deploy, host or operate a copied version of COLLEGENTRA, whether publicly or privately.
- Use the project name, logo, branding, visual design or original project materials as your own.
- Sell, sublicense or commercially exploit the project or its materials.

You may view the public repository for portfolio evaluation and learning about the project's high-level approach. This notice does not technically disable GitHub's public viewing, downloading or forking features. It states the owner's usage restrictions; it is not a technical copy-protection mechanism. See the accompanying `LICENSE` file for the project's proprietary terms.

## 2. Project Objectives

- Centralise higher-education discovery information.
- Organise colleges by institution type, category and academic discipline.
- Help students understand undergraduate degrees and specialisations.
- Present institution-specific course and admission information.
- Support comparison of college fees, placements and academic indicators.
- Connect educational programmes with potential career pathways.
- Make higher-education information understandable to parents and first-time applicants.
- Maintain structured, source-traceable institutional data.

## 3. Key Modules

### College Discovery
A searchable college directory designed to help users explore institutions across India.

Capabilities include:
- Institution search.
- State and city filtering.
- Course and department filtering.
- Institution-type and ownership filtering.
- College categorisation.
- COLLEGENTRA Tier 1, Tier 2 and Tier 3 classifications.
- Individual college profiles.

### COLLEGENTRA Spotlight
A dedicated discovery section for selected nationally recognised and well-known institutions.

- Spreadsheet-controlled featured ordering.
- Separate featured status and tier classification.
- Institution and campus information.
- Course strengths and ranking references.
- Direct access to college profiles and comparisons.

### Degree and Course Discovery
Structured exploration of undergraduate programmes.

- Degree categories.
- Course descriptions.
- Branches and specialisations.
- Eligibility information.
- Subject and curriculum explanations.
- Related academic pathways.

### Career Exploration
Connects educational choices with potential professional pathways.

- Career categories.
- Course-to-career relationships.
- Required skills.
- Industry opportunities.
- Further-study options.

### College Comparison
A structured comparison interface for evaluating institutions.

Comparison dimensions include:
- Institution identity.
- Campus and location.
- Academic programmes.
- Accreditation and rankings.
- Course fees.
- Entrance examinations.
- Admission routes.
- Historical cutoffs.
- Scholarships.
- Placement outcomes.
- Hostel and campus facilities.

Course-specific comparisons should use equivalent programmes wherever possible.

### Admissions and Entrance Examinations
Provides information about:
- National and state entrance examinations.
- University-specific admission tests.
- Eligibility requirements.
- Counselling routes.
- Application portals.
- Admission prospectuses.
- Historical cutoff information.

Official links should be associated with their correct examination and admission purpose.

### COLLEGENTRA AI Guide
An education-focused conversational interface for common student and parent questions.

Designed around:
- Educational knowledge content.
- Saved question-and-answer records.
- Context-aware question matching.
- Structured information retrieval.
- Beginner-friendly explanations.

The local knowledge-based approach is intended to support common education questions without requiring a paid external AI API.

### Student Dashboard – My Future
A personal area for student-specific activities.

Planned capabilities include:
- Saved colleges.
- Saved courses.
- Personal preferences.
- Saved comparisons.
- Education planning.

### Parent-Friendly Guided Tour
A guided website introduction intended to help first-time visitors understand the platform.

The experience explains the main sections, college discovery process, course exploration and comparison workflow in simple language.

---

## 4. Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python |
| Web Framework | Flask |
| Frontend | HTML5, CSS3, JavaScript |
| Templating | Jinja2 |
| Database | SQLite |
| Data Processing | Pandas, OpenPyXL |
| Data Source | Google Sheets / Excel |
| Deployment | Vercel |
| Version Control | Git and GitHub |

The architecture is designed to keep application logic, institutional data, frontend assets and reusable services organised independently.

## 5. System Architecture

```text
                  COLLEGENTRA
                       |
             Flask Web Application
                       |
        +--------------+--------------+
        |              |              |
      Routes         Models        Templates
        |              |              |
        +--------------+--------------+
                       |
                   Services
                       |
        +--------------+--------------+
        |              |              |
    Colleges         Courses       Admissions
        |              |              |
        +--------------+--------------+
                       |
              Data Management
                       |
        +--------------+--------------+
        |              |              |
    Google Sheets    Validation     SQLite
        |              |              |
        +--------------+--------------+
                       |
                Public Web Pages
```

### Data Management Principle

Public college and course information should be managed through a structured master dataset.

The intended workflow is:

```text
Google Sheets / Excel
          |
          v
    Data Retrieval
          |
          v
     Validation
          |
          v
  Database / Data Layer
          |
          v
   Flask Application
          |
          v
     Website UI
```

The production refresh strategy must respect the hosting platform's storage, caching and execution constraints.

## 6. Project Structure

The repository is organised into application modules and supporting resources.

```text
COLLEGENTRA/
│
├── app.py
├── README.md
├── requirements.txt
│
├── data/
│   ├── sync_reports/
│   ├── templates/
│   └── educational_content/
│
├── database/
│   ├── schema.sql
│   ├── collegentra.db
│   └── backups/
│
├── models/
│
├── routes/
│   ├── home.py
│   ├── colleges.py
│   ├── courses.py
│   ├── careers.py
│   ├── admissions.py
│   └── ai_guide.py
│
├── scripts/
│
├── services/
│   ├── college_service.py
│   ├── course_service.py
│   ├── comparison_service.py
│   └── guide_service.py
│
├── static/
│   ├── css/
│   ├── js/
│   ├── images/
│   ├── icons/
│   └── illustrations/
│
└── templates/
    ├── admissions/
    ├── ai/
    ├── auth/
    ├── careers/
    ├── colleges/
    ├── comparison/
    ├── courses/
    └── student/
```

*This is a logical project structure based on the existing application organisation. Refer to the actual repository for the complete file inventory.*

## 7. Public Project Access

COLLEGENTRA is available to explore through its hosted application. The public GitHub repository is provided for portfolio inspection and project transparency.

- **Live application:** https://collegentra.vercel.app/
- **Public repository:** https://github.com/kskreddy2k7/COLLEGENTRA

This portfolio README intentionally does not provide clone, local installation, configuration or self-hosting instructions. Access to a public repository is not permission to copy, run, deploy, modify or redistribute the project. Any request to evaluate or reuse the source beyond viewing it requires prior written permission from the project owner.

### Configuration and credentials

Operational configuration, private credentials, production environment variables, signing keys, database secrets and service-role keys must never be published. No secret or private access token should be committed to this repository.

---

## 8. Data Management and Integrity

Institutional data is structured to support relationships between institutions, campuses and academic programmes.

A college may have:
- Multiple campuses.
- Multiple undergraduate programmes.
- Different fees by programme.
- Different admission routes.
- Multiple scholarship schemes.
- Different placement reporting years.

Data records should maintain stable identifiers and explicit academic years.

### Data Verification Standards

Use the following statuses:

| Status | Meaning |
|---|---|
| VERIFIED | Supported by an appropriate source |
| PARTIALLY VERIFIED | Some details have supporting evidence |
| NOT VERIFIED | Evidence is insufficient |
| NOT PUBLISHED | The institution has not published the information found |
| NEEDS UPDATE | Existing information needs a new check |
| OUTDATED DATA | Information belongs to an older reporting period |

### Placement Data

Placement information should distinguish:

- Median salary.
- Average salary.
- Highest salary.
- Eligible students.
- Students placed.
- Placement percentage.
- Graduating cohort.
- Reporting year.

Institution-wide statistics must not be presented as branch-specific outcomes.

### Fee Data

Course fees should be maintained independently for each institution, campus, programme and academic year.

Tuition, admission, examination, hostel and mess charges must remain distinguishable.

Missing information must not be interpreted as zero.

---

## 9. Quality, Security and Performance

The application is intended to follow these engineering practices:

### Application Security
- Environment-based secret configuration.
- Server-side authentication and session management.
- Input validation.
- Secure handling of personal information.
- Protected administrative operations.
- Safe rendering of user-generated content.

### Performance
- Responsive image delivery.
- Efficient JavaScript and CSS.
- Lazy loading of non-critical images.
- Database query optimisation.
- Paginated college listings.
- Appropriate public-data caching.
- Mobile-first responsive layouts.

### Accessibility
- Semantic HTML.
- Keyboard navigation.
- Descriptive labels.
- Readable colour contrast.
- Proper heading hierarchy.
- Accessible interactive components.

### Data Reliability
- Input validation.
- Duplicate detection.
- Stable record identifiers.
- Source tracking.
- Database backups where applicable.
- Safe handling of incomplete records.

---

## 10. Development Roadmap

The platform is under active development.

| Workstream | Direction |
|---|---|
| College directory | Expand and verify curated national coverage |
| Course discovery | Improve programme and branch-level information |
| College comparison | Complete source-backed, course-specific comparisons |
| Data integration | Reliable automatic Google Sheets refresh |
| Placement intelligence | Add historical and programme-level outcomes |
| Admission information | Improve official portal and cutoff verification |
| AI Guide | Expand structured educational knowledge and retrieval |
| Parent experience | Complete guided tour and contextual explanations |
| Performance | Improve mobile and desktop Core Web Vitals |
| Personalisation | Expand student planning and saved information |

---

## 11. Scope and Data Disclaimer

COLLEGENTRA focuses on non-medical higher-education discovery.

The main directory currently follows the project's scope exclusions for IITs, NITs and IIITs, as well as medical and healthcare programmes.

Rankings, fees, scholarships, cutoffs, accreditation and placement outcomes are dependent on their respective academic years, reporting periods and official sources.

COLLEGENTRA tier classifications are internal analytical labels and are not official government rankings.

Students and parents should verify final admission rules, eligibility, application deadlines and fees using the relevant institution's official notifications.

---

## 12. Feedback and Enquiries

Feedback about the live application is welcome. Please use the project's official contact channel or repository issue tracker to report a problem.

When reporting an issue, include:
- A clear description of the problem.
- The relevant page or module.
- Steps to reproduce the issue on the live application.
- Expected and observed behaviour.
- Screenshots, where appropriate.

### Code contributions and reuse

The project is maintained by its owner. Do not submit copied code, derivative implementations, repackaged versions or deployment copies without obtaining written permission first. A public issue tracker or the ability to create a fork does not grant permission to use or redistribute the project.

---

## 13. Project Links

| Resource | Link |
|---|---|
| Live Application | https://collegentra.vercel.app/ |
| Public GitHub Repository (Portfolio Review) | https://github.com/kskreddy2k7/COLLEGENTRA |
| Proprietary Usage Terms | [LICENSE](LICENSE) |
| Developer Initiative | https://kskreddy2k7.github.io/i2flow/ |
| i2flow Instagram | https://www.instagram.com/i2flow.ai/ |

---

## 14. Acknowledgement

COLLEGENTRA is being developed with the aim of making higher-education discovery more understandable, structured and accessible for students and parents across India.

<p align="center">
  <strong>COLLEGENTRA</strong>
  <br/>
  Your Future. Your Choice. Your College.
  <br/><br/>
  <em>Understand before you choose. Choose without regret.</em>
  <br/><br/>
  Built with care by the COLLEGENTRA development team.
  <br/>
  Copyright © 2026 COLLEGENTRA. All Rights Reserved.
</p>
