"""How AI companies name their lines: every company has a naming scheme of its own.

A company takes a scheme that suits its specialty when it names its first line, and keeps it for
good (player.ai_line_name_scheme, saved with the game). No scheme is ever used by two AI companies,
bankrupt ones and those that joined later included: when a favourite is taken the company takes
another, and when all are, it names its lines after itself, which no other company does.
"""
import re

from ai_specialties import (
    ALL_BUS, CITY_RAIL, COMMUTER_RAIL, EXPRESS_BUS, FERRY, LIGHT_RAIL, LOCAL_BUS, specialty_of,
)

PLACES = 'places'    # "Northside–Riverside Line": worked out from the route (ai._ai_place_line_name)
COMPANY = 'company'  # "Metro Transit 3": the last resort

_WORDS = {
    'colours': ("Green", "Blue", "Red", "Orange", "Purple", "Yellow", "Silver", "Gold", "Teal", "Crimson",
                "Brown", "Pink", "Copper", "Indigo", "Jade", "Amber", "Scarlet", "Violet", "Emerald", "Navy"),
    'trees': ("Oak", "Maple", "Cedar", "Elm", "Birch", "Willow", "Chestnut", "Hickory", "Juniper", "Sycamore",
              "Poplar", "Hemlock", "Linden", "Walnut", "Spruce", "Magnolia", "Hawthorn", "Aspen", "Laurel", "Beech"),
    'birds': ("Heron", "Osprey", "Gull", "Tern", "Cormorant", "Egret", "Plover", "Sandpiper", "Pelican", "Kingfisher",
              "Falcon", "Swallow", "Loon", "Petrel", "Bittern", "Curlew", "Ibis", "Kestrel", "Merlin", "Swift"),
    'stars': ("Polaris", "Vega", "Sirius", "Rigel", "Altair", "Capella", "Arcturus", "Antares", "Deneb", "Spica",
              "Regulus", "Procyon", "Castor", "Pollux", "Bellatrix", "Mira", "Aldebaran", "Canopus", "Achernar", "Mizar"),
    'greek': ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda",
              "Omicron", "Rho", "Sigma", "Tau", "Upsilon", "Phi", "Chi", "Psi", "Omega"),
    'inventors': ("Fulton", "Whitney", "Morse", "Stephenson", "Watt", "Trevithick", "Cooper", "Janney", "Westinghouse",
                  "Sprague", "Edison", "Tesla", "Otis", "Bessemer", "Ericsson", "Pullman", "Diesel", "Daimler", "Bell",
                  "Faraday"),
    'flowers': ("Rose", "Lily", "Violetta", "Iris", "Daisy", "Tulip", "Aster", "Orchid", "Peony", "Dahlia",
                "Marigold", "Lilac", "Primrose", "Zinnia", "Poppy", "Jasmine", "Camellia", "Lavender", "Foxglove", "Begonia"),
    'virtues': ("Liberty", "Unity", "Concord", "Harmony", "Fortune", "Progress", "Prosperity", "Industry", "Courage",
                "Endeavor", "Justice", "Honor", "Triumph", "Victory", "Resolute", "Reliance", "Enterprise", "Providence",
                "Independence", "Hope"),
}
# "M4": the letter before the number.
_PREFIXES = {'x_numbers': 'X', 'm_numbers': 'M', 'l_numbers': 'L', 's_numbers': 'S', 't_numbers': 'T',
             'b_numbers': 'B', 'r_numbers': 'R'}
SCHEMES = ('letters', 'numbers', 'bus_numbers', PLACES, 'roman', *_PREFIXES, *_WORDS)

# Best first; then any other scheme still free, in the order of SCHEMES.
_FAVOURITES = {
    CITY_RAIL: ('letters', 'numbers', 'm_numbers', 'roman', 'greek'),
    LIGHT_RAIL: ('colours', 'trees', 'l_numbers', 't_numbers', 'flowers'),
    LOCAL_BUS: ('bus_numbers', 'b_numbers', 'r_numbers'),
    ALL_BUS: ('bus_numbers', 'b_numbers', 'r_numbers'),
    EXPRESS_BUS: ('x_numbers', 'stars', 'r_numbers'),
    COMMUTER_RAIL: (PLACES, 'inventors', 's_numbers', 'virtues'),
    FERRY: (PLACES, 'birds', 'virtues', 'stars'),
}

_ROMAN = ((100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I'))


def _roman(n: int) -> str:
    out = ''
    for value, sign in _ROMAN:
        while n >= value:
            out, n = out + sign, n - value
    return out


def name_at(scheme: str, n: int, kind: str = None, company: str = '') -> str:
    """The scheme's name number ``n`` (from 0) for a line; ``kind``: 'bus', 'ferry' or None (rail)."""
    ending = {'bus': 'Bus', 'ferry': 'Ferry'}.get(kind, 'Line')
    if scheme == 'letters':
        return f"{chr(ord('A') + n % 26) * (n // 26 + 1)} {ending}"
    if scheme == 'numbers':
        return f"{n + 1} {ending}"
    if scheme == 'bus_numbers':   # (horse cars on rails before there are buses: "Route 12")
        return f"{'Bus' if kind == 'bus' else 'Ferry' if kind == 'ferry' else 'Route'} {n + 1}"
    if scheme == 'roman':
        return f"{ending} {_roman(n + 1)}"
    if scheme in _PREFIXES:
        return f"{_PREFIXES[scheme]}{n + 1}"
    if scheme in _WORDS:
        words = _WORDS[scheme]
        again = n // len(words)
        return f"{words[n % len(words)]} {ending}" + (f" {again + 1}" if again else '')
    return f"{company} {ending} {n + 1}"


def _scheme_of_name(name: str):
    """The scheme a line's name follows (None: named after places, or by hand)."""
    ending = r'(?:Line|Bus|Ferry)'
    if re.fullmatch(rf'([A-Z])\1* {ending}', name):
        return 'letters'
    if re.fullmatch(rf'\d+ {ending}', name):
        return 'numbers'
    if re.fullmatch(r'(?:Bus|Route|Ferry) \d+', name):
        return 'bus_numbers'
    if re.fullmatch(rf'{ending} [IVXLC]+', name):
        return 'roman'
    for scheme, prefix in _PREFIXES.items():
        if re.fullmatch(rf'{prefix}\d+', name):
            return scheme
    word = re.fullmatch(rf'(\w+) {ending}(?: \d+)?', name)
    return next((s for s, words in _WORDS.items() if word and word.group(1) in words), None)


def naming_scheme(game, player) -> str:
    """The company's own naming scheme, taken now if it has none yet. Companies of older saves take
    theirs in turn, each keeping the style of its lines when no other company has it."""
    players = [p for p in (game.get_players() or []) if getattr(p, 'is_ai', False)] if game is not None else []
    if not any(p is player for p in players):
        players.append(player)
    used = {}
    for p in players:   # (a scheme already held twice, e.g. by a company copied into this game: the first keeps it)
        scheme = getattr(p, 'ai_line_name_scheme', None)
        if scheme and (scheme == COMPANY or scheme not in used):
            used[scheme] = p
        else:
            p.ai_line_name_scheme = None
    seed = int(getattr(game, '_ai_rng_seed', 0) or 0)
    with_lines = [p for p in players if p.get_line_names()]
    for p in with_lines + [player]:
        if getattr(p, 'ai_line_name_scheme', None):
            continue
        names = [_scheme_of_name(name) for name in p.get_line_names() or []]
        styles = sorted({s for s in names if s}, key=lambda s: -names.count(s))
        favourites = list(_FAVOURITES.get(specialty_of(p), ()))
        if favourites[:2] == ['letters', 'numbers'] and seed % 2:
            favourites[:2] = ['numbers', 'letters']
        p.ai_line_name_scheme = next(
            (s for s in (*styles, *favourites, *SCHEMES) if s not in used), COMPANY)
        used[p.ai_line_name_scheme] = p
    return player.ai_line_name_scheme
