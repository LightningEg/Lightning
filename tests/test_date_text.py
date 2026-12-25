"""Dates as people say them on screens (guideline A06.1, IV-3BK2): each output in English and Arabic, year
boundaries, and today taken from LIGHTNING_TODAY."""
from datetime import date

from lightning.ui.date_text import day_text, month_text, range_text
from lightning.ui.web import templates

NOW = date(2026, 11, 8)


def test_a_day_is_today_yesterday_or_its_date():
    assert [day_text(d, "en", NOW) for d in ("2026-11-08", "2026-11-07", "2026-11-05", "2025-11-08")] == [
        "Today", "Yesterday", "5 Nov", "8 Nov 2025"]
    assert [day_text(d, "ar", NOW) for d in ("2026-11-08", "2026-11-07", "2026-11-05", "2025-11-08")] == [
        "النهارده", "امبارح", "٥ نوفمبر", "٨ نوفمبر ٢٠٢٥"]
    assert day_text(date(2026, 12, 1), "en", NOW) == "1 Dec"
    assert day_text("not a date", "en", NOW) == "not a date" and day_text(None) == ""


def test_yesterday_crosses_a_year():
    new_year = date(2027, 1, 1)
    assert day_text("2026-12-31", "en", new_year) == "Yesterday"
    assert day_text("2026-12-30", "en", new_year) == "30 Dec 2026"
    assert day_text("2027-01-01", "ar", new_year) == "النهارده"


def test_a_month_is_named_in_full():
    assert month_text("2026-11", "en") == "November 2026" and month_text(date(2026, 1, 9), "en") == "January 2026"
    assert month_text("2026-11", "ar") == "نوفمبر ٢٠٢٦"
    assert month_text("2026-13", "en") == "2026-13"


def test_a_range_says_each_part_once():
    assert range_text("2026-11-01", "2026-11-08", "en", NOW) == "1–8 Nov"
    assert range_text("2026-10-28", "2026-11-08", "en", NOW) == "28 Oct – 8 Nov"
    assert range_text("2025-12-28", "2026-01-03", "en", NOW) == "28 Dec 2025 – 3 Jan 2026"
    assert range_text("2025-11-01", "2025-11-08", "en", NOW) == "1–8 Nov 2025"
    assert range_text("2025-12-01", "2026-01-31", "en", NOW) == "Dec 2025 – Jan 2026"
    assert range_text("2026-09", "2026-11", "en", NOW) == "Sep – Nov 2026"
    assert range_text("2026-11-01", "2026-11-30", "en", NOW) == "November 2026"
    assert range_text("2026-11-08", "2026-11-08", "en", NOW) == "Today"
    assert range_text("2026-11-01", "2026-11-08", "ar", NOW) == "١–٨ نوفمبر"
    assert range_text("2026-10-28", "2026-11-08", "ar", NOW) == "٢٨ أكتوبر – ٨ نوفمبر"
    assert range_text("2025-12-01", "2026-01-31", "ar", NOW) == "ديسمبر ٢٠٢٥ – يناير ٢٠٢٦"


def test_today_comes_from_lightning_today_and_the_filters_are_registered(monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-08")
    assert day_text("2026-11-07") == "Yesterday" and range_text("2026-11-01", "2026-11-08") == "1–8 Nov"
    render = templates.env.from_string("{{ d|day('en') }} · {{ m|month('ar') }} · {{ a|day_range(b, 'en') }}").render
    assert render(d="2026-11-08", m="2026-11", a="2026-11-01", b="2026-11-08") == "Today · نوفمبر ٢٠٢٦ · 1–8 Nov"


def test_a_sentence_says_today_not_on_today():
    from lightning.ui.date_text import human_text
    assert human_text("reached your account on 2026-11-08", "en", NOW) == "reached your account today"
    assert human_text("Due 2026-11-07 · until 2026-12-01", "en", NOW) == "Due yesterday · until 1 Dec"


def test_examples_from_ranges_and_month_days_read_right():
    from lightning.ui.date_text import human_dates, human_text
    assert human_text("yyyy-mm-dd, like 2026-01-31", "en", NOW) == "yyyy-mm-dd, like 2026-01-31"
    assert human_text("Use the month format yyyy-mm, e.g. 2026-09.", "en", NOW).endswith("e.g. 2026-09.")
    assert human_text("سنة-شهر-يوم، زي 2026-01-31", "ar", NOW).endswith("2026-01-31")
    assert human_text("spread from 2026-09-01 to 2026-09-30.", "en", NOW) == "spread from 1–30 Sep."
    assert human_text("Against 2026-09 days 1–14", "en", NOW) == "Against 1–14 Sep"
    page = '<p><bdi dir="ltr">2026-10-01</bdi> to <bdi dir="ltr">2026-11-30</bdi></p>'
    assert human_dates(page, "en", NOW) == '<p><bdi dir="ltr">Oct – Nov 2026</bdi></p>'
    assert human_dates(page, "ar", NOW) == '<p><bdi dir="rtl">أكتوبر – نوفمبر ٢٠٢٦</bdi></p>'
    assert human_dates('<b><bdi dir="ltr">2026-11-05</bdi></b>', "ar", NOW) == '<b><bdi dir="rtl">٥ نوفمبر</bdi></b>'
    assert human_text("spread from 2026-01-01 to 2026-12-31.", "en", NOW) == "spread from Jan – Dec 2026."


def test_a_chart_end_label_names_the_month_short():
    from lightning.ui.date_text import month_short
    assert month_short("2026-10") == "Oct" and month_short("2026-10", "ar") == "أكتوبر" and month_short("Last year") == "Last year"


def test_a_date_joined_to_an_arabic_word_reads_as_a_date():
    from lightning.ui.date_text import human_text
    """r67 F12: Compare spending said «مقارنة بـ2026-09-01 لحد ٢ سبتمبر»: a joined preposition hid the date."""
    today = date(2026, 10, 5)
    assert human_text("مقارنة بـ2026-09-01 لحد 2026-09-02", "ar", today) == "مقارنة بـ١–٢ سبتمبر"
    assert "2026" not in human_text("أقل بـ 500 من 2026-09-01 لحد 2026-09-30.", "ar", today)
    assert human_text("OUT-2026-09-01-001 x2026-09-01", "en", today) == "OUT-2026-09-01-001 x2026-09-01"
