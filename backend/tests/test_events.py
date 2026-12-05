def test_get_events(client):
    response = client.get("/events")

    assert response.status_code == 200
    events = response.json()
    assert len(events) == 2
    assert {e["name"] for e in events} == {"Koncert", "Seans filmowy"}
    for event in events:
        assert isinstance(event["id"], int)
        assert isinstance(event["name"], str)

