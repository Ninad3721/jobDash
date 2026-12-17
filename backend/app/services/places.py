"""Enough geography to answer one question: can this person work where the job is?"""
import re

COUNTRIES: dict[str, list[str]] = {
    "India": ["bharat"], "United States": ["usa", "u.s.", "us", "united states of america", "america"],
    "United Kingdom": ["uk", "u.k.", "england", "scotland", "london"], "Canada": ["toronto", "vancouver"],
    "Germany": ["deutschland", "berlin", "munich", "hamburg", "frankfurt", "cologne"], "France": ["paris"],
    "Netherlands": ["amsterdam"], "Ireland": ["dublin"], "Spain": ["madrid", "barcelona"], "Portugal": ["lisbon"],
    "Italy": ["milan"], "Poland": ["warsaw", "krakow"], "Sweden": ["stockholm"], "Switzerland": ["zurich"],
    "Austria": ["vienna"], "Belgium": ["brussels"], "Denmark": ["copenhagen"], "Norway": ["oslo"], "Finland": ["helsinki"],
    "Romania": ["bucharest"], "Czech Republic": ["czechia", "prague"], "Ukraine": [], "Turkey": ["istanbul"],
    "Israel": ["tel aviv"], "United Arab Emirates": ["uae", "dubai", "abu dhabi"], "Saudi Arabia": ["riyadh"],
    "Singapore": [], "Japan": ["tokyo"], "South Korea": ["seoul"], "China": ["shanghai", "beijing"],
    "Australia": ["sydney", "melbourne"], "New Zealand": ["auckland"], "Philippines": ["manila"], "Indonesia": ["jakarta"],
    "Malaysia": ["kuala lumpur"], "Vietnam": [], "Thailand": ["bangkok"], "Pakistan": [], "Bangladesh": [], "Sri Lanka": [],
    "Nepal": [], "Brazil": ["sao paulo", "são paulo"], "Mexico": ["mexico city"], "Argentina": ["buenos aires"],
    "Colombia": ["bogota"], "Chile": ["santiago"], "South Africa": ["cape town", "johannesburg"], "Nigeria": ["lagos"],
    "Kenya": ["nairobi"], "Costa Rica": [], "Peru": ["lima"], "Uruguay": [], "Estonia": ["tallinn"], "Lithuania": ["vilnius"],
    "Latvia": [], "Hungary": ["budapest"], "Greece": ["athens"], "Serbia": ["belgrade"], "Bulgaria": ["sofia"], "Croatia": [], "Slovakia": [],
    "Taiwan": ["taipei"], "Hong Kong": [], "Ghana": [], "Morocco": [], "Qatar": ["doha"], "Kuwait": [], "Oman": [], "Bahrain": [], "Egypt": ["cairo"],
}
US_CITIES = ["san francisco", "new york", "nyc", "seattle", "austin", "boston", "chicago", "los angeles", "denver", "atlanta",
             "california", "texas", "washington", "bay area", "palo alto", "mountain view"]
CITIES: dict[str, list[str]] = {  # Indian cities and their other names
    "Bengaluru": ["bangalore"], "Mumbai": ["bombay", "navi mumbai"], "Delhi NCR": ["delhi", "new delhi", "ncr"],
    "Gurugram": ["gurgaon"], "Noida": ["greater noida"], "Hyderabad": ["secunderabad"], "Chennai": ["madras"], "Pune": [],
    "Kolkata": ["calcutta"], "Ahmedabad": [], "Jaipur": [], "Kochi": ["cochin"], "Indore": [], "Chandigarh": ["mohali"],
    "Coimbatore": [], "Lucknow": [], "Bhopal": [], "Nagpur": [], "Surat": [], "Vadodara": ["baroda"],
    "Thiruvananthapuram": ["trivandrum"], "Visakhapatnam": ["vizag"], "Bhubaneswar": [], "Mysuru": ["mysore"], "Goa": [],
}
NCR = {"Delhi NCR", "Gurugram", "Noida"}
_EUROPE = ["Germany", "France", "Netherlands", "Ireland", "Spain", "Portugal", "Italy", "Poland", "Sweden", "Switzerland",
           "Austria", "Belgium", "Denmark", "Norway", "Finland", "Romania", "Estonia", "Lithuania", "Latvia", "Hungary", "Greece", "Bulgaria", "Croatia", "Slovakia", "Czech Republic", "Ukraine", "United Kingdom"]
_ASIA = ["India", "Singapore", "Japan", "South Korea", "China", "Philippines", "Indonesia", "Malaysia", "Vietnam",
         "Thailand", "Pakistan", "Bangladesh", "Sri Lanka", "Nepal"]
_LATAM = ["Brazil", "Mexico", "Argentina", "Colombia", "Chile"]
REGIONS: dict[str, list[str]] = {
    "europe": _EUROPE, "eu": _EUROPE, "emea": [*_EUROPE, "United Arab Emirates", "Saudi Arabia", "Israel", "Turkey",
                                               "South Africa", "Nigeria", "Kenya", "Egypt"],
    "asia": _ASIA, "apac": [*_ASIA, "Australia", "New Zealand"], "south asia": ["India", "Pakistan", "Bangladesh", "Sri Lanka", "Nepal"],
    "latam": _LATAM, "latin america": _LATAM, "south america": _LATAM, "north america": ["United States", "Canada", "Mexico"],
    "americas": ["United States", "Canada", *_LATAM], "africa": ["South Africa", "Nigeria", "Kenya", "Egypt"],
    "middle east": ["United Arab Emirates", "Saudi Arabia", "Israel", "Egypt"], "oceania": ["Australia", "New Zealand"],
}
WORLDWIDE = re.compile(r"\b(worldwide|anywhere|global(ly)?|work from anywhere|any country|international)\b", re.I)


def _has(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", text) is not None


def cities_in(text: str) -> set[str]:
    t = text.lower()
    return {c for c, al in CITIES.items() if any(_has(t, w) for w in [c.lower(), *al])}


def countries_in(text: str) -> set[str]:
    """Every country the text allows, with regions such as "Europe" expanded."""
    t = text.lower()
    found = {c for c, al in COUNTRIES.items() if any(_has(t, w) for w in [c.lower(), *al])}
    for region, members in REGIONS.items():
        if _has(t, region):
            found.update(members)
    if cities_in(text):
        found.add("India")
    if any(_has(t, c) for c in US_CITIES) or re.search(r",\s*(?:A[LKZR]|C[AOT]|DE|FL|GA|HI|I[ADL]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b", text):
        found.add("United States")
    return found


def is_worldwide(text: str) -> bool:
    return bool(WORLDWIDE.search(text))
