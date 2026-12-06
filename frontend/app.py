import streamlit as st
import requests
import os

BACKEND_URL = os.environ["BACKEND_URL"]
uzytkownik = st.sidebar.text_input("Twój e-mail (zapisywany w historii zmian)")
NAGLOWKI = {"X-User": uzytkownik} if uzytkownik else {}


def widok_rezerwacji():
    st.title("Rezerwacja biletów")

    if "komunikat" in st.session_state:
        st.success(st.session_state.pop("komunikat"))

    try:
        response = requests.get(f"{BACKEND_URL}/events", timeout=5)
        response.raise_for_status()
        events = response.json()
    except requests.exceptions.RequestException as e:
        st.error(f"Błąd połączenia z backendem.\nSzczegóły: {e}")
        st.stop()

    if not events:
        st.info("Brak dostępnych wydarzeń.")
        st.stop()

    st.dataframe(events)
    event = st.selectbox("Wydarzenie", events, format_func=lambda e: e["name"])

    try:
        seats_resp = requests.get(f"{BACKEND_URL}/events/{event['id']}/seats", timeout=5)
        seats_resp.raise_for_status()
        seats = seats_resp.json()
    except requests.exceptions.RequestException as e:
        st.error(f"Nie udało się pobrać listy miejsc.\nSzczegóły: {e}")
        st.stop()

    st.dataframe([
        {"Miejsce": s["label"], "Status": "zajęte" if s["reserved"] else "wolne"}
        for s in seats
    ])

    free = [s for s in seats if not s["reserved"]]
    if not free:
        st.info("Brak wolnych miejsc")
        return

    seat = st.selectbox("Wybierz miejsce", free, format_func=lambda s: s["label"])
    email = st.text_input("E-mail")

    if st.button("Zarezerwuj"):
        try:
            r = requests.post(
                f"{BACKEND_URL}/reservations",
                json={"seat_id": seat["id"], "email": email},
                headers={"X-User": email},
                timeout=5,
            )
        except requests.exceptions.RequestException as e:
            st.error(f"Błąd połączenia: {e}")
            return

        if r.status_code == 201:
            st.session_state["komunikat"] = (
                f"Zarezerwowano miejsce {seat['label']} (nr rezerwacji {r.json()['id']})"
            )
            st.rerun()
        elif r.status_code in (400, 404, 409):
            st.error(r.json().get("detail", "Błąd rezerwacji"))
        else:
            st.error("Błąd rezerwacji")


def widok_listy_rezerwacji():
    st.title("Lista rezerwacji")

    if "komunikat" in st.session_state:
        st.success(st.session_state.pop("komunikat"))

    try:
        response = requests.get(f"{BACKEND_URL}/reservations", timeout=5)
        response.raise_for_status()
        reservations = response.json()
    except requests.exceptions.RequestException as e:
        st.error(f"Nie udało się pobrać rezerwacji.\nSzczegóły: {e}")
        st.stop()

    if not reservations:
        st.info("Brak aktywnych rezerwacji.")
        return

    st.dataframe([
        {
            "ID": r["id"],
            "Wydarzenie": r["name"],
            "Miejsce": r["label"],
            "E-mail": r["email"],
            "Data": r["created_at"],
        }
        for r in reservations
    ])

    st.subheader("Anulowanie rezerwacji")
    selected = st.selectbox(
        "Wybierz rezerwację do usunięcia",
        reservations,
        format_func=lambda r: f"#{r['id']} – {r['name']} ({r['label']}, {r['email']})",
    )

    if st.button("Anuluj rezerwację"):
        try:
            r = requests.delete(f"{BACKEND_URL}/reservations/{selected['id']}",headers=NAGLOWKI, timeout=5)
        except requests.exceptions.RequestException as e:
            st.error(f"Błąd połączenia: {e}")
            return

        if r.status_code == 200:
            st.session_state["komunikat"] = f"Usunięto rezerwację #{selected['id']}"
            st.rerun()
        else:
            st.error(r.json().get("detail", "Nie udało się usunąć rezerwacji"))



AKCJE = {"created": "dodano", "updated": "zmieniono", "deleted": "usunięto"}


def widok_historii():
    st.title("Historia zmian rezerwacji")

    numer = st.number_input("Numer rezerwacji", min_value=1, value=1, step=1)

    try:
        r = requests.get(f"{BACKEND_URL}/reservations/{int(numer)}/history", timeout=5)
    except requests.exceptions.RequestException as e:
        st.error(f"Błąd połączenia: {e}")
        return

    if r.status_code == 404:
        st.info("Brak historii dla tej rezerwacji.")
        return
    if not r.ok:
        st.error("Nie udało się pobrać historii.")
        return

    st.dataframe([
        {
            "Kiedy": w["changed_at"],
            "Kto": w["changed_by"],
            "Akcja": AKCJE.get(w["action"], w["action"]),
            "Przed": str(w["old_data"]) if w["old_data"] else "-",
            "Po": str(w["new_data"]) if w["new_data"] else "-",
        }
        for w in r.json()
    ])


REGULY = {
    "too_many_reservations": "Masowe rezerwacje",
    "high_occupancy": "Wysokie obłożenie",
}


def widok_alertow():
    st.title("Alerty i detekcja anomalii")

    try:
        r = requests.get(f"{BACKEND_URL}/alerts", timeout=5)
        r.raise_for_status()
        alerts = r.json()
    except requests.exceptions.RequestException as e:
        st.error(f"Nie udało się pobrać alertów.\nSzczegóły: {e}")
        return

    if not alerts:
        st.info("Brak zarejestrowanych alertów.")
        return

    st.warning(f"Liczba wykrytych alertów: {len(alerts)}")
    st.dataframe([
        {
            "ID": a["id"],
            "Kiedy": a["created_at"],
            "Reguła": REGULY.get(a["rule"], a["rule"]),
            "E-mail": a["email"],
            "Opis": a["message"],
        }
        for a in alerts
    ])


NAGLOWKI = {"X-User": uzytkownik} if uzytkownik else {}

strona = st.sidebar.radio(
    "Nawigacja",
    ["Rezerwacja miejsc", "Lista rezerwacji", "Historia zmian", "Alerty"],
)

if strona == "Rezerwacja miejsc":
    widok_rezerwacji()
elif strona == "Lista rezerwacji":
    widok_listy_rezerwacji()
elif strona == "Historia zmian":
    widok_historii()
else:
    widok_alertow()