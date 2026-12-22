from tests.conftest import at


def book_new(client, start=None, name="Wanjiru Kamau", phone="0712 345 678", doctor=1):
    return client.post(
        f"/book/{doctor}/confirm",
        data={"start": start or at(4, 9), "name": name, "phone": phone, "reason": "Check-up"},
        follow_redirects=False,
    )


def test_home_lists_doctors_and_hours(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Dr. Achieng Otieno" in response.text
    assert "Dr. Esther Njeri" in response.text
    assert "Mon – Fri" in response.text
    assert "Closed" in response.text
    assert "<script" not in response.text
    assert "Mon · Tue · Wed" in response.text
    assert "Â" not in response.text


def test_slot_page_shows_free_times(client, book):
    book(start_at=at(4, 9))
    response = client.get("/book/1?day=2027-01-04")
    assert response.status_code == 200
    assert ">08:00<" in response.text
    assert ">09:00<" not in response.text
    assert ">09:30<" in response.text


def test_slot_page_for_unknown_doctor(client):
    assert client.get("/book/99").status_code == 404


def test_new_patient_books_and_is_remembered(client):
    response = book_new(client)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/my-appointments?booked=")
    page = client.get(response.headers["location"])
    assert "Your appointment is booked." in page.text
    assert "Dr. Achieng Otieno" in page.text
    assert "09:00" in page.text
    assert "Wanjiru Kamau" in page.text


def test_returning_patient_by_phone_reuses_record(client):
    response = book_new(client, name="Faith Akinyi", phone="+254700000001")
    assert response.status_code == 303
    page = client.get("/my-appointments")
    assert "Faith Akinyi" in page.text
    assert client.get("/patients/1/appointments").json()[0]["start_at"] == at(4, 9)


def test_phone_under_another_name_is_refused(client):
    response = book_new(client, name="Someone Else", phone="+254700000001")
    assert response.status_code == 409
    assert "registered under a different name" in response.text


def test_bad_phone_is_refused(client):
    response = book_new(client, phone="12")
    assert response.status_code == 422
    assert "valid phone number" in response.text


def test_taken_slot_shows_error(client, book):
    book(patient_id=2, start_at=at(4, 9))
    response = book_new(client)
    assert response.status_code == 409
    assert "already booked" in response.text


def test_find_my_appointments(client, book):
    book(patient_id=1, start_at=at(4, 10))
    miss = client.post("/my-appointments/find", data={"name": "Faith Akinyi", "phone": "0700"})
    assert miss.status_code == 404
    hit = client.post(
        "/my-appointments/find", data={"name": "faith akinyi", "phone": "+254700000001"}, follow_redirects=True
    )
    assert hit.status_code == 200
    assert "10:00" in hit.text


def test_cancel_from_the_page(client):
    book_new(client)
    appointment_id = client.get("/patients/4/appointments").json()[0]["id"]
    short = client.post(f"/my-appointments/{appointment_id}/cancel", data={"reason": "no"})
    assert short.status_code == 422
    done = client.post(
        f"/my-appointments/{appointment_id}/cancel", data={"reason": "Feeling better"}, follow_redirects=True
    )
    assert "Your appointment has been cancelled." in done.text
    assert client.get(f"/appointments/{appointment_id}").json()["status"] == "cancelled"


def test_move_from_the_page(client):
    book_new(client)
    appointment_id = client.get("/patients/4/appointments").json()[0]["id"]
    slots = client.get(f"/book/1?day=2027-01-04&move={appointment_id}")
    assert "Moving your appointment" in slots.text
    done = client.post(f"/my-appointments/{appointment_id}/move", data={"start": at(4, 11)}, follow_redirects=True)
    assert "Your appointment has been moved." in done.text
    assert client.get(f"/appointments/{appointment_id}").json()["start_at"] == at(4, 11)


def test_cannot_touch_someone_elses_appointment(client, book):
    other = book(patient_id=2, start_at=at(4, 10)).json()
    book_new(client)
    assert client.get(f"/my-appointments/{other['id']}/cancel").status_code == 404
    response = client.post(f"/my-appointments/{other['id']}/cancel", data={"reason": "Not mine"})
    assert response.status_code == 404
    assert client.get(f"/appointments/{other['id']}").json()["status"] == "booked"


def test_sign_out_forgets_the_patient(client):
    book_new(client)
    client.post("/sign-out")
    assert "Show my appointments" in client.get("/my-appointments").text


def test_stylesheet_and_photos_are_served(client):
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/img/hero.jpg").headers["content-type"] == "image/jpeg"


def test_slot_page_opens_on_first_day_with_free_times(client, clock):
    clock.now = clock.now.replace(hour=18)
    response = client.get("/book/1")
    assert "Tuesday 05 January" in response.text
    assert ">08:00<" in response.text


def test_api_reference_replaces_swagger(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "swagger" not in response.text.lower()
    assert "<script" not in response.text
    for title in ("Book a slot", "Free slots for a day", "Cancel an appointment", "Move an appointment"):
        assert title in response.text
    assert "SLOT_NOT_ALIGNED" in response.text
    assert "curl -X POST" in response.text
    assert "greater than 0.0" not in response.text
    assert "greater than 0" in response.text
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 200
