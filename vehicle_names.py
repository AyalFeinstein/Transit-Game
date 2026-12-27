"""Old vehicle names and the names in vehicle_presets.py that replaced them.

Saved games and older rulesets still hold the old names: vehicle.Vehicle renames a vehicle as it is loaded, and
lookups by name go through canonical_vehicle_name so either name finds the vehicle.
"""
import functools
import re

VEHICLE_NAME_ALIASES = {
    # Steam locomotives
    "Stephenson's Rocket": "Rocket Coal",
    "Stephenson 2-2-2 Patentee": "2-2-2 Coal",
    "Norris 4-2-0 Lafayette": "2-2-2 Wood",
    "0-6-0 Tank Coal": "0-6-0",
    "Baldwin 0-6-0 Switcher": "0-6-0",
    "4-4-0 American Standered Coal": "4-4-0 American Coal",
    "Baldwin 4-4-0 American": "4-4-0 American Coal",
    "4-4-0 American Standered Wood": "4-4-0 American Wood",
    "Rogers 4-4-0 American": "4-4-0 American Wood",
    "PRR G5s": "PRR G5",
    # Diesel locomotives and railcars
    "GM Boxcab Switcher": "ALCO-GE-IR Boxcab",
    "EMD F-40PH": "EMD F40PH",
    "Siemens Charger": "Siemens Charger SC-44",
    "Diesel Railcar": "EMC Doodlebug",
    "Pioneer Zephyr": "Budd Pioneer Zephyr",
    "Pioneer Zephyr Additional Car": "Budd Zephyr Coach",
    "Budd Zephyr Coach-Observation Car": "Budd Zephyr Coach",
    "Diesel Multiple Unit": "Budd RDC-1",
    "Diesel Multiple Unit additional car": "Budd RDC-9",
    # Streetcars and light rail
    "St. Louis Car PCC Streetcar": "PCC Streetcar",
    "Birney Safety Streetcar": "Brill Basic Trolley",
    "Brill Birney Safety Car": "Brill Basic Trolley",
    "Brill Trolley": "Brill Basic Trolley",
    "Seimans SD LRV": "Siemens-Duewag U2",
    # Subway cars (power car, then the cars it is bought with)
    "Gate Stock Subway Car": "Jackson & Sharp Gate Car",
    "Gate Stock Subway additional car": "Jackson & Sharp Gate Trailer",
    "Gibbs Subway Car": "ACF Gibbs Hi-V",
    "Gibbs Subway additional car": "ACF Hi-V Trailer",
    "Modern Subway Car": "ACF R1 Subway Car",
    "R1 Subway Car": "ACF R4 Subway Car",
    "Contemporary Subway Car": "R62 Subway Car",
    "Kawasaki R62 Subway Car": "R62 Subway Car",
    "Bombardier R62A Subway Car": "R62A Subway Car",
    # Electric locomotives
    "GG-1": "PRR GG1",
    "AEM-7": "EMD AEM-7",
    "ACS-64": "Siemens ACS-64",
    # Electric multiple units
    "Interurban Car": "Niles Interurban Car",
    "Interurban additional car": "Niles Interurban Trailer",
    "Modern EMU": "GE Silverliner IV",
    "Modern EMU additional car": "GE Silverliner IV Married-Pair Car",
    # (a power car and the cars it is bought with share one name)
    "Metropolitan M1 Commuter": "Metropolitan M1",
    "Metropolitan M1 additional car": "Metropolitan M1",
    "Budd M1 Metropolitan": "Metropolitan M1",
    "Budd M1A Metropolitan": "Metropolitan M1",
    "Metropolitan M7 Commuter": "Metropolitan M7",
    "Metropolitan M7 additional car": "Metropolitan M7",
    "Bombardier M7": "Metropolitan M7",
    "Bombardier M7A": "Metropolitan M7",
    "Metropolitan M9 Commuter": "Metropolitan M9",
    "Metropolitan M9 additional car": "Metropolitan M9",
    "Kawasaki M9": "Metropolitan M9",
    "Kawasaki M9A": "Metropolitan M9",
    "Stadler KISS additional car": "Stadler KISS Intermediate Car",
    "Avelia Horizon": "Alstom Avelia Horizon",
    "Avelia Horizon additional car": "Alstom Avelia Horizon Trailer",
    # Horse-drawn vehicles
    "Horse-Drawn Carriage": "Hackney Carriage",
    "Horse-Drawn Omnibus": "Abbot-Downing Omnibus",
    "Horse-Drawn Streetcar": "John Stephenson Horsecar",
    # Passenger cars
    "Wooden Coach Car": "Imlay Coach Car",
    "Crackerbox Passenger Car": "Wason Wooden Coach",
    "BU Passenger Car": "Barney & Smith Coach",
    "Harriman First Class Car": "Harriman Parlor Car",
    "Suburban Passenger Car": "Pullman Heavyweight Coach",
    "Pullman Gallery Car": "Pullman-Standard Gallery Car",
    "Superliner First Class Car": "Superliner Sleeping Car",
    "Horizon First Class Car": "Bombardier Horizon Club Car",
    "Horizon Passenger Car": "Bombardier Horizon Coach",
    # Ferries
    "Early Ferry": "Fulton Steam Ferry",
    "Steam Ferry": "Walking-Beam Sidewheel Ferry",
    "Steamboat": "Walking-Beam Sidewheel Ferry",
    "Modern Ferry": "Steel Electric-class Ferry",
    "Deisel Ferry": "Steel Electric-class Ferry",
    "Gas Ferry": "Evergreen State-class Ferry",
    "Large Catamaran": "Westamaran 95",
    "High-Speed Ferry": "Incat Wave-Piercing Catamaran",
    # Buses
    "Early Motor Bus": "Benz Motor Omnibus",
    "Double-Decker Bus": "AEC K-type Double-Decker",
    "Standard City Bus": "Twin Coach Model 40",
    "Articulated Bus": "Twin Coach Super Twin",
    "Modern Low-Floor Bus": "New Flyer D40LF",
    "Hybrid Bus": "Orion VII Hybrid",
    "Electric Bus": "Proterra EcoRide BE35",
    "BRT Bus": "Van Hool Exqui.City",
}

# An older catalog listed the 1999 commuter unit as a second "Metropolitan M1 Commuter"; the car it
# came with tells it apart.
_RENAME_BY_ASSOCIATED_CAR = {
    ("Metropolitan M1 Commuter", "Metropolitan M7 additional car"): "Metropolitan M7",
}


# Old names of cars that a power car now uses: "R62 Subway Car" was once the car bought with the
# "Contemporary Subway Car", and is now that power car's own name.
_CAR_ALIASES = {
    "R62 Subway Car": "R62A Subway Car",
}


def canonical_vehicle_name(name):
    """The current name for ``name`` (itself when it is not an old name). For cars, see
    canonical_car_name."""
    if not isinstance(name, str):
        return name
    return VEHICLE_NAME_ALIASES.get(name, name)


def canonical_car_name(name):
    """The current name for a railcar's name ``name`` (or for the car a power car comes with)."""
    if not isinstance(name, str):
        return name
    return _CAR_ALIASES.get(name) or canonical_vehicle_name(name)


def renamed_vehicle_name(name, associated_railcar_name=None):
    """The current name of a vehicle saved as ``name`` (with the car it came with, if any)."""
    special = _RENAME_BY_ASSOCIATED_CAR.get((name, associated_railcar_name))
    return special or canonical_vehicle_name(name)


STARTING_CAR_NAME = "Standard Passenger"   # what the car of a company's starting trainsets is called


def railcar_model_name(name: str) -> str:
    """The catalog name of a railcar. The cars of a ready-made trainset are numbered ("Imlay Coach
    Car_0", "Imlay Coach Car_1"...): the number is left off. A starting trainset's car is the
    catalog's earliest one under a name of its own."""
    if name == STARTING_CAR_NAME:
        from vehicle_presets import get_vehicle_registry
        earliest = get_vehicle_registry().get_earliest_railcar()
        return earliest.name if earliest else name
    return _unnumbered_car_name(name)


@functools.lru_cache(maxsize=None)
def _unnumbered_car_name(name: str) -> str:
    return canonical_car_name(re.sub(r'_\d+$', '', name))
