import psycopg

import main


def test_get_events(client):
    response = client.get("/events")

    assert response.status_code == 200
    events = response.json()
    assert len(events) == 3
    assert {e["name"] for e in events} == {"Koncert", "Seans filmowy", "Spektakl teatralny"}
    for event in events:
        assert isinstance(event["id"], int)
        assert isinstance(event["name"], str)


def test_get_event_seats(client):
    event_id = client.get("/events").json()[0]["id"]

    response = client.get(f"/events/{event_id}/seats")

    assert response.status_code == 200
    seats = response.json()
    assert len(seats) == 33
    assert [s["label"] for s in seats] == [
        f"{row}{num}" for row in ("A", "B", "C") for num in range(1, 12)
    ]
    assert all(isinstance(s["id"], int) and s["reserved"] is False for s in seats)


def test_get_event_seats_not_found(client):
    response = client.get("/events/999999/seats")

    assert response.status_code == 404
    assert response.json() == {"detail": "Event not found"}


def test_get_event_seats_invalid_id(client):
    response = client.get("/events/abc/seats")

    assert response.status_code == 422


def test_get_event_seats_uses_cache(client):
    event_id = client.get("/events").json()[0]["id"]
    hits_before = main.CACHE_HITS._value.get()
    misses_before = main.CACHE_MISSES._value.get()

    first = client.get(f"/events/{event_id}/seats")
    assert first.status_code == 200
    assert main.CACHE_MISSES._value.get() == misses_before + 1
    assert f"seats:{event_id}" in main.cache.store

    second = client.get(f"/events/{event_id}/seats")
    assert second.status_code == 200
    assert second.json() == first.json()
    assert main.CACHE_HITS._value.get() == hits_before + 1



def test_health_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_db_unavailable(client, monkeypatch):
    def broken_conn():
        raise psycopg.OperationalError("connection failed")

    monkeypatch.setattr(main, "get_conn", broken_conn)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}




def test_get_metrics(client):
    response = client.get("/metrics")

    assert response.status_code == 200
    body = response.text
    assert "reservations_created_total" in body
    assert "reservations_deleted_total" in body
    assert "seats_cache_hits_total" in body
    assert "seats_cache_misses_total" in body
    assert "alerts_triggered_total" in body
