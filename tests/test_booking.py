from datetime import timedelta

from tests.conftest import at


def error_code(response):
    return response.json()["error"]["code"]


def test_book_free_slot(book):
    response = book(start_at=at(4, 9), reason="Check-up")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "booked"
    assert body["start_at"] == at(4, 9)
    assert body["end_at"] == at(4, 9, 30)
    assert body["reason"] == "Check-up"


def test_time_without_offset_is_read_as_clinic_time(book):
    response = book(start_at="2027-01-04T09:00:00")
    assert response.status_code == 201
    assert response.json()["start_at"] == at(4, 9)


def test_time_in_utc_is_converted(book):
    response = book(start_at="2027-01-04T06:00:00Z")
    assert response.status_code == 201
    assert response.json()["start_at"] == at(4, 9)


def test_same_slot_cannot_be_booked_twice(book):
    assert book(patient_id=1).status_code == 201
    response = book(patient_id=2)
    assert response.status_code == 409
    assert error_code(response) == "SLOT_TAKEN"


def test_other_doctor_same_time_is_fine(book):
    assert book(doctor_id=1, patient_id=1).status_code == 201
    assert book(doctor_id=2, patient_id=2).status_code == 201


def test_patient_cannot_see_two_doctors_at_once(book):
    assert book(doctor_id=1, patient_id=1).status_code == 201
    response = book(doctor_id=2, patient_id=1)
    assert response.status_code == 409
    assert error_code(response) == "PATIENT_BUSY"


def test_slot_in_the_past_is_rejected(book):
    response = book(start_at=at(1, 9))
    assert response.status_code == 422
    assert error_code(response) == "SLOT_IN_PAST"


def test_slot_within_one_hour_is_rejected(book, clock):
    clock.now = clock.now.replace(hour=8, minute=45)
    response = book(start_at=at(4, 9, 30))
    assert response.status_code == 422
    assert error_code(response) == "TOO_SOON"
    assert book(start_at=at(4, 10)).status_code == 201


def test_outside_working_hours_is_rejected(book):
    for start in (at(5, 7, 30), at(4, 12, 30), at(4, 13), at(4, 17), at(10, 9)):
        response = book(start_at=start)
        assert response.status_code == 422, start
        assert error_code(response) == "OUTSIDE_WORKING_HOURS"


def test_last_slot_of_the_day_is_bookable(book):
    assert book(start_at=at(4, 16, 30)).status_code == 201


def test_slot_must_start_on_the_half_hour(book):
    response = book(start_at=at(4, 9, 15))
    assert response.status_code == 422
    assert error_code(response) == "SLOT_NOT_ALIGNED"


def test_unknown_doctor_and_patient_return_404(book):
    response = book(doctor_id=99)
    assert response.status_code == 404
    assert error_code(response) == "DOCTOR_NOT_FOUND"
    response = book(patient_id=99)
    assert response.status_code == 404
    assert error_code(response) == "PATIENT_NOT_FOUND"


def test_bad_body_returns_field_errors(client):
    response = client.post("/appointments", json={"doctor_id": 1, "start_at": "tomorrow"})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    fields = {f["field"] for f in body["fields"]}
    assert {"patient_id", "start_at"} <= fields


def test_availability_lists_free_slots(client):
    response = client.get("/doctors/1/availability", params={"date": "2027-01-04"})
    assert response.status_code == 200
    body = response.json()
    assert body["timezone"] == "Africa/Nairobi"
    starts = [s["start_at"] for s in body["slots"]]
    assert starts[0] == at(4, 8)
    assert starts[-1] == at(4, 16, 30)
    assert at(4, 12, 30) not in starts
    assert at(4, 13) not in starts
    assert len(starts) == 16


def test_availability_hides_booked_slots(client, book):
    book(start_at=at(4, 9))
    starts = [s["start_at"] for s in client.get("/doctors/1/availability?date=2027-01-04").json()["slots"]]
    assert at(4, 9) not in starts
    assert len(starts) == 15


def test_availability_hides_slots_inside_the_lead_time(client, clock):
    clock.now = clock.now.replace(hour=9, minute=10)
    starts = [s["start_at"] for s in client.get("/doctors/1/availability?date=2027-01-04").json()["slots"]]
    assert starts[0] == at(4, 10, 30)


def test_availability_on_a_day_off_is_empty(client):
    response = client.get("/doctors/2/availability", params={"date": "2027-01-09"})
    assert response.status_code == 200
    assert response.json()["slots"] == []


def test_availability_for_past_day_is_empty(client):
    assert client.get("/doctors/1/availability?date=2027-01-01").json()["slots"] == []


def test_availability_needs_a_valid_date(client):
    assert client.get("/doctors/1/availability").status_code == 422
    assert client.get("/doctors/1/availability?date=2027-02-30").status_code == 422


def test_availability_for_unknown_doctor(client):
    response = client.get("/doctors/99/availability?date=2027-01-04")
    assert response.status_code == 404


def test_cancel_frees_the_slot(client, book):
    appointment = book().json()
    response = client.patch(f"/appointments/{appointment['id']}/cancel", json={"reason": "Feeling better"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["cancel_reason"] == "Feeling better"
    assert body["cancelled_at"] is not None
    starts = [s["start_at"] for s in client.get("/doctors/1/availability?date=2027-01-04").json()["slots"]]
    assert at(4, 9) in starts
    assert book(patient_id=2).status_code == 201


def test_cancel_twice_is_an_error(client, book):
    appointment = book().json()
    client.patch(f"/appointments/{appointment['id']}/cancel", json={"reason": "Travelling"})
    response = client.patch(f"/appointments/{appointment['id']}/cancel", json={"reason": "Travelling"})
    assert response.status_code == 409
    assert error_code(response) == "ALREADY_CANCELLED"


def test_cancel_needs_a_reason(client, book):
    appointment = book().json()
    for body in ({}, {"reason": ""}, {"reason": "   "}):
        response = client.patch(f"/appointments/{appointment['id']}/cancel", json=body)
        assert response.status_code == 422


def test_cancel_unknown_appointment(client):
    response = client.patch("/appointments/999/cancel", json={"reason": "No longer needed"})
    assert response.status_code == 404
    assert error_code(response) == "APPOINTMENT_NOT_FOUND"


def test_cannot_cancel_after_start(client, book, clock):
    appointment = book().json()
    clock.now = clock.now + timedelta(hours=2, minutes=5)
    response = client.patch(f"/appointments/{appointment['id']}/cancel", json={"reason": "Too late"})
    assert response.status_code == 409
    assert error_code(response) == "APPOINTMENT_STARTED"


def test_reschedule_moves_and_frees_old_slot(client, book):
    appointment = book().json()
    response = client.patch(f"/appointments/{appointment['id']}/reschedule", json={"start_at": at(4, 11)})
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == appointment["id"]
    assert body["start_at"] == at(4, 11)
    assert body["end_at"] == at(4, 11, 30)
    starts = [s["start_at"] for s in client.get("/doctors/1/availability?date=2027-01-04").json()["slots"]]
    assert at(4, 9) in starts
    assert at(4, 11) not in starts


def test_reschedule_to_another_day(client, book):
    appointment = book().json()
    response = client.patch(f"/appointments/{appointment['id']}/reschedule", json={"start_at": at(9, 10)})
    assert response.status_code == 200
    assert response.json()["start_at"] == at(9, 10)


def test_reschedule_cancelled_is_an_error(client, book):
    appointment = book().json()
    client.patch(f"/appointments/{appointment['id']}/cancel", json={"reason": "Travelling"})
    response = client.patch(f"/appointments/{appointment['id']}/reschedule", json={"start_at": at(4, 11)})
    assert response.status_code == 409
    assert error_code(response) == "APPOINTMENT_CANCELLED"


def test_reschedule_into_taken_slot(client, book):
    first = book(patient_id=1, start_at=at(4, 9)).json()
    book(patient_id=2, start_at=at(4, 10))
    response = client.patch(f"/appointments/{first['id']}/reschedule", json={"start_at": at(4, 10)})
    assert response.status_code == 409
    assert error_code(response) == "SLOT_TAKEN"
    assert client.get(f"/appointments/{first['id']}").json()["start_at"] == at(4, 9)


def test_reschedule_is_validated_like_a_new_booking(client, book):
    appointment = book().json()
    url = f"/appointments/{appointment['id']}/reschedule"
    assert error_code(client.patch(url, json={"start_at": at(1, 9)})) == "SLOT_IN_PAST"
    assert error_code(client.patch(url, json={"start_at": at(4, 7, 30)})) == "TOO_SOON"
    assert error_code(client.patch(url, json={"start_at": at(4, 18)})) == "OUTSIDE_WORKING_HOURS"
    assert error_code(client.patch(url, json={"start_at": at(4, 9, 45)})) == "SLOT_NOT_ALIGNED"
    assert error_code(client.patch(url, json={"start_at": at(4, 9)})) == "SAME_SLOT"


def test_reschedule_to_adjacent_slot_does_not_clash_with_itself(client, book):
    appointment = book(start_at=at(4, 9)).json()
    response = client.patch(f"/appointments/{appointment['id']}/reschedule", json={"start_at": at(4, 9, 30)})
    assert response.status_code == 200


def test_patient_upcoming_appointments_sorted(client, book, clock):
    book(patient_id=1, start_at=at(6, 9))
    book(patient_id=1, start_at=at(4, 14))
    cancelled = book(patient_id=1, start_at=at(5, 9)).json()
    client.patch(f"/appointments/{cancelled['id']}/cancel", json={"reason": "Clash"})
    book(patient_id=2, start_at=at(4, 9))
    past = book(patient_id=1, start_at=at(4, 8)).json()

    clock.now = clock.now.replace(hour=9)
    response = client.get("/patients/1/appointments")
    assert response.status_code == 200
    starts = [a["start_at"] for a in response.json()]
    assert starts == [at(4, 14), at(6, 9)]
    assert past["id"] not in [a["id"] for a in response.json()]


def test_patient_appointments_for_unknown_patient(client):
    assert client.get("/patients/99/appointments").status_code == 404
