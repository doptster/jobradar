import io

import pytest

LINES = [
    ("Alex Tan", 18),
    ("Lead Software Engineer", 12),
    ("alex.tan@example.com | +60 12-345 6789 | github.com/alextan", 9),
    ("", 9),
    ("SUMMARY", 11),
    ("Lead engineer with 9 years building payment and investment platforms.", 10),
    ("SKILLS", 11),
    ("Languages: Python, Kotlin, TypeScript", 10),
    ("Platforms: AWS, Kubernetes, PostgreSQL, Kafka", 10),
    ("EXPERIENCE", 11),
    ("Lead Engineer at Fintech Co  Jan 2021 - Present", 10),
    ("• Led a team of 6 engineers building the portfolio rebalancing service", 10),
    ("• Cut p99 latency of order APIs by 40% by moving to event-driven Kafka pipelines", 10),
    ("Senior Software Engineer at ShopCo  2017 - 2020", 10),
    ("• Built checkout microservices in Kotlin handling 2M orders per month", 10),
    ("EDUCATION", 11),
    ("BSc Computer Science, Universiti Malaya, 2016", 10),
]


@pytest.fixture(scope="session")
def resume_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800.0
    for text, size in LINES:
        c.setFont("Helvetica", size)
        c.drawString(50, y, text)
        y -= size + 8
    c.save()
    return buf.getvalue()
