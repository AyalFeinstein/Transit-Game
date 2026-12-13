"""Old vehicle names and the real model names that replaced them.

Vehicles were renamed to real models (builder and model where there is one). Saved games and
older rulesets still hold the old names: vehicle.Vehicle renames a vehicle as it is loaded, and
lookups by name go through canonical_vehicle_name so either name finds the vehicle.
"""

VEHICLE_NAME_ALIASES = {
    # Steam locomotives
    "Rocket Coal": "Stephenson's Rocket",
    "2-2-2 Coal": "Stephenson 2-2-2 Patentee",
    "2-2-2 Wood": "Norris 4-2-0 Lafayette",
    "0-6-0 Tank Coal": "Baldwin 0-6-0 Switcher",
    "4-4-0 American Standered Coal": "Baldwin 4-4-0 American",
    "4-4-0 American Standered Wood": "Rogers 4-4-0 American",
    "PRR G5": "PRR G5s",
    # Diesel locomotives and railcars
    "GM Boxcab Switcher": "ALCO-GE-IR Boxcab",
    "EMD F-40PH": "EMD F40PH",
    "Siemens Charger": "Siemens Charger SC-44",
    "Diesel Railcar": "EMC Doodlebug",
    "Pioneer Zephyr": "Budd Pioneer Zephyr",
    "Pioneer Zephyr Additional Car": "Budd Zephyr Coach-Observation Car",
    "Diesel Multiple Unit": "Budd RDC-1",
    "Diesel Multiple Unit additional car": "Budd RDC-9",
    # Streetcars and light rail
    "PCC Streetcar": "St. Louis Car PCC Streetcar",
    "Birney Safety Streetcar": "Brill Birney Safety Car",
    "Seimans SD LRV": "Siemens-Duewag U2",
    # Subway cars (power car, then the cars it is bought with)
    "Gate Stock Subway Car": "Jackson & Sharp Gate Car",
    "Gate Stock Subway additional car": "Jackson & Sharp Gate Trailer",
    "Gibbs Subway Car": "ACF Gibbs Hi-V",
    "Gibbs Subway additional car": "ACF Hi-V Trailer",
    "Modern Subway Car": "ACF R1 Subway Car",
    "R1 Subway Car": "ACF R4 Subway Car",
    "Contemporary Subway Car": "Kawasaki R62 Subway Car",
    "R62 Subway Car": "Bombardier R62A Subway Car",
    # Electric locomotives
    "GG-1": "PRR GG1",
    "AEM-7": "EMD AEM-7",
    "ACS-64": "Siemens ACS-64",
    # Electric multiple units
    "Interurban Car": "Niles Interurban Car",
    "Interurban additional car": "Niles Interurban Trailer",
    "Modern EMU": "GE Silverliner IV",
    "Modern EMU additional car": "GE Silverliner IV Married-Pair Car",
    "Metropolitan M1 Commuter": "Budd M1 Metropolitan",
    "Metropolitan M1 additional car": "Budd M1A Metropolitan",
    "Metropolitan M7 Commuter": "Bombardier M7",
    "Metropolitan M7 additional car": "Bombardier M7A",
    "Metropolitan M9 Commuter": "Kawasaki M9",
    "Metropolitan M9 additional car": "Kawasaki M9A",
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
    ("Metropolitan M1 Commuter", "Metropolitan M7 additional car"): "Bombardier M7",
}


def canonical_vehicle_name(name):
    """The current name for ``name`` (itself when it is not an old name)."""
    if not isinstance(name, str):
        return name
    return VEHICLE_NAME_ALIASES.get(name, name)


def renamed_vehicle_name(name, associated_railcar_name=None):
    """The current name of a vehicle saved as ``name`` (with the car it came with, if any)."""
    special = _RENAME_BY_ASSOCIATED_CAR.get((name, associated_railcar_name))
    return special or canonical_vehicle_name(name)
