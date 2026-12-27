"""Government entity: 50 seats + tiebreaker, controls taxes, re-elected every 6 years.
Seats have different influence: leader (tiebreaker) has most; new seats have less and gain over time."""
import random
from typing import Optional


# Small chance each year that laws override favor (pass favorable laws for unfavored, or vice versa)
# Low value = laws most likely favor the player the government favors
LAW_OVERRIDE_CHANCE = 0.01

# First election year - seats are hidden (gray) until then; can be lobbyed before
FIRST_ELECTION_YEAR = 1832

# Seats that favour no company belong to the anti-transit party (stored as None in the seat
# list). get_seats_with_allegiance shows them with this id.
ANTI_TRANSIT_PARTY_ID = 'anti_transit_party'
# A bankrupt company's seats (and the leader, if it held it) become unaffiliated until the next
# election: they favour no one, have no influence and do not vote. Easy to win by lobbying.
UNAFFILIATED_SEAT = 'unaffiliated'
# The leader's index among the lobbied seats (the 50 seats are 0-49).
LEADER_SEAT_INDEX = 50


class AntiTransitParty:
    """The anti-transit party: a separate player in the National Congress with its own funds,
    which it spends each year on lobbying seats and suing transit companies. Its seats are
    unfavourable to every company."""

    is_ai = False

    def __init__(self, money: int = 0):
        from game_presets import ANTI_TRANSIT_PARTY_NAME
        self.name = ANTI_TRANSIT_PARTY_NAME
        self.money = int(money)
        self.last_income = 0
        self.history = []   # [{'year', 'income', 'lobby_spent', 'seats_won', 'lawsuits'}]

    def get_name(self) -> str:
        return self.name

    def get_money(self) -> int:
        return int(self.money)

    def add_money(self, amount) -> None:
        self.money = int(self.money + int(amount))

    def deduct_money(self, amount) -> None:
        self.money = max(0, int(self.money - int(amount)))

# Influence: leader weight (tiebreaker counts as this many seats), base seat weight, new-seat penalty
LEADER_INFLUENCE_WEIGHT = 3.0  # Leader counts as ~3 seats
BASE_SEAT_INFLUENCE = 1.0
NEW_SEAT_INFLUENCE = 0.4  # Newly elected seats start at 40%
INFLUENCE_GROWTH_PER_YEAR = 0.1  # +10% per year until full


class Government:
    """Government with 50 seats + 1 tiebreaker leader.
    Each seat is favorable (True) or unfavorable (False) to a given player.
    Government controls tax rates. Re-elected every 6 years.
    Seats are hidden (gray) until first election (1832); can be lobbyed before then.
    Seats favouring no company (None) belong to the anti-transit party (anti_transit_party)."""

    NUM_SEATS = 50
    ELECTION_INTERVAL = 6

    def __init__(self, start_year: int, num_players: int):
        """Create government. start_year: game start year. num_players: for seat assignment."""
        self._election_year = FIRST_ELECTION_YEAR - self.ELECTION_INTERVAL  # So first election is 1832
        self._num_players = num_players
        self._seats: list[Optional[int]] = []
        self._tiebreaker: Optional[int] = None
        self._lobbied_hidden: set[int] = set()   # (no longer used: lobbied seats stay as they were)
        # Seats won by lobbying: {seat index (LEADER_SEAT_INDEX for the leader): the company id, or
        # None for the anti-transit party}. A won seat keeps its holder until the next election,
        # where it goes to the lobbyist (see _apply_lobbied_seats).
        self._lobbied_seats: dict = {}
        self._last_override_year: Optional[int] = None  # Override only lasts one turn; next year normal
        self._has_held_election = False
        # Per-seat influence: (elected_year, years_held) - new seats have less influence, grows over time
        self._seat_elected_year: list[Optional[int]] = [None] * self.NUM_SEATS
        self._tiebreaker_elected_year: Optional[int] = None
        self._current_year = start_year
        self._start_year = start_year
        from game_presets import ANTI_TRANSIT_PARTY_START_FUNDS
        self.anti_transit_party = AntiTransitParty(ANTI_TRANSIT_PARTY_START_FUNDS)
        self._randomize_seats()

    def add_player(self, player_id: int) -> None:
        """Add a new player to government (e.g. from random AI spawn)."""
        self._num_players = max(self._num_players, player_id + 1)

    def get_anti_transit_party(self) -> AntiTransitParty:
        party = getattr(self, 'anti_transit_party', None)
        if party is None:   # games saved before the party existed
            from game_presets import ANTI_TRANSIT_PARTY_START_FUNDS
            party = self.anti_transit_party = AntiTransitParty(ANTI_TRANSIT_PARTY_START_FUNDS)
        return party

    def party_seat_weight(self, year: int = None) -> float:
        """Election weight of the anti-transit party (each company's is about 1): weak at first
        (ANTI_TRANSIT_PARTY_START_SEAT_WEIGHT), growing ANTI_TRANSIT_PARTY_SEAT_WEIGHT_GROWTH a year
        up to ANTI_TRANSIT_PARTY_MAX_SEAT_WEIGHT."""
        from game_presets import (
            ANTI_TRANSIT_PARTY_MAX_SEAT_WEIGHT, ANTI_TRANSIT_PARTY_SEAT_WEIGHT_GROWTH,
            ANTI_TRANSIT_PARTY_START_SEAT_WEIGHT,
        )
        year = self._current_year if year is None else year
        years = max(0, int(year) - int(getattr(self, '_start_year', FIRST_ELECTION_YEAR - 2)))
        return min(ANTI_TRANSIT_PARTY_MAX_SEAT_WEIGHT,
                   ANTI_TRANSIT_PARTY_START_SEAT_WEIGHT + ANTI_TRANSIT_PARTY_SEAT_WEIGHT_GROWTH * years)

    def party_seat_count(self) -> int:
        """Seats held by the anti-transit party (hidden lobby results included)."""
        return sum(1 for s in self._seats if s is None)

    def _randomize_seats(self) -> None:
        """Randomly assign seats and tiebreaker (the anti-transit party starts weak)."""
        options = list(range(self._num_players)) + [None]  # favor player 0, 1, ... or the party
        weights = [1.0] * self._num_players + [self.party_seat_weight()]
        self._seats = random.choices(options, weights=weights, k=self.NUM_SEATS)
        self._tiebreaker = random.choices(options, weights=weights, k=1)[0] if options else None

    def _randomize_seats_with_retention(self, retention: dict, eliminated_player_ids: set = None,
                                        seat_weights: dict = None, served: list = None) -> None:
        """Re-randomize seats. Good players keep favorable seats. Bad players (low retention):
        favorable seats change more, unfavorable seats (favoring others) stay more.
        Eliminated players are never assigned favorable seats.
        seat_weights: {player_id: weight} for who a changing seat goes to (default 1.0 each;
        a company that is winning gets less than 1).
        served: for each seat, the companies that serve its district (not for the leader)."""
        eliminated = eliminated_player_ids or set()
        options = [p for p in range(self._num_players) if p not in eliminated] + [None]
        if not options:
            options = [None]
        weights = [self.party_seat_weight() if p is None else max(0.0, float((seat_weights or {}).get(p, 1.0)))
                   for p in options]
        from game_presets import ANTI_TRANSIT_PARTY_SEAT_RETENTION
        retention = dict(retention or {})
        retention[None] = ANTI_TRANSIT_PARTY_SEAT_RETENTION   # the party keeps some of its seats
        if sum(weights) <= 0:
            weights = [1.0] * len(options)

        from game_presets import DISTRICT_SERVICE_RETENTION_BONUS, DISTRICT_SERVICE_SEAT_WEIGHT_BONUS

        def pick(serving=()):
            leaning = [w * (1.0 + DISTRICT_SERVICE_SEAT_WEIGHT_BONUS) if p in serving else w
                       for p, w in zip(options, weights)]
            return random.choices(options, weights=leaning, k=1)[0]
        companies = {p: r for p, r in retention.items() if p is not None}
        bad_players = {p for p, r in companies.items() if r < 0.5 and p not in eliminated}
        badness = max(0.0, 0.5 - min(companies.values())) if companies else 0.0
        for i in range(self.NUM_SEATS):
            current = self._seats[i]
            serving = served[i] if served and i < len(served) else ()
            if current in eliminated or current == UNAFFILIATED_SEAT:
                self._seats[i] = pick(serving)
                self._seat_elected_year[i] = self._current_year
                continue
            keep_chance = retention.get(current, 0.0)
            if badness > 0 and current is not None and current not in bad_players:
                keep_chance = min(1.0, keep_chance + badness)
            if current is not None and current in serving:
                keep_chance = min(1.0, keep_chance + DISTRICT_SERVICE_RETENTION_BONUS)
            if keep_chance > 0 and random.random() < keep_chance:
                self._seat_elected_year[i] = self._seat_elected_year[i] or self._current_year
                continue
            self._seats[i] = pick(serving)
            self._seat_elected_year[i] = self._current_year  # New holder
        current_tb = self._tiebreaker
        if current_tb in eliminated or current_tb == UNAFFILIATED_SEAT:
            self._tiebreaker = pick() if options else None
            self._tiebreaker_elected_year = self._current_year
        else:
            keep_chance = retention.get(current_tb, 0.0)
            if badness > 0 and current_tb is not None and current_tb not in bad_players:
                keep_chance = min(1.0, keep_chance + badness)
            if keep_chance > 0 and random.random() < keep_chance:
                self._tiebreaker_elected_year = self._tiebreaker_elected_year or self._current_year
            else:
                self._tiebreaker = pick() if options else None
                self._tiebreaker_elected_year = self._current_year

    def hold_election(self, current_year: int, player_retention_bonuses: dict = None, eliminated_player_ids: set = None,
                      seat_weights: dict = None, served: list = None) -> bool:
        """Hold election if due (every 6 years). Returns True if election was held.
        First election (1832) reveals seats; subsequent elections re-randomize.
        player_retention_bonuses: dict[player_id, float] 0-1; higher = less likely to change.
        eliminated_player_ids: players who are eliminated - never assigned favorable seats.
        served: for each seat, the companies that serve its district."""
        self._current_year = current_year
        eliminated = eliminated_player_ids or set()
        if not self._has_held_election:
            if current_year >= FIRST_ELECTION_YEAR:
                self._lobbied_hidden.clear()  # Reveal lobby results
                self._has_held_election = True
                self._election_year = current_year
                # Reassign any seats held by eliminated players to active players or neutral
                options = [p for p in range(self._num_players) if p not in eliminated] + [None]
                if not options:
                    options = [None]
                for i in range(self.NUM_SEATS):
                    if self._seats[i] in eliminated or self._seats[i] == UNAFFILIATED_SEAT:
                        self._seats[i] = random.choice(options)
                    if self._seat_elected_year[i] is None:
                        self._seat_elected_year[i] = current_year
                if self._tiebreaker in eliminated or self._tiebreaker == UNAFFILIATED_SEAT:
                    self._tiebreaker = random.choice(options) if options else None
                if self._tiebreaker_elected_year is None:
                    self._tiebreaker_elected_year = current_year
                self._apply_lobbied_seats(eliminated)
                return True
            return False
        if current_year >= self._election_year + self.ELECTION_INTERVAL:
            self._lobbied_hidden.clear()  # Reveal all lobby results before re-election
            # Seats nobody won by lobbying are re-elected by each company's chances; the lobbied
            # ones then go to whoever won them.
            self._randomize_seats_with_retention(player_retention_bonuses or {}, eliminated, seat_weights, served)
            self._apply_lobbied_seats(eliminated)
            self._election_year = current_year
            return True
        return False

    def lobbied_seats(self) -> dict:
        """{seat index (LEADER_SEAT_INDEX for the leader): who won it by lobbying (company id, or
        None for the anti-transit party)}: they change hands at the next election."""
        seats = getattr(self, '_lobbied_seats', None)
        if seats is None:
            seats = self._lobbied_seats = {}
        return seats

    def _lobbied_seat_owner(self, seat_index: int, default=UNAFFILIATED_SEAT):
        return self.lobbied_seats().get(seat_index, default)

    def _apply_lobbied_seats(self, eliminated: set = None) -> None:
        """At an election, every seat won by lobbying goes to the company (or party) that won it,
        newly elected; a company that has gone bankrupt since gets none."""
        eliminated = eliminated or set()
        for idx, owner in sorted(self.lobbied_seats().items()):
            if owner is not None and owner in eliminated:
                continue
            if idx == LEADER_SEAT_INDEX:
                self._tiebreaker = owner
                self._tiebreaker_elected_year = self._current_year
            elif 0 <= idx < self.NUM_SEATS:
                self._seats[idx] = owner
                self._seat_elected_year[idx] = self._current_year
        self.lobbied_seats().clear()

    def release_player_seats(self, player_id: int) -> int:
        """A bankrupt company loses all its influence: its seats (and the leader, if it held it)
        become unaffiliated until the next election. Returns how many seats it held."""
        released = 0
        lobbied = self.lobbied_seats()
        for idx in [i for i, owner in lobbied.items() if owner == player_id]:
            del lobbied[idx]   # its lobbying wins lapse
        for i, s in enumerate(self._seats):
            if s == player_id:
                self._seats[i] = UNAFFILIATED_SEAT
                released += 1
        if self._tiebreaker == player_id:
            self._tiebreaker = UNAFFILIATED_SEAT
        return released

    def seat_is_easy_to_lobby(self, seat_index: int) -> bool:
        """An unaffiliated seat (a bankrupt company's, until the next election): cheaper to win
        than any other. Anti-transit party seats cost the same as a company's."""
        if 0 <= seat_index < len(self._seats):
            return self._seats[seat_index] == UNAFFILIATED_SEAT
        return False

    def _get_seat_influence(self, seat_index: int) -> float:
        """Influence weight for a seat. New seats have less; grows over time."""
        if seat_index < 0 or seat_index >= self.NUM_SEATS:
            return 0.0
        elected = self._seat_elected_year[seat_index]
        if elected is None:
            return BASE_SEAT_INFLUENCE
        years_held = self._current_year - elected
        growth = min(1.0, years_held * INFLUENCE_GROWTH_PER_YEAR)
        return NEW_SEAT_INFLUENCE + (BASE_SEAT_INFLUENCE - NEW_SEAT_INFLUENCE) * growth

    def get_favorable_count(self, player_id: int) -> int:
        """Number of seats favorable to this player (legacy count)."""
        return sum(1 for s in self._seats if s == player_id)

    def set_favor_multipliers(self, multipliers: dict) -> None:
        """{player id: how much its favourable influence counts} (challenge AIs 1.5, else 1)."""
        self._favor_multipliers = {int(k): float(v) for k, v in (multipliers or {}).items() if float(v) != 1.0}

    def _favor_multiplier(self, player_id) -> float:
        return float((getattr(self, '_favor_multipliers', None) or {}).get(player_id, 1.0))

    def get_favorable_influence(self, player_id: int) -> float:
        """Total influence of seats favorable to this player, times its favour multiplier
        (set_favor_multipliers)."""
        total = 0.0
        for i, s in enumerate(self._seats):
            if s == player_id:
                total += self._get_seat_influence(i)
        if self._tiebreaker == player_id:
            total += LEADER_INFLUENCE_WEIGHT
        return total * self._favor_multiplier(player_id)

    def get_favorable_influence_for_players(self, player_ids: set) -> float:
        """Total influence of seats favorable to any of the given players (for multi-target good
        laws), each company's seats times its favour multiplier."""
        if not player_ids:
            return 0.0
        total = 0.0
        for i, s in enumerate(self._seats):
            if s in player_ids:
                total += self._get_seat_influence(i) * self._favor_multiplier(s)
        if self._tiebreaker in player_ids:
            total += LEADER_INFLUENCE_WEIGHT * self._favor_multiplier(self._tiebreaker)
        return total

    def get_total_influence(self) -> float:
        """Total influence of all seats that vote (for computing unfavorable = total - favorable);
        unaffiliated seats have none."""
        total = 0.0
        for i in range(self.NUM_SEATS):
            if self._seats[i] != UNAFFILIATED_SEAT:
                total += self._get_seat_influence(i)
        if self._tiebreaker != UNAFFILIATED_SEAT:
            total += LEADER_INFLUENCE_WEIGHT
        return total

    def get_party_influence(self) -> float:
        """Total influence of the anti-transit party's seats (and the leader, if it holds it)."""
        total = sum(self._get_seat_influence(i) for i, s in enumerate(self._seats) if s is None)
        if self._tiebreaker is None:
            total += LEADER_INFLUENCE_WEIGHT
        return total

    def influence_state(self, player_id: int) -> tuple:
        """Everything a player's influence depends on (the player first)."""
        return ((player_id, self._favor_multiplier(player_id)), tuple(self._seats), tuple(self._seat_elected_year),
                self._tiebreaker, self._current_year)

    def get_unfavorable_influence(self, player_id: int) -> float:
        """Total influence of seats unfavorable to this player (unaffiliated seats have none)."""
        total = 0.0
        for i, s in enumerate(self._seats):
            if s != player_id and s != UNAFFILIATED_SEAT:
                total += self._get_seat_influence(i)
        if self._tiebreaker != player_id and self._tiebreaker != UNAFFILIATED_SEAT:
            total += LEADER_INFLUENCE_WEIGHT
        return total

    def get_tiebreaker_favorable(self, player_id: int) -> bool:
        """Whether tiebreaker favors this player."""
        return self._tiebreaker == player_id

    def get_tax_multiplier(self, player_id: int) -> float:
        """Tax multiplier based on government composition (weighted by influence).
        1.0 = normal, <1 = lower taxes, >1 = higher."""
        favorable = self.get_favorable_influence(player_id)
        unfavorable = self.get_unfavorable_influence(player_id)
        # Use influence-weighted comparison
        if favorable > unfavorable:
            return 0.75
        if unfavorable > favorable:
            return 1.25
        return 0.75 if self.get_tiebreaker_favorable(player_id) else 1.25

    def get_seats_for_display(self, player_id: int, current_year: int = 1830) -> list[tuple[Optional[bool], bool]]:
        """Return list of (is_favorable, is_tiebreaker) for UI. 50 seats + tiebreaker.
        is_favorable is None for lobbied seats not yet revealed (until election).
        Before first election (1832), all seats show as unaffiliated (gray)."""
        if not self._has_held_election and current_year < FIRST_ELECTION_YEAR:
            return [(None, False)] * self.NUM_SEATS + [(None, True)]
        result = []
        for i, s in enumerate(self._seats):
            if i in self._lobbied_hidden or s == UNAFFILIATED_SEAT:
                result.append((None, False))
            else:
                result.append((s == player_id, False))
        if 50 in self._lobbied_hidden:
            result.append((None, True))
        else:
            result.append((self._tiebreaker == player_id, True))
        return result

    def get_seats_with_allegiance(self, current_year: int = 1830) -> list[tuple[Optional[int], float, bool]]:
        """Return list of (allegiance_player_id, influence, is_tiebreaker) for UI. 50 seats + tiebreaker.
        allegiance_player_id is ANTI_TRANSIT_PARTY_ID for the anti-transit party's seats,
        UNAFFILIATED_SEAT for a bankrupt company's seats until the next election, and None for
        hidden seats (gray: before the first election, and lobbied seats in games saved before
        20 December 2026). A seat won by lobbying shows its holder until the next election."""
        if not self._has_held_election and current_year < FIRST_ELECTION_YEAR:
            inf = self._get_seat_influence(0)
            return [(None, inf, False)] * self.NUM_SEATS + [(None, LEADER_INFLUENCE_WEIGHT, True)]
        result = []
        for i, s in enumerate(self._seats):
            if i in self._lobbied_hidden:
                result.append((None, self._get_seat_influence(i), False))
            else:
                result.append((ANTI_TRANSIT_PARTY_ID if s is None else s, self._get_seat_influence(i), False))
        if 50 in self._lobbied_hidden:
            result.append((None, LEADER_INFLUENCE_WEIGHT, True))
        else:
            tb = self._tiebreaker
            result.append((ANTI_TRANSIT_PARTY_ID if tb is None else tb, LEADER_INFLUENCE_WEIGHT, True))
        return result

    def get_next_election_year(self, current_year: int) -> int:
        """Year of next election."""
        if not self._has_held_election:
            return FIRST_ELECTION_YEAR
        next_elec = self._election_year + self.ELECTION_INTERVAL
        while next_elec <= current_year:
            next_elec += self.ELECTION_INTERVAL
        return next_elec

    def pick_seat_to_lobby(self, player_id: int, served: list = None):
        """A seat not yet favorable to ``player_id`` for an any-seat lobby: an unaffiliated seat
        (easier to win), else an anti-transit party seat, else one held by another company.
        None if all are already favorable. Among those, one whose district the company serves
        (``served``: for each seat, the companies that do) when there is one."""
        def coming_to(i):
            return self._lobbied_seat_owner(i, self._seats[i])   # who holds it after the election
        open_seats = [i for i in range(len(self._seats)) if coming_to(i) != player_id]
        for group in ([i for i in open_seats if self._seats[i] == UNAFFILIATED_SEAT],
                      [i for i in open_seats if self._seats[i] is None], open_seats):
            if group:
                own = [i for i in group if served and i < len(served) and player_id in served[i]]
                return random.choice(own or group)
        return None

    def lobby_flip_seat(self, player_id: int) -> tuple[bool, int | None, int | None]:
        """Win one seat not yet coming to the company by lobbying (pick_seat_to_lobby). Returns
        (success, seat_index, previous_owner_id). The seat keeps its holder until the next
        election, then goes to the company."""
        idx = self.pick_seat_to_lobby(player_id)
        if idx is None:
            return False, None, None
        prev_owner = self._seats[idx]
        self.lobbied_seats()[idx] = player_id
        return True, idx, prev_owner

    def lobby_flip_seat_at_index(self, seat_index: int, player_id: int) -> bool:
        """Win a specific seat by lobbying: it keeps its holder until the next election, then goes
        to the company. False if it is already coming to (or staying with) the company."""
        if seat_index < 0 or seat_index >= self.NUM_SEATS:
            return False
        if self._lobbied_seat_owner(seat_index, self._seats[seat_index]) == player_id:
            return False
        self.lobbied_seats()[seat_index] = player_id
        return True

    def party_lobby_flip_seat(self, seat_index: int) -> bool:
        """The anti-transit party wins a seat by lobbying: it goes to the party at the next
        election. False if the seat is already coming to (or staying with) the party."""
        if seat_index < 0 or seat_index >= self.NUM_SEATS:
            return False
        if self._lobbied_seat_owner(seat_index, self._seats[seat_index]) is None:
            return False
        self.lobbied_seats()[seat_index] = None
        return True

    def lobby_flip_tiebreaker(self, player_id: int) -> bool:
        """Win the leader by lobbying: the leader stays until the next election, then goes to
        the company. False if it is already coming to (or staying with) the company."""
        if self._lobbied_seat_owner(LEADER_SEAT_INDEX, self._tiebreaker) == player_id:
            return False
        self.lobbied_seats()[LEADER_SEAT_INDEX] = player_id
        return True

    def pass_annual_laws(self, year: int, eliminated_player_ids: set = None) -> dict:
        """Pass annual laws based on government composition. Usually favors majority-favored players.
        Eliminated players are never favored. With LAW_OVERRIDE_CHANCE, laws may override favor for one turn only."""
        # After an override year, next year we never override (one-turn effect only)
        if self._last_override_year is not None and year == self._last_override_year + 1:
            override = False
        else:
            override = random.random() < LAW_OVERRIDE_CHANCE
            if override:
                self._last_override_year = year
        return self.annual_laws(year, eliminated_player_ids, override=override)

    def annual_laws(self, year: int, eliminated_player_ids: set = None, override: bool = False) -> dict:
        """The annual laws the government as it is now passes (no random override unless
        ``override``): forecasts use this to expect the year end's laws. Changes nothing."""
        eliminated = eliminated_player_ids or set()
        tax_modifiers: dict[int, float] = {}
        lawsuit_protection: list[int] = []
        lawsuit_target: list[int] = []
        maintenance_relief: dict[int, float] = {}
        grants: dict[int, int] = {}

        base_grant = 2000 + (year - 1830) // 10 * 500  # Scales with time

        for pid in range(self._num_players):
            if pid in eliminated:
                is_favored = False
            else:
                favorable = self.get_favorable_influence(pid)
                unfavorable = self.get_unfavorable_influence(pid)
                tiebreaker = self.get_tiebreaker_favorable(pid)
                is_favored = favorable > unfavorable or (favorable == unfavorable and tiebreaker)
                if override:
                    is_favored = not is_favored

            if is_favored:
                tax_modifiers[pid] = 0.85
                lawsuit_protection.append(pid)
                maintenance_relief[pid] = 0.9
                grants[pid] = base_grant
            else:
                tax_modifiers[pid] = 1.15
                lawsuit_target.append(pid)
                maintenance_relief[pid] = 1.1

        return {
            'tax_modifiers': tax_modifiers,
            'lawsuit_protection': lawsuit_protection,
            'lawsuit_target': lawsuit_target,
            'maintenance_relief': maintenance_relief,
            'grants': grants,
        }

    def pass_random_government_laws(self, year: int, eliminated_player_ids: set = None,
                                    standing: dict = None) -> list[dict]:
        """Randomly pass some lobby-style laws, favoring favored players and harming unfavored.
        Eliminated players are never favored. Returns list of effect dicts for operations to apply."""
        eliminated = eliminated_player_ids or set()
        effects = []
        favored = []
        unfavored = []
        for pid in range(self._num_players):
            if pid in eliminated:
                unfavored.append(pid)
            else:
                favorable = self.get_favorable_influence(pid)
                unfavorable = self.get_unfavorable_influence(pid)
                tiebreaker = self.get_tiebreaker_favorable(pid)
                is_favored = favorable > unfavorable or (favorable == unfavorable and tiebreaker)
                if is_favored:
                    favored.append(pid)
                else:
                    unfavored.append(pid)

        from game_presets import (
            GOVERNMENT_RANDOM_LAW_EXTRA_FAVORABLE_CHANCE,
            GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE,
            GOVERNMENT_RANDOM_LAW_FAVORABLE_CHANCE,
            GOVERNMENT_RANDOM_LAW_UNFAVORABLE_CHANCE,
        )

        def tax_target():
            """Target of a wealth or property tax law: with ``standing`` ({player id: how well it is
            doing, 0-1}) any company still playing, the ones doing better more often (favoured
            ones half as often); without it a random unfavoured company."""
            from game_presets import TAX_LAW_LEADER_EXTRA_WEIGHT
            if not standing:
                return random.choice(unfavored)
            pool = [pid for pid in favored + unfavored if pid not in eliminated]
            if not pool:
                return random.choice(unfavored)
            weights = [(1.0 + float(TAX_LAW_LEADER_EXTRA_WEIGHT) * max(0.0, float(standing.get(pid, 0.0))))
                       * (0.5 if pid in favored else 1.0) for pid in pool]
            return random.choices(pool, weights=weights, k=1)[0]

        if favored and random.random() < GOVERNMENT_RANDOM_LAW_FAVORABLE_CHANCE:
            effects.append({'type': 'reduce_property_tax_15', 'player_ids': [random.choice(favored)]})
        if favored and random.random() < GOVERNMENT_RANDOM_LAW_EXTRA_FAVORABLE_CHANCE:
            effects.append({
                'type': 'tax_break',
                'player_id': random.choice(favored),
                'year': year + 1,
            })
        # Wealth tax laws: one company's rate up (much likelier from 1845 to 1870), every
        # company's rate up, and rare cuts (see game_presets).
        from game_presets import (WEALTH_TAX_CUT_CHANCE, WEALTH_TAX_GLOBAL_CUT_CHANCE,
                                  wealth_tax_global_law_chance, wealth_tax_law_chance)
        if unfavored and random.random() < wealth_tax_law_chance(int(year)):
            effects.append({'type': 'wealth_tax_law', 'player_ids': [tax_target()]})
        if random.random() < wealth_tax_global_law_chance(int(year)):
            effects.append({'type': 'wealth_tax_law', 'global': True})
        if random.random() < WEALTH_TAX_CUT_CHANCE:
            pool = favored or [pid for pid in unfavored if pid not in eliminated]
            if pool:
                effects.append({'type': 'wealth_tax_cut', 'player_ids': [random.choice(pool)]})
        if random.random() < WEALTH_TAX_GLOBAL_CUT_CHANCE:
            effects.append({'type': 'wealth_tax_cut', 'global': True})
        from game_presets import tax_audit_chance
        if unfavored and random.random() < tax_audit_chance(int(year)):
            effects.append({
                'type': 'audit_target',
                'player_ids': [random.choice(unfavored)],
                'year': year + 1,
            })
        # A worker protection law against one company passes like a tax audit.
        if unfavored and random.random() < GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE:
            effects.append({'type': 'worker_protection', 'player_ids': [random.choice(unfavored)]})
        # So does a property tax law against one company, from PROPERTY_TAX_LAW_START_YEAR.
        from game_presets import PROPERTY_TAX_LAW_START_YEAR
        if (unfavored and int(year) >= int(PROPERTY_TAX_LAW_START_YEAR)
                and random.random() < GOVERNMENT_RANDOM_LAW_EXTRA_UNFAVORABLE_CHANCE):
            effects.append({'type': 'property_tax_law', 'player_ids': [tax_target()]})

        if not effects and (favored or unfavored):
            if favored:
                effects.append({'type': 'reduce_property_tax_15', 'player_ids': [random.choice(favored)]})
            else:
                effects.append({'type': 'wealth_tax_law', 'player_ids': [tax_target()]})

        return effects

    def get_favor_ranking(self) -> list[tuple[int, float]]:
        """Return list of (player_id, favorable_influence) sorted by influence descending. Who gov favors most first."""
        ranking = []
        for pid in range(self._num_players):
            inf = self.get_favorable_influence(pid)
            ranking.append((pid, inf))
        ranking.sort(key=lambda x: -x[1])
        return ranking
