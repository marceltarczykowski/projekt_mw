import math

import pytest

import main



def test_get_alerts_empty(client):
    response = client.get("/alerts")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("limit", [0, -1, 501])
def test_get_alerts_invalid_limit_returns_400(client, limit):
    response = client.get(f"/alerts?limit={limit}")

    assert response.status_code == 400
    assert response.json() == {"detail": "Parametr limit musi być z zakresu 1-500"}


def test_get_alerts_non_int_limit_returns_422(client):
    response = client.get("/alerts?limit=abc")

    assert response.status_code == 422




def test_alert_too_many_reservations_triggered(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    metric_before = main.ALERTS_TRIGGERED.labels(rule="too_many_reservations")._value.get()

    for i in range(2):
        resp = client.post(
            "/reservations",
            json={"seat_id": seats[i]["id"], "email": "spam@example.com"},
        )
        assert resp.status_code == 201
    assert client.get("/alerts").json() == []

    third = client.post(
        "/reservations",
        json={"seat_id": seats[2]["id"], "email": "spam@example.com"},
    )
    assert third.status_code == 201

    alerts = client.get("/alerts").json()
    assert len(alerts) == 1
    assert alerts[0]["rule"] == "too_many_reservations"
    assert alerts[0]["email"] == "spam@example.com"
    assert "3 rezerwacji" in alerts[0]["message"]
    assert "created_at" in alerts[0]
    assert main.ALERTS_TRIGGERED.labels(rule="too_many_reservations")._value.get() == metric_before + 1


def test_alert_high_occupancy_triggered(client):
    event = client.get("/events").json()[0]
    seats = client.get(f"/events/{event['id']}/seats").json()
    metric_before = main.ALERTS_TRIGGERED.labels(rule="high_occupancy")._value.get()
    threshold_count = math.ceil(len(seats) * main.ALERT_OCCUPANCY_PERCENT / 100)

    for i in range(threshold_count - 1):
        resp = client.post(
            "/reservations",
            json={"seat_id": seats[i]["id"], "email": f"user{i}@example.com"},
        )
        assert resp.status_code == 201
    assert client.get("/alerts").json() == []

    trigger_idx = threshold_count - 1
    trigger_resp = client.post(
        "/reservations",
        json={"seat_id": seats[trigger_idx]["id"], "email": f"user{trigger_idx}@example.com"},
    )
    assert trigger_resp.status_code == 201

    expected_percent = int(threshold_count * 100 / len(seats))
    alerts = client.get("/alerts?limit=1").json()
    assert len(alerts) == 1
    assert alerts[0]["rule"] == "high_occupancy"
    assert alerts[0]["email"] == f"user{trigger_idx}@example.com"
    assert f"{expected_percent}%" in alerts[0]["message"]
    assert main.ALERTS_TRIGGERED.labels(rule="high_occupancy")._value.get() == metric_before + 1
