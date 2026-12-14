"""Unit tests for the HR contact classifier (AI-25)."""

import pytest

from ai.extraction.contact_classifier import classify_contact


@pytest.mark.parametrize("title", [
    "HR Manager",
    "Senior HR Executive",
    "Technical Recruiter",
    "Talent Acquisition Specialist",
    "Human Resources Director",
    "HR Business Partner",
    "HRBP",
    "People Operations Manager",
    "People & Culture Manager",
    "Recruitment Consultant",
    "Head of Recruitment",
    "Engineering Recruiter",
])
def test_recruiter_hr(title):
    category, confidence = classify_contact(title)
    assert category == "Recruiter/HR"
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title", [
    "Engineering Manager",
    "Senior Engineering Manager",
    "Software Engineering Manager",
    "Head of Engineering",
    "Director of Engineering",
    "Technical Lead",
    "Software Development Manager",
    "Backend Engineering Manager",
    "Frontend Manager",
    "DevOps Manager",
    "Platform Engineering Manager",
    "Engineering Team Lead",
])
def test_engineering_manager(title):
    category, confidence = classify_contact(title)
    assert category == "Engineering Manager"
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title", [
    "Founder",
    "Co-Founder",
    "CEO",
    "CTO",
    "CFO",
    "COO",
    "CHRO",
    "Chief Executive Officer",
    "Chief Technology Officer",
    "Managing Director",
    "VP of Engineering",
    "Founder & CEO",
])
def test_founder_exec(title):
    category, confidence = classify_contact(title)
    assert category == "Founder/Exec"
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title", [
    "Software Engineer",
    "Data Scientist",
    "Frontend Developer",
    "Accountant",
    "Marketing Specialist",
    "Sales Manager",
    "Product Designer",
    "Founding Engineer",
    "HRMS Developer",
    "Microcontroller Engineer",
    "Executive Assistant",
])
def test_other(title):
    category, confidence = classify_contact(title)
    assert category == "Other"
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("record", [
    None,
    "",
    "   ",
    {},
    {"title": None},
    {"title": ""},
    {"title": 123},
    123,
    [],
    "Unknown",
    "N/A",
])
def test_missing_or_invalid_input(record):
    category, confidence = classify_contact(record)
    assert category == "Other"
    assert confidence == 0.0


@pytest.mark.parametrize("record, expected", [
    ({"title": "HR Manager"}, "Recruiter/HR"),
    ({"job_title": "Engineering Manager"}, "Engineering Manager"),
    ({"position": "CEO"}, "Founder/Exec"),
    ({"title": "", "job_title": "Recruiter"}, "Recruiter/HR"),
    ({"title": "Software Engineer"}, "Other"),
])
def test_dictionary_input(record, expected):
    category, confidence = classify_contact(record)
    assert category == expected
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title, expected", [
    ("  SENIOR   HR MANAGER  ", "Recruiter/HR"),
    ("co-founder", "Founder/Exec"),
    ("engineering-manager", "Engineering Manager"),
    ("Talent-Acquisition Specialist", "Recruiter/HR"),
    ("CEO / Founder", "Founder/Exec"),
])
def test_title_normalization(title, expected):
    category, confidence = classify_contact(title)
    assert category == expected
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title, expected", [
    ("Founder and Engineering Manager", "Founder/Exec"),
    ("Technical Recruiter", "Recruiter/HR"),
    ("Chief Human Resources Officer", "Founder/Exec"),
    ("Engineering Recruitment Manager", "Recruiter/HR"),
])
def test_category_precedence(title, expected):
    category, confidence = classify_contact(title)
    assert category == expected
    assert 0.0 <= confidence <= 1.0


@pytest.mark.parametrize("title", [
    "HR Manager",
    "Engineering Manager",
    "CEO",
    "Software Engineer",
    "",
])
def test_confidence_bounds(title):
    category, confidence = classify_contact(title)

    assert category in {
        "Recruiter/HR",
        "Engineering Manager",
        "Founder/Exec",
        "Other",
    }
    assert isinstance(confidence, float)
    assert 0.0 <= confidence <= 1.0


def test_deterministic_classification():
    title = "Senior Engineering Manager"
    assert classify_contact(title) == classify_contact(title)
