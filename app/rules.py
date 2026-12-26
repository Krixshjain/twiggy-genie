"""Guardrails. Plain functions with no database and no LLM, so they always behave the same."""
import math

CONFIRMATION_TTL_SECONDS = 10 * 60
HIGH_VALUE_LIMIT = 2000       # above this, the user must confirm twice
MAX_DELIVERY_KM = 25          # also stops ordering from a different city
MAX_QUANTITY = 50
ROAD_FACTOR = 1.3             # roads are longer than a straight line
SPEED_KMPH = 25

CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777), "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867), "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
CITY_ALIASES = {"bangalore": "Bengaluru", "new delhi": "Delhi", "bombay": "Mumbai", "madras": "Chennai"}
DIETS = ("veg", "jain", "eggetarian", "nonveg")
DIET_ALIASES = {"vegetarian": "veg", "non-veg": "nonveg", "non_veg": "nonveg", "non veg": "nonveg",
                "nonvegetarian": "nonveg", "non-vegetarian": "nonveg", "egg": "eggetarian"}
KNOWN_ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
ALLERGEN_ALIASES = {
    "peanuts": ["peanut"], "groundnut": ["peanut"], "groundnuts": ["peanut"],
    "nut": ["peanut", "tree_nut"], "nuts": ["peanut", "tree_nut"],
    "tree nut": ["tree_nut"], "tree nuts": ["tree_nut"], "tree_nuts": ["tree_nut"], "tree-nut": ["tree_nut"],
    "tree-nuts": ["tree_nut"], "cashew": ["tree_nut"], "cashews": ["tree_nut"], "almond": ["tree_nut"],
    "almonds": ["tree_nut"], "milk": ["dairy"], "lactose": ["dairy"], "eggs": ["egg"], "wheat": ["gluten"],
    "soya": ["soy"], "prawn": ["shellfish"], "prawns": ["shellfish"], "shrimp": ["shellfish"], "crab": ["shellfish"],
}


class RuleError(Exception):
    """A request the rules refuse. `code` is for programs, `message` is for people."""
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def clean_allergens(values: list[str]) -> list[str]:
    found: set[str] = set()
    for value in values:
        key = value.strip().lower()
        if key:
            found.update(ALLERGEN_ALIASES.get(key, [key.replace(" ", "_").replace("-", "_")]))
    return sorted(found)


def clean_diet(value: str) -> str:
    key = value.strip().lower()
    key = DIET_ALIASES.get(key, key)
    if key not in DIETS:
        raise RuleError("INVALID_DIET", f"diet must be one of: {', '.join(DIETS)}")
    return key


def clean_city(value: str) -> str:
    key = value.strip().lower()
    city = CITY_ALIASES.get(key, key.title())
    if city not in CITY_CENTRES:
        raise RuleError("INVALID_CITY", f"Twiggy delivers in: {', '.join(CITY_CENTRES)}")
    return city


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "veg":
        return veg_type == "veg"
    return veg_type == "veg" and jain_friendly  # jain, and the safe choice for anything unknown


def why_blocked(diet: str, allergens: list[str], dish) -> str | None:
    """The one check used by search, menu, cart, preview and order. None means the dish is safe."""
    clash = sorted(set(allergens) & set(dish.allergens))
    # Also read the name, so a dish with a missing tag ("Peanut Chikki") is still caught.
    named = [a for a in allergens if a not in clash and a.replace("_", " ") in dish.name.lower()]
    if clash or named:
        return f"ALLERGEN_BLOCKED: {dish.name} contains {', '.join(clash + named)}, which is on your allergen list."
    if not diet_allows(diet, dish.veg_type, dish.jain_friendly):
        return f"DIET_BLOCKED: {dish.name} does not fit a {diet} diet."
    return None


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Haversine formula: straight-line distance between two points on the Earth."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> int:
    return math.ceil(km * ROAD_FACTOR / SPEED_KMPH * 60)
