"""Create the users and fields for the exam demo (S5-34).

    make db-demo-seed

This is not the dev seed (api.db.seed). The dev seed has fixed passwords and
only runs on a dev machine. The demo seed also runs on the cloud, so it reads
the passwords from the environment:

    DEMO_PRESENTER_PASSWORD   at least 12 characters
    DEMO_FARMER_PASSWORD      at least 12 characters

It creates a presenter and a farmer, and two fields of the farmer in different
DMI cells: one with a sowing window and one with a sowing date. The presenter
is a viewer of both fields. It then queues a simulation job for each field.
Start the worker (make worker-dev) to finish the jobs.

Running it twice changes nothing: it finds each user by email and each field
by its name and owner. It only changes a password when the environment holds a
new one, and it only queues a job when the field has no job with its current
inputs. It deletes nothing, with one exception: when a field's outline in
this file changes, the satellite means of its old outline go (api.db.seed).

The presenter is the only demo user who can move the demo date (S5-33).
"""

import datetime as dt
import os
import sys

from dotenv import load_dotenv
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api.db.dev import REPO_ROOT_ENV
from api.db.models import AuthSession, FieldRole, User
from api.db.seed import SeedField, upsert_field, upsert_member
from api.db.session import session_local
from api.jobs.field_jobs import queue_field_job
from api.routers.auth import hash_password, verify_password
from api.schemas.user import normalize_email
from api.settings import DemoDateMissingError, get_demo_date

PRESENTER_EMAIL = "presenter@example.com"
FARMER_EMAIL = "demo.farmer@example.com"
PRESENTER_PASSWORD_ENV = "DEMO_PRESENTER_PASSWORD"
FARMER_PASSWORD_ENV = "DEMO_FARMER_PASSWORD"
# The same rule as registration (api.schemas.user.Password)
MIN_PASSWORD_LENGTH = 12

# About 28 ha on western Amager, the same field as the dev seed. DMI cell
# 10km_617_72. The sowing window is the one in apps/sim/models/wheat.apsimx, so
# APSIM picks the sowing day.
AMAGER_FIELD = SeedField(
    name="Amager winter wheat",
    owner_email=FARMER_EMAIL,
    corners=[
        (12.5550, 55.6350),
        (12.5640, 55.6350),
        (12.5640, 55.6395),
        (12.5550, 55.6395),
        (12.5550, 55.6350),
    ],
    cell_id="10km_617_72",
    wind_station_id="06180",  # Københavns Lufthavn (Kastrup)
    sowing_window_start=dt.date(2025, 9, 15),
    sowing_window_end=dt.date(2025, 10, 15),
)

# About 14 ha of farmland 2 km south of the Flakkebjerg research station in
# western Zealand, where the Danish wheat trials that the model is tuned on were
# grown. The outline is field 17-2 in block 651131-60 of the Danish field map
# (Marker 2024, winter wheat that year). Its Sentinel-2 curve for 2025/26 is a
# winter crop: green over winter, a peak in June and ripening in July. A sown
# field with a fixed date. The worker looks up its wind station on the first job.
FLAKKEBJERG_FIELD = SeedField(
    name="Flakkebjerg winter wheat",
    owner_email=FARMER_EMAIL,
    corners=[
        (11.381997, 55.301576),
        (11.382665, 55.302112),
        (11.383129, 55.302496),
        (11.383921, 55.303152),
        (11.383927, 55.303157),
        (11.384236, 55.303100),
        (11.385065, 55.302949),
        (11.385842, 55.302817),
        (11.386251, 55.302748),
        (11.386469, 55.302710),
        (11.386550, 55.302696),
        (11.386638, 55.302680),
        (11.386775, 55.302657),
        (11.386814, 55.302650),
        (11.386826, 55.302648),
        (11.386835, 55.302646),
        (11.386678, 55.302281),
        (11.386134, 55.301020),
        (11.386019, 55.300755),
        (11.385883, 55.300441),
        (11.385876, 55.300422),
        (11.385875, 55.300422),
        (11.385874, 55.300423),
        (11.384976, 55.298274),
        (11.384975, 55.298274),
        (11.384974, 55.298274),
        (11.384970, 55.298265),
        (11.384466, 55.298333),
        (11.384465, 55.298333),
        (11.384418, 55.298353),
        (11.384226, 55.298436),
        (11.382345, 55.298666),
        (11.381628, 55.298753),
        (11.380430, 55.298900),
        (11.380350, 55.298911),
        (11.380215, 55.298930),
        (11.380128, 55.298964),
        (11.380078, 55.299022),
        (11.380225, 55.299623),
        (11.380384, 55.300137),
        (11.380419, 55.300215),
        (11.380505, 55.300334),
        (11.380626, 55.300446),
        (11.380957, 55.300716),
        (11.381219, 55.300933),
        (11.381392, 55.301076),
        (11.381762, 55.301382),
        (11.381997, 55.301576),
    ],
    cell_id="10km_613_65",
    wind_station_id=None,
    sowing_date=dt.date(2025, 9, 25),
)

FIELDS = [AMAGER_FIELD, FLAKKEBJERG_FIELD]


class DemoSeedError(Exception):
    """The environment is missing a demo password, or a password is too short."""


def demo_passwords() -> dict[str, str]:
    """Return {email: password} from the environment, or raise DemoSeedError."""
    passwords = {}
    for email, env in [
        (PRESENTER_EMAIL, PRESENTER_PASSWORD_ENV),
        (FARMER_EMAIL, FARMER_PASSWORD_ENV),
    ]:
        password = os.environ.get(env, "")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise DemoSeedError(
                f"Set {env} to a password of at least {MIN_PASSWORD_LENGTH} characters."
            )
        passwords[email] = password
    return passwords


def demo_seed(db: Session) -> None:
    """Create or update the demo users and fields, queue their jobs, and commit."""
    passwords = demo_passwords()
    # Read it before any change, so a missing demo date changes nothing
    demo_date = get_demo_date(db)
    users = {
        email: upsert_demo_user(db, email, password)
        for email, password in passwords.items()
    }
    users[PRESENTER_EMAIL].is_presenter = True
    for seed_field in FIELDS:
        field = upsert_field(db, seed_field, users[seed_field.owner_email])
        upsert_member(db, field, users[seed_field.owner_email], FieldRole.owner)
        upsert_member(db, field, users[PRESENTER_EMAIL], FieldRole.viewer)
        # Reuses a queued, running or finished job with the same inputs, and
        # queues a new one when the inputs changed or the last job failed
        queue_field_job(db, field, demo_date)
    db.commit()


def upsert_demo_user(db: Session, email: str, password: str) -> User:
    """Find the user by email or create it. Set the password only if it changed."""
    email = normalize_email(email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, password_hash=hash_password(password))
        db.add(user)
    elif not verify_password(password, user.password_hash):
        user.password_hash = hash_password(password)
        # Like the change-password route: a new password ends every session
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    # The demo users have example.com addresses, which cannot get the
    # confirmation email (S9-04), so they count as confirmed
    if user.email_verified_at is None:
        user.email_verified_at = func.now()
    db.flush()
    return user


def main() -> int:
    # The passwords can also come from the repo root .env file on a dev machine
    load_dotenv(REPO_ROOT_ENV)
    try:
        demo_passwords()
    except DemoSeedError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    with session_local() as db:
        try:
            demo_seed(db)
        except DemoDateMissingError:
            print(
                "error: No demo date in app_settings. "
                "Run the migrations first (make migrate).",
                file=sys.stderr,
            )
            return 1
    print(
        f"Seeded the demo: {PRESENTER_EMAIL} and {FARMER_EMAIL}, {len(FIELDS)} fields."
    )
    print("Start the worker (make worker-dev) to run the queued jobs.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
