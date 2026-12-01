"""Education Hub, Course Explorer, Visual Lessons, and Course Comparison tests."""
from __future__ import annotations


def test_degrees_and_detail_pages(client):
    res = client.get("/degrees")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "B.Tech" in html
    assert "BCA" in html
    assert "B.Arch" in html

    res_detail = client.get("/degrees/btech")
    assert res_detail.status_code == 200
    assert "Bachelor of Technology" in res_detail.get_data(as_text=True)


def test_course_search_and_category_filter(client):
    res = client.get("/courses?q=VLSI")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "VLSI Design" in html

    res_cat = client.get("/courses?category=Mechanical+%26+Manufacturing")
    assert res_cat.status_code == 200
    html_cat = res_cat.get_data(as_text=True)
    assert "Mechanical Engineering" in html_cat
    assert "Mechatronics" in html_cat


def test_course_detail_includes_visual_lessons_and_roadmap_separation(client):
    res = client.get("/courses/computer-science-and-engineering")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "INTERACTIVE TOPIC MAP" in html
    assert "Data Structures" in html
    assert "OFFICIAL CURRICULA" in html
    assert "ILLUSTRATIVE 4-YEAR LEARNING JOURNEY" in html

    res_ece = client.get("/courses/electronics-and-communication-engineering")
    assert res_ece.status_code == 200
    assert "Signals and Systems" in res_ece.get_data(as_text=True)


def test_course_comparison(client):
    res = client.get("/compare/courses?c1=computer-science-and-engineering&c2=mechanical-engineering")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Computer Science and Engineering" in html
    assert "Mechanical Engineering" in html


def test_explore_visual_map_and_non_medical_families(test_app, client):
    res = client.get("/explore")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "FUTURE EXPLORER" in html
    assert "Computers and Digital Technology" in html
    assert "Law, Humanities, Media and Other Disciplines" in html
    assert "Architecture, Planning and Design" in html

    # Verify strictly non-medical catalogue
    from sqlalchemy import select
    from models.course import Course
    with test_app.extensions["db_manager"].session() as s:
        names = [c.course_name.lower() for c in s.execute(select(Course)).scalars().all()]
    for forbidden in ("mbbs", "bds", "nursing", "b.pharm", "physiotherapy"):
        assert not any(forbidden in n for n in names)


def test_distinct_course_worlds_and_typed_relationships(client):
    cse_html = client.get("/courses/computer-science-and-engineering").get_data(as_text=True)
    ece_html = client.get("/courses/electronics-and-communication-engineering").get_data(as_text=True)
    law_html = client.get("/courses/integrated-law-llb").get_data(as_text=True)

    assert "Inside a Digital System" in cse_html
    assert "Inside an Electronic &amp; Power System" in ece_html
    assert "Inside Society, Law, Media &amp; Learning" in law_html
    assert "Level 1" in cse_html
    assert "Specialization of" in cse_html or "Closely related" in cse_html

    # Degrees taxonomy & Careers ecosystem
    deg_html = client.get("/degrees").get_data(as_text=True)
    assert "UNDERGRADUATE DEGREE" in deg_html
    assert "Integrated Law" in deg_html

    car_html = client.get("/careers").get_data(as_text=True)
    assert "CAREER ECOSYSTEM" in car_html
    assert "Urban &amp; Regional Planner" in car_html
