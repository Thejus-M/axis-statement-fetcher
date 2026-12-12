"""Settings. Credentials are read from the environment (loaded from .env) and
are never printed or written anywhere by this project."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"
load_dotenv(ROOT / ".env")


# Dedicated, reusable Chrome profile for automation.
# Must NOT be your daily Chrome profile (profile lock + safety).
CHROME_PROFILE_DIR = str(ROOT / "chrome-profile")




LOGIN_URL = os.environ.get("AXIS_LOGIN_URL", "https://omni.axis.bank.in/axisretailbanking/")
AXIS_USERNAME = os.environ.get("AXIS_USERNAME", "")
AXIS_PASSWORD = os.environ.get("AXIS_PASSWORD", "")
# Optional: which account to read when the login has more than one.
AXIS_ACCOUNT_LAST4 = os.environ.get("AXIS_ACCOUNT_LAST4", "")
# Optional: answers to the security questions Axis asks when it sees a new
# browser. Format: "keyword=answer;keyword=answer". A question is answered
# when it contains the keyword, e.g. "teacher=Blue;pet=Rex" answers "What is
# the color of your teacher's eyes?" with "Blue". Never printed or logged.
AXIS_SECURITY_ANSWERS = os.environ.get("AXIS_SECURITY_ANSWERS", "")
# Or one pair of variables per question: AXIS_SECURITY_KEY_1 is a word from the
# question and AXIS_SECURITY_ANSWER_1 is its answer (1 to 5).
for _n in range(1, 6):
    _key, _answer = os.environ.get(f"AXIS_SECURITY_KEY_{_n}", "").strip(), os.environ.get(f"AXIS_SECURITY_ANSWER_{_n}", "").strip()
    if _key and _answer:
        AXIS_SECURITY_ANSWERS += f";{_key}={_answer}"
