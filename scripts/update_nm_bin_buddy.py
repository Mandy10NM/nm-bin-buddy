import re
from datetime import datetime, timedelta
import pytz
from playwright.sync_api import sync_playwright

TIMEZONE = "Europe/London"
REMINDER_TIME = "T183000"  # 6:30pm
CAL_NAME = "NM Bin Buddy"

tz = pytz.timezone(TIMEZONE)
REFERENCE_TUESDAY = tz.localize(datetime(2026, 3, 10))  # Tue 10 March 2026 = Black

COUNCIL_URL = "https://my.guildford.gov.uk/customers/s/view-bin-collections"

WEEKS_AHEAD = 12
TEST_MODE = False


def fetch_page_text():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(COUNCIL_URL, wait_until="domcontentloaded")

        try:
            if page.locator("text=Accept").first.is_visible():
                page.locator("text=Accept").first.click()
        except:
            pass

        textbox = page.get_by_role("textbox").first
        textbox.click()
        textbox.fill("GU2 4LL")

        page.get_by_role("button", name="Find address").click()
        page.wait_for_timeout(2000)

        page.locator("text=10 NETHER MOUNT, GUILDFORD, GU2 4LL").click()

        page.get_by_role("button", name="Continue").click()
        page.wait_for_timeout(3000)

        text = page.inner_text("body")
        browser.close()
        return text


def parse_any_date(s):
    formats = [
        "%A %d %B %Y",  # Tuesday 30 December 2026
        "%a %d %b %Y",  # Tue 30 Dec 2026
        "%d %B %Y",     # 30 December 2026
        "%d %b %Y",     # 30 Dec 2026
        "%d/%m/%Y"      # 30/12/2026
    ]
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except:
            pass
    return None


def parse_next_collection_date(text):
    patterns = [
        r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+\d{1,2}\s+[A-Za-z]+\s+\d{4}",
        r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+\d{1,2}\s+[A-Za-z]+\s+\d{4}",
        r"\d{1,2}\s+[A-Za-z]+\s+\d{4}",
        r"\d{1,2}/\d{1,2}/\d{4}"
    ]

    dates = []
    for pat in patterns:
        for m in re.findall(pat, text):
            # If regex returns only part, rebuild the full match
            if isinstance(m, tuple):
                m = " ".join(m)
            d = parse_any_date(m)
            if d:
                dates.append(d)

    if not dates:
        return None

    today = datetime.now()
    future = [d for d in dates if d.date() >= today.date()]
    return sorted(future)[0] if future else sorted(dates)[0]


def next_tuesday(today):
    weekday_target = 1  # Tuesday
    days_ahead = (weekday_target - today.weekday()) % 7
    return today + timedelta(days=days_ahead)


def week_tuesday(d):
    week_start = d - timedelta(days=d.weekday())
    return week_start + timedelta(days=1)


def bin_type_for_week(collection_date):
    tuesday = week_tuesday(collection_date)
    weeks = int((tuesday - REFERENCE_TUESDAY).days / 7)
    return "Black" if weeks % 2 == 0 else "Green/Brown"


def make_event(dt, summary, uid):
    return f"""BEGIN:VEVENT
UID:{uid}
DTSTAMP:{datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")}
DTSTART;TZID={TIMEZONE}:{dt.strftime("%Y%m%d")}{REMINDER_TIME}
DTEND;TZID={TIMEZONE}:{dt.strftime("%Y%m%d")}{REMINDER_TIME}
SUMMARY:{summary}
END:VEVENT
"""


def generate_calendar():
    today = datetime.now(tz)

    text = fetch_page_text()
    next_date = parse_next_collection_date(text)

    scheduled_tuesday = next_tuesday(today)

    next_week_shift = None
    next_week_msg = None

    if next_date and next_date.date() != scheduled_tuesday.date():
        next_week_shift = tz.localize(next_date)
        next_week_msg = f"Collection moved this week: {next_week_shift.strftime('%A')} instead of Tuesday."

    cal = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//NM Bin Buddy//EN
X-WR-CALNAME:{CAL_NAME}
CALSCALE:GREGORIAN
"""

    for i in range(WEEKS_AHEAD):
        tuesday = scheduled_tuesday + timedelta(days=7 * i)
        collection_date = tuesday
        holiday_msg = None
        holiday_notice_day = tuesday - timedelta(days=1)

        if next_week_shift and i == 0:
            collection_date = next_week_shift
            holiday_msg = next_week_msg

        bin_type = bin_type_for_week(collection_date)
        reminder_day = collection_date - timedelta(days=1)

        summary = f"Reminder: put out your {bin_type} bin – and give your neighbour a wave if theirs is still in!"
        cal += make_event(reminder_day, summary, f"nm-reminder-{reminder_day.strftime('%Y%m%d')}")

        if holiday_msg:
            cal += make_event(holiday_notice_day, holiday_msg, f"nm-holiday-{holiday_notice_day.strftime('%Y%m%d')}")

    cal += "END:VCALENDAR"
    return cal


if __name__ == "__main__":
    cal = generate_calendar()
    with open("nm_bin_buddy.ics", "w") as f:
        f.write(cal)
