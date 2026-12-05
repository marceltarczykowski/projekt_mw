import pytest


def test_get_reservations_empty(client):
    response = client.get("/reservations")

    assert response.status_code == 200
    assert response.json() == []


def test_get_reservations_returns_list(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()

    first = client.post(
        "/reservations",
        json={"seat_id": seats[0]["id"], "email": "pierwszy@example.com"},
    )
    second = client.post(
        "/reservations",
        json={"seat_id": seats[1]["id"], "email": "drugi@example.com"},
    )
    assert first.status_code == 201
    assert second.status_code == 201

    response = client.get("/reservations")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 2
    assert items[0]["id"] == first.json()["id"]
    assert items[0]["email"] == "pierwszy@example.com"
    assert items[0]["label"] == seats[0]["label"]
    assert items[0]["name"] == event["name"]
    assert "created_at" in items[0]

    assert items[1]["id"] == second.json()["id"]
    assert items[1]["email"] == "drugi@example.com"
    assert items[1]["label"] == seats[1]["label"]
    assert items[0]["id"] < items[1]["id"]

def test_post_reservation_success(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    seat_id = seats[0]["id"]

    response = client.post(
        "/reservations",
        json={"seat_id": seat_id, "email": "jan@example.com"},
        headers={"X-User": "jan@example.com"},
    )

    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], int)
    assert body["seat_id"] == seat_id
    assert body["email"] == "jan@example.com"
    assert "created_at" in body

    updated_seats = client.get(f"/events/{event['id']}/seats").json()
    seat_map = {s["id"]: s["reserved"] for s in updated_seats}
    assert seat_map[seat_id] is True


@pytest.mark.parametrize(
    "payload, expected_detail",
    [
        ({}, "Brak wymaganych pól: seat_id oraz email"),
        ({"seat_id": 1}, "Brak wymaganych pól: seat_id oraz email"),
        ({"email": "jan@example.com"}, "Brak wymaganych pól: seat_id oraz email"),
        ({"seat_id": "1", "email": "jan@example.com"}, "Pole seat_id musi być liczbą całkowitą"),
        ({"seat_id": 1.5, "email": "jan@example.com"}, "Pole seat_id musi być liczbą całkowitą"),
        ({"seat_id": None, "email": "jan@example.com"}, "Pole seat_id musi być liczbą całkowitą"),
        ({"seat_id": 1, "email": "niepoprawny"}, "Niepoprawny format adresu e-mail"),
        ({"seat_id": 1, "email": "jan@domena"}, "Niepoprawny format adresu e-mail"),
        ({"seat_id": 1, "email": "jan.domena"}, "Niepoprawny format adresu e-mail"),
        ({"seat_id": 1, "email": 12345}, "Niepoprawny format adresu e-mail"),
    ],
)
def test_post_reservation_validation_errors(client, payload, expected_detail):
    response = client.post("/reservations", json=payload)

    assert response.status_code == 400
    assert response.json() == {"detail": expected_detail}


def test_post_reservation_invalid_body_type(client):
    response = client.post("/reservations", json=["niepoprawne", "cialo"])

    assert response.status_code == 422


def test_post_reservation_seat_not_found(client):
    response = client.post(
        "/reservations",
        json={"seat_id": 999999, "email": "jan@example.com"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Miejsce o podanym ID nie istnieje"}


def test_post_reservation_conflict(client):
    event = client.get("/events").json()[0]
    seat_id = client.get(f"/events/{event['id']}/seats").json()[0]["id"]

    first = client.post(
        "/reservations",
        json={"seat_id": seat_id, "email": "pierwszy@example.com"},
    )
    assert first.status_code == 201

    second = client.post(
        "/reservations",
        json={"seat_id": seat_id, "email": "drugi@example.com"},
    )

    assert second.status_code == 409
    assert second.json() == {"detail": "To miejsce jest już zarezerwowane"}




def test_get_reservation_by_id_success(client):
    event = client.get("/events").json()[0]
    seat = client.get(f"/events/{event['id']}/seats").json()[0]
    created = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "anna@example.com"},
    ).json()

    response = client.get(f"/reservations/{created['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["email"] == "anna@example.com"
    assert body["label"] == seat["label"]
    assert body["name"] == event["name"]
    assert "created_at" in body


def test_get_reservation_by_id_not_found(client):
    response = client.get("/reservations/999999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Rezerwacja o podanym ID nie istnieje"}


def test_get_reservation_by_id_invalid_id(client):
    response = client.get("/reservations/abc")

    assert response.status_code == 422


# --- DELETE /reservations/{reservation_id} ---


def test_delete_reservation_success(client):
    event = client.get("/events").json()[0]
    seat = client.get(f"/events/{event['id']}/seats").json()[0]
    created = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "jan@example.com"},
    ).json()

    response = client.delete(
        f"/reservations/{created['id']}",
        headers={"X-User": "admin@example.com"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": "Rezerwacja została usunięta",
        "id": created["id"],
    }
    assert client.get(f"/reservations/{created['id']}").status_code == 404

    updated_seats = client.get(f"/events/{event['id']}/seats").json()
    seat_map = {s["id"]: s["reserved"] for s in updated_seats}
    assert seat_map[seat["id"]] is False

    # Zwolnione miejsce można ponownie zarezerwować
    rebook = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "inny@example.com"},
    )
    assert rebook.status_code == 201


def test_delete_reservation_not_found(client):
    response = client.delete("/reservations/999999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Rezerwacja o podanym ID nie istnieje"}


def test_delete_reservation_invalid_id(client):
    response = client.delete("/reservations/abc")

    assert response.status_code == 422
