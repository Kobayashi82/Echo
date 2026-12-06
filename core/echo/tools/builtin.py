"""The tools that come with Echo. Each returns short facts in English for the model (she says them in her own words).

ctx (see tools/runtime.py): ctx.cfg (live config), ctx.timers, ctx.notes, ctx.memory, ctx.meaning.
"""
from __future__ import annotations

import ast
import logging
import math
import operator
import os
import re
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

import json

from . import Tool, fail, ok
from ..timers import human_left

LOG = logging.getLogger("echo")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}


# ======================================================================= time and reminders
def _now(args, ctx):
    place = (args.get("place") or "").strip()
    if not place:
        return ok(datetime.now().strftime("It is %H:%M on %A, %d %B %Y (here)."))
    try:
        p = _place(place, "es" if ctx.cfg["ui"].get("language") == "es" else "en")
        if p is None:
            return fail(f"Couldn't find the place '{place}'.")
        lat, lon, name = p
        d = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "current": "temperature_2m"}).json()
        local = datetime.fromisoformat(d["current"]["time"])
        off = d.get("utc_offset_seconds", 0) / 3600
    except Exception as e:
        return fail(f"Couldn't get the time there ({e}).")
    here = datetime.now().astimezone().utcoffset().total_seconds() / 3600
    diff = off - here
    rel = "the same as here" if abs(diff) < 0.01 else f"{abs(diff):g} h {'ahead of' if diff > 0 else 'behind'} here"
    return ok(f"In {name} it is about {local.strftime('%H:%M on %A')} (UTC{off:+g}, {rel}).")


def _set_timer(args, ctx):
    secs = float(args.get("hours", 0)) * 3600 + float(args.get("minutes", 0)) * 60 + float(args.get("seconds", 0))
    if secs <= 0:
        return fail("The duration must be more than zero: give hours, minutes or seconds.")
    if secs > 7 * 86400:
        return fail("At most a week: for later dates use set_reminder.")
    t = ctx.timers.add(seconds=secs, label=args.get("label", ""))
    return ok(f"Timer set for {human_left(secs)}" + (f" ({t['label']})" if t["label"] else "") + ".",
              undo=lambda: (ctx.timers.remove(t["id"]), "The timer was removed.")[1], id=t["id"])


def _set_reminder(args, ctx):
    try:
        hh, mm = map(int, re.match(r"^\s*(\d{1,2})[:.h]?(\d{2})?\s*$", args["time"]).groups(default="0"))
    except Exception:
        return fail("time must be like 07:30 (24 h).")
    if args.get("date"):
        try:
            day = date.fromisoformat(args["date"])
        except ValueError:
            return fail("date must be YYYY-MM-DD.")
    else:
        day = date.today()
    at = datetime.combine(day, datetime.min.time()).replace(hour=hh % 24, minute=mm)
    if at <= datetime.now():
        if args.get("date"):
            return fail("That moment has already passed.")
        at += timedelta(days=1)
    t = ctx.timers.add(at=at.timestamp(), label=args.get("label", ""), kind="reminder")
    return ok(f"Reminder set for {at.strftime('%A %d %B at %H:%M')}" + (f": {t['label']}" if t["label"] else "") + ".",
              undo=lambda: (ctx.timers.remove(t["id"]), "The reminder was removed.")[1], id=t["id"])


def _list_timers(args, ctx):
    items = ctx.timers.pending()
    if not items:
        return ok("There are no timers or reminders pending.")
    now = time.time()
    lines = [f"- {t['kind']} '{t['label'] or 'no label'}': in {human_left(t['due'] - now)} "
             f"({datetime.fromtimestamp(t['due']).strftime('%a %H:%M')})" for t in items]
    return ok("Pending:\n" + "\n".join(lines))


def _cancel_timer(args, ctx):
    found = ctx.timers.find(args.get("which") or None)
    if not found:
        return fail("No timer or reminder matches that." if ctx.timers.pending() else "There are no timers to cancel.")
    if len(found) > 1 and not args.get("which"):
        return fail("There are several: say which (" + ", ".join(t["label"] or t["kind"] for t in found) + ").")
    for t in found:
        ctx.timers.remove(t["id"])
    return ok(f"Cancelled: {', '.join(t['label'] or t['kind'] for t in found)}.",
              undo=lambda: ([ctx.timers.restore(t) for t in found], "Put back.")[1])


def _dates(args, ctx):
    op = args["operation"]
    try:
        d1 = date.fromisoformat(args["date"]) if args.get("date") else date.today()
        d2 = date.fromisoformat(args["date2"]) if args.get("date2") else date.today()
    except ValueError:
        return fail("Dates must be YYYY-MM-DD.")
    if op == "days_until":
        n = (d1 - date.today()).days
        return ok(f"{n} days from today until {d1.isoformat()} ({d1.strftime('%A')}).")
    if op == "days_between":
        return ok(f"{abs((d2 - d1).days)} days between {d1} and {d2}.")
    if op == "add_days":
        r = d1 + timedelta(days=int(args.get("days", 0)))
        return ok(f"{d1} plus {args.get('days', 0)} days is {r.isoformat()}, a {r.strftime('%A')}.")
    if op == "weekday":
        return ok(f"{d1.isoformat()} is a {d1.strftime('%A')}.")
    return fail("Unknown operation.")


# ======================================================================= calculation and conversion
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {k: getattr(math, k) for k in ("sqrt", "sin", "cos", "tan", "log", "log10", "exp", "floor", "ceil", "factorial", "radians", "degrees")}
_FUNCS.update(abs=abs, round=round, pi=math.pi, e=math.e)


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 1000:
            raise ValueError("exponent too big")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    if isinstance(node, ast.Name) and node.id in ("pi", "e"):
        return _FUNCS[node.id]
    raise ValueError("not allowed")


def _calculate(args, ctx):
    expr = args["expression"].replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", ".")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"\1/100*", expr)
    try:
        v = _eval(ast.parse(expr, mode="eval").body)
    except Exception as e:
        return fail(f"Can't calculate that ({e}). Use + - * / ** % and sqrt(), log()…")
    if isinstance(v, float):
        v = round(v, 10)
        v = int(v) if v.is_integer() else v
    return ok(f"{args['expression']} = {v}")


# unit -> (dimension, factor to the base unit); temperatures apart
_UNITS = {
    "m": ("length", 1), "km": ("length", 1000), "cm": ("length", .01), "mm": ("length", .001), "mi": ("length", 1609.344),
    "mile": ("length", 1609.344), "yd": ("length", .9144), "ft": ("length", .3048), "foot": ("length", .3048), "feet": ("length", .3048),
    "in": ("length", .0254), "inch": ("length", .0254), "nmi": ("length", 1852),
    "kg": ("mass", 1), "g": ("mass", .001), "mg": ("mass", 1e-6), "t": ("mass", 1000), "lb": ("mass", .45359237), "pound": ("mass", .45359237),
    "oz": ("mass", .028349523125), "stone": ("mass", 6.35029318),
    "l": ("volume", 1), "ml": ("volume", .001), "cl": ("volume", .01), "dl": ("volume", .1), "m3": ("volume", 1000),
    "gal": ("volume", 3.785411784), "gallon": ("volume", 3.785411784), "qt": ("volume", .946352946), "pt": ("volume", .473176473),
    "cup": ("volume", .2365882365), "floz": ("volume", .0295735296), "tbsp": ("volume", .0147867648), "tsp": ("volume", .00492892159),
    "m/s": ("speed", 1), "km/h": ("speed", 1 / 3.6), "kmh": ("speed", 1 / 3.6), "mph": ("speed", .44704), "knot": ("speed", .514444),
    "m2": ("area", 1), "km2": ("area", 1e6), "ha": ("area", 1e4), "acre": ("area", 4046.8564224), "ft2": ("area", .09290304),
    "b": ("data", 1), "kb": ("data", 1e3), "mb": ("data", 1e6), "gb": ("data", 1e9), "tb": ("data", 1e12),
    "kib": ("data", 1024), "mib": ("data", 1024 ** 2), "gib": ("data", 1024 ** 3), "tib": ("data", 1024 ** 4),
    "s": ("time", 1), "min": ("time", 60), "h": ("time", 3600), "day": ("time", 86400), "week": ("time", 604800), "year": ("time", 31557600),
    "j": ("energy", 1), "kj": ("energy", 1000), "cal": ("energy", 4.184), "kcal": ("energy", 4184), "kwh": ("energy", 3.6e6), "wh": ("energy", 3600),
    "w": ("power", 1), "kw": ("power", 1000), "hp": ("power", 745.699872),
    "pa": ("pressure", 1), "kpa": ("pressure", 1000), "bar": ("pressure", 1e5), "atm": ("pressure", 101325), "psi": ("pressure", 6894.757),
}
_ALIASES = {"meter": "m", "metre": "m", "meters": "m", "metros": "m", "metro": "m", "kilometers": "km", "kilometros": "km", "kilometro": "km",
            "centimeters": "cm", "centimetros": "cm", "miles": "mi", "millas": "mi", "milla": "mi", "inches": "in", "pulgadas": "in", "pulgada": "in",
            "pies": "ft", "pie": "ft", "yards": "yd", "yardas": "yd", "kilos": "kg", "kilo": "kg", "kilograms": "kg", "kilogramos": "kg",
            "grams": "g", "gramos": "g", "pounds": "lb", "libras": "lb", "libra": "lb", "lbs": "lb", "ounces": "oz", "onzas": "oz",
            "liters": "l", "litres": "l", "litros": "l", "litro": "l", "milliliters": "ml", "mililitros": "ml", "gallons": "gal", "galones": "gal",
            "cups": "cup", "tazas": "cup", "taza": "cup", "km/hr": "km/h", "kph": "km/h", "seconds": "s", "segundos": "s", "minutes": "min",
            "minutos": "min", "hours": "h", "horas": "h", "days": "day", "dias": "day", "weeks": "week", "semanas": "week", "years": "year", "anos": "year",
            "celsius": "c", "°c": "c", "centigrados": "c", "fahrenheit": "f", "°f": "f", "kelvin": "k"}


def _unit(u: str) -> str:
    u = u.strip().lower().replace("²", "2").replace("³", "3").replace("í", "i").replace("á", "a").replace("ñ", "n")
    return _ALIASES.get(u, u.rstrip("s") if u.rstrip("s") in _UNITS else u)


def _convert_units(args, ctx):
    v, a, b = float(args["value"]), _unit(args["from_unit"]), _unit(args["to_unit"])
    temps = {"c", "f", "k"}
    if a in temps and b in temps:
        c = v if a == "c" else (v - 32) * 5 / 9 if a == "f" else v - 273.15
        r = c if b == "c" else c * 9 / 5 + 32 if b == "f" else c + 273.15
        return ok(f"{v:g} °{a.upper()} = {r:.4g} °{b.upper()}")
    if a not in _UNITS or b not in _UNITS:
        return fail(f"Unknown unit: {a if a not in _UNITS else b}.")
    if _UNITS[a][0] != _UNITS[b][0]:
        return fail(f"Can't convert {_UNITS[a][0]} to {_UNITS[b][0]}.")
    r = v * _UNITS[a][1] / _UNITS[b][1]
    return ok(f"{v:g} {args['from_unit']} = {r:.6g} {args['to_unit']}")


_rates: dict = {"t": 0, "rates": {}}


def _convert_currency(args, ctx):
    if time.time() - _rates["t"] > 6 * 3600:
        try:
            xml = httpx.get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", timeout=10).text
            _rates["rates"] = {c: float(r) for c, r in re.findall(r"currency='(\w{3})' rate='([\d.]+)'", xml)}
            _rates["rates"]["EUR"] = 1.0
            _rates["date"] = (re.search(r"time='([\d-]+)'", xml) or [None, "?"])[1]
            _rates["t"] = time.time()
        except Exception as e:
            return fail(f"Couldn't get the exchange rates ({e}).")
    a, b, r = args["from_currency"].upper(), args["to_currency"].upper(), _rates["rates"]
    if a not in r or b not in r:
        return fail(f"Unknown currency code: {a if a not in r else b}. Use ISO codes like EUR, USD, GBP, JPY.")
    v = float(args["amount"]) / r[a] * r[b]
    return ok(f"{float(args['amount']):g} {a} = {v:,.2f} {b} (ECB rate of {_rates.get('date')}).")


# ======================================================================= weather (Open-Meteo, no account)
_WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog", 51: "light drizzle",
        53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "heavy freezing rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers", 82: "violent showers",
        85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}


def _place(name: str, lang: str):
    """«Lanjarón, Granada»: the town, preferring the one in the region/country given after the comma."""
    from ..memory import plain
    town, _, where = name.partition(",")
    r = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": town.strip(), "count": 10, "language": lang}, timeout=10).json()
    found = r.get("results") or []
    if not found:
        return None
    want = plain(where).strip()
    p = next((x for x in found if want and any(want in plain(x.get(k) or "") for k in ("admin1", "admin2", "admin3", "country"))), found[0])
    return p["latitude"], p["longitude"], ", ".join(x for x in (p.get("name"), p.get("admin1"), p.get("country")) if x)


def _weather(args, ctx):
    where = (args.get("place") or ctx.cfg.get("tools", {}).get("location") or "").strip()
    if not where:
        return fail("No place given and the user's city isn't set (Ajustes › Herramientas › Dónde estás). Ask the user for the city.")
    try:
        p = _place(where, "es" if ctx.cfg["ui"].get("language") == "es" else "en")
        if p is None:
            return fail(f"Couldn't find the place '{where}'.")
        lat, lon, name = p
        d = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 7,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,sunrise,sunset"}).json()
    except Exception as e:
        return fail(f"The weather service didn't answer ({e}).")
    day = args.get("day", "today")
    dl = d["daily"]

    def line(i):
        return (f"{datetime.fromisoformat(dl['time'][i]).strftime('%A')}: {_WMO.get(dl['weather_code'][i], 'unknown')}, "
                f"{dl['temperature_2m_min'][i]:.0f} to {dl['temperature_2m_max'][i]:.0f} °C, "
                f"rain chance {dl['precipitation_probability_max'][i] or 0}%, "
                f"sunrise {dl['sunrise'][i][-5:]}, sunset {dl['sunset'][i][-5:]}")
    if day == "today":
        c = d["current"]
        return ok(f"{name} now: {_WMO.get(c['weather_code'], 'unknown')}, {c['temperature_2m']:.0f} °C (feels {c['apparent_temperature']:.0f}), "
                  f"wind {c['wind_speed_10m']:.0f} km/h, humidity {c['relative_humidity_2m']}%. Today: {line(0)}.")
    if day == "tomorrow":
        return ok(f"{name} tomorrow: {line(1)}.")
    return ok(f"{name}, next days:\n" + "\n".join(line(i) for i in range(len(dl["time"]))))


# ======================================================================= internet
AD_RX = re.compile(r"bing\.com/aclick|/aclk\?|doubleclick\.net|googleadservices|r\.search\.yahoo\.com/cbclk|/y\.js\?ad_", re.I)
SEARCH_BACKENDS = ["yahoo", "bing", "auto"]      # through ddgs, in this order (some engines turn programs away some days)


def _web_search(args, ctx):
    """Web search through the ddgs library (it asks the engines' result pages directly; nothing stays running), with
    Wikipedia's official API as the fallback when no engine answers. Ads left out."""
    lang = "es" if ctx.cfg["voice"].get("language", "en") == "es" or ctx.cfg["ui"].get("language") == "es" else "en"
    region = "es-es" if lang == "es" else "us-en"
    q = args["query"]
    results, used, errors = [], "", []
    try:
        from ddgs import DDGS
        for backend in SEARCH_BACKENDS:
            try:
                found = DDGS(timeout=6).text(q, region=region, max_results=8, backend=backend)
            except Exception as e:
                errors.append(f"{backend}: {str(e)[:60]}")
                continue
            results = [(r.get("title", ""), r.get("href", ""), r.get("body", "")) for r in found if not AD_RX.search(r.get("href", ""))][:6]
            if results:
                used = backend
                break
    except ImportError:
        errors.append("ddgs not installed")
    if not results:
        try:
            results = _wikipedia_search(q, lang) or _wikipedia_search(q, "en" if lang == "es" else "es")
            used = "wikipedia"
        except Exception as e:
            errors.append(f"wikipedia: {e}")
    if not results:
        LOG.info("web_search: nothing (%s)", "; ".join(errors))
        return fail("No results.")
    lines = [f"- {t} — {u}\n  {c[:300]}" for t, u, c in results]
    return ok(f"Results ({used}); answer from the snippets if they are enough, else read_page one link:\n" + "\n".join(lines))


def _wikipedia_search(q: str, lang: str) -> list[tuple[str, str, str]]:
    r = httpx.get(f"https://{lang}.wikipedia.org/w/api.php", headers=BOT_UA, timeout=12, params={
        "action": "query", "list": "search", "srsearch": q, "srlimit": 5, "format": "json", "utf8": 1})
    r.raise_for_status()
    import html as H
    return [(x["title"], f"https://{lang}.wikipedia.org/wiki/" + x["title"].replace(" ", "_"),
             H.unescape(re.sub(r"<[^>]+>", "", x.get("snippet", "")))) for x in r.json().get("query", {}).get("search", [])]


# Some sites (Wikipedia) turn away a browser-looking client and ask robots to say who they are: second try like that.
BOT_UA = {"User-Agent": "EchoAssistant/0.1 (+https://localhost; personal voice assistant)"}


def fetch(url: str, timeout: float = 15) -> httpx.Response:
    r = httpx.get(url, headers=UA, timeout=timeout, follow_redirects=True)
    if r.status_code in (401, 403, 429):
        r = httpx.get(url, headers=BOT_UA, timeout=timeout, follow_redirects=True)
    return r


def _read_page(args, ctx):
    import trafilatura
    url = args["url"] if re.match(r"^https?://", args["url"]) else "https://" + args["url"]
    try:
        r = fetch(url)
        if r.status_code >= 400:
            return fail(f"The page answered {r.status_code}.")
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False, favor_recall=True) or ""
    except Exception as e:
        return fail(f"Couldn't read the page ({e}).")
    if not text.strip():
        return fail("The page has no readable text.")
    limit = 3500
    return ok(f"Text of {url}" + (" (cut)" if len(text) > limit else "") + ":\n" + text[:limit])


# sites people name by name («abre youtube»): never guessed by trying endings (a misheard «el IC» opened elic.com)
KNOWN_SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com", "wikipedia": "https://es.wikipedia.org",
    "github": "https://github.com", "reddit": "https://www.reddit.com", "twitter": "https://x.com", "x": "https://x.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com", "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.es", "twitch": "https://www.twitch.tv", "chatgpt": "https://chatgpt.com",
    "whatsapp": "https://web.whatsapp.com", "linkedin": "https://www.linkedin.com", "el tiempo": "https://www.eltiempo.es",
    "aemet": "https://www.aemet.es", "marca": "https://www.marca.com", "el pais": "https://elpais.com", "spotify": "https://open.spotify.com",
    "outlook": "https://outlook.live.com", "drive": "https://drive.google.com", "google drive": "https://drive.google.com",
    "traductor": "https://translate.google.com", "google translate": "https://translate.google.com", "deepl": "https://www.deepl.com",
}


def _site_url(site: str) -> str | None:
    """An address said whole (github.com, «punto com»), a site known by its name, or a site the web search finds whose
    address has the name in it; never a guess by trying .com, .es…"""
    from ..memory import plain
    s = site.strip().lower()
    if re.match(r"^https?://", s):
        return s
    s = re.sub(r"\s+punto\s+|\s+dot\s+", ".", s)
    if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", s.replace(" ", "")):
        return "https://" + s.replace(" ", "")
    name = re.sub(r"^(el|la|los|las|the|la web de|la pagina de|pagina de|web de)\s+", "", plain(s)).strip()
    if name in KNOWN_SITES:
        return KNOWN_SITES[name]
    squash = re.sub(r"[^a-z0-9]", "", name)
    if len(squash) < 4:
        return None
    try:
        from ddgs import DDGS
        for r in DDGS(timeout=6).text(name + " web oficial", max_results=5, backend="auto"):
            host = re.sub(r"^www\.", "", re.sub(r"^https?://", "", r.get("href", "")).split("/")[0].lower())
            if squash in re.sub(r"[^a-z0-9]", "", host):
                return "https://" + host
    except Exception as e:
        LOG.info("open_website: search failed: %s", e)
    return None


def _open_website(args, ctx):
    url = _site_url(args["site"])
    if not url:
        return fail(f"No website called '{args['site']}' was found (it may have been misheard). Tell the user and ask for the name again; don't guess an address.")
    os.startfile(url)
    return ok(f"Opened {url} in the browser.")


# ======================================================================= the PC
_apps: dict = {"t": 0, "items": {}}


def installed_apps() -> dict[str, str]:
    """Everything the Start menu has, Store apps included (Bloc de notas, Calculadora…): name -> how to start it.
    Windows' own list (Get-StartApps), kept 10 minutes; the shortcuts in the Start-menu folders as a fallback."""
    if time.time() - _apps["t"] < 600 and _apps["items"]:
        return _apps["items"]
    items: dict[str, str] = {}
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("apps.ps1"))],
                             capture_output=True, timeout=20,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        for a in json.loads(out or "[]"):
            name, path = (a.get("n") or "").strip(), (a.get("p") or "").strip()
            if not name or not path or re.search(r"uninstall|desinstal|readme|léame|manual|help\b|update|redistributable|runtime|driver", name, re.I):
                continue
            if path.startswith("shell:AppsFolder\\") and re.match(r"^[A-Za-z]:\\", path[17:]):
                path = path[17:]                                      # a desktop app listed by its own path
            if path.lower().endswith(".exe") and "unins" in Path(path).name.lower():
                path = _main_exe(Path(path).parent, name) or ""      # Steam's entry points at its uninstaller
            if path.startswith("shell:") or (path.lower().endswith(".exe") and os.path.exists(path)):
                items.setdefault(name, path)
    except Exception as e:
        LOG.warning("apps: listing failed: %s", e)
    for root in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
                 Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs"):
        for p in root.rglob("*.lnk"):
            items.setdefault(p.stem, str(p))
    _apps.update(t=time.time(), items=items)
    return items


def _main_exe(folder: Path, name: str) -> str | None:
    """The program's own executable in its folder: the one named like it (steam.exe for «Steam»)."""
    want = re.sub(r"[^a-z0-9]", "", name.lower())
    try:
        for exe in folder.glob("*.exe"):
            stem = re.sub(r"[^a-z0-9]", "", exe.stem.lower())
            if stem and (stem == want or (len(stem) > 3 and stem in want)) and "unins" not in stem:
                return str(exe)
    except OSError:
        pass
    return None


def find_app(name: str, meaning=None) -> tuple[str, str] | None:
    from ..memory import plain
    apps = installed_apps()
    squash = lambda x: re.sub(r"[^a-z0-9]", "", plain(x))
    want = squash(re.sub(r"^(el|la|los|las|the)\s+", "", name.strip(), flags=re.I))
    if not want:
        return None
    for n, p in apps.items():
        if squash(n) == want:
            return n, p
    # part of the name: a short piece only as the start of one of its words («ain» is not «Paint»)
    words = lambda n: [squash(w) for w in re.split(r"[\s\-_.:()]+", n) if w]
    part = lambda n: want in squash(n) if len(want) >= 5 else any(w.startswith(want) for w in words(n))
    close = [(n, p) for n, p in apps.items() if part(n) or (len(squash(n)) > 3 and squash(n) in want)]
    if close:
        return min(close, key=lambda x: len(x[0]))
    if meaning is not None and apps:
        names = list(apps)
        sims = meaning.similarity(name, names, "similar")
        i = int(sims.argmax())
        if sims[i] >= 0.8:
            return names[i], apps[names[i]]
    # last: by how it sounds (Parakeet writes «cron» for Chrome, «ain» for AIMP, «estim» for Steam)
    from ..sounds import best
    hit = best(name, list(apps), least=0.78)
    if hit:
        LOG.info("apps: %r taken as %r by its sound (%.2f)", name, hit[0], hit[1])
        return hit[0], apps[hit[0]]
    return None


def _open_app(args, ctx):
    hit = find_app(args["name"], ctx.meaning)
    if hit is None:
        return fail(f"No installed program called '{args['name']}' was found (it may have been misheard, or be one of K-Desktop's commands). "
                    "Tell the user and ask again; don't try a website with that name unless they said it is one.")
    os.startfile(hit[1])
    return ok(f"Opened {hit[0]}.")


def _close_app(args, ctx):
    """Closes a program as its window's ✕ would (no force): its processes found by the program's name."""
    import psutil
    from ..memory import plain
    want = re.sub(r"[^a-z0-9]", "", plain(re.sub(r"^(el|la|los|las|the)\s+", "", args["name"].strip(), flags=re.I)))
    hit = find_app(args["name"], ctx.meaning)
    exe = Path(hit[1]).stem.lower() if hit and hit[1].lower().endswith(".exe") else ""
    names = {"bloc de notas": "notepad", "notepad": "notepad", "calculadora": "calculatorapp", "explorador de archivos": "explorer"}
    target = names.get(plain(args["name"]).strip(), "")
    procs = []
    for p in psutil.process_iter(["pid", "name"]):
        n = re.sub(r"[^a-z0-9]", "", (p.info["name"] or "").lower().removesuffix(".exe"))
        if n and (n == exe or n == target or (len(want) > 3 and (n == want or n.startswith(want)))):
            procs.append(p)
    if not procs:
        return fail(f"'{args['name']}' doesn't seem to be open.")
    if any(p.info["name"].lower() == "explorer.exe" for p in procs):
        return fail("Won't close Windows' explorer (it runs the desktop).")
    pids = sorted({p.pid for p in procs})
    subprocess.run(["taskkill"] + [a for pid in pids for a in ("/PID", str(pid))], capture_output=True, timeout=10,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(16):                              # a program may take a few seconds to close
        time.sleep(0.25)
        still = [p for p in procs if p.is_running()]
        if len(still) < len(procs):
            break
    label = hit[0] if hit else args["name"]
    reopen = (lambda: (os.startfile(hit[1]), f"Opened {label} again.")[1]) if hit else None
    if len(still) == len(procs):
        return fail(f"{label} didn't close (it may be asking to save something, or it hides in the tray).")
    return ok(f"Closed {label}." + (" Some of its processes are still running in the background." if still else ""), undo=reopen)


def _endpoint_volume():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers().EndpointVolume


def _volume(args, ctx):
    import comtypes
    comtypes.CoInitialize()
    vol = _endpoint_volume()
    before, muted = vol.GetMasterVolumeLevelScalar(), vol.GetMute()
    action = args.get("action", "set")
    if action == "mute":
        vol.SetMute(1, None)
    elif action == "unmute":
        vol.SetMute(0, None)
    elif action == "get":
        return ok(f"Volume is {round(before * 100)}%" + (" (muted)." if muted else "."))
    else:
        if action == "set":
            if "level" not in args:
                return fail("Give level (0-100) to set the volume.")
            level = float(args["level"]) / 100
        else:
            step = float(args.get("level", 10))
            step = (step if step >= 5 else 10) / 100            # «un poco» came as level 1: a step is at least 5 points
            level = before + (step if action == "up" else -step)
        vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
        if muted:
            vol.SetMute(0, None)

    def undo():
        comtypes.CoInitialize()
        v = _endpoint_volume()
        v.SetMasterVolumeLevelScalar(before, None)
        v.SetMute(muted, None)
        return f"Volume back to {round(before * 100)}%."
    now = vol.GetMasterVolumeLevelScalar()
    return ok(f"Volume {'muted' if action == 'mute' else 'unmuted' if action == 'unmute' else f'now {round(now * 100)}%'} "
              f"(was {round(before * 100)}%).", undo=undo)


# What plays: every program that tells Windows (System Media Transport Controls). Windows' own «current» session is
# just the last one that changed, so orders go to the player named, or to the only one that fits.
BROWSERS = ("chrome", "msedge", "edge", "firefox", "308046b0af4a39cb", "opera", "brave", "vivaldi")
WEB_PLAYERS = ("youtube", "netflix", "twitch", "prime video", "disney", "navegador", "browser", "web")
STATUS = {4: "playing", 5: "paused", 3: "stopped"}


def _app_name(app_id: str) -> str:
    a = app_id.split("!")[-1].replace(".exe", "").replace(".EXE", "")
    return "Firefox" if a.upper() == "308046B0AF4A39CB" else a


class _Aimp:
    """AIMP through its own remote API (it doesn't tell Windows what it plays): window messages for orders and state,
    shared memory for the track. Constants from AIMP's apiRemote (also used by pyaimp)."""
    WM_COMMAND, WM_PROPERTY = 0x400 + 0x75, 0x400 + 0x77
    PLAY, PLAYPAUSE, PAUSE, STOP, NEXT, PREV = 13, 14, 15, 16, 17, 18
    STATE = 0x40

    def __init__(self, hwnd):
        self.hwnd = hwnd

    @staticmethod
    def find():
        import ctypes
        h = ctypes.windll.user32.FindWindowW("AIMP2_RemoteInfo", "AIMP2_RemoteInfo")
        return _Aimp(h) if h else None

    def _send(self, cmd) -> bool:
        import ctypes
        ctypes.windll.user32.SendMessageW(self.hwnd, self.WM_COMMAND, cmd, 0)
        return True

    def status(self) -> str:
        import ctypes
        return {0: "stopped", 1: "paused", 2: "playing"}.get(ctypes.windll.user32.SendMessageW(self.hwnd, self.WM_PROPERTY, self.STATE, 0), "idle")

    def track(self) -> tuple[str, str]:
        """(title, artist) from AIMP's shared memory (a header of 88 bytes, then album, artist, date, file, genre, title)."""
        import ctypes
        import struct
        k = ctypes.windll.kernel32
        k.OpenFileMappingW.restype = k.MapViewOfFile.restype = ctypes.c_void_p
        k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenFileMappingW(4, False, "AIMP2_RemoteInfo")
        if not h:
            return "", ""
        v = k.MapViewOfFile(h, 4, 0, 0, 2048)
        try:
            raw = ctypes.string_at(v, 2048)
        finally:
            k.UnmapViewOfFile(v)
            k.CloseHandle(h)
        lens, off, out = struct.unpack_from("<6I", raw, 40), 88, []
        for n in lens:
            out.append(raw[off:off + 2 * n].decode("utf-16-le", "ignore") if off + 2 * n <= len(raw) else "")
            off += 2 * n
        return out[5], out[1]

    # the same calls as a Windows media session
    async def try_play_async(self): return self._send(self.PLAY)
    async def try_pause_async(self): return self._send(self.PAUSE)
    async def try_toggle_play_pause_async(self): return self._send(self.PLAYPAUSE)
    async def try_stop_async(self): return self._send(self.STOP)
    async def try_skip_next_async(self): return self._send(self.NEXT)
    async def try_skip_previous_async(self): return self._send(self.PREV)


def _sessions() -> list[dict]:
    """Every media session: {s, app, title, artist, status}."""
    import asyncio

    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M

    async def go():
        m = await M.request_async()
        out = []
        for s in m.get_sessions():
            try:
                p = await s.try_get_media_properties_async()
                title, artist = p.title or "", p.artist or ""
            except Exception:
                title = artist = ""
            out.append({"s": s, "app": _app_name(s.source_app_user_model_id), "id": s.source_app_user_model_id.lower(),
                        "title": title, "artist": artist,
                        "status": STATUS.get(int(s.get_playback_info().playback_status), "idle")})
        return out
    found = asyncio.run(go())
    aimp = _Aimp.find()
    if aimp and not any("aimp" in x["id"] for x in found):
        try:
            title, artist = aimp.track()
            found.append({"s": aimp, "app": "AIMP", "id": "aimp", "title": title, "artist": artist, "status": aimp.status()})
        except Exception as e:
            LOG.warning("aimp: %s", e)
    return found


def _matches(x: dict, player: str) -> bool:
    """Whether a session is the player named: its program (aimp, spotify, chrome…) or, for a site (youtube, netflix…),
    a browser. Empty: any."""
    p = plain_name(player)
    if not p:
        return True
    if any(w in p for w in WEB_PLAYERS):
        return any(b in x["id"] for b in BROWSERS)
    if p.replace(" ", "") in x["id"].replace(" ", "") or p in plain_name(x["app"]):
        return True
    from ..sounds import alike                       # «ain» for AIMP, «espotifai» for Spotify
    return max(alike(p, x["app"]), alike(p, x["id"])) >= 0.78


def plain_name(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().strip()


def _describe(x: dict) -> str:
    what = f"'{x['title']}'" + (f" by {x['artist']}" if x["artist"] else "") if x["title"] else "something"
    return f"{x['app']} ({x['status']}): {what}"


def _now_playing(args, ctx):
    try:
        found = [x for x in _sessions() if _matches(x, args.get("player", ""))]
    except Exception as e:
        return fail(f"Couldn't read what is playing ({e}).")
    if not found:
        return ok("Nothing is playing (no player has a media session)." if not args.get("player") else
                  f"{args['player']} has no media session (not open, or it doesn't tell Windows what it plays).")
    found.sort(key=lambda x: x["status"] != "playing")
    return ok("; ".join(_describe(x) for x in found) + ".")


def _launch_player(name: str, ctx) -> str | None:
    """Opens a player that isn't open: an installed program by that name, else K-Desktop's command for it. Its name, or None."""
    hit = find_app(name, ctx.meaning)
    if hit and hit[1].lower().endswith((".exe", ".lnk")) or hit and hit[1].startswith("shell:"):
        os.startfile(hit[1])
        return hit[0]
    from ..memory import plain
    want = re.sub(r"[^a-z0-9]", "", plain(name))
    for t in ctx.core.toolbox.all():
        if t.kind == "kdesktop" and re.sub(r"[^a-z0-9]", "", plain(t.title.get("es") or "")) == want:
            if t.run({}, ctx).ok:
                return t.title.get("es")
    return None


def _wait_session(player: str, seconds: float) -> list:
    import time as _t
    end = _t.time() + seconds
    while True:
        targets = [x for x in _sessions() if _matches(x, player)]
        if targets or _t.time() > end:
            return targets
        _t.sleep(0.5)


def _media(args, ctx):
    import asyncio
    import time as _t
    action, player = args["action"], args.get("player", "").strip()
    launched = None
    try:
        sessions = _sessions()
        if not player and not sessions and action in ("play", "play_pause"):
            player = ctx.cfg.get("tools", {}).get("last_player", "")      # «pon música» with nothing open: her usual player
            if not player:
                return fail("No player is open. Ask the user which player to open.")
        if player:
            targets = [x for x in sessions if _matches(x, player)]
            if not targets and action in ("play", "play_pause"):
                # not open: open it, wait until it is ready, then play (an order, not a chain of steps for the model)
                launched = _launch_player(player, ctx)
                if not launched:
                    return fail(f"{player} isn't open and couldn't be opened (no installed program or K-Desktop command by that name).")
                targets = _wait_session(player, 20)
                if not targets:
                    return fail(f"Opened {launched}, but it didn't get ready to play within 20 seconds.")
                _t.sleep(1.5)                                   # its window is there; give it a moment to load its playlist
                action = "play"
            elif not targets:
                # just opened by something else: give it a few seconds to show up
                targets = _wait_session(player, 6)
                if not targets:
                    return fail(f"{player} has no media session: it is not open yet, or it doesn't tell Windows what it plays.")
            targets = targets[:1]
        else:
            playing = [x for x in sessions if x["status"] == "playing"]
            paused = [x for x in sessions if x["status"] == "paused"]
            if not sessions:
                return fail("No player is open. Ask the user which player to open.")
            if action in ("pause", "stop"):
                targets = playing or sessions[:1]
            elif action == "play":
                if playing:
                    return ok("Already playing: " + "; ".join(_describe(x) for x in playing) + ".")
                if len(paused) > 1:
                    return fail("Several players are paused: " + "; ".join(_describe(x) for x in paused) +
                                ". Ask the user which one, then call media_control again with 'player'.")
                targets = paused[:1] or sessions[:1]
            else:                                   # play_pause, next, previous: what is playing, else the only one
                targets = playing[:1] or (sessions if len(sessions) == 1 else [])
                if not targets:
                    return fail("Several players are open: " + "; ".join(_describe(x) for x in sessions) +
                                ". Ask the user which one, then call media_control again with 'player'.")
        names = {"play": "try_play_async", "pause": "try_pause_async", "play_pause": "try_toggle_play_pause_async",
                 "next": "try_skip_next_async", "previous": "try_skip_previous_async", "stop": "try_stop_async"}
        others = [x for x in sessions if x["status"] == "playing" and x not in targets] if action in ("play", "play_pause") else []

        async def go():
            done = [await getattr(x["s"], names[action])() for x in targets]
            for x in others:                        # one thing at a time: the rest pause
                await x["s"].try_pause_async()
            return done
        done = asyncio.run(go())
    except Exception as e:
        return fail(f"Couldn't control the player ({e}).")
    if not any(done):
        return fail(f"{targets[0]['app']} didn't accept '{action}'.")
    if launched and action == "play":
        # a player just opened may take the first «play» too early: check it plays, and send it once more if not
        _t.sleep(1.2)
        now = [x for x in _sessions() if _matches(x, player)]
        if now and now[0]["status"] != "playing":
            asyncio.run(getattr(now[0]["s"], "try_play_async")())
            _t.sleep(1.0)
            now = [x for x in _sessions() if _matches(x, player)]
        state = now[0]["status"] if now else "unknown"
        track = _describe(now[0]) if now else player
        return ok(f"Opened {launched} and started playing: {track}." if state == "playing" else
                  f"Opened {launched} and sent play, but it says it is {state}.")
    said = f"{action} sent to " + ", ".join(x["app"] for x in targets) + "."
    if action in ("play", "play_pause") and targets and targets[0]["app"] != ctx.cfg.get("tools", {}).get("last_player"):
        ctx.core.patch_config({"tools": {"last_player": targets[0]["app"]}})     # her usual player, for «pon música»
    if others:
        said += " Paused " + ", ".join(x["app"] for x in others) + " so they don't play over each other."
    return ok(said)


def _pc_status(args, ctx):
    import psutil
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    parts = [f"CPU {cpu:.0f}%", f"RAM {mem.used / 2**30:.1f} of {mem.total / 2**30:.0f} GB ({mem.percent:.0f}%)",
             f"system disk {disk.free / 2**30:.0f} GB free of {disk.total / 2**30:.0f} GB"]
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        if out:
            n, u, mu, mt, tmp = [x.strip() for x in out.splitlines()[0].split(",")]
            parts.append(f"GPU {n} {u}% busy, VRAM {int(mu) / 1024:.1f} of {int(mt) / 1024:.0f} GB, {tmp} °C")
    except Exception:
        pass
    try:
        b = psutil.sensors_battery()
        if b:
            parts.append(f"battery {b.percent:.0f}%{' charging' if b.power_plugged else ''}")
    except Exception:
        pass
    return ok("; ".join(parts) + ".")


# ======================================================================= the screen and texts (tools/desktop.py)
def _which_window(where: str):
    from . import desktop as D
    hwnd = D.user_window()
    if where == "window" and not hwnd:
        return None, "No window is open (only the desktop)."
    return hwnd, ""


def _read_screen(args, ctx):
    from . import desktop as D
    where = args.get("where", "window")
    hwnd, problem = _which_window(where)
    if problem:
        return fail(problem)
    try:
        if where == "window":
            w, h, px = D.capture_window(hwnd)
            label = f"the window '{D.title(hwnd)}' ({D.app_name(hwnd)})"
        elif where == "all":
            w, h, px = D.capture_all()
            label = "all the monitors"
        else:
            w, h, px = D.capture_monitor(hwnd)
            label = "the screen where the user is working"
        text = D.ocr(w, h, px)
    except Exception as e:
        return fail(f"Couldn't read the screen ({e}).")
    if not text:
        return ok(f"No text can be read on {label} (it may be a picture or a video).")
    limit = 4000
    return ok(f"Text read on {label} by OCR (may have small errors; layout lost)" + (" (cut)" if len(text) > limit else "") +
              ":\n" + text[:limit])


def _pictures_dir() -> Path:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "My Pictures")[0]))
    except OSError:
        return Path.home() / "Pictures"


def _screenshot(args, ctx):
    from . import desktop as D
    what = args.get("what", "screen")
    hwnd, problem = _which_window(what)
    if problem:
        return fail(problem)
    try:
        if what == "window":
            w, h, px = D.capture_window(hwnd)
        elif what == "all":
            w, h, px = D.capture_all()
        else:
            w, h, px = D.capture_monitor(hwnd)
        folder = _pictures_dir() / "Screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"Echo {datetime.now():%Y-%m-%d %H%M%S}.png"
        path.write_bytes(D.png(w, h, px))
        D.set_clipboard_image(w, h, px)
    except Exception as e:
        return fail(f"Couldn't take the screenshot ({e}).")

    def undo():
        path.unlink(missing_ok=True)
        return "The screenshot was deleted."
    which = f"the window '{D.title(hwnd)}'" if what == "window" else "all the monitors" if what == "all" else "the screen"
    return ok(f"Screenshot of {which} saved as {path.name} in {folder}, and copied to the clipboard.", undo=undo, path=str(path))


def _clipboard(args, ctx):
    from . import desktop as D
    if args.get("action", "read") == "read":
        kind = D.clipboard_kind()
        if kind == "empty":
            return ok("The clipboard is empty.")
        text = D.get_clipboard()
        if text is None:
            files = D.get_clipboard_files()
            if files:
                return ok(f"The user copied {len(files)} file(s) in the Explorer: " + "; ".join(files[:20]))
            return ok("The clipboard holds a picture (its content can't be seen).")
        limit = 4000
        return ok("The clipboard has" + (" (cut)" if len(text) > limit else "") + ":\n" + text[:limit])
    text = args.get("text", "")
    if not text:
        return fail("Give the text to copy.")
    before = D.get_clipboard() if D.clipboard_kind() == "text" else None
    D.set_clipboard(text)
    undo = (lambda: (D.set_clipboard(before), "The clipboard has what it had before.")[1]) if before is not None else None
    return ok(f"Copied to the clipboard ({len(text)} characters).", undo=undo)


ACTIONS = ["read", "translate", "correct", "summarize", "formal", "casual", "list", "shorter", "longer", "other"]
ACTION_ALIASES = {"summary": "summarize", "summarise": "summarize", "fix": "correct", "spelling": "correct", "proofread": "correct",
                  "bullets": "list", "bullet_points": "list", "shorten": "shorter", "expand": "longer", "improve": "other"}


def _instruction(action: str, language: str, details: str, user_lang: str) -> str:
    """What the model is asked to do with the text (as K-Desktop's transform_text)."""
    what = {
        "translate": f"Translate it into {language.strip() or 'English'}.",
        "correct": "Correct its spelling, grammar and punctuation; change nothing else.",
        "summarize": f"Summarize it in {user_lang}, in a few short sentences.",     # said to the user: in their language
        "formal": "Rewrite it in a more formal, polite tone.",
        "casual": "Rewrite it in a more casual, friendly tone.",
        "list": "Turn it into a list of short bullet points.",
        "shorter": "Make it shorter, keeping what matters.",
        "longer": "Expand it a little, in the same tone.",
    }.get(action, "")
    return f"{what} {details.strip()}".strip()


def _clean_model_text(t: str) -> str:
    t = re.sub(r"^\s*```[\w-]*\n|\n```\s*$", "", t.strip())
    t = re.sub(r"^(here is|here's|aquí (tienes|está)|this is)[^\n:]*:\s*\n", "", t, flags=re.I)
    return t.strip()


def _excerpt(text: str, most: int = 700) -> str:
    t = text.strip()
    return t if len(t) <= most else t[:most].rstrip() + "…"


def _selection(args, ctx):
    """The text selected in the window in use (or else what is copied): read it, or have the model work on it and put
    the result back (in place of the selection, copied, or said). K-Desktop's transform_text."""
    from . import desktop as D
    import asyncio
    action = (args.get("action") or "read").strip().lower()
    action = ACTION_ALIASES.get(action, action if action in ACTIONS else "other")
    details = args.get("details", "") or ""
    user_lang = "Spanish" if ctx.cfg["voice"].get("language") == "es" else "English"
    if action == "other" and not details.strip():
        return fail("Say what to do with the text (details).")
    hwnd, text, source = D.user_window(), None, ""
    if hwnd:
        try:
            text = D.copy_selection(hwnd)
            source = "selection"
        except Exception as e:
            LOG.info("selection: %s", e)
    if not text or not text.strip():
        text = D.get_clipboard() if D.clipboard_kind() == "text" else None
        source = "clipboard"
    if not text or not text.strip():
        return fail("Nothing is selected and nothing is copied. Ask the user to select the text first.")
    where = f"'{D.title(hwnd)}' ({D.app_name(hwnd)})" if source == "selection" else "the clipboard"
    if action == "read":
        return ok(f"The text {'selected in ' + where if source == 'selection' else 'copied (nothing was selected)'}:\n" + text[:4000])
    if len(text) > 8000:
        return fail("The text is too long for that (over 8000 characters): ask the user for a smaller part.")
    msgs = [{"role": "system", "content": "You rewrite texts. " + _instruction(action, args.get("language", ""), details, user_lang) +
             " Answer with the resulting text only: no introduction, no quotes, no notes."},
            {"role": "user", "content": text}]
    try:
        fut = asyncio.run_coroutine_threadsafe(
            ctx.core.brain.llm.complete(msgs, temperature=0.2, max_tokens=min(3000, len(text) // 2 + 300), timeout=80), ctx.core.loop)
        out = _clean_model_text(fut.result(90))
    except Exception as e:
        return fail(f"The model couldn't do it ({e}).")
    if not out:
        return fail("The model gave no text back.")
    deliver = (args.get("deliver") or "auto").lower()
    if deliver not in ("paste", "copy", "say"):
        deliver = "say" if action == "summarize" else "paste" if source == "selection" else "copy"
    if deliver == "paste" and source != "selection":
        deliver = "copy"
    if deliver == "say":
        D.set_clipboard(out)
        return ok(f"The result (also left copied): \"{_excerpt(out)}\". Tell it to the user.")
    if deliver == "copy":
        before = D.get_clipboard() if D.clipboard_kind() == "text" else None
        D.set_clipboard(out)
        return ok(f"Done: the result was left in the clipboard. It begins: \"{_excerpt(out, 200)}\". Say it briefly; do not read the whole text.",
                  undo=(lambda: (D.set_clipboard(before), "The clipboard has what it had before.")[1]) if before is not None else None)
    if out.strip() == text.strip():
        return ok("The text was already right: nothing changed. Say so.")
    try:
        D.paste_text(hwnd, out)
    except Exception as e:
        D.set_clipboard(out)
        return fail(f"It couldn't be pasted ({e}); the result was left copied. It begins: \"{_excerpt(out, 200)}\".")

    def undo():
        if D.focus(hwnd):
            D.ctrl("z")
            return "Asked the program to undo the change (Ctrl+Z)."
        return "Couldn't reach that window to undo it."
    return ok(f"Done: the result was pasted in place of the selection in {where}. It begins: \"{_excerpt(out, 200)}\". "
              "Say it briefly; do not read the whole text.", undo=undo)


MOST_PIECES, MAX_TEXT = 6, 7000


def _search_knowledge(args, ctx):
    """search_knowledge (K-Desktop's, stage 19.3): the pieces of the user's own documents that answer, by words and
    meaning, each with its file and page so the answer says where it comes from. Also while they are still being read."""
    kn = ctx.core.knowledge
    query = (args.get("query") or "").strip()
    if not query:
        return fail("What should be looked for? Give the query.")
    if kn is None or not kn.enabled():
        return fail("The user has not chosen any folder of documents for you yet. Say so, and that they can do it in "
                    "Ajustes › Lo que sabe.")
    found, _ = kn.search(query, MOST_PIECES, (args.get("file") or "").strip())
    reading, done, total = kn.progress()
    still = (f" (Their documents are still being read: {done} of {total} files so far, so the answer may be incomplete; say so.)"
             if reading and total else "")
    if not found:
        return ok(f"Nothing in the user's documents answers «{query}».{still} Say you did not find it in their documents; do not make it up.")
    parts, used = [f"From the user's documents, for «{query}»{still}:"], 0
    for n, h in enumerate(found, 1):
        piece = h["text"].strip()
        if used + len(piece) > MAX_TEXT and n > 1:
            break
        used += len(piece)
        name = Path(h["path"]).name
        parts.append(f"\n[{n}] {name}" + (f", page {h['page']}" if h["pages"] > 1 else "") + f" ({h['path']})\n" + piece[:MAX_TEXT])
    first = found[0]
    example = Path(first["path"]).stem + (f", page {first['page']}" if first["pages"] > 1 else "")
    # small models leave the source out unless they see how to say it
    parts.append(f"\nAnswer from these pieces, in the user's language, and always say which document (and page) it comes from, by its "
                 f"name (like «according to {example}, …»). If they do not answer the question, say you did not find it in their documents.")
    return ok("\n".join(parts))


def _recycle_bin(args, ctx):
    """What is in the Recycle Bin (all drives): how many items and how much they take."""
    import ctypes
    import ctypes.wintypes as W

    class INFO(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]
    info = INFO(ctypes.sizeof(INFO), 0, 0)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
        return fail("Windows didn't say what is in the Recycle Bin.")
    if not info.i64NumItems:
        return ok("The Recycle Bin is empty.")
    size = info.i64Size
    s = f"{size / 2**30:.1f} GB" if size >= 2**30 else f"{size / 2**20:.0f} MB" if size >= 2**20 else f"{max(1, size // 1024)} KB"
    return ok(f"The Recycle Bin has {info.i64NumItems} item(s), {s} in all.")


def _lock_pc(args, ctx):
    from . import desktop as D
    return ok("The PC is locked.") if D.lock() else fail("Windows didn't lock the PC.")


# ======================================================================= notes and memory
def _add_note(args, ctx):
    n = ctx.notes.add(args["text"])
    return ok(f"Note saved: {n['text']}", undo=lambda: (ctx.notes.remove(n["id"]), "Note removed.")[1], id=n["id"])


def _find_notes(args, ctx):
    found = ctx.notes.search(args.get("query", ""))
    if not found:
        return ok("No notes match." if args.get("query") else "There are no notes.")
    return ok("Notes:\n" + "\n".join(f"- [{n['id']}] {n['text']} ({datetime.fromtimestamp(n['created']).strftime('%d %b')})" for n in found[:10]))


def _edit_note(args, ctx):
    n = ctx.notes.best(args["which"])
    if n is None:
        return fail("No note matches that.")
    before = n["text"]
    ctx.notes.update(n["id"], args["text"])
    return ok(f"Note changed from '{before}' to '{args['text']}'.",
              undo=lambda: (ctx.notes.update(n["id"], before), "Note put back.")[1])


def _delete_note(args, ctx):
    n = ctx.notes.best(args["which"])
    if n is None:
        return fail("No note matches that.")
    ctx.notes.remove(n["id"])
    return ok(f"Note deleted: {n['text']}", undo=lambda: (ctx.notes.restore(n), "Note restored.")[1])


def _remember(args, ctx):
    m, new = ctx.memory.add(args["fact"], args.get("kind", "fact"), 0.9, "said")
    return ok(("Saved to memory: " if new else "Already known (refreshed): ") + m["text"],
              undo=(lambda: (ctx.memory.remove(m["id"]), "Memory removed.")[1]) if new else None)


def _forget(args, ctx):
    found = ctx.memory.find(args["what"])
    if not found:
        return fail("Nothing like that is in memory.")
    for m in found:
        ctx.memory.remove(m["id"])
    return ok("Forgot: " + " ".join(m["text"] for m in found),
              undo=lambda: ([ctx.memory.items.append(m) for m in found], "Memories restored.")[1])


# ======================================================================= the list
S = {"type": "string"}
N = {"type": "number"}


def T(es, en):
    return {"es": es, "en": en}


from .files import find_files as _find_files, open_file as _open_file, read_file as _read_file  # noqa: E402

TOOLS = [
    Tool("get_time", "time", T("Hora y fecha", "Time and date"), "The current time, date and weekday; here, or in another city or country.",
         ["qué hora es", "qué día es hoy", "qué hora es en Londres", "a qué fecha estamos", "what time is it", "what time is it in Tokyo"],
         _now, {"place": {**S, "description": "a city or country; empty for here", "default": ""}}, reads_only=True),
    Tool("set_timer", "time", T("Temporizador", "Timer"), "Starts a countdown timer; when it ends you tell the user.",
         ["pon un temporizador de 10 minutos", "avísame en media hora", "cuenta atrás de 5 minutos para la pasta",
          "set a timer for 20 minutes", "remind me in an hour"], _set_timer,
         {"hours": {**N, "default": 0}, "minutes": {**N, "default": 0}, "seconds": {**N, "default": 0},
          "label": {**S, "description": "what it is for, in the user's words", "default": ""}}, kind="timer"),
    Tool("set_reminder", "time", T("Recordatorio", "Reminder"), "A reminder at a clock time (and date); you tell the user then.",
         ["recuérdame a las 7 que llame a mi madre", "avísame mañana a las 9 de la reunión", "remind me at 6 pm to take the pills",
          "el viernes a las 10 recuérdame la cita"], _set_reminder,
         {"time": {**S, "description": "HH:MM, 24 h"}, "date": {**S, "description": "YYYY-MM-DD; omit for the next time it comes", "default": ""},
          "label": {**S, "default": ""}}, kind="timer"),
    Tool("list_timers", "time", T("Ver lo pendiente", "Pending timers"), "Lists the pending timers and reminders and how long is left.",
         ["cuánto le queda al temporizador", "qué recordatorios tengo", "qué tienes pendiente", "how long is left on the timer",
          "what reminders do I have"], _list_timers, reads_only=True),
    Tool("cancel_timer", "time", T("Quitar un aviso", "Cancel a timer"), "Cancels a timer or reminder.",
         ["cancela el temporizador", "quita el recordatorio de la reunión", "ya no hace falta que me avises", "cancel the timer",
          "remove the reminder"], _cancel_timer, {"which": {**S, "description": "its label; empty if there is only one", "default": ""}},
         kind="delete"),
    Tool("date_math", "time", T("Cuentas con fechas", "Date maths"),
         "days_until: days from today until `date`; days_between: between `date` and `date2`; add_days: `date` plus `days`; weekday: of `date`.",
         ["cuántos días faltan para navidad", "qué día de la semana cae el 15 de agosto", "qué fecha será dentro de 90 días",
          "how many days until my birthday", "what day of the week is March 3"], _dates,
         {"operation": {**S, "enum": ["days_until", "days_between", "add_days", "weekday"]},
          "date": {**S, "description": "YYYY-MM-DD", "default": ""}, "date2": {**S, "default": ""}, "days": {"type": "integer", "default": 0}},
         reads_only=True),
    Tool("calculate", "calc", T("Calculadora", "Calculator"), "Exact arithmetic: + - * / ** % sqrt() log() etc. Always use it for sums.",
         ["cuánto es 15 por 37", "calcula el 21 por ciento de 340", "raíz cuadrada de 2", "what is 12 percent of 250", "divide 1000 entre 7"],
         _calculate, {"expression": S}, reads_only=True),
    Tool("convert_units", "calc", T("Convertir unidades", "Convert units"), "Converts length, mass, volume, temperature, speed, area, data, time, energy, power, pressure.",
         ["cuántos centímetros son 6 pies", "pasa 70 grados fahrenheit a celsius", "cuántas libras son 3 kilos", "convert 10 miles to km",
          "how many ounces in a cup"], _convert_units, {"value": N, "from_unit": S, "to_unit": S}, reads_only=True),
    Tool("convert_currency", "calc", T("Convertir monedas", "Convert currency"), "Converts money with today's ECB rates (ISO codes).",
         ["cuánto son 50 dólares en euros", "pasa 100 libras a euros", "how much is 20 euros in yen", "cambio de euro a dólar"],
         _convert_currency, {"amount": N, "from_currency": S, "to_currency": S}, reads_only=True),
    Tool("weather", "weather", T("El tiempo", "Weather"), "Weather now and forecast, with sunrise and sunset (Open-Meteo). Without place: the user's city.",
         ["qué tiempo hace", "va a llover mañana", "qué tiempo va a hacer mañana", "qué tiempo hará el fin de semana en Madrid",
          "hace frío fuera", "a qué hora se pone el sol", "what's the weather like", "will it rain tomorrow", "when is sunset"], _weather,
         {"place": {**S, "default": ""}, "day": {**S, "enum": ["today", "tomorrow", "week"], "default": "today"}}, reads_only=True),
    Tool("web_search", "web", T("Buscar en internet", "Web search"), "Searches the web: titles, links and snippets.",
         ["busca en internet cuánto cuesta una rtx 5080", "quién ganó el partido ayer", "búscame información sobre", "search the web for",
          "look up the latest news about"], _web_search, {"query": S}, reads_only=True, timeout=20),
    Tool("read_page", "web", T("Leer una página", "Read a web page"), "Reads the main text of a web page.",
         ["lee esta página", "resúmeme este artículo", "qué dice esa web", "read this page", "summarize that article"],
         _read_page, {"url": S}, reads_only=True, timeout=25),
    Tool("open_website", "web", T("Abrir una web", "Open a website"), "Opens a website in the browser.",
         ["abre youtube", "entra en la web del tiempo", "llévame a github", "open google maps", "go to reddit"],
         _open_website, {"site": {**S, "description": "address or name of the site"}}, kind="open"),
    Tool("open_app", "pc", T("Abrir un programa", "Open a program"), "Opens an installed program by its name.",
         ["abre spotify", "arranca el bloc de notas", "lanza steam", "open discord", "start visual studio code"],
         _open_app, {"name": S}, kind="open"),
    Tool("close_app", "pc", T("Cerrar un programa", "Close a program"), "Closes an open program the normal way, as its window's close button.",
         ["cierra steam", "cierra el bloc de notas", "quita discord", "close spotify", "quit discord"], _close_app, {"name": S},
         risk="once", kind="close"),
    Tool("volume", "pc", T("Volumen", "Volume"), "The speakers' volume: get, set to a level, up/down by a step, mute or unmute.",
         ["sube el volumen", "baja el volumen un poco", "pon el volumen al 30", "silencia el ordenador", "turn the volume up", "mute"],
         _volume, {"action": {**S, "enum": ["get", "set", "up", "down", "mute", "unmute"]},
                   "level": {**N, "description": "0-100 for set; step for up/down", "default": 10}}, kind="volume"),
    Tool("now_playing", "pc", T("Qué suena", "Now playing"), "What is playing or paused on the PC, in every player.",
         ["qué suena", "qué canción es esta", "quién canta esto", "what song is this", "what's playing"], _now_playing,
         {"player": {**S, "description": "only this player (e.g. aimp, spotify, youtube); empty: all", "default": ""}}, reads_only=True),
    Tool("media_control", "pc", T("Controlar lo que suena", "Media control"),
         "Play, pause, next, previous or stop a player. Name the player whenever the user names one or has just opened one "
         "(e.g. 'aimp', 'spotify', 'youtube'); playing one pauses the others. In Spanish «para» / «pausa» mean stop / pause "
         "(«para la música» = pause), «continúa» / «reanuda» / «pon» mean play.",
         ["pausa la música", "para la música", "pon la siguiente canción", "para el vídeo", "continúa la música en aimp",
          "pause", "next song", "resume the music", "dale al play", "reproduce en aimp", "envía play al reproductor", "pon música",
          "ponle play", "play the music"], _media,
         {"action": {**S, "enum": ["play", "pause", "play_pause", "next", "previous", "stop"]},
          "player": {**S, "description": "the player's or site's name, as the user says it; empty: the one that fits", "default": ""}},
         kind="media", timeout=45),
    Tool("pc_status", "pc", T("Estado del PC", "PC status"), "CPU, RAM, disk, GPU (use, VRAM, temperature) and battery.",
         ["cómo va el ordenador", "cuánta memoria queda", "a qué temperatura está la gráfica", "how busy is the pc", "how much ram is free"],
         _pc_status, reads_only=True),
    Tool("recycle_bin", "pc", T("La papelera", "Recycle Bin"), "Whether the Recycle Bin is empty: how many items it has and how much they take.",
         ["está vacía la papelera", "mira si la papelera está vacía", "cuánto ocupa la papelera", "qué hay en la papelera de reciclaje",
          "is the recycle bin empty", "how much is in the trash"], _recycle_bin, reads_only=True),
    Tool("lock_pc", "pc", T("Bloquear el PC", "Lock the PC"), "Locks the PC (Windows' lock screen).",
         ["bloquea el ordenador", "bloquea el pc", "me voy, bloquea la pantalla", "lock the pc", "lock my computer"],
         _lock_pc, kind="lock"),
    Tool("find_files", "files", T("Buscar archivos", "Find files"),
         "Finds files or folders on the PC by words of their name or content, kind, folder and date. Only finds and lists them "
         "(numbered); to open one use open_file, to know what it says use read_file.",
         ["busca el pdf de la factura", "dónde está el documento del contrato", "encuentra las fotos de la playa",
          "qué archivos descargué ayer", "busca la carpeta de proyectos", "find my resume", "where is the file called budget"],
         _find_files, {"query": {**S, "description": "words of its name or content; empty to list by kind, folder or date", "default": ""},
                       "kind": {**S, "enum": ["any", "document", "pdf", "word", "spreadsheet", "presentation", "text", "picture", "video",
                                              "music", "archive", "program", "folder"], "default": "any"},
                       "folder": {**S, "description": "desktop, downloads, documents, pictures, videos, music or a full path; empty: anywhere", "default": ""},
                       "days": {"type": "integer", "description": "only changed or arrived in the last N days; 0: any time", "default": 0},
                       "newest": {"type": "boolean", "description": "newest first («lo último que descargué»)", "default": False}},
         reads_only=True, timeout=15),
    Tool("open_file", "files", T("Abrir un archivo", "Open a file"),
         "Opens a file or folder of the PC (a document, manual, photo, video…) with its program, for the user to look at, or shows "
         "it in its folder. which: a number from the last find_files list, its full path, or words of its name. It never runs "
         "programs or scripts. Not to know what it says (read_file), not for programs (open_app) nor web pages.",
         ["abre el primero", "ábreme la factura", "abre ese documento", "enséñamelo en la carpeta", "open the second one", "open that pdf"],
         _open_file, {"which": S, "show_in_folder": {"type": "boolean", "default": False}}, kind="open"),
    Tool("read_file", "files", T("Leer un archivo", "Read a file"),
         "Reads the text of a document (txt, Word, PDF also scanned, Excel, PowerPoint, code, pictures by OCR) to answer about it, "
         "summarize it or read it aloud. which: its number in the last find_files list, its full path, or words of its name.",
         ["léeme ese documento", "resúmeme el pdf del contrato", "qué pone en el archivo de notas", "resúmeme lo que pone en él",
          "de qué trata ese documento", "read me that file", "what does the document say", "summarize the first one"],
         _read_file, {"which": S, "part": {"type": "integer", "description": "for long files: 2, 3… to go on", "default": 1}},
         reads_only=True, timeout=40),
    Tool("read_screen", "screen", T("Leer la pantalla", "Read the screen"),
         "Reads the text on the user's screen with Windows' OCR: the window they are working in, the whole screen, or all monitors.",
         ["qué pone en la pantalla", "léeme lo que hay en esta ventana", "qué dice este mensaje de error", "traduce lo que hay en pantalla",
          "what's on my screen", "read this window", "what does this error say"],
         _read_screen, {"where": {**S, "enum": ["window", "screen", "all"], "default": "window"}}, reads_only=True, timeout=20),
    Tool("screenshot", "screen", T("Captura de pantalla", "Screenshot"),
         "Takes a screenshot (saved in Pictures › Screenshots and copied to the clipboard): the screen, the window in use, or all monitors.",
         ["haz una captura de pantalla", "captura esta ventana", "haz un pantallazo", "take a screenshot", "screenshot this window"],
         _screenshot, {"what": {**S, "enum": ["screen", "window", "all"], "default": "screen"}}, kind="capture"),
    Tool("clipboard", "screen", T("Portapapeles", "Clipboard"),
         "Reads the text on the clipboard, or copies a text to it.",
         ["qué tengo en el portapapeles", "léeme lo que he copiado", "copia esto al portapapeles", "cópiame la dirección",
          "what did I copy", "copy that to the clipboard"],
         _clipboard, {"action": {**S, "enum": ["read", "write"], "default": "read"},
                      "text": {**S, "description": "for write: the text to copy", "default": ""}}, kind="clipboard"),
    Tool("selected_text", "screen", T("Lo que tienes seleccionado", "The selected text"),
         "Works on the text the user has selected (or else copied): read it, translate, correct (spelling and grammar), summarize, "
         "formal, casual, list (bullet points), shorter, longer, or other (say how in details). The result replaces the selection, "
         "or is left copied; a summary is said. Use it for «this», «the text», «what I selected / copied». Not for a text the user "
         "says in the order itself: do that yourself.",
         ["traduce lo que tengo seleccionado al inglés", "corrige el texto seleccionado", "corrígeme esto", "qué pone en lo que he seleccionado",
          "ponlo más formal", "resume lo seleccionado", "hazlo más corto", "pásalo a una lista", "translate the selected text",
          "fix the grammar of this", "make this more casual"],
         _selection, {"action": {**S, "enum": ACTIONS},
                      "language": {**S, "description": "for translate: the language to translate into, in English (e.g. English, French)", "default": ""},
                      "details": {**S, "description": "for other, or anything more the user asked (e.g. under 50 words), in English", "default": ""},
                      "deliver": {**S, "enum": ["auto", "paste", "copy", "say"], "description": "auto: replace the selection, or copy if it came from the clipboard; a summary is said", "default": "auto"}},
         kind="edit", timeout=100),
    Tool("search_knowledge", "docs", T("Buscar en tus documentos", "Search your documents"),
         "Searches the user's own documents (the folders they chose for you: their notes, manuals, contracts, invoices, papers, "
         "books…) and gives the pieces that answer, each with its file and page. Use it whenever they ask about something that "
         "would be in their documents or files («según mis apuntes», «en el contrato», «¿qué dice el manual de…?», «¿cuánto pagué "
         "de…?»). Then answer from those pieces and say which document (and page) it comes from.",
         ["qué dicen mis documentos sobre", "según mis apuntes", "qué pone en el contrato del alquiler", "qué dice el manual de la lavadora",
          "cuánto pagué de luz el mes pasado", "busca en mis documentos", "what do my documents say about", "according to my notes",
          "what does the manual say about"],
         _search_knowledge, {"query": {**S, "description": "what to look for, as a question or the key words, with every name, figure or code the user said"},
                             "file": {**S, "description": "words of the name of the document to look in, when the user names one; empty: all", "default": ""}},
         reads_only=True, timeout=30),
    Tool("add_note", "notes", T("Apuntar una nota", "Add a note"),
         "Saves a note (a to-do, an idea, a list item) in the user's own words and language: never translate it.",
         ["apunta que tengo que comprar leche", "toma nota de esta idea", "anota el número del fontanero", "note that", "add to my notes"],
         _add_note, {"text": {**S, "description": "as the user said it, in their language"}}, kind="note"),
    Tool("find_notes", "notes", T("Buscar en las notas", "Find notes"), "Lists or searches the user's notes.",
         ["qué tengo apuntado", "léeme mis notas", "busca la nota del fontanero", "what are my notes", "find my note about"],
         _find_notes, {"query": {**S, "default": ""}}, reads_only=True),
    Tool("edit_note", "notes", T("Cambiar una nota", "Edit a note"), "Changes the text of a note.",
         ["cambia la nota de la compra", "corrige la nota del fontanero", "edit my note about", "change the note"],
         _edit_note, {"which": {**S, "description": "words of the note"}, "text": {**S, "description": "its new text"}}, kind="note"),
    Tool("delete_note", "notes", T("Borrar una nota", "Delete a note"), "Deletes a note.",
         ["borra la nota de la leche", "quita esa nota", "delete the note about", "remove my note"], _delete_note,
         {"which": {**S, "description": "words of the note"}}, risk="once", kind="delete"),
    Tool("remember", "memory", T("Recordar algo de ti", "Remember about you"), "Saves a lasting fact about the user to memory.",
         ["recuerda que mi hermana se llama Ana", "acuérdate de que soy alérgico", "añade a tu memoria que tengo una 4070",
          "guarda en tu memoria que me llamo Marcos", "remember that I'm vegetarian", "add to your memory that"],
         _remember, {"fact": {**S, "description": "third person, English: 'The user ...'"},
                     "kind": {**S, "enum": ["fact", "like", "event"], "default": "fact"}}, kind="memory"),
    Tool("forget", "memory", T("Olvidar un recuerdo", "Forget a memory"), "Removes something from memory.",
         ["olvida lo de mi trabajo", "borra de tu memoria que tengo gato", "forget about my job"],
         _forget, {"what": S}, kind="delete"),
]
