from flask import Flask, render_template, request
import sqlite3
import requests
import json
from datetime import datetime

app = Flask(__name__)

DB_NAME = "db.sqlite"

# ===============================
# CONFIG
# ===============================
OPENWEATHER_API_KEY = "YOUR_OPENWEATHER_API_KEY"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.2:latest"


# ===============================
# DATABASE
# ===============================

def init_db():
    conn = sqlite3.connect(DB_NAME)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS trips(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        destination TEXT,
        budget TEXT,
        days INTEGER,
        weather_summary TEXT,
        itinerary TEXT,
        packing_list TEXT,
        hotel_email TEXT,
        created_at TEXT
    )
    """)

    conn.commit()
    conn.close()


init_db()


# ===============================
# WEATHER
# ===============================

def get_weather(destination):
    try:
        url = (
            f"https://api.openweathermap.org/data/2.5/weather"
            f"?q={destination}"
            f"&appid={OPENWEATHER_API_KEY}"
            f"&units=metric"
        )

        res = requests.get(url, timeout=10)
        data = res.json()

        temp = data["main"]["temp"]
        desc = data["weather"][0]["description"]

        return f"{temp}°C, {desc}"

    except Exception:
        return "Weather unavailable. Assume moderate seasonal conditions."


# ===============================
# GEOCODING
# ===============================

def get_location_info(destination):
    try:
        headers = {
            "User-Agent": "TravelPlannerApp"
        }

        geo_url = (
            f"https://nominatim.openstreetmap.org/search"
            f"?q={destination}&format=json&limit=1"
        )

        geo = requests.get(
            geo_url,
            headers=headers,
            timeout=10
        ).json()

        if not geo:
            return None

        lat = geo[0]["lat"]
        lon = geo[0]["lon"]

        overpass_query = f"""
        [out:json];
        (
          node(around:5000,{lat},{lon})["tourism"];
        );
        out;
        """

        overpass = requests.post(
            "https://overpass-api.de/api/interpreter",
            data=overpass_query,
            timeout=20
        ).json()

        pois = []

        for item in overpass.get("elements", [])[:10]:
            tags = item.get("tags", {})
            name = tags.get("name")

            if name:
                pois.append(name)

        return {
            "lat": lat,
            "lon": lon,
            "pois": pois
        }

    except Exception:
        return None


# ===============================
# OLLAMA
# ===============================

def generate_plan(destination, budget, days,
                  weather_summary, pois):

    poi_text = ", ".join(pois) if pois else "No POI data available"

    prompt = f"""
You are an expert travel planner.

Destination: {destination}
Budget: {budget}
Number of Days: {days}

Weather:
{weather_summary}

Nearby Attractions:
{poi_text}

Generate exactly three sections.

SECTION 1: ITINERARY
Create a detailed day-by-day itinerary.

SECTION 2: PACKING LIST
Create a weather-appropriate packing list.

SECTION 3: HOTEL EMAIL
Create a polite hotel inquiry email asking about room
availability and pricing.

Use clear headings:
ITINERARY
PACKING LIST
HOTEL EMAIL
"""

    try:

        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False
            },
            timeout=120
        )

        data = response.json()

        text = data.get("response", "")

        itinerary = ""
        packing = ""
        email = ""

        current = None

        for line in text.splitlines():

            upper = line.upper()

            if "ITINERARY" in upper:
                current = "itinerary"
                continue

            if "PACKING LIST" in upper:
                current = "packing"
                continue

            if "HOTEL EMAIL" in upper:
                current = "email"
                continue

            if current == "itinerary":
                itinerary += line + "\n"

            elif current == "packing":
                packing += line + "\n"

            elif current == "email":
                email += line + "\n"

        return itinerary, packing, email

    except Exception:

        return (
            "AI itinerary unavailable.",
            "Packing list unavailable.",
            "Hotel email unavailable."
        )


# ===============================
# SAVE TRIP
# ===============================

def save_trip(
        destination,
        budget,
        days,
        weather,
        itinerary,
        packing,
        email):

    conn = sqlite3.connect(DB_NAME)

    conn.execute("""
    INSERT INTO trips(
        destination,
        budget,
        days,
        weather_summary,
        itinerary,
        packing_list,
        hotel_email,
        created_at
    )
    VALUES(?,?,?,?,?,?,?,?)
    """, (
        destination,
        budget,
        days,
        weather,
        itinerary,
        packing,
        email,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    conn.commit()
    conn.close()


# ===============================
# GET TRIPS
# ===============================

def get_trips():
    conn = sqlite3.connect(DB_NAME)

    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT *
        FROM trips
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    return rows


# ===============================
# ROUTES
# ===============================

@app.route("/")
def index():

    trips = get_trips()

    return render_template(
        "index.html",
        trips=trips
    )


@app.route("/plan", methods=["POST"])
def plan():

    destination = request.form["destination"]
    budget = request.form["budget"]
    days = request.form["days"]

    weather_summary = get_weather(destination)

    location = get_location_info(destination)

    pois = []

    if location:
        pois = location["pois"]

    itinerary, packing, email = generate_plan(
        destination,
        budget,
        days,
        weather_summary,
        pois
    )

    save_trip(
        destination,
        budget,
        days,
        weather_summary,
        itinerary,
        packing,
        email
    )

    trips = get_trips()

    return render_template(
        "index.html",
        destination=destination,
        budget=budget,
        days=days,
        weather_summary=weather_summary,
        itinerary=itinerary,
        packing=packing,
        email=email,
        trips=trips
    )


if __name__ == "__main__":
    app.run(debug=True)