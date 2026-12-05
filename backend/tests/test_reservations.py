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
