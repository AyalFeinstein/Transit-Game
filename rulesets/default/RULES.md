# GoCommuter Rules

## Introduction and overview
GoCommuter is a strategic transportation simulation where you build and operate transit lines for profit. You connect population and demand with stations and rolling stock, manage money, workers, government, and events, and try to stay solvent to the end of the timeline. The default campaign spans **1830–2050**, so technology, competition, and costs evolve across the full modern transit era.

## Objective
Build profitable transit lines by connecting population centers with stations and operating trainsets. Manage your finances, workers, and infrastructure to maximize profits while avoiding bankruptcy.

## Game Mechanics

### Starting Conditions
- **Starting Money**: $50,000 (default from game presets; can be customized when starting a game)
- **Starting Year**: 1830
- **End Year**: 2050
- Players take turns building and managing their transit networks

### Player Elimination
- Players are eliminated if their money drops to $0 or below
- Eliminated players lose all their lines and trainsets. Their lines go on the marketplace; a company that goes under **in debt** (negative money or unpaid loans) has them listed by the bank, the **Bank of <map name>**
- An eliminated player can still watch the game but not affect it: their tab keeps only the **Marketplace** and **Government** tabs, with no buttons or other controls
- The game's governing body is the **National Congress**
- The game continues until only one player remains or the end year is reached

### Turns and Years
- Each turn represents one year
- Players can perform multiple actions per turn
- At the end of each year:
  - Lines generate profit based on ridership
  - Maintenance costs are deducted
  - Worker salaries are paid
  - Marketplace items may go on sale or expire
  - Population may change due to events

## Building transit lines

You can build several kinds of lines depending on the map preset. Each mode has its own routing rules; construction time and cost still depend on length, elevation (where applicable), workers, and terrain.

**Trains (rail lines)** connect two or more points with fixed guideway. Segments can use different **elevations**: **street level** (cheapest), **above ground** (elevated, pricier), or **underground** (subways, most expensive). Rail is the default mode for long corridors and heavy capacity; you later add **overhead wire** or **third rail** if you want electric stock (see Line upgrades). Rail does not replace ferries for long water crossings—use ferry lines where the map allows.

**Bus lines** run on **streets and roads**. On supported presets (including many OSM maps), routes are checked against the road network; bus **stops** cannot be placed in water, while short segments over water are allowed when both ends are on land (e.g. bridges). Buses are usually cheaper to build than rail but face **traffic** penalties in later eras unless you invest in busways.

**Ferry lines** are for **water**. Terminals and the route must stay within **60 m** of navigable water; each vertex and segment is validated using the preset and, where available, OSM. Ferries use **water** elevation for segments; they cannot run over land as a substitute for rail or bus.

### Construction (all line types)
- Lines connect at least **two** points on the map
- Construction time depends on: number of **construction workers** (stations need none: a station opens at the end of the year, or once its line is built), elevation (underground/elevated take longer), terrain (e.g. water crossings), and a **minimum of one turn**
- AI players refuse to queue a new line when a conservative model suggests **annual operating revenue would not cover minimum line maintenance plus one engineer’s base salary** once the line is in service. The estimate uses **endpoints and interior samples along the route**, event **profit multipliers** (capped downward for the check), and **AI difficulty** (easier AIs accept slightly thinner projected margins than hard AIs). Humans are not blocked by this check.
- AI line endpoints are picked at random from the places that already meet the **minimum population** setting; a place below it is never used as an endpoint
- Each AI company has one or two **line-type specialties** (for example ferry, local bus, light rail, commuter rail) and only ever builds lines of those types, however profitable it is
- AI **ferry** companies run most of their ferry lines out of a **main terminal** at a highly populated place on the water
- **Ferry lines** sail open water: they cannot follow streets or bridges, even over water
- AI **commuter rail** companies run a few (at most three) long, high-capacity lines between major population centres, about 6–25 miles long with stops about 3 miles apart. Between towns these lines may run in **straight sections** that cross the odd road, but they follow the streets through built-up areas, go around high ground and cross water only briefly (a bridge), never running along it

### Stations
- Stations must be built on lines to generate revenue
- Stations connect to population points on the map
- Multiple stations can be built on a single line
- Stations can be extended to serve more population points
- Station costs increase with each additional station on a line

### Line Upgrades
- **Overhead Wire**: Required for electric locomotives and EMUs
- **Third Rail**: Required for subway cars
- Upgrades cost money and must be completed before using electric vehicles

## Vehicles and Trainsets

### Vehicle Types
- **Locomotives**: Pulling power, can have railcars attached (if `can_have_railcars=True`)
- **Railcars**: Passenger capacity, attached to locomotives
- **Trainsets**: Combination of locomotive + railcars
- **Self-contained Units**: EMUs, DMUs, streetcars, subway cars that don't need railcars

### Vehicle Categories
- **Steam Locomotives**: Early era (1820s-1900s), use Coal or Wood
- **Diesel Locomotives**: Mid era (1920s+), use Oil
- **Electric Locomotives**: Require overhead wire, use Electricity
- **EMUs**: Electric Multiple Units, self-contained or with associated railcars
- **Subway Cars**: Require third rail, self-contained
- **Trolleys/LRVs**: Require overhead wire, self-contained
- **Ferries**: Water-only vehicles, cannot traverse land
- **Horse-Drawn Vehicles**: Early era, use Food resource

### Assembling Trainsets
- Purchase locomotives and railcars from the marketplace
- Assemble them into trainsets in the Rolling Stock tab
- Locomotives with `can_have_railcars=False` cannot have railcars attached
- Some locomotives have associated railcars (EMUs, DMUs)
- Maximum number of railcars depends on locomotive's `max_cars` attribute

### Assigning Trainsets to Lines
- Trainsets must be assigned to lines to generate revenue
- Each trainset can only be assigned to one line
- Lines can have multiple trainsets assigned
- Trainsets require engineers to operate

## Workers

### Worker Types
- **Engineers**: Required to operate trainsets (1 per trainset)
- **Construction Workers**: Required to build lines (more workers = faster construction). Stations need no construction workers: a new station opens at the end of the year, or once the line it serves has been built
- **Maintenance Workers**: Improve line quality, increasing ridership, and keep a line in better repair: each one on a line makes a natural disaster **15% less likely** to hit it (down to a quarter of the usual chance). No natural disaster strikes in a game's first **10 years**
- **Lawyers**: Help win lawsuits against other players

### Worker Management
- Workers are rented from the marketplace: right where they are used (construction workers in the Construction tab, engineers in Rolling Stock, maintenance workers in Lines, lawyers in Law)
- New lawyers join the marketplace every 5 years (1–3 at a time)
- **Salary inflation**: Base worker rent uses the same calendar inflation curve as marketplace prices (about **1× in 1830 to 10× by 2050**), before your per-type salary multiplier setting
- **Base pay** (1830 money, a year): engineer and construction worker **\$1,845**, maintenance worker **\$461**, lawyer **\$3,691**
- **Demanded pay**: Workers also expect a higher multiplier over the era (**about 1× in 1830 up to 5× by 2050**, with small random variance)
- If workers are underpaid by **0.5× or more** relative to demand, they may go on strike
- Strikes last **1–5** turns. **Engineers** on strike: assigned trainsets cannot earn line revenue. **Construction workers** on strike: you have **no effective construction headcount** for building until the strike ends

## Marketplace

### Available Items
- **Lines**: Pre-built lines available for purchase
- **Trainsets**: Ready-to-use vehicle combinations
- **Locomotives**: Individual locomotives
- **Ferries**: Water-only vehicles
- **Railcars**: Passenger cars to attach to locomotives
- **Resources**: Fuel costs (Coal, Wood, Oil, Electricity, Food)
- **Workers**: Engineers, construction workers, maintenance workers, lawyers

### Sales and Pricing
- Items may go on sale (5-30% discount)
- Sales last for one turn only
- Once an item has been on sale, it will never be on sale again. When a sale appears, you might want to take it.
- Prices include inflation (1x in 1830, up to 10x by 2050)
- Supply and demand affects prices (lower quantity = higher price)
- Older items (20+ years) get age-based discounts

### Marketplace Categories
- Items are organized by category (Locomotives, Ferries, Railcars, Trainsets, etc.)
- Items must be within 40 years of the current year to appear
- Items within 20 years are always available

### Where people live (map features)
- Some maps mark **land with no houses** (airfields, landfills, marshes, port and rail land); only a handful of people live there, however much the map grows
- The map's population grows by a steady **percentage** each year between its historical milestones (not by the same number of people every year)
- A finished line counts every **long straight section** of its route as built: a route does not need a point at every grid step to carry riders. Only a line still under construction has gaps between separately built pieces
- Some maps have **special locations** such as airports, landmark office towers, ports, stadiums and amusement parks. Each appears in its own year (some later close), covers a fixed area of its own size (it never spreads over more of the map) and brings its own number of people, which grows over time; riders travel to and from it like any other population point. Special locations are shown on the map with a large symbol and their name

## Line Operations

### Profit generation (year-end, primary model)
- Each year the simulation allocates **ridership** among lines (population, transfers, and line quality influence who rides where). Each commuter (see the time periods below) travels to a place picked in proportion to its population; the game works out the expected trips between every pair of places at once (a trip matrix) and splits each pair's riders between its options (walking, driving, one line, or two lines with a transfer): the best option gets the most riders, and a worse one a share that falls off with the **square** of how much worse it is (an option 50% worse or more gets none; one 10% worse than its rival gets about 39% of the riders), so a slightly better new line wins some riders, not all of them. People live all over a cell, so walks to stations start from spots spread across it. Your line’s share of riders is capped by **how many passengers your schedules could carry** (service frequency × total trainset capacity on the line).
- **Line revenue** (before track/rolling-stock maintenance in the yearly settlement) is **riders × fare**, from:
  - **Riders served** (minimum of allocated ridership and scheduled capacity; small floors apply when ridership sampling is sparse)
  - **Fare**, compared to a **maximum acceptable fare** that rises over time (**\$0.10 in 1830** to **\$15 in 2050**); the fare used for revenue is effectively scaled by an inflation factor (capped at **5.5×** by 2050) so nominal fares stay in a sensible “real” range
  - Rider counts shown in the game are scaled up from the simulated riders to real-world levels; revenue uses the simulated riders.
  - **Line quality**: `update_quality()` combines maintenance workers and vehicle quality into a score up to **3.0**; revenue uses a **quality multiplier** derived from that score (higher quality ⇒ higher profit, all else equal)
  - **Event profit multipliers** (e.g. **COVID-19** scales line profits down during the recovery window) and **natural-disaster recovery** can temporarily reduce line profits
- **Maintenance** for track segments, vehicles, and schedule-related operating cost is computed **separately** (`calc_maitnance` / year-end finances) and reduces cash along with other expenses.
- A **legacy per-station formula** still exists on the `Line` class for a few secondary calculations (e.g. some line valuation helpers); year-end cashflow uses the **ridership-based** model above.

### Line quality (maintenance and rolling stock)
- **Maintenance workers** on the line and **vehicle quality** raise the line’s quality score (components: base from maintenance workers, locomotive contribution up to **0.3**, railcar contribution up to **0.5**; **maximum 3.0**)
- Higher quality increases profit in the **ridership-based** year-end calculation and also influences **ridership assignment** in the simulation

- **Full trains**: a line carries at most its yearly capacity (timetable × vehicles). Riders who do not fit take another route, walk or drive, and the end-of-year summary lists every line that turned riders away and how many

### Fares
- Players set each line’s fare
- Every line's fare **rises with inflation automatically** each year (fares show in 5-cent steps, but each line keeps its exact fare so small yearly rises add up). A fare you change starts rising from your new value
- The **maximum acceptable fare** rises linearly from **\$0.10** (1830) to **\$15** (2050); in the legacy station-by-station helper, fares above that cap reduce modeled utilization. In the primary ridership model, fare is clamped to the acceptable cap before the inflation scaling described above

### Capacity and schedules
- Schedules and maximum trains/hour are kept to the nearest **hundredth**; the least service above none is **0.2 trains/hour** (one every 5 hours), unless a line cannot even run that
- **Schedules** (peak / off-peak / night frequencies) and trainset **speed** set how many trips per year the line can run; unused capacity does not earn revenue beyond what riders demand. Riders crowd into the peak. Each period (peak, off-peak, night) is simulated once and then scaled up to a year: on weekdays the riders per hour at night : off-peak : peak are **1 : 6 : 24**, each multiplied by the period's hours a day (peak 9.6, off-peak 9.6, night 4.8) and by **261 weekdays**; the **104 weekend days** add off-peak and night travel at **5 : 1** riders per hour (off-peak 19.2 hours, night 4.8). **Before the Worker Protection Act (1925) there are no weekends**: all **365** days are workdays. Only part of the population commutes beyond an easy walk: about **1.5%** in 1830, **4%** in 1860, **10%** in 1900, **20%** in 1930 and **30%** from 1960 on (a smooth curve between). Each of them makes about one trip per workday (365 a year before 1925, about 297 after), of which about 69% are at peak, 29% off-peak and 2% at night
- **Automobile** and other events that change **map population** indirectly change ridership; **COVID-19** applies a direct **profit multiplier** on lines (see Events)

## Events and Disasters

### Natural Disasters
- Frequency can be adjusted in game settings
- Disasters can **damage** lines (queued repair segments) and may **reduce population** in the event’s year
- While a disaster is in its **recovery window**, **line profits** are reduced by a type-specific fraction (e.g. earthquake up to **50%** reduction for **2** years) and repairs can cost more until recovery ends
- Players must repair damaged infrastructure
- Natural disasters are **25% more likely** to hit lines and stations of the richer half of the companies

### War (random world events)
- Each time you advance the year, the simulation may **start** a war (default 2% per year), **end** an ongoing war (default 30% per year), and while a war is active may trigger a **draft** event (default 50% per year).
- **Pacifism (drafted law)**: If the **Pacifism** law passes committee, the per-year chance of a **new** war **starting** is multiplied by **50%** for the **next 10** war-start rolls—i.e. when advancing the calendar into years **(passage year + 1)** through **(passage year + 10)**. Passing again while active only extends coverage if the new end date would be later. End-war and draft rolls are unchanged.
- **Drafts**: When a draft fires, workers can be removed from operating companies. The government weights losses toward players with **less favorable** influence (higher unfavorable vs. favorable seat influence), so lobbying and elections matter.
- **Worker costs**: While a war is active, **new worker hires** (marketplace rentals that increase headcount) cost more (default 1.25×). Salaries for workers you already employ follow the normal inflation and pay rules.
- **News**: Wars, armistices, and draft impacts generate **news log** headlines.
- **Settings**: On the host **Game** tab (Game Settings), you can change the yearly start/end/draft percentages and the wartime new-hire cost multiplier before starting a game.

### Historical Events
- Events occur at specific years
- Can affect:
  - **Population** (growth, reduction, or regional shifts on preset maps)
  - **Line profit multipliers** (e.g. temporary demand shocks)
  - **Construction costs** (e.g. government policies)
  - **Lawsuit / agency rules** (flags the game checks, such as trust-busting or EPA)

#### Major Historical Events

**Invention of the Automobile (1910)**
- Models suburbanization and car competition by reducing **underlying population growth** used for ridership (not a separate “profit %” flag for this event)
- Effect ramps from **0%** at 1910 to **60%** maximum drag by **2020**, then continues from **60% to 70%** by **2050** (same mechanic: population growth adjustment)

**Government Automobile Preference (1945-1975)**
- Post-World War II government policies heavily favor automobile infrastructure
- Massive highway construction and suburbanization programs
- Reduced funding for public transportation
- Effects:
  - Reduces transit ridership (peaks at 25% reduction in 1960)
  - Increases construction costs for public transit (peaks at 30% increase in 1960)
  - Effect gradually decreases from 1960 to 1975 as environmental concerns rise
- This period represents the "highway era" when public transit was neglected in favor of car-centric development

**Worker Protection Act (1925)**
- You **cannot fire workers who are currently on strike**
- From 1925 onward you may fire **at most half** of each worker type you employ **per year** (rounded down; e.g. 1 worker of a type ⇒ 0 may be fired that year)

**Trust Busting (1904)**
- Enables lawsuits against monopolistic practices
- Players can sue each other for monopolizing

**Environmental Protection Act (1970)**
- Establishes the Environmental Protection Agency (EPA)
- Enables EPA lawsuits for environmental damage

**COVID-19 Pandemic (2020)**
- Temporarily reduces **transit line profit** (demand shock): profit multiplier starts around **35%** in 2020 and recovers **linearly to 100%** over **four** calendar years (no separate city-wide population penalty for this event)

## Government

### Government Chamber
- 50 seats plus 1 tiebreaker leader control taxes and annual laws
- First election at year 1832; subsequent elections every 6 years
- Seats are unaffiliated (gray) until first election; can be lobbied before then
- Green = favorable to you (lower taxes), red = unfavorable (higher taxes)
- **Seat influence**: Leader (tiebreaker) has most influence (~3 seats). Regular seats have base influence. Newly elected seats start at 40% influence and gain 10% per year until full.
- **Seat lobby**: Decided at the end of the turn (when you advance the year), with the success chance shown when you lobby: the more you pay, the likelier. An **unaffiliated** seat (grey, no allegiance) is much easier to win: the same money gives about **twice** the chance of a seat another company holds. Lobbying for "any seat" goes after an unaffiliated seat first. A failed lobby keeps the money spent. Results are revealed at the next election. Lobbying the leader works the same way.

### Election Behavior
- **Good behavior** (no strikes, paying workers well, not losing lawsuits): Government is less likely to change in election years. Favorable seats tend to stay favorable.
- **Bad behavior** (strikes, underpaying workers, losing agency lawsuits): Government is more likely to change when favorable to you, and less likely to change when unfavorable. Treating workers poorly and losing lawsuits makes it harder to keep a favorable government.

### Government Tab
- Refreshes automatically at the beginning of every year
- Right-click a seat to lobby it (takes effect at end of turn; results revealed at next election)

## Lobbying and Laws

### Lobbying
- Players can spend money to lobby for various outcomes (no minimum cost; success chance increases with amount).
- **Drop a lawsuit excuse**: Government drops one pending case against you.
- **Tax break**: Half taxes for one year (next year).
- **One-time grant**: Immediate government grant (half of annual funding amount).
- **Pass a law**: Delay agency lawsuit checks against you for 2 years.
- **Area protection**: Lobby for area protections (delay next 2 lawsuit checks in your favor).
- **Government attack**: Lobby for a one-time financial penalty on another player (applied next year). The fine is at most **twice what you paid** to lobby (and at most the government's yearly funding), and never more than **25%** of the target's money
- **Government funding (1970+)**: Be chosen for that year's government funding, or redirect it from another player to you.

### Law Drafting
- Lawyers can draft laws (1 year). Assign more lawyers to a draft for higher success chance when submitting to the committee (+5% per extra lawyer, max +25%).
- Occupied lawyers cannot fight lawsuits.
- **Pacifism**: A draftable law that, if passed, **halves** the yearly probability of a **new** war beginning for **10** years (see **War**). If passed again before it expires, the end date moves later only when that would lengthen the effect.

### Lawsuits and Excuses
- Players and agencies can sue over various excuses (safety violations, property damage, noise, environmental damage, breach of contract, discrimination, accidents, service interruption, monopolizing, wrongful termination, wage disputes, emissions, accessibility, false advertising).
- Damages scale with inflation. More lawyers improve your chance of winning.
- **Agency lawsuits**: NIMBYs (after 1890) and EPA (after 1970) can bring cases; lobbying can delay these checks for multiple years.

## Financial Management

### Income Sources
- Line profits (fare revenue, ridership-based year-end model)
- Selling trainsets (**half** of their current inflated marketplace-style price)
- **Historical Society**: **5×** the trainset’s or spare locomotive’s **catalog base price** (sum of component **base prices**, the same basis as new equipment before inflation) for rolling stock whose locomotive is **100+ years** old

### Expenses
- Line construction costs: lines and extensions cost **1.575x** their base construction cost
- Station construction costs
- Line upgrades (overhead wire, third rail)
- Trainset purchases: new vehicles cost **1.125x** their catalog price (resale and Historical Society prices follow)
- Worker salaries
- Maintenance costs (trainsets and lines): line upkeep is **4.56x** the line's base maintenance and vehicle upkeep **2.28x** the vehicles' own maintenance cost
- Resource costs (fuel for vehicles): only vehicles running on a line pay; rolling stock and boats waiting unassigned pay nothing

### Grants and taxes
- Government grants (transit subsidies, relief grants and government funding) are **50% larger** than before
- **No government grants for cash-flow-positive companies**: a company whose year makes money before any grant gets no grant that year, and relief grants and government funding go only to companies that lost money the year before
- Poll and property taxes rise with inflation **plus 0.5% a year** on top
- Poll and property taxes are **3.375 times** their base rates: poll tax \$338 a year, property tax \$338 a line and \$68 a trainset (all rising with inflation). Income tax is a share of the year's line profit (nothing in a year with no profit): **none** in 1830 and 1831, then rising **3%** every year from 1832 (3% in 1832, 6% in 1833) to **60%** from 1851 on. All before the National Congress's tax multipliers, laws and lobbying. The poll and property tax multiplier and the income tax's starting rate, yearly rise, when it starts rising and maximum can be changed in **Game Settings** (Economy & events)
- Rider counts are shown as simulated, with no extra scaling

### AI construction
- Every AI company keeps a few **lawyers** to fight lawsuits once it makes money, whatever its focus: **1** from its 5th year, **2** from its 20th (lobbying-focused companies keep up to 3)
- An AI company that is **losing money** skips lobbying and marketplace shopping (except vehicles its lines need) so its cash goes into building lines, and lets go of idle workers: lawyers not drafting laws, engineers without a train and maintenance workers not assigned to a line
- AI companies stop searching once they have found enough: after **2** good new lines or extensions in a turn (plus the extra lines spare cash allows, below), after **2** line searches in a row find nothing, and each line's extension search is tried once a turn when it finds nothing (targets already turned down are not looked at again). They no longer search until their thinking time runs out
- AI companies with spare cash keep building: one extra line (or extension) a turn for every **\$15,000** above **\$30,000** (both rising with inflation), up to **10** a turn, with extra thinking time so large maps do not cut the search short
- New line ends and extension targets are drawn at random from **every population point that qualifies** (for extensions: those ahead of the line end and within reach)

### Long-distance fares
- Riders on longer lines accept higher fares: up to **5x the year's fare cap** on a line of **20 miles or more**, rising evenly from 1x on lines of 3 miles or less. Fare income uses the lower of your fare and this limit
- AI companies know this and raise **commuter rail** fares toward their line's limit

### Bus and ferry upkeep
- **Bus lines** pay no line upkeep: buses use public streets. Only **off-street stretches** are charged, at the same rate as railroad track. Bus stops cost little to maintain (**\$10** a stop a year, rising with inflation)
- **Ferry lines** pay no line upkeep, but boats are expensive to maintain (ferry maintenance costs are three times what they were) and each terminal costs **\$400** a year (rising with inflation)

### Marketplace railcars
- Railcars restock faster than other vehicles: the marketplace keeps **twice** the usual stock of loose railcars and refills twice as much of any early-game shortage each year

### Frequency
- Riders care how often trains come **in the time period they travel**: in each period (peak, off-peak, night) the share of possible riders who take a line is **zero** if it does not run then and **40%** of normal with very rare service, rising evenly to **100%** at **6 trains an hour** (one every 10 minutes) or more. The periods are weighted by how many people travel in each (most at the peak, few at night)
- AI companies count these extra riders when deciding whether another train on a line pays

### Capacity
- Only the **single yearly peak** limits how many riders a line carries; off-peak and night never do. The riders who travel at peak, **each counted 3 times**, must fit in the line's peak trips x seats per trip
- Riders who do not fit try another route; if none has room they walk or drive
- AI companies whose lines turned riders away work hard to add capacity the next year: they add railcars to every train up to its maximum, put more vehicles on the line, and run as many trains/hour at the peak as the fleet allows

### Loans
- Each new loan is priced **once, when you take it**, from how likely the game predicts you are to repay it: the **very low** base rate (**1%** by default) for a borrower sure to repay, up to **25% more** for a very risky one, plus a little for terms over 20 years, and then the whole rate is **halved** (so 0.5% to about 14%). You choose a term of **20 to 40 years**. Every company can borrow at least **\$40,000** (rising with inflation), or more: up to **8 years** of its yearly profit plus half its vehicles' value and its lines, less what it already owes. The rate then stays fixed for the life of the loan. This applies to people and AI companies alike

### Help for struggling companies
- Each year the government gives its grant to the companies it favours, and to each other company with a **25%** chance (**75%** in the game's first **5 years**)
- AI companies that **lost money** last year are **20–40% more likely** to get that grant, and lenders rate them 20–40% more likely to repay, so they are offered **lower interest** (the bigger the loss compared with costs, the bigger the help)
- An AI company whose cash would not last **two years** at its current losses borrows enough to cover two years, accepting riskier loans than usual
- An AI company that is **almost broke** (under about \$5,000, rising with inflation) borrows back to a safe cash level, and one whose money falls to zero at the year end takes any loan lenders will give it before bankruptcy is decided

- AI companies **gang up on the leader**: the company holding more than its fair share of all the money is the target of AI lawsuits and attack lobbying far more often (up to 4×), and rival AIs sue and attack more often the further it pulls ahead. The leader itself, when an AI, aims its lawsuits and attack lobbying at **second place**

- **Rescue takeovers**: an AI company that has run out of money and cannot get a loan offers itself to the company that becomes last place without it (the poorest AI company still playing), which takes over its lines, trains and workers if they would add to its yearly profit (their line profits less line and vehicle maintenance and wages). Otherwise it goes bankrupt

### Bankruptcy
- If money drops to $0 or below, player is eliminated
- **Last company standing wins**: when every other company has gone bankrupt, the one left wins and the game ends (no new companies join after that)
- All lines and trainsets are removed
- Player cannot continue playing

## Additional systems (not covered above)

These exist in the game and settings but are not spelled out in the core sections:

- **Bus lines** and **road-snapped** routing on supported OSM presets
- **Mergers** between players (optional rules) and **random AI** companies joining mid-campaign (interval and difficulty configurable); a company that joins starts with the **average money of the companies still playing**
- **Map presets** (e.g. standard grid, NYC, NY Metro): discovery-based loading—add new preset modules without editing core files
- **OSM** water/terrain for display and **ferry** validation (**60 m** near-water rule)
- **Host / game settings**: worker replenishment, natural disaster frequency, marketplace years visible, **line build speed multiplier**, **marketplace bulk discount**, **inflation rate** (scales lawsuit/lobby/etc. inflation caps), **loan interest rate**, **war** probabilities and wartime hire multiplier, **AI** options, optional **`game_seed`** for reproducible AI
- **News log** filler articles (economy/oddities pools) and war/draft headlines
- **Preset-specific timeline events** (e.g. NYC history) in addition to the global events in this document
- **Edit mode** (remove population points) and session-scoped deleted-point memory in networked play
- **Networked play**: if you leave or lose your connection, reconnecting to the same server from the same computer puts you back in charge of your own company (the game keeps your seat while you are away, and the year can end without you)
- **Government funding** (1970+) and **law drafting** interactions with the chamber (see Lobbying / Government)

## Strategies and tips

### Early game
- Start with simple lines connecting nearby population centers
- Use early steam locomotives or horse-drawn vehicles
- Focus on high-population areas
- Build stations strategically

### Mid game
- Upgrade to diesel or electric locomotives
- Expand network to cover more territory
- Add maintenance workers to improve quality
- Consider line upgrades for better vehicles

### Late game
- Use modern high-speed vehicles
- Optimize schedules and frequencies
- Manage worker salaries to avoid strikes
- Expand to maximize coverage

### Ongoing play
- Balance fare pricing: too high reduces ridership, too low reduces profit
- Assign maintenance workers to improve line quality
- Monitor worker demands to avoid strikes
- Plan construction carefully—underground and elevated lines are expensive
- Use **ferry lines** for water crossings where rail or bus is impractical
- Keep enough **engineers** to operate all trainsets
- Watch for **marketplace sales** to save money
- Sell very old rolling stock to the **Historical Society** for strong returns (see Financial Management)
