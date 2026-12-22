import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, select

from app.deps import Booking
from app.errors import AppError, NotFound
from app.models import Appointment, Doctor, Patient
from app.schemas import CancelRequest, PatientCreate
from app.services.booking import BookingService

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
router = APIRouter(include_in_schema=False)

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAYS_AHEAD = 14
AVATAR_COLOURS = ["#0f7c80", "#ff6b57", "#3d5a80", "#e0a100", "#7b4b94"]


def initials(name: str) -> str:
    parts = [p for p in name.replace("Dr.", "").split() if p]
    return "".join(p[0] for p in parts[:2]).upper()


def work_days(doctor: Doctor) -> str:
    return " · ".join(DAY_NAMES[d] for d in sorted({h.weekday for h in doctor.working_hours}))


def doctor_card(doctor: Doctor) -> dict:
    return {
        "doctor": doctor,
        "initials": initials(doctor.name),
        "colour": AVATAR_COLOURS[(doctor.id - 1) % len(AVATAR_COLOURS)],
        "days": work_days(doctor),
    }


def signed_in(request: Request, service: BookingService) -> Patient | None:
    patient_id = request.session.get("patient_id")
    if patient_id is None:
        return None
    patient = service.db.get(Patient, patient_id)
    if patient is None:
        request.session.clear()
    return patient


def page(request: Request, service: BookingService, name: str, status_code: int = 200, **context):
    context.setdefault("patient", signed_in(request, service))
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def not_found(request: Request, service: BookingService):
    return page(request, service, "not_found.html", status.HTTP_404_NOT_FOUND)


def go(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


def owned(service: BookingService, patient: Patient | None, appointment_id: int) -> Appointment:
    appointment = service.get_appointment(appointment_id)
    if patient is None or appointment.patient_id != patient.id:
        raise NotFound("Appointment not found.", "APPOINTMENT_NOT_FOUND")
    return appointment


def parse_start(value: str, service: BookingService) -> datetime | None:
    try:
        return service.to_local(datetime.fromisoformat(value))
    except ValueError:
        return None


def clean_phone(phone: str) -> str:
    return re.sub(r"[\s\-()]", "", phone or "")


def opening_hours(doctors) -> list[dict]:
    spans = {}
    for doctor in doctors:
        for h in doctor.working_hours:
            start, end = spans.get(h.weekday, (h.start_time, h.end_time))
            spans[h.weekday] = (min(start, h.start_time), max(end, h.end_time))
    rows: list[dict] = []
    for weekday in range(7):
        hours = (
            f"{spans[weekday][0].strftime('%H:%M')} – {spans[weekday][1].strftime('%H:%M')}"
            if weekday in spans
            else "Closed"
        )
        if rows and rows[-1]["hours"] == hours:
            rows[-1]["last"] = DAY_NAMES[weekday]
        else:
            rows.append({"first": DAY_NAMES[weekday], "last": None, "hours": hours})
    return rows


@router.get("/")
def home(request: Request, service: Booking):
    doctors = service.db.scalars(select(Doctor).order_by(Doctor.id)).all()
    return page(request, service, "home.html", cards=[doctor_card(d) for d in doctors], hours=opening_hours(doctors))


@router.get("/book/{doctor_id}")
def choose_slot(request: Request, service: Booking, doctor_id: int, day: date | None = None, move: int | None = None):
    patient = signed_in(request, service)
    try:
        doctor = service.get_doctor(doctor_id)
        moving = owned(service, patient, move) if move else None
    except NotFound:
        return not_found(request, service)
    if moving and (moving.is_cancelled or moving.doctor_id != doctor.id):
        return not_found(request, service)

    today = service.to_local(service.now).date()
    working = {h.weekday for h in doctor.working_hours}
    strip = [today + timedelta(days=i) for i in range(DAYS_AHEAD)]
    if day is not None and day in strip:
        slots = service.available_slots(doctor.id, day)
    else:
        day, slots = today, []
        for candidate in (d for d in strip if d.weekday() in working):
            slots = service.available_slots(doctor.id, candidate)
            if slots:
                day = candidate
                break

    return page(
        request,
        service,
        "slots.html",
        patient=patient,
        card=doctor_card(doctor),
        strip=[{"day": d, "name": DAY_NAMES[d.weekday()], "open": d.weekday() in working} for d in strip],
        day=day,
        morning=[s for s in slots if s.hour < 12],
        afternoon=[s for s in slots if s.hour >= 12],
        moving=service.to_local(moving.start_at) if moving else None,
        move=move,
    )


@router.get("/book/{doctor_id}/confirm")
def confirm(request: Request, service: Booking, doctor_id: int, start: str, move: int | None = None):
    patient = signed_in(request, service)
    try:
        doctor = service.get_doctor(doctor_id)
        if move:
            owned(service, patient, move)
    except NotFound:
        return not_found(request, service)
    when = parse_start(start, service)
    if when is None:
        return not_found(request, service)
    return page(
        request, service, "confirm.html", patient=patient, card=doctor_card(doctor), when=when, move=move, form={}
    )


@router.post("/book/{doctor_id}/confirm")
def book(
    request: Request,
    service: Booking,
    doctor_id: int,
    start: Annotated[str, Form()],
    name: Annotated[str, Form()] = "",
    phone: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
):
    patient = signed_in(request, service)
    try:
        doctor = service.get_doctor(doctor_id)
    except NotFound:
        return not_found(request, service)
    when = parse_start(start, service)
    if when is None:
        return not_found(request, service)
    form = {"name": name, "phone": phone, "email": email, "reason": reason}

    def again(message: str, code: int = status.HTTP_422_UNPROCESSABLE_CONTENT):
        return page(
            request,
            service,
            "confirm.html",
            code,
            patient=patient,
            card=doctor_card(doctor),
            when=when,
            move=None,
            form=form,
            error=message,
        )

    if patient is None:
        try:
            details = PatientCreate(name=name, phone=clean_phone(phone), email=email or None)
        except ValidationError as exc:
            field = exc.errors()[0]["loc"][0]
            messages = {
                "name": "Enter your full name.",
                "phone": "Enter a valid phone number.",
                "email": "Enter a valid email address.",
            }
            return again(messages.get(field, "Check your details."))
        patient = service.db.scalars(select(Patient).where(Patient.phone == details.phone)).first()
        if patient is None:
            patient = Patient(name=details.name, phone=details.phone, email=details.email)
            service.db.add(patient)
            service.db.commit()
        elif patient.name.casefold() != details.name.casefold():
            return again("That phone number is registered under a different name.", status.HTTP_409_CONFLICT)
        request.session["patient_id"] = patient.id

    try:
        appointment = service.book(doctor.id, patient.id, when, reason.strip() or None)
    except AppError as exc:
        return again(exc.message, exc.status_code)
    return go(f"/my-appointments?booked={appointment.id}")


@router.get("/my-appointments")
def my_appointments(
    request: Request,
    service: Booking,
    booked: int | None = None,
    moved: int | None = None,
    cancelled: int | None = None,
):
    patient = signed_in(request, service)
    if patient is None:
        return page(request, service, "find.html", patient=None, form={})
    doctors = {d.id: d for d in service.db.scalars(select(Doctor))}
    rows = [
        {
            "appointment": a,
            "start": service.to_local(a.start_at),
            "card": doctor_card(doctors[a.doctor_id]),
            "fresh": a.id in (booked, moved),
        }
        for a in service.upcoming_for_patient(patient.id)
    ]
    notice = None
    if booked:
        notice = "Your appointment is booked."
    elif moved:
        notice = "Your appointment has been moved."
    elif cancelled:
        notice = "Your appointment has been cancelled."
    return page(request, service, "appointments.html", patient=patient, rows=rows, notice=notice)


@router.post("/my-appointments/find")
def find_me(request: Request, service: Booking, name: Annotated[str, Form()], phone: Annotated[str, Form()]):
    patient = service.db.scalars(
        select(Patient).where(
            Patient.phone == clean_phone(phone),
            func.lower(Patient.name) == name.strip().lower(),
        )
    ).first()
    if patient is None:
        return page(
            request,
            service,
            "find.html",
            status.HTTP_404_NOT_FOUND,
            patient=None,
            form={"name": name, "phone": phone},
            error="No patient found with that name and phone number.",
        )
    request.session["patient_id"] = patient.id
    return go("/my-appointments")


@router.get("/my-appointments/{appointment_id}/cancel")
def cancel_form(request: Request, service: Booking, appointment_id: int):
    patient = signed_in(request, service)
    try:
        appointment = owned(service, patient, appointment_id)
    except NotFound:
        return not_found(request, service)
    doctor = service.db.get(Doctor, appointment.doctor_id)
    return page(
        request,
        service,
        "cancel.html",
        patient=patient,
        appointment=appointment,
        start=service.to_local(appointment.start_at),
        card=doctor_card(doctor),
        reason="",
    )


@router.post("/my-appointments/{appointment_id}/cancel")
def cancel(request: Request, service: Booking, appointment_id: int, reason: Annotated[str, Form()] = ""):
    patient = signed_in(request, service)
    try:
        appointment = owned(service, patient, appointment_id)
    except NotFound:
        return not_found(request, service)
    doctor = service.db.get(Doctor, appointment.doctor_id)

    def again(message: str, code: int):
        return page(
            request,
            service,
            "cancel.html",
            code,
            patient=patient,
            appointment=appointment,
            start=service.to_local(appointment.start_at),
            card=doctor_card(doctor),
            reason=reason,
            error=message,
        )

    try:
        body = CancelRequest(reason=reason)
    except ValidationError:
        return again("Give a reason of at least 3 characters.", status.HTTP_422_UNPROCESSABLE_CONTENT)
    try:
        service.cancel(appointment.id, body.reason)
    except AppError as exc:
        return again(exc.message, exc.status_code)
    return go("/my-appointments?cancelled=1")


@router.post("/my-appointments/{appointment_id}/move")
def move(request: Request, service: Booking, appointment_id: int, start: Annotated[str, Form()]):
    patient = signed_in(request, service)
    try:
        appointment = owned(service, patient, appointment_id)
        doctor = service.get_doctor(appointment.doctor_id)
    except NotFound:
        return not_found(request, service)
    when = parse_start(start, service)
    if when is None:
        return not_found(request, service)
    try:
        service.reschedule(appointment.id, when)
    except AppError as exc:
        return page(
            request,
            service,
            "confirm.html",
            exc.status_code,
            patient=patient,
            card=doctor_card(doctor),
            when=when,
            move=appointment.id,
            form={},
            error=exc.message,
        )
    return go(f"/my-appointments?moved={appointment.id}")


@router.post("/sign-out")
def sign_out(request: Request):
    request.session.clear()
    return go("/")
