"""Settings. Credentials are read from the environment (loaded from .env) and
are never printed or written anywhere by this project."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"
load_dotenv(ROOT / ".env")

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
