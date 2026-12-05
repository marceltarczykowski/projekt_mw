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




def test_patch_reservation_email_only(client):
    event = client.get("/events").json()[0]
    seat = client.get(f"/events/{event['id']}/seats").json()[0]
    created = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "stary@example.com"},
    ).json()

    response = client.patch(
        f"/reservations/{created['id']}",
        json={"email": "nowy@example.com"},
        headers={"X-User": "admin@example.com"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["seat_id"] == seat["id"]
    assert body["email"] == "nowy@example.com"


def test_patch_reservation_seat_only(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    seat_1, seat_2 = seats[0]["id"], seats[1]["id"]
    created = client.post(
        "/reservations",
        json={"seat_id": seat_1, "email": "jan@example.com"},
    ).json()

    response = client.patch(
        f"/reservations/{created['id']}",
        json={"seat_id": seat_2},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["seat_id"] == seat_2
    assert body["email"] == "jan@example.com"

    seat_map = {s["id"]: s["reserved"] for s in client.get(f"/events/{event['id']}/seats").json()}
    assert seat_map[seat_1] is False
    assert seat_map[seat_2] is True


def test_patch_reservation_both_fields(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    seat_1, seat_2 = seats[0]["id"], seats[1]["id"]
    created = client.post(
        "/reservations",
        json={"seat_id": seat_1, "email": "stary@example.com"},
    ).json()

    response = client.patch(
        f"/reservations/{created['id']}",
        json={"seat_id": seat_2, "email": "nowy@example.com"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["seat_id"] == seat_2
    assert body["email"] == "nowy@example.com"


@pytest.mark.parametrize(
    "payload, expected_detail",
    [
        ({}, "Podaj seat_id i/lub email"),
        ({"nieznane_pole": 123}, "Podaj seat_id i/lub email"),
        ({"email": "ok@example.com", "extra": "x"}, "Podaj seat_id i/lub email"),
        ({"seat_id": "abc"}, "Pole seat_id musi być liczbą całkowitą"),
        ({"seat_id": 2.5}, "Pole seat_id musi być liczbą całkowitą"),
        ({"seat_id": None}, "Pole seat_id musi być liczbą całkowitą"),
        ({"email": "zly-email"}, "Niepoprawny format adresu e-mail"),
        ({"email": "bez@kropki"}, "Niepoprawny format adresu e-mail"),
        ({"email": 999}, "Niepoprawny format adresu e-mail"),
    ],
)
def test_patch_reservation_validation_errors(client, payload, expected_detail):
    event = client.get("/events").json()[0]
    seat = client.get(f"/events/{event['id']}/seats").json()[0]
    created = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "jan@example.com"},
    ).json()

    response = client.patch(f"/reservations/{created['id']}", json=payload)

    assert response.status_code == 400
    assert response.json() == {"detail": expected_detail}


def test_patch_reservation_not_found(client):
    response = client.patch("/reservations/999999", json={"email": "nowy@example.com"})

    assert response.status_code == 404
    assert response.json() == {"detail": "Rezerwacja o podanym ID nie istnieje"}


def test_patch_reservation_new_seat_not_found(client):
    event = client.get("/events").json()[0]
    seat = client.get(f"/events/{event['id']}/seats").json()[0]
    created = client.post(
        "/reservations",
        json={"seat_id": seat["id"], "email": "jan@example.com"},
    ).json()

    response = client.patch(f"/reservations/{created['id']}", json={"seat_id": 999999})

    assert response.status_code == 404
    assert response.json() == {"detail": "Miejsce o podanym ID nie istnieje"}


def test_patch_reservation_conflict(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    seat_1, seat_2 = seats[0]["id"], seats[1]["id"]

    client.post("/reservations", json={"seat_id": seat_1, "email": "pierwszy@example.com"})
    res_2 = client.post(
        "/reservations",
        json={"seat_id": seat_2, "email": "drugi@example.com"},
    ).json()

    response = client.patch(f"/reservations/{res_2['id']}", json={"seat_id": seat_1})

    assert response.status_code == 409
    assert response.json() == {"detail": "To miejsce jest już zarezerwowane"}

    # Oryginalna rezerwacja pozostaje bez zmian
    unchanged = client.get(f"/reservations/{res_2['id']}").json()
    assert unchanged["label"] == seats[1]["label"]
    assert unchanged["email"] == "drugi@example.com"


def test_patch_reservation_invalid_id(client):
    response = client.patch("/reservations/abc", json={"email": "nowy@example.com"})

    assert response.status_code == 422



def test_reservation_history_full_lifecycle(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    seat_1, seat_2 = seats[0]["id"], seats[1]["id"]

    created = client.post(
        "/reservations",
        json={"seat_id": seat_1, "email": "jan@example.com"},
        headers={"X-User": "jan@example.com"},
    ).json()
    res_id = created["id"]

    patch_resp = client.patch(
        f"/reservations/{res_id}",
        json={"seat_id": seat_2, "email": "nowy@example.com"},
        headers={"X-User": "admin"},
    )
    assert patch_resp.status_code == 200
    delete_resp = client.delete(f"/reservations/{res_id}")
    assert delete_resp.status_code == 200

    response = client.get(f"/reservations/{res_id}/history")

    assert response.status_code == 200
    entries = response.json()
    assert len(entries) == 3
    assert [e["action"] for e in entries] == ["created", "updated", "deleted"]
    assert entries[0]["id"] < entries[1]["id"] < entries[2]["id"]

    assert entries[0]["changed_by"] == "jan@example.com"
    assert entries[0]["old_data"] is None
    assert entries[0]["new_data"] == {"seat_id": seat_1, "email": "jan@example.com"}

    assert entries[1]["changed_by"] == "admin"
    assert entries[1]["old_data"] == {"seat_id": seat_1, "email": "jan@example.com"}
    assert entries[1]["new_data"] == {"seat_id": seat_2, "email": "nowy@example.com"}

    assert entries[2]["changed_by"] == "anonymous"
    assert entries[2]["old_data"] == {"seat_id": seat_2, "email": "nowy@example.com"}
    assert entries[2]["new_data"] is None

    for entry in entries:
        assert "changed_at" in entry


def test_reservation_history_not_found(client):
    response = client.get("/reservations/999999/history")

    assert response.status_code == 404
    assert response.json() == {"detail": "Brak historii dla rezerwacji o podanym ID"}


def test_reservation_history_invalid_id(client):
    response = client.get("/reservations/abc/history")

    assert response.status_code == 422
