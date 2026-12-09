from flask import Flask, jsonify, render_template, request
import requests, os, datetime

app = Flask(__name__)
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()

# ESPN's public scoreboard endpoints are used for schedules/results.
# Availability and fields can change; this is an unofficial feed, not a guaranteed SLA.
SPORTS = {
    "NFL": ("football", "nfl"),
    "College Football": ("football", "college-football"),
    "NBA": ("basketball", "nba"),
    "Men's College Basketball": ("basketball", "mens-college-basketball"),
    "Women's College Basketball": ("basketball", "womens-college-basketball"),
    "WNBA": ("basketball", "wnba"),
    "MLB": ("baseball", "mlb"),
    "NHL": ("hockey", "nhl"),
    "MLS": ("soccer", "usa.1"),
}
ODDS_SPORT_KEYS = {
    "NFL":"americanfootball_nfl",
    "College Football":"americanfootball_ncaaf",
    "NBA":"basketball_nba",
    "Men's College Basketball":"basketball_ncaab",
    "WNBA":"basketball_wnba",
    "MLB":"baseball_mlb",
    "NHL":"icehockey_nhl",
    "MLS":"soccer_usa_mls",
}

def score_probability(home, away):
    # Conservative heuristic, not a trained predictive model.
    # Uses score differential only for in-progress/completed events.
    if home is None or away is None:
        return None
    diff = home - away
    p = 1 / (1 + 10 ** (-diff / 12))
    return round(p * 100, 1)

@app.get("/")
def index():
    return render_template("index.html", sports=list(SPORTS.keys()))

@app.get("/api/games")
def games():
    sport = request.args.get("sport", "NBA")
    if sport not in SPORTS:
        return jsonify({"error":"Unsupported sport"}), 400
    category, league = SPORTS[sport]
    date = request.args.get("date") or datetime.date.today().strftime("%Y%m%d")
    url = f"https://site.api.espn.com/apis/site/v2/sports/{category}/{league}/scoreboard"
    try:
        r = requests.get(url, params={"dates": date}, timeout=12,
                         headers={"User-Agent":"SportsResearchDashboard/1.0"})
        r.raise_for_status()
        payload = r.json()
        out = []
        for event in payload.get("events", []):
            comp = (event.get("competitions") or [{}])[0]
            competitors = comp.get("competitors") or []
            teams = {}
            for c in competitors:
                side = c.get("homeAway", "")
                team = c.get("team", {})
                teams[side] = {
                    "name": team.get("displayName") or team.get("name") or "Unknown",
                    "record": c.get("records", [{}])[0].get("summary") if c.get("records") else None,
                    "score": c.get("score"),
                    "winner": c.get("winner", False)
                }
            home, away = teams.get("home", {}), teams.get("away", {})
            status = (comp.get("status") or {}).get("type", {})
            out.append({
                "id": event.get("id"),
                "name": event.get("name"),
                "date": event.get("date"),
                "status": status.get("detail") or status.get("description") or "Scheduled",
                "completed": bool(status.get("completed")),
                "home": home, "away": away,
                "venue": (comp.get("venue") or {}).get("fullName"),
                "source": "ESPN public scoreboard"
            })
        return jsonify({"sport":sport, "date":date, "games":out,
                        "note":"Schedule/score feed only. Injuries, H2H and odds require verified data sources."})
    except Exception as e:
        return jsonify({"error":f"Scoreboard feed unavailable: {e}", "games":[]}), 502

@app.get("/api/odds")
def odds():
    sport = request.args.get("sport", "NBA")
    key = ODDS_API_KEY or request.args.get("key", "").strip()
    odds_key = ODDS_SPORT_KEYS.get(sport)
    if not odds_key:
        return jsonify({"error":"Odds feed not mapped for this sport.", "odds":[]}), 400
    if not key:
        return jsonify({"error":"No Odds API key configured. Add ODDS_API_KEY to your environment. The free plan/limits are controlled by the provider.", "odds":[]})
    try:
        r = requests.get(f"https://api.the-odds-api.com/v4/sports/{odds_key}/odds/",
            params={"apiKey":key, "regions":"us", "markets":"h2h", "oddsFormat":"american"},
            timeout=12)
        if r.status_code == 401:
            return jsonify({"error":"Odds API rejected the key. Check it in your provider account.", "odds":[]}), 401
        r.raise_for_status()
        data = r.json()
        return jsonify({"odds":data, "remaining_requests":r.headers.get("x-requests-remaining"),
                        "source":"The Odds API"})
    except Exception as e:
        return jsonify({"error":f"Odds feed unavailable: {e}", "odds":[]}), 502

@app.get("/health")
def health():
    return jsonify({"ok":True})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
