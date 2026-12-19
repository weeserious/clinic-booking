from datetime import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import make_engine
from app.models import Doctor, Patient, WorkingHours

WEEKDAYS = range(0, 5)
MORNING = (time(8, 0), time(12, 30))
AFTERNOON = (time(13, 30), time(17, 0))
SATURDAY = (time(9, 0), time(13, 0))

DOCTORS = [
    ("Dr. Achieng Otieno", "General practice", {d: [MORNING, AFTERNOON] for d in WEEKDAYS} | {5: [SATURDAY]}),
    ("Dr. Brian Mwangi", "Paediatrics", {d: [MORNING, AFTERNOON] for d in WEEKDAYS}),
    ("Dr. Carol Wanjiku", "Gynaecology", {0: [MORNING], 2: [MORNING, AFTERNOON], 4: [MORNING, AFTERNOON]}),
    ("Dr. David Kiprop", "Dermatology", {1: [AFTERNOON], 3: [AFTERNOON], 5: [SATURDAY]}),
    ("Dr. Esther Njeri", "Dentistry", {d: [(time(9, 0), time(16, 0))] for d in WEEKDAYS}),
]

PATIENTS = [
    ("Faith Akinyi", "+254700000001", "faith@example.com"),
    ("George Kamau", "+254700000002", None),
    ("Hellen Chebet", "+254700000003", "hellen@example.com"),
]


def seed(session: Session) -> bool:
    if session.scalars(select(Doctor.id).limit(1)).first() is not None:
        return False
    for name, specialty, week in DOCTORS:
        doctor = Doctor(name=name, specialty=specialty)
        doctor.working_hours = [
            WorkingHours(weekday=day, start_time=start, end_time=end)
            for day, blocks in week.items()
            for start, end in blocks
        ]
        session.add(doctor)
    for name, phone, email in PATIENTS:
        session.add(Patient(name=name, phone=phone, email=email))
    session.commit()
    return True


def main() -> None:
    engine = make_engine(get_settings().database_url)
    with Session(engine) as session:
        print("seeded demo data" if seed(session) else "data already present, seed skipped")


if __name__ == "__main__":
    main()
