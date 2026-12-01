import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


@dataclass(frozen=True)
class OnlineAnswer:
    text: str
    url: str
    source: str


class AnswerUnavailable(Exception):
    pass


WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "light freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 66: "light freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light rain showers",
    81: "rain showers", 82: "heavy rain showers", 85: "light snow showers",
    86: "heavy snow showers", 95: "thunderstorms", 96: "thunderstorms with hail",
    99: "thunderstorms with hail",
}
NEWS_FEEDS = {"": "top-stories", "india": "india-news", "world": "world-news"}
USER_AGENT = "PalmCadence/1.0 (Windows voice assistant; interactive weather, headlines and facts)"


def fetch(url, **parameters):
    if parameters:
        url += "?" + urlencode(parameters)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=7) as response:
        data = response.read(1_500_001)
    if len(data) > 1_500_000:
        raise OSError("The source sent too much data.")
    return data


def weather(city):
    matches = json.loads(fetch("https://geocoding-api.open-meteo.com/v1/search", name=city,
                               count=1, language="en", format="json")).get("results")
    if not matches:
        raise AnswerUnavailable(f"I couldn’t find {city}. Try the city name on its own.")
    place = matches[0]
    result = json.loads(fetch("https://api.open-meteo.com/v1/forecast", latitude=place["latitude"],
                              longitude=place["longitude"], timezone="auto",
                              current="temperature_2m,apparent_temperature,weather_code"))
    current = result["current"]
    location = place["name"]
    region = place.get("admin1") or place.get("country")
    if region and region != location:
        location += f", {region}"
    conditions = WEATHER_CODES.get(current["weather_code"])
    temperature = round(current["temperature_2m"])
    feels_like = round(current["apparent_temperature"])
    description = f"It’s {temperature} degrees Celsius in {location}"
    if conditions:
        description += f", with {conditions}" if current["weather_code"] >= 51 else f", and {conditions}"
    description += "."
    if abs(feels_like - temperature) >= 2:
        description += f" It feels like {feels_like}."
    return OnlineAnswer(description, "https://open-meteo.com/", "Open-Meteo")


def headlines(edition):
    feed = fetch(f"https://feeds.feedburner.com/ndtvnews-{NEWS_FEEDS[edition]}")
    items = ElementTree.fromstring(feed).findall("./channel/item")
    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    stories = []
    for item in items:
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
        except ValueError:
            continue
        if published.tzinfo is None or published < cutoff:
            continue
        title = " ".join(unescape(item.findtext("title") or "").split()).rstrip(" .!?")
        url = safe_source(item.findtext("link"), ("ndtv.com", "www.ndtv.com"))
        if title and title not in {story[0] for story in stories}:
            stories.append((title, url))
        if len(stories) == 2:
            break
    if not stories:
        raise AnswerUnavailable("I couldn’t find any recent headlines right now.")
    text = "Here’s what NDTV is reporting. " + ". ".join(title for title, _ in stories) + "."
    return OnlineAnswer(text, stories[0][1] or "https://www.ndtv.com/", "NDTV.com")


def safe_source(url, hosts):
    url = (url or "").strip()
    parsed = urlsplit(url)
    return url if parsed.scheme == "https" and parsed.netloc in hosts else ""


def lookup(topic):
    short_topic = topic.split(maxsplit=1)
    titles = [topic, short_topic[1]] if len(short_topic) == 2 and short_topic[0].casefold() in {"a", "an", "the"} else [topic]
    for title in titles:
        result = json.loads(fetch("https://en.wikipedia.org/w/api.php", action="query", titles=title,
                                  prop="info|extracts|pageprops", inprop="url", exintro=1, explaintext=1,
                                  exsentences=2, redirects=1, format="json", formatversion=2))
        pages = result.get("query", {}).get("pages") or []
        if not pages:
            continue
        page = pages[0]
        text = " ".join(page.get("extract", "").split())
        source = safe_source(page.get("fullurl"), ("en.wikipedia.org",))
        if text and source and "disambiguation" not in page.get("pageprops", {}):
            if len(text) > 480:
                text = text[:478].rsplit(" ", 1)[0] + "…"
            return OnlineAnswer(text, source, "Wikipedia")
    raise AnswerUnavailable("I couldn’t find a short answer. You can ask me to search Google for that.")


def answer(action, query):
    try:
        return {"weather": weather, "headlines": headlines, "lookup": lookup}[action](query)
    except (KeyError, OSError, TypeError, ValueError, ElementTree.ParseError) as error:
        service = {"weather": "the weather service", "headlines": "the news service", "lookup": "Wikipedia"}[action]
        raise AnswerUnavailable(f"I couldn’t reach {service} just now. Try again in a moment.") from error
