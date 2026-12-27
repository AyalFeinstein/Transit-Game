# GoCommuter Rules

## Introduction and overview
GoCommuter is a strategic transportation simulation where you build and operate transit lines for profit. You connect population and demand with stations and rolling stock, manage money, workers, government, and events, and try to stay solvent to the end of the timeline. The default campaign spans **1830–2050**, so technology, competition, and costs evolve across the full modern transit era.

## Objective
Build profitable transit lines by connecting population centers with stations and operating trainsets. Manage your finances, workers, and infrastructure to maximize profits while avoiding bankruptcy.

## Game Mechanics

### Starting Conditions
- **Starting Money**: $100,000 (default from game presets, set on 20 December 2026; can be customized when starting a game). The Public Transit Authority starts with $140,000 on the Standard and NYC maps
- **Starting Year**: 1830
- **End Year**: 2050. When the last year is over the game ends and the company with the most **wealth** (cash less loans owed) wins (as does the last company standing at any time). The New Game setting **No end year** (also in Game Settings until the game ends) lets play go on for ever instead: after the end year the map's population, and with it the riders, falls by **1%** every year (about 10% after 10 years, 39% after 50)
- Players take turns building and managing their transit networks

### Player Elimination
- Players are eliminated if their money drops to $0 or below
- Eliminated players lose all their lines and trainsets. Their lines go on the marketplace; a company that goes under **in debt** (negative money or unpaid loans) has them listed by the bank, the **Bank of <map name>**
- A company that goes bankrupt (or is absorbed in a merger) **loses all its influence in the government**: its National Congress seats, and the leader if it held it, become **unaffiliated** (grey) until the next election. Unaffiliated seats favour no one and do not vote: they count neither for nor against any company. Any company can lobby them, at about half the cost of any other seat (a lobby for "any seat" goes after them first). The bankrupt company's lobbies still waiting at the end of the turn are dropped, and at the next election its seats go to other companies or the party
- An eliminated player can still watch the game but not affect it: their tab keeps only the **Marketplace** and **Government** tabs, with no buttons or other controls
- The game's governing body is the **National Congress**
- **Districts**: each of the National Congress's 50 representatives has a **district**, a part of the map; all districts have about the same number of people (small in the city, large in the country), and they are drawn again after an election when people have moved so much that the largest has over **1.5 times** the average. The **leader** has no district. A company **serves** a district when a line of its own that runs vehicles has a station there. The representative leans slightly toward the companies that do: when the seat changes hands at an election their chance counts **1.25 times**, a seat they hold is **5 percentage points** more likely to be kept, and lobbying that seat is **5 points** more likely to succeed (a lobby for "any seat" picks one in a district the company serves when it can). Point at a seat in the Government tab to see its district and who serves it; right-click it to show the district on the map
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

**Trains (rail lines)** connect two or more points with fixed guideway. Segments can use different **elevations**: **street level** (on streets), **ground level** (anywhere on land), **above ground** (elevated, pricier), or **underground** (subways, most expensive). Rail is the default mode for long corridors and heavy capacity; you later add **overhead wire** or **third rail** if you want electric stock (see Line upgrades). Rail does not replace ferries for long water crossings—use ferry lines where the map allows.

**Ground level** (train lines only) needs no streets but cannot cross water wider than a brook. Its price depends on how many people live in each map cell it passes **when it is built**: half the street price in empty country, about 0.6x at 200 people, 2x at 2,000 and 20x at 20,000. Every **street it crosses** when built costs another **$500**, plus **$50 a year** in upkeep (1830 dollars, rising with inflation; both sides of a divided road count once). Streets built across the line later add nothing. The yearly upkeep of the track follows the same rule as its price: the people who lived there **when it was built**, however much the place grows afterwards. AI companies use ground level where it is cheaper than the streets.

**Bus lines** run on **streets and roads**. On supported presets (including many OSM maps), routes are checked against the road network; bus **stops** cannot be placed in water, while short segments over water are allowed when both ends are on land (e.g. bridges). Buses are usually cheaper to build than rail but face **traffic** penalties in later eras unless you invest in busways.

**Ferry lines** are for **water**. Terminals and the route must stay within **60 m** of navigable water; each vertex and segment is validated using the preset and, where available, OSM. Ferries use **water** elevation for segments; they cannot run over land as a substitute for rail or bus.

### Construction (all line types)
- Lines connect at least **two** points on the map
- Construction time depends on: number of **construction workers** (stations need none: a station opens at the end of the year, or once the track under it is built. A station can be placed on a stretch of line or extension still under construction; it shows grey until it opens), elevation (underground/elevated take longer), terrain (e.g. water crossings), and a **minimum of one turn**. When a line is built in pieces, one whose work is done but which waits for the piece before it needs no workers: they move to other work and it opens by itself
- **Sharing a station**: a station can be expanded to another line only when that line's track passes at most **10 m** from it
- **Stations of the Public Transit Authority**: any company's line whose track passes at most **10 m** from one may stop there too (expand the station to your line, or add a station there under its name). It stays the Authority's: only the Authority renames or closes it, and your line pays **no upkeep** for it but **half** of that upkeep a year as **rent** to the Authority. The Authority (from 1930 on the usual maps) opens stations about **1 mile** apart on its train lines, those it builds and those it buys
- **Rent for track**: a train line built **on top of** another company's train line, at the **same level**, pays that company rent **for each train** it has on the line: **50%** of the upkeep of the stretches they share per train, **on top of** its own normal upkeep. With no trains on it the line pays none. Crossing a line, running at another level, bus and ferry lines, and your own lines cost no rent; nor does a line another company builds over yours later (it pays you). Where several lines share a stretch, the owner of the oldest is paid, once. The rent ends when that line is gone. The game tells you the yearly rent per train before you build. Lines built before 24 December 2026 pay none
- Rent paid and received have their own rows in the **Finance** tab; a line's upkeep figure includes the rent it pays
- An AI company's **first line** may cost at most **half** its money, so it keeps the rest for workers, vehicles and the years before the line earns
- AI players refuse to queue a new line when a conservative model suggests **annual operating revenue would not cover minimum line maintenance plus one engineer’s base salary** once the line is in service. The estimate uses **endpoints and interior samples along the route**, event **profit multipliers** (capped downward for the check), and **AI difficulty** (easier AIs accept slightly thinner projected margins than hard AIs). Humans are not blocked by this check.
- AI line endpoints are picked at random from the places that already meet the **minimum population** setting; a place below it is never used as an endpoint
- Each AI company has one or two **line-type specialties** (for example ferry, local bus, light rail, commuter rail) and builds lines of those types; it takes up another kind only when it has idle cash and finds no more places for its own
- An AI company with **no lines** (none built or being built) builds one at once: that turn it may run along other lines as much as it likes, a ferry company takes the best crossing there is even if it is expected to lose money, and if its first specialty finds nothing it tries its other one
- AI **ferry** companies weigh up to 30 crossings of each kind (from their main terminal, between the busiest shores, and a random sample) and build the one expected to earn the most: its riders worked out like real ridership, less a year of running one boat and the upkeep of its two terminals. A crossing expected to lose money is not built. Routes from the company's **main terminal** (its first line's busier end) count a quarter more, so most of its lines run from there
- **Ferry lines** sail open water: they cannot follow streets or bridges, even over water
- AI **commuter rail** companies run a few (at most three) long, high-capacity lines between major population centres, about 6–25 miles long with stops about 3 miles apart (a company's **first** commuter line is shorter, 4–8 miles, so it opens and earns sooner). They run **from a city out to a town** (or another city), preferring places with open country between them, and leave the streets as soon as they can for long stretches at **ground level**. These **straight sections** may cross the odd road, but they follow the streets through built-up areas, go around high ground and cross water only briefly (a bridge), never running along it

### Stations
- Stations must be built on lines to generate revenue
- Stations connect to population points on the map
- Multiple stations can be built on a single line
- Stations can be extended to serve more population points
- Station costs increase with each additional station on a line
- A **bus stop** (a stop serving only bus lines) costs **a quarter** of a station
- A **bus line** costs **1/48** of a street-level train line of the same length to build (a quarter of the rail rate, then the bus and ferry factor below against the train factor)
- **Buses are plentiful** in the marketplace: from the start and every year, each bus model on sale is topped up to at least **20** for sale (ten times the usual stock)
- **Commuter rail is a train line**: there is no separate type. A train line that does not follow the streets is still accepted when it meets the commuter rail rules (straight runs between towns crossing few roads, no high ground or open water)
- **Snap points to streets** (map sidebar): while it is on, each point you click for a line or extension moves at once to the nearest point on a street or an existing train or bus line of any company (shown green), and the connection from the point before follows the shortest route along the streets and those lines, like a navigation app. (Ferry lines do not count, nor does the line you are extending.) Across water it takes a bridge or tunnel that is open that year, even some way round (a straight crossing counts four times its length); only when no bridge is worth it does it go to the shore, cross straight and carry on. It can be switched on and off while drawing

### The Map's Streets
- The **New York City** and **New York Metropolitan Zone** maps show the streets of the game's year: streets open as the years pass (the years are estimates), and lines and AI companies can only use streets that are open. The ends of bridges and main streets are carried on to the next open street. Games saved on the earlier versions of these maps, with today's streets, keep them

### Other Companies' Lines
- **Other Players → Lines** shows a report on each line: fare (and the most its riders accept), riders, fares and costs of last year, vehicles, timetable, stations and quality
- **Other Players → Finance** shows a company's finances as your own Finance tab does: last year's earnings and this year's expected ones, each line's expected result, next year's forecast and its active loans. Nothing in the other companies' tabs can be changed, also in a loaded game

### Line Upgrades
- **Overhead Wire**: Required for electric locomotives and EMUs
- **Third Rail**: Required for subway cars
- Upgrades cost money and must be completed before using electric vehicles
- From 1890 a new rail line can also be built with either or both: tick them when choosing its elevations. They cost the same as adding them later and are ready when the line opens

### Duplicate Lines

- You can **duplicate** any of your finished lines for **free**: **Duplicate…** in the line's section of the Lines tab asks for the new line's name and which of its stations it should serve (at least two). It opens at once
- The duplicate starts with the **same fare**, an **empty timetable** and no vehicles or maintenance workers. It runs between the outermost stations you chose, on the same track, with the same overhead wire and third rail. Fewer stops make a faster trip, so it can run as an express
- Lines on the same track **share its upkeep**: each stretch is paid for once, split evenly between the lines that use it. Each line still pays for its own stations and vehicles, and counts as a line for property tax
- Track is scrapped for money only when its **last** line goes: scrapping one of two lines on the same track refunds only the track the other does not use. A line sharing its track cannot be sold on the marketplace until the other is scrapped
- **Disasters** that damage shared track cut every line on it, and one repair fixes them all. Upgrading a line also upgrades the duplicates that run only on its track
- A line that is damaged or still being built cannot be duplicated
- **AI companies** look every **3** years at whether an express version of a paying line with at least **6** stations (stopping at both ends and about every third station) would pay, either with **2** or **4** new vehicles or with a third or half of the line's own. They open it only if the fares it adds, less those their other lines lose to it, are at least **1.2** times its costs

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
- **EMUs**: Electric Multiple Units, self-contained or sold as multiple units (see below)
- **Subway Cars**: Require third rail; sold as multiple units of up to 10–12 cars (or self-contained single cars)
- **Trolleys/LRVs**: Require overhead wire, self-contained
- **Ferries**: Water-only vehicles, cannot traverse land
- **Horse-Drawn Vehicles**: Early era, use Food resource

### Assembling Trainsets
- Purchase locomotives and railcars from the marketplace (each listing shows what the vehicle runs on: coal, wood, oil, electricity, gasoline or food for horses)
- Assemble them into trainsets in the Rolling Stock tab
- Locomotives with `can_have_railcars=False` cannot have railcars attached
- **Multiple units** (DMUs, EMUs and the early subway cars that come with their own matching cars, e.g. the Budd RDC-1, Budd Pioneer Zephyr, Niles Interurban Car, the Jackson & Sharp Gate Car and ACF Gibbs Hi-V subway cars, the ACF R1 Subway Car with its **R4** cars (1930) and the R62 Subway Car with its **R62A** cars (1980), the Metropolitan M1, M7 and M9 commuter units, GE Silverliner IV, Stadler KISS, Alstom Avelia Horizon) are bought **whole**: when you buy one you pick how many cars it has, from 1 (the power car alone) up to the power car plus its `max_cars` matching cars. The price is the power car's listed price plus each added car at the same rate (inflation, sale discount and stock apply alike). It arrives as a **self-contained trainset**: its size is fixed, so cars cannot be added or removed later, its power car cannot be swapped and it cannot be taken apart. Its matching cars are not sold on their own and ready-made multiple units are no longer listed. Multiple units already owned in older saves keep their size and become fixed too
- Maximum number of railcars depends on locomotive's `max_cars` attribute (for a multiple unit: the most cars it can be bought with, besides its power car)

### Assigning Trainsets to Lines
- Trainsets must be assigned to lines to generate revenue
- Each trainset can only be assigned to one line
- Lines can have multiple trainsets assigned
- Every vehicle on a line (trains, buses and ferries) needs an engineer: a vehicle cannot be put on a line without a free one (moving it between lines keeps its engineer)

## Workers

### Worker Types
- **Engineers**: Required to run any vehicle on a line (1 per train, bus or ferry)
- **Construction Workers**: Required to build lines (more workers = faster construction). When a job is finished, its workers move straight on to the company's other construction jobs (if any). Stations need no construction workers: a new station opens at the end of the year, or once the line it serves has been built
- **Maintenance Workers**: Improve line quality, increasing ridership, and keep a line in better repair: each one on a line makes a natural disaster **15% less likely** to hit it (down to a quarter of the usual chance). No natural disaster strikes in a game's first **10 years**; after **1840** natural disasters come **twice** as often (about every 20–30 years at the default frequency, instead of every 40–60), and the random event multiplier (see **How often random events come**) makes them more frequent still
- **Lawyers**: Help win lawsuits against other players

### Every company plays by the same rules
- AI and human companies change the game the same way: by moves (build a line, set a fare, hire workers, sell a vehicle...) that the game checks against its own records and carries out or refuses. The game never takes a company's own figures (a cost it worked out, the year, a check it says it already ran); it works them out again
- The rules are the same for everyone; AI companies differ only in their difficulty bonuses (cheaper building and vehicles, better lobbying odds, lower yearly expenses (running costs and taxes), more weight with the government for challenge AIs, and rescue at the year end for medium, hard and challenge AIs)
- AI companies hold themselves to stricter planning rules than the game requires: their lines follow the streets, never double back, return to their start or copy another route, have two good station sites, and keep their stops apart. A human may build what these rules would rule out
- No company's station may stand in water

### Worker Management
- Workers are rented from the marketplace: right where they are used (construction workers in the Construction tab, engineers in Rolling Stock, maintenance workers in Lines, lawyers in Law). Every company, AI or human, hires the same way: only as many as the marketplace has, paying the hiring price at once (dearer when few are left). The marketplace has **60** maintenance workers for each company at the start
- New lawyers join the marketplace every 5 years (1–3 at a time)
- **Salary inflation**: Base worker rent (raised 30% with the other recurring costs on 18 December 2026, and 20%, then 50%, on 20 December 2026; cut 40% on 24 December 2026) uses the same calendar inflation curve as marketplace prices (about **1× in 1830 to 10× by 2050**), before your company's per-type salary multiplier setting (each company sets its own pay, **0.5×–5×**)
- **Base pay** (1830 money, a year): engineer **\$353**, construction worker **\$471**, maintenance worker **\$176**, lawyer **\$1,412**
- **Least pay accepted**: workers accept **1×** pay until **worker protection laws** (see Lobbying and Laws) raise the least pay they accept from your company, **5%** a law (compounding, at most 5×). A law does not raise your pay: if you now pay less, a **strike warning** goes out at the year end. If you **cut** a salary below the least accepted, the warning comes **at once**. Workers strike only after a warning in an **earlier turn**: still paid less at the year end after the turn they warned in, they go on strike (a warning given this turn cannot start a strike until the next year end). Paying enough withdraws the warning. Workers you hire are paid at least that least pay
- Strikes last **1–5** turns, for engineers, construction workers, maintenance workers and lawyers alike. Strikers leave their jobs: **engineers'** trains come off their lines, **construction workers** leave their building jobs and **maintenance workers** their lines. When the strike ends they **go back to the jobs they left** where they still can: trains onto their old lines (with those lines' timetables, if there are engineers for them), construction workers to jobs still being built, maintenance workers to lines you still own. The year-end report says who went back
- **Workers on strike cannot be used**: striking engineers cannot have vehicles put on lines (and their trains earn nothing), striking construction workers build nothing, striking maintenance workers cannot be assigned and give their lines no quality, and striking lawyers cannot file lawsuits or draft laws

## Marketplace

### Available Items
- **Lines**: Pre-built lines available for purchase
- **Trainsets**: Ready-to-use vehicle combinations
- **Favorite trainsets** (at the top of the Trainsets tab): every kind of trainset your company owns, most owned first. You can buy new copies already assembled, as long as the marketplace has the locomotive and all the railcars; they cost what those parts cost bought one by one
- **Locomotives**: Individual locomotives
- **Ferries**: Water-only vehicles
- **Railcars**: Passenger cars to attach to locomotives
- **Resources**: Fuel costs (Coal, Wood, Oil, Electricity, Food)
- **Workers**: Engineers, construction workers, maintenance workers, lawyers

### Sales and Pricing
- Lines and multiple units may go on sale (5-30% discount)
- Sales last for one turn only
- Once an item has been on sale, it will never be on sale again. When a sale appears, you might want to take it.
- Prices of lines and multiple units include inflation (1x in 1830, up to 10x by 2050). Single vehicles (locomotives, railcars, self-contained units, buses and ferries) are sold at 1830 prices, without inflation or sales
- Supply and demand affects prices (lower quantity = higher price)
- Older lines and multiple units (20+ years) get age-based discounts

### Marketplace Categories
- Items are organized by category (Locomotives, Ferries, Railcars, Trainsets, etc.)
- Items must be within 40 years of the current year to appear
- Items within 20 years are always available

### Where people live (map features)
- Some maps mark **land with no houses** (airfields, landfills, marshes, port and rail land); only a handful of people live there, however much the map grows
- The map's population grows by a steady **percentage** each year between its historical milestones (not by the same number of people every year)
- A place's population counts the trips that **start** there (homes) and the trips that **end** there (workplaces). On the New York maps each borough starts with its **1830 census** count (Manhattan 202,589, Brooklyn 20,535, Queens 9,049, Staten Island 7,082, the Bronx 3,023). Within Manhattan people are spread as the 1830 city was: by its wards, nearly all below 14th Street, with part of them counted where the jobs were, crowded downtown by the wharves; north of 42nd Street there were only farms and villages
- On the **NY Metro** map **every town** has its own history: each of its **383** towns, cities and boroughs starts with its 1830 census count (towns not yet founded: an estimate from their county's) and then grows or shrinks at the rate of its own **US Census counts**, decade by decade to 2020, and by forecasts to 2050: Newark booms in the 1800s and empties after 1950, Levittown's Hempstead explodes after 1945, farm towns stay small for a century. Good service still makes a town outgrow its history. Of a town's new people **30%** settle evenly over its land and the rest where people already are, so its emptier parts fill up. In a game saved before this, each town moves toward its own history by **5%** of the gap a year
- Areas grow at different speeds, and an area's lean drifts slowly rather than changing at random every year: each year it keeps **90%** of last year's lean plus a small random nudge (typically about **2%** a year faster or slower than the map, never more than **10%**), so a booming area keeps booming for a decade or so. (On the NY Metro map this and the streets below move people only within a town.) The leans only move people between areas: the map's total still follows its milestones
- **People settle near stations and along streets**: a place's growth rate (the map's percentage, with the area's lean; at least **1%** a year) is multiplied by its **growth ratio**: **4x** near one station up to **5x** near five or more, and **2x** where one street is open up to **3x** with 40 or more streets in that place. Where there are both, the two are **added** (6x to 8x). A station's pull fades with distance (about a sixth as strong a mile away, none past about two miles), each place counting once however many lines stop there. New streets count from the year they open. The map's total still follows its milestones, so this draws people from places without stations or streets
- Railroad stations (not bus stops or ferry terminals) pull hardest on the blocks right around them: up to **5%** a year more at the station itself, about 4% an eighth of a mile away, under 2% a quarter mile away and almost nothing past half a mile. When a line opens, the places near its stations grow once by **10-30%** (less farther out). A neighbourhood fills up: stations make a place at most **3 times** as big as it would have been without them (less farther out), however many lines come, and streets at most **twice** as big. Neighbourhoods grow at slightly different rates from year to year (**±10%**), varying smoothly across the map, so no single place races ahead of its neighbours
- A finished line counts every **long straight section** of its route as built: a route does not need a point at every grid step to carry riders. Only a line still under construction has gaps between separately built pieces
- Some maps have **special locations** such as airports, landmark office towers, ports, stadiums and amusement parks. Each appears in its own year (some later close), covers a fixed area of its own size (it never spreads over more of the map) and brings its own number of people, which grows over time; **everyone** at an airport, office tower, port or amusement park (not just the commuting share of the city) travels there in the morning rush and home in the evening rush **every day of the year**, weekends included, from homes all over the map in proportion to where people live. **Stadiums** hold very large crowds (Yankee Stadium **58,000** in 1923, the Meadowlands **78,000** in 1976) who come only on **5** event days a year: there from 5 to 8 pm, home from 9 pm to midnight. Special locations are shown on the map with a large symbol and their name. **Ellis Island** is an **immigration center** from 1892 (3,000 people a day, 8,000 in 1907), empties from **1922** until it closes in **1952**, stands **abandoned** (grey on the map, nobody travels there) and reopens in **1990** as a **tourist destination** with 4,000 to 5,500 visitors a day

## Line Operations

### Profit generation (year-end, primary model)
- **Ride times** between two stations are the miles of track between them at the speed of the line's fastest vehicle, plus **half a minute** for each stop on the way. When a station was added to the line makes no difference
- Each year the simulation allocates **ridership** among lines (population, transfers, and line quality influence who rides where). Each commuter (see the time periods below) travels to a place picked in proportion to its population; the game works out the expected trips between every pair of places at once (a trip matrix) and splits each pair's riders between its options (walking, driving, a taxi, one line, or two lines with a transfer): the best option gets the most riders, and a worse one a share that falls off with the **square** of how much worse it is (an option 50% worse or more gets none; one 10% worse than its rival gets about 39% of the riders), so a slightly better new line wins some riders, not all of them. **Water is in the way**: nobody walks, drives or takes a taxi across a river, bay or sound, and nobody walks to a station on the far shore. Until a bridge or tunnel joins two shores (on the New York maps, the historic crossings in the year each opened: the Brooklyn Bridge in 1883, the Williamsburg in 1903, the Manhattan and Queensboro in 1909, the Holland Tunnel in 1927, the George Washington in 1931, the Verrazzano-Narrows in 1964 and so on), a trip between them can only be made on a line: a ferry, or a railway that crosses. A population point's people live all over the area nearest that point (its cell), not at the point: walks to stations start from spots spread across that area, and a place can ride when any part of its area is within walking distance of a station. (AI planning estimates, which merge places into bigger blocks on busy maps, spread each block's people over the whole block.) Your line’s share of riders is capped by **how many passengers your schedules could carry** (service frequency × total trainset capacity on the line).
- There are also **taxis** (stagecoaches and horse cabs at first, motor cabs later), competing with walking and the lines. They are not run by any company, and their fares go to no one. A taxi goes door to door, much faster than walking (**7 mph** in 1830), and is far more comfortable: its time counts only **half** as much as time spent walking or on a line. In 1830 its fare is very high, about **\$1 plus \$4.65 a mile** (fixed), so it scores about 40% worse than walking and by the quadratic split only a few take it: almost nobody on a short trip, and about **2–3%** of long trips that would otherwise walk. From **1840** taxis get better and really compete: cheaper every year, down to **60%** of that fare by **1870**, and faster (**9 mph** by 1870, **18 mph** with motor cabs by 1910). By the 1860s a taxi beats walking on longer trips and takes riders from slow or infrequent lines. But there are **not enough taxis for everyone**: at most **2%** of all trips can go by taxi in 1830, rising to **5%** by 1870, **8%** by 1910 and **10%** from 1950. When more people want a taxi, those who cannot get one choose between walking (or driving) and the lines as they would without taxis
- **Cars** (from **1900**) are another way to travel, chosen like the others. Driving costs about **\$10 a trip plus \$1 a mile** in 1900 (owning and parking the car, then fuel; fixed money, like taxi fares), getting cheaper every decade (**\$3 + \$0.30 a mile** by 1925, **\$1.50 + \$0.15** by 1950, **\$0.80 + \$0.10** by 2050), and faster as cars and roads improve (**12 mph** in 1900, **22** by 1920, **30** by 1950, **35** from 1970). But cars slow each other down: where many people drive, driving is slower. Each place's car trips a day per square mile (from last year's drivers) make driving there take **1 + (trips / 50,000)²** times as long, up to **6 times**, so cars win in the suburbs and lose to the lines in crowded centres
- **Line revenue** (before track/rolling-stock maintenance in the yearly settlement) is **riders × fare**, from:
  - **Riders served** (minimum of allocated ridership and scheduled capacity; small floors apply when ridership sampling is sparse)
  - **Fare**, compared to a **maximum acceptable fare** that rises over time (a **base fare of 2 cents in 1830**, rising to **\$2.50 in 2050**, about 1.1 cents more each year; longer and better lines accept more: **Fares** below); the fare used for revenue is effectively scaled by an inflation factor (capped at **5.5×** by 2050) so nominal fares stay in a sensible “real” range
  - Rider counts shown in the game are scaled up from the simulated riders to real-world levels; revenue uses the simulated riders.
  - **Line quality**: `update_quality()` combines maintenance workers and vehicle quality into a score up to **3.0**; riders accept a higher fare on a better line (up to **1.4x** at quality 3: **Fares** below), so higher quality lets a line charge, and earn, more
  - **Event profit multipliers** and **disaster recovery** (natural disasters, and rare disasters such as a **Global Pandemic**) can temporarily reduce line profits
- **Maintenance** for track segments and vehicles, and the train operating cost (fuel, crew and upkeep per train-hour), are computed **separately** (`calc_maitnance` / year-end finances) and reduces cash along with other expenses.
- A **legacy per-station formula** still exists on the `Line` class for a few secondary calculations (e.g. some line valuation helpers); year-end cashflow uses the **ridership-based** model above.

### Line quality (maintenance and rolling stock)
- **Maintenance workers** on the line and **vehicle quality** raise the line’s quality score (components: a base of **1.05** on train lines, **1.1** on ferry lines and **1.0** on bus lines, plus maintenance workers, locomotive contribution up to **0.3**, railcar contribution up to **0.5**; **maximum 3.0**). Maintenance workers have **diminishing returns**: n workers add 2 × (1 − e^(−n/7)), which approaches **+2.0** but never reaches it (the first adds about **0.27**, 5 about **1.02**, 10 about **1.52**, 20 about **1.89**; until 20 December 2026 each added 0.1 up to a hard cap)
- Higher quality raises the fare riders accept (1 + 0.2 × (quality − 1): **1x** at quality 1, **1.4x** at quality 3) and also influences **ridership assignment** in the simulation
- Riders care more about quality the **longer they ride**: the time spent riding a line counts as longer or shorter by its quality when riders choose between their options (quality 1.0: 1.1x as long, 1.5: as it is, 3.0: 0.7x). Walking to the station and waiting do not change, so quality matters little on a short hop and a lot on a long trip; a new line being planned is counted at quality 1.05

- **Full trains**: a line carries at most its yearly capacity (timetable × vehicles). Riders who do not fit take another route, walk or drive, and the end-of-year summary lists every line that turned riders away and how many

### Fares
- Players set each line’s fare
- Every line's fare **rises with inflation automatically** each year (fares move in 1-cent steps, but each line keeps its exact fare so small yearly rises add up). A fare you change starts rising from your new value
- The **base fare** riders accept rises linearly from **2 cents** (1830) to **\$2.50** (2050). What riders on a line accept is that base fare times two multipliers: **distance** (lines longer than 3 miles accept more, up to **3x** at 20 miles or more: **Long-distance fares** below) and **quality** (**1x** at quality 1 up to **1.4x** at quality 3). Fare income uses the lower of your fare and that limit; the Lines tab shows each line's limit and its multipliers. A higher fare also turns some riders to walking, taxis or other lines; in the legacy station-by-station helper, fares above that cap reduce modeled utilization. In the primary ridership model, fare is clamped to the acceptable cap before the inflation scaling described above

### Capacity and schedules
- Schedules and maximum trains/hour are kept to the nearest **hundredth**; the least service above none is **0.2 trains/hour** (one every 5 hours), unless a line cannot even run that
- **Schedules** (peak / off-peak / night frequencies) and trainset **speed** set how many trips per year the line can run; unused capacity does not earn revenue beyond what riders demand. Riders crowd into the rush hours. **Every hour of the year is simulated**: the 24 hours of a workday (each repeated on every workday) and of a weekend day, each with its own trips, on the trains its period runs. The day's periods: night from midnight to 5 am, the **peak** in the morning rush (**6-10 am**) and the evening rush (**3-8 pm**), off-peak the rest (peak 9 hours a day, off-peak 10, night 5; on weekends night 5 and off-peak 19). Only part of the population commutes: about **1.2%** in 1830, **1.3%** in 1850, **1.8%** in 1870, **3.6%** in 1885, **10%** in 1900, **20%** in 1930 and **30%** from 1960 on: one smooth curve that rises every year in between. Each commuter goes **to work in the morning rush** (15% of them 6-7 am, 35% 7-8, 35% 8-9, 15% 9-10) and **comes home in the evening rush** (10% 3-4 pm, 20% 4-5, 35% 5-6, 25% 6-7, 10% 7-8) every workday. Other trips come all day: per commuter **0.026** an hour in the peak and off-peak and **0.0043** an hour at night (weekends **0.0217** an hour off-peak and **0.0043** at night, with no commute). The **261 weekdays** and **104 weekend days** make the year; **before the Worker Protection Act (1925) there are no weekends**: all **365** days are workdays. In all that is about 918 trips a commuter a year before 1925 (89% at peak, 10% off-peak, 1% at night) and about 700 after (83% at peak, 16% off-peak, 1% at night). In each hour a line carries at most that hour's seats, and crowding is worked out from that hour's riders, so the rush hours fill trains that are half empty at midday. A commuter is making a trip, not necessarily by transit: each trip chooses between walking or driving and the lines, as described above
- Events that change **map population** indirectly change ridership (cars compete as a way to travel, see above); epidemics and pandemics cut line profits directly while they last (see Events)

## Events and Disasters

### How often random events come
- Random events (natural and rare disasters, population swings, wars, and economic booms and downturns) come **1.5×** as often as their own chances below say, and more often as time goes on: **1.75×** from **1850**, **2×** from **1900**, then **0.25×** more every fifty years (**2.25×** from 1950, **2.5×** from 2000)
- Population swings (a 2–8% rise or 2–6% fall) come every 3–7 years, divided by the same multiplier (about every 2–5 years before 1850, every 1–3 years from 2000)

### Economic Events
- **Booms**, **busts**, **recessions** and **depressions** come at random, each with a **severity from 1 to 5**, and each lasts **more than one year**. They change how many trips people make (commuters find or lose work), so riders on **every line** rise or fall together, along with fare revenue. One starts at a year end, after that year's fares are counted, and first changes the coming year's trips
- At its worst year a downturn cuts trips by **4%** (severity 1), **8%**, **13%**, **20%** or **30%** (severity 5, as deep as the **Great Depression**, when transit ridership fell about 30% from 1929 to 1933). A boom at its height adds **3%**, **5%**, **8%**, **11%** or **15%**
- Each kind has its own shape:
  - A **Market Bust** (financial panic) hits hardest at once and is over in 2–4 years
  - A **Recession** worsens for about a third of its 2–5 years, then recovers
  - A **Depression** lasts 4–10 years (10 at severity 5), sinking for about 40% of it before a slow recovery
  - An **Economic Boom** builds for half of its 3–7 years, then fades
- One runs at a time. In a year with none running (and none that ended the year before), one starts with a **6%** chance (times the random event multiplier above). Lower severities are much more common (severity 5 about one start in twenty), and two severity-5 downturns are at least **60 years** apart
- A new economic event is announced at year end with its kind, severity, how far ridership can move and the years it lasts

### Natural Disasters
- Frequency can be adjusted in game settings
- Disasters can **damage** lines (queued repair segments) and may **reduce population** in the event’s year
- A disaster strikes at the **year end, after the year's fares and finances are settled**: the year just ended is never affected. Its damage, its profit cut and its population loss count from the **coming year** (its recovery window starts then)
- While a disaster is in its **recovery window**, **line profits** are reduced by a type-specific fraction (e.g. earthquake up to **50%** reduction for **2** years) and repairs can cost more until recovery ends
- Players must repair damaged infrastructure: each damaged stretch goes into the owner's construction queue as a repair job, which moves only while construction workers are assigned to it; construction workers you rent who are not busy start on a new repair at once. AI companies hire workers for their repairs. A line that changes hands (a merger or a purchase) takes its repair jobs and other queued work with it to the new owner.
- Trains cannot run through a damaged stretch, but the rest of the line keeps running. A line cut in the middle runs as separate lines, one for each intact piece: each piece keeps the stations on it, gets a share of the line's vehicles in proportion to its length (whole vehicles, only to pieces with at least two stations while any piece has two), runs the line's timetable as far as its own vehicles allow, and its riders, seats and running costs count as a separate line's. Riders cannot ride from one piece to the other. When the repair is done the line runs whole again
- Natural disasters are **25% more likely** to hit lines and stations of the richer half of the companies

### Rare Disasters
- Epidemics, pandemics, civil disorder and hostile attacks strike **at random**, but only in years when they could happen; they replace the old fixed-year events (the 1832, 1849 and 1866 cholera epidemics, the 1918 flu and COVID-19 in 2020). Each year at most one strikes, and it takes the place of that year's natural disaster. None strikes in a game's first **10 years**, and each type's chance is multiplied by the game's natural disaster frequency and by the random event multiplier
- **Cholera Epidemic** (1830–1880, before sewers and clean water): **5%** a year, at least 10 years apart. The population falls **4%** the year it strikes, **2%** the next and **1%** the year after; line profits fall **15%**, then **5%**
- **Global Pandemic** (from 1889, once fast travel spreads disease around the world): **1.2%** a year, at least 25 years apart. Before 1950 it is deadly: the population falls **4%**, **2%**, **1%** over three years, and line profits fall **30%**, then **10%**. From 1950 the population falls only **0.5%**, then **0.3%**. From 1990 people can work from home: line profits fall **65%**, **45%**, **30%** and **15%** over four years
- **Civil Disorder** (any year): **2%** a year, at least 8 years apart. Rioters damage **10%** of lines and stations (repaired like disaster damage), and line profits fall **25%** that year
- **Hostile Attack** (any year): **1.2%** a year, at least 12 years apart; **while a war is on, 10% every year**, however recent the last one (this chance is not raised by the random event multiplier). It wrecks everything within **0.6 miles** of one place: every line's track there is cut and queued for repair, and the stations there are closed until it is mended. Lines elsewhere are untouched. Up to **40%** of the people at the centre leave the area (half that share at its edge). **Special locations** (airports, landmarks) are the likeliest targets: a **15%** chance for each one open, up to **60%** in all; otherwise it strikes a populated place, crowded ones much more often. A special location gets its own crowd back over **10** years; other areas only regrow as the city does

### War (random world events)
- Each time you advance the year, the simulation may **start** a war (default 2% per year, times the random event multiplier), **end** an ongoing war (default 30% per year), and while a war is active may trigger a **draft** event (default 50% per year).
- **Pacifism (drafted law)**: If the **Pacifism** law passes committee, the per-year chance of a **new** war **starting** is multiplied by **50%** for the **next 10** war-start rolls—i.e. when advancing the calendar into years **(passage year + 1)** through **(passage year + 10)**. Passing again while active only extends coverage if the new end date would be later. End-war and draft rolls are unchanged.
- **Drafts**: When a draft fires, workers can be removed from operating companies. The government weights losses toward players with **less favorable** influence (higher unfavorable vs. favorable seat influence), so lobbying and elections matter. When the war ends, each company may hire its drafted workers back itself (AI companies do in their next turn, as far as their money goes); the game hires no one for anyone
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
- A news event: cars no longer cut the population. They compete as a way to travel from 1900 (see Ridership), cheaper every decade and slower where many drive

**Government Automobile Preference (1945-1975)**
- Post-World War II government policies heavily favor automobile infrastructure
- Massive highway construction and suburbanization programs
- Reduced funding for public transportation
- Effects:
  - Increases construction costs for public transit (peaks at 30% increase in 1960)
  - Effect gradually decreases from 1960 to 1975 as environmental concerns rise
- This period represents the "highway era" when public transit was neglected in favor of car-centric development

**Worker Protection Act (1925)**
- **Never more workers on jobs than you have**: whenever a company ends up with fewer workers of a type than it has assigned (after firing them, a war draft, or any other loss), workers of that type picked **at random** leave their jobs until it is put right: vehicles come off their lines (engineers), workers leave construction jobs or the lines they maintain, and lawyers leave the laws they are drafting (a draft left with no lawyer is dropped). This is checked again at every year end
- You **cannot fire workers who are currently on strike**
- From 1925 onward you may fire **at most half** of each worker type you employ **per year** (rounded down; e.g. 1 worker of a type ⇒ 0 may be fired that year)

**Trust Busting (1904)**
- Enables lawsuits against monopolistic practices
- Players can sue each other for monopolizing

**Environmental Protection Act (1970)**
- Establishes the Environmental Protection Agency (EPA)
- Enables EPA lawsuits for environmental damage

(Pandemics and epidemics, such as COVID-19 in 2020, are no longer fixed-year events: see **Rare Disasters**.)

## Government

### Government Chamber
- 50 seats plus 1 tiebreaker leader control taxes and annual laws
- **Wealth tax laws**: the government may raise the **wealth tax** (below) by **0.1 of a percentage point** on every tier for good, for one company or for every company. A raise for one company comes **10%** of years, but **60%** of years from **1845 to 1870** (while it has a company it does not favour), and falls more often on the companies **doing better**: each company still playing is picked with weight 1 + 3 × (its money ÷ the richest company's money), halved if the government favours it, so the richest is about four times as likely as a broke one. A raise for every company comes **3%** of years, **30%** from 1845 to 1870. Cuts are rare: a **3%** chance a year of a cut for one company the government favours (any company when it favours none), and a **2%** chance of a cut for everyone. A company can also **draft a law cutting its wealth tax** by 0.1 point (Law tab; it can name other companies to share it, and their seats help pass it; the anti-transit party votes against it); AI companies draft one whenever their rates are above the base. No tier goes below its base rate (cuts only undo raises) and no slice ever pays more than **15%**. (The wealth tax replaced the poll tax and its laws on 7 December 2026; the one-off 15% property tax increase comes only from lobbying or a drafted law.)
- **Property tax laws** (from **1840**, passed like worker protection laws): each year the government may pass one against one company, as often as a tax audit, falling more often on the companies doing better (picked like wealth tax laws), and the anti-transit party brings one for every company (its seats for, every company's seats against, the usual law committee pass chance). Each raises that company's property tax by **2%** for good, compounding, up to **5 times**
- First election at year 1832; subsequent elections every 6 years
- Seats are hidden (gray) until first election; can be lobbied before then
- Green = favorable to you (lower taxes), red = unfavorable (higher taxes)
- **Seat influence**: Leader (tiebreaker) has most influence (~3 seats). Regular seats have base influence. Newly elected seats start at 40% influence and gain 10% per year until full.
- **Seat lobby**: Decided at the end of the turn (when you advance the year), with the success chance shown when you lobby: the more you pay, the likelier. An **Anti-Transit Party** seat (dark brown) costs the same to win as a seat another company holds; only an **unaffiliated** seat (grey, below) is easier: the same money gives about **twice** the chance. Lobbying for "any seat" goes after an unaffiliated seat first, then an Anti-Transit Party seat. A failed lobby keeps the money spent. Lobbying a seat that is **already favorable to you**, or that your lobbying has already won, **costs nothing** (and nothing happens); the same goes for the leader. A seat won by lobbying does **not** change hands at once: it keeps its holder (and votes for them) until the **next election**, and then goes to the company that won it. At that election every other seat is re-elected as usual, by each company's chances of keeping its seats and of winning new ones. Lobbying the leader works the same way.

### Anti-Transit Party
- The seats that favour no company belong to the **Anti-Transit Party**. Its seats (and the leader, if it holds it) are unfavourable to every company
- It acts as a separate player with its own funds: **\$1,000** at the start, and an income of **\$1,500** a year in 1830 that grows **5%** a year and rises with inflation (about \$3,450 in 1840, \$14,400 in 1860, \$177,000 in 1900; raised by half on 13 December 2026)
- It starts with a real base: at the start, and when a seat changes hands at an election, it is as likely as a company to get it, rising **0.01** a year up to **1.5** times as likely (from 1880). It keeps each of its seats at an election with a **50%** chance
- Each year, at the end of the turn, it spends up to **half** its funds lobbying seats away from the company with the most influence (then the next), with the same chances as a company's seat lobby; seats it wins go to it at the next election, like a company's
- It then spends up to **30%** of its funds suing the richest companies (at most **3** a year) that the government does not protect from lawsuits, but only when that money also covers what losing would cost it (court costs and reparations, 60% of the damages). Each lawyer costs it \$500 (rising with inflation); it brings **1** lawyer, plus one more every **10 years** (at most 10), against the company's free lawyers. It has no real cause (a made-up complaint), so damages and reparations work as for a company suing without an excuse; damages it wins add to its funds
- Its seats (and the leader, if it holds it) always **vote for** bills that raise taxes on transit companies (a permanent property tax increase, a forced tax audit), add a lawsuit excuse against them, protect their workers or raise their property tax, and **vote against** every other bill, tax cuts included
- Each year it brings a **worker protection law for every company**: its seats (and the leader, if it holds it) vote for it and every company's seats against, with the usual law committee pass chance (at least **5%**, so it rarely passes while the party is weak)
- It also **writes laws of its own** and passes them through the government: each year it spends up to **20%** of its funds drafting at most **2** laws, one against the **richest** company and one against the next richest (by wealth), each picked at random from a **tax audit**, a **permanent 5% property tax increase**, a **lawsuit excuse** (the government sues at once, as for any lawsuit excuse law) and a **worker protection law** (only ones that would still do something to that company). A draft costs \$500 per lawyer (rising with inflation; it uses as many lawyers as it brings to a lawsuit) and, like a company's draft, takes a year. Next year it goes to the government: the party's seats (and the leader, if it holds it) vote for it, the target's seats against, and the other companies' seats abstain, with the usual law committee pass chance (more lawyers help, as for a company's draft). The year-end messages and the news say what it drafted and what passed
- The Government tab shows its seats, funds and income

### Election Behavior
- **Wealth**: the National Congress leans away from rich companies. At an election, a seat that changes hands is up to **5 times** less likely to go to a company holding far more than its fair share of all the companies' money (and such a company keeps its favourable seats less often), and up to **50%** more likely to go to a company poorer than its fair share
- **Good behavior** (no strikes, paying workers well, not losing lawsuits): Government is less likely to change in election years. Favorable seats tend to stay favorable.
- **Bad behavior** (strikes, underpaying workers, losing agency lawsuits): Government is more likely to change when favorable to you, and less likely to change when unfavorable. Treating workers poorly and losing lawsuits makes it harder to keep a favorable government.

### Government Tab
- Refreshes automatically at the beginning of every year
- Right-click a seat to lobby it (decided at the end of the turn; a seat won changes hands at the next election)

## Lobbying and Laws

### Lobbying
- Players can spend money to lobby for various outcomes (success chance increases with amount).
- **Lobby cost**: paying the **lobby cost**, **$5,000** in 1830 dollars times inflation (the lobby inflation factor, up to 10x by 2050), for a seat gives a **90%** chance; the lobby dialogs start at that amount. Paying less gives less, in proportion, down to **20%** for next to nothing; paying more raises it further, to at most **95%** at twice the cost. Lobbies for bigger things cost more in proportion to their power (a seat or a dropped case 1x, a one-time grant about 1.2x, a tax break 1.3x, a law or area protection 1.5x, a lawsuit excuse 1.8x, government funding changes 1.7x, a government attack, audit or worker protection 2x, the leader 2.3x, permanent tax changes 2.5x); an Anti-Transit Party or unaffiliated seat costs half. Both the cost and the chance can be changed in **Game Settings** (Game) before a game starts. AI difficulty bonuses (Medium +5 points, Hard +20) are added to the chance.
- **Drop a lawsuit excuse**: Government drops one pending case against you.
- **Tax break**: Half taxes for one year (next year).
- **Tax audit** (lobbied for, drafted as a law, or passed by the government): the target's taxes are **10% higher for 5 years**, from next year. A company already being audited cannot be audited again until it ends. Each lawyer the company employs makes it **0.5%** milder (never below 5%). The government orders one against a company it does not favour with **40%** a year until 1850, rising to **70%** a year from 1870 to 1990 (mid-game audits are likelier), then back down to 40% by 2010
- **Worker protection law** (lobbied for, drafted as a law, or passed by the government against a company it does not favour, as often as a tax audit): the target's workers accept **5%** more pay at least (see Workers). The anti-transit party also brings one for every company each year (see Anti-Transit Party)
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
- Damages are each cause's base damages (\$2,000 for noise to \$8,000 for an accident) times **1.5** (raised by half on 13 December 2026), rising with inflation; a lawsuit with no real cause claims the average. The loser pays the damages (or, when the plaintiff loses, half of them as reparations) and **both sides pay court costs of 10% of the damages**. More lawyers improve your chance of winning.
- **Agency lawsuits**: NIMBYs (after 1890) and EPA (after 1970) can bring cases; lobbying can delay these checks for multiple years. An agency brings **2-6** lawyers (the government's suits too) against the company's free lawyers; if it has more, the company pays **\$2,000** (1830 money, rising with inflation) plus **2%** of its wealth (cash less loans owed), never more than its cash (raised on 20 December 2026 from \$10 a year since 1830, 1-5 lawyers)
- **The Neighborhood Association** (from **1835**) is an agency that sues the company that is **winning**, whatever excuses it has: each year, with a **40%** chance, it sues the company with the most wealth (cash less loans owed) when at least two companies are playing and it has at least **1.25 times** the wealth of the next richest. Its 2-6 lawyers face the company's free lawyers, as in other agency lawsuits; if it has more, the company pays **5%** of its wealth (at least \$500 in 1830 money, never more than its cash). Lawsuit protection (laws and lobbying) keeps it away as well
- **Noise Pollution and Environmental Damage need a real cause**: they are never handed out at random (yearly, by lobbying or by a law); only a company whose lines give cause can get them. From **1900**, **steam engines** (coal or wood) running at **street level or elevated** through the map's most crowded areas (its busiest tenth of populated places, for at least a quarter mile of the line) give cause for **Noise Pollution**; coal or wood smoke through them (underground too, and from **1970** also oil, i.e. diesel) gives cause for **Environmental Damage**. Electric trains, horses and lines through thinly peopled country give none. Each year a company with cause has a **50%** chance of a complaint for each such cause (one held at a time), which the NIMBYs (and the EPA, for environmental damage, after 1970) can take to court. A company suing another over noise or environmental damage has a real case (as with an excuse) only when the other company gives cause; otherwise it counts as a made-up complaint, and AI companies sue over real causes when they find them
- **Lawsuit excuse laws**: when a law (or a lobby) that gives target companies a lawsuit excuse passes, the **government sues them at once** over it, fought like an agency lawsuit (its lawyers against the target's free lawyers); the excuse is used up whichever side wins

## Financial Management

### Income Sources
- Line profits (fare revenue, ridership-based year-end model)
- Selling trainsets (**half** of their current inflated marketplace-style price)
- **Historical Society**: **5×** the trainset’s or spare locomotive’s **catalog base price** (sum of component **base prices**, the same basis as new equipment before inflation) for rolling stock whose locomotive is **100+ years** old

### Expenses
- Line construction costs: lines and extensions cost **1.575x** their base construction cost, then **3x** for train lines and **a quarter** for bus and ferry lines. The **construction cost** game setting multiplies all of it: **1.00** is the normal price and the default (what a setting of 4.0 was before)
- Station construction costs
- Line upgrades (overhead wire, third rail)
- Trainset purchases: new vehicles cost **1.125x** their catalog price (resale and Historical Society prices follow)
- Worker salaries
- A line still being built pays upkeep only for the **segments already finished**
- Maintenance costs (trainsets and lines): line upkeep is **9.75x** the line's base maintenance (halved later on 20 December 2026, from 19.5x) and vehicle upkeep **13.93x** the vehicles' own maintenance cost (all recurring costs, including fuel, crew and upkeep per train-hour and bus stop and ferry terminal upkeep, raised 40% and then 20% on 13 December 2026, then x1.5 on 16 December 2026, x1.3, with worker pay, on 18 December 2026 and x1.2 and then x1.5, with worker pay, on 20 December 2026). Each **station** of a railroad line costs **\$360** a year to maintain (1830 dollars, rising with inflation; bus stop and ferry terminal upkeep was raised 50% the same day, 20 December 2026). Heavier trains wear the track a little more: a railroad line also pays **\$0.054** a year (1830 dollars, rising with inflation) per ton of its trains' average weight per grid unit of route. A car weighs 5 tons plus 0.3 tons a seat, a locomotive 5 tons plus 6 tons for each car it can pull (a horsecar 2 tons plus its seats), so a 4-2-0 with three coaches (about 98 tons) on a 5-unit line adds about \$27 a year. Track off the streets costs **50%** more to maintain (a line entirely off the streets pays 1.5x; short connectors are exempt)
- **Train operating costs are fuel, crew and upkeep, by the train-hour**: every vehicle running on a line pays its fuel's price, plus flat rates for its crew and for the wear running puts on the vehicle and the track or road, for every hour the line's timetable keeps it running. Each **car** attached to a trainset adds **5%** to its price per train-hour (a locomotive with 4 cars costs 20% more to run). In each period (peak, off-peak, night) the trains in use are trains per hour x the round-trip time (both ways, station stops and the 4-minute terminal turnaround), at most the vehicles assigned; train-hours = those trains x the period's hours of the year (peak 40%, off-peak 40%, night 20% of 8,760). The line's vehicles share the running equally. Prices per train-hour in 1830: coal **\$0.111**, wood **\$0.058**, oil **\$0.178**, electricity **\$0.042**, gasoline **\$0.375**, horse feed **\$0.083**. They change over history (coal and wood cheaper before 1850, electricity cheap but never free before 1880, gasoline dear before 1900, oil dear after 1970) and rise with inflation much faster than other costs: evenly up to **x40** by 2050 (about x4.5 by 1850 and x13 by 1900), so fuel starts at half its old price, is back near it by 1900 and ends at the same price. The flat rates, paid by every vehicle whatever it burns, are in 1830 **\$0.222** for the crew, **\$0.122** for vehicle upkeep and **\$0.122** for track upkeep per train-hour, rising evenly up to x20 by 2050 (about x2.7 by 1850 and x7 by 1900). (All these prices are cut to a third of what they first were, doubled, then cut 15%; fuel then halved; all raised 5%, then cut 20%; the two upkeep rates then raised 10%; all cut 10% on 12 December 2026 with line and vehicle maintenance; all raised 10% on 13 December 2026 with line maintenance, then 40% and 20% that day, x1.5 on 16 December 2026, x1.3 on 18 December 2026, x1.2 and then x1.5 on 20 December 2026, and cut to four fifths later that day.) So a coal train kept running around the clock costs about \$5,100 a year in 1830 (more with cars attached); running fewer trains at night or off-peak saves money. Vehicles waiting unassigned, or assigned but not needed by the timetable, cost nothing to run. The yearly maintenance of track and vehicles and the engineers' wages are paid as well. (This replaces the old flat fuel charge per vehicle and the small separate schedule cost.)

### Grants and taxes
- Government grants (transit subsidies, relief grants and government funding) are **50% larger** than before
- **No government grants for cash-flow-positive companies**: a company whose year makes money before any grant gets no grant that year, and relief grants and government funding go only to companies that lost money the year before
- The property tax rises with inflation **plus 0.5% a year** on top
- **All taxes are tiered.** The **wealth tax** (it replaced the poll tax) is charged each year on the company's **wealth**: its cash less what it still owes on loans (nothing when it owes more than it has). Each slice of wealth pays its own base rate: in 1830 dollars, the first **\$100,000** pays **2%**, **\$100,000-\$500,000** **3%**, **\$500,000-\$2,000,000** **4%**, **\$2,000,000-\$5,000,000** **6%**, **\$5,000,000-\$10,000,000** **8%** and everything over **\$10,000,000** **10%**; the tier edges rise with inflation. Each wealth tax law (above) adds 0.1 of a percentage point to **every** tier, but no slice ever pays more than **15%**; cuts only undo raises, so no tier goes below its base rate. Tax breaks and audits apply to it as to the income tax; the property tax multiplier and the government's stance do not. The **property tax** is **3.375 times** its base rates: \$338 a line and \$68 a trainset (rising with inflation), tiered by size: lines 1-5 pay that, lines 6-15 1.5 times it and every line from the 16th twice it; trainsets 1-20 pay the base, 21-60 1.5 times it and from the 61st twice it. Income tax is a share of the year's line profit (nothing in a year with no profit), at the company's **full rate** (from **1850**; see below): **25%** for a company the National Congress fully favours, **40%** for one it fully opposes, in proportion between (by the seats' influence for and against it). Income tax is **tiered**: each slice of the year's profit pays its own share of that rate. In 1830 dollars, the first **\$1,000** is untaxed, **\$1,000-\$2,500** pays a tenth of the rate, **\$2,500-\$5,000** a quarter of it, **\$5,000-\$25,000** half the rate, **\$25,000-\$100,000** the rate, **\$100,000-\$500,000** 1.5 times the rate and everything over **\$500,000** twice the rate, but no slice more than **50%**. The tier edges rise with inflation (like the property tax, without its extra yearly growth), so each tier stands for the same real income every year. They also move with the National Congress's stance toward the company: **twice as wide** for a company it fully favours (its profit reaches the higher tiers later), **half as wide** for one it fully opposes, in proportion between (unchanged when the influence for and against is even). (A fully opposed company at 40% pays 0%, 4%, 10%, 20%, 40%, 50% and 50% on its slices.) Before 1850 every tier pays only part of its rate: **25%** of it in 1830, rising evenly to the whole rate in 1850 (about 62% in 1840). The **property tax** is eased in the same way: 25% of it in 1830, rising evenly to the whole tax in 1850. The government's other tax multipliers and tax bills do not apply to income tax. All before the National Congress's tax multipliers, laws and lobbying. **Where the lines run** changes the property tax too: half of it is the same everywhere and half follows the people who live along the company's lines **now**, by the square root of their number (the average over its lines). At 2,000 people a map cell it is the normal tax, in empty country half of it, at 20,000 about twice it: a line whose surroundings grow pays more each year. The property tax multiplier and the income tax's full rates can be changed in **Game Settings** (Economy & events)
- Rider counts are shown as simulated, with no extra scaling

### AI construction
- AI lines are named in the style of the company's specialty: in-city rail by letter ("A Line") or number ("1 Line"), light rail by colour ("Green Line"), buses by number ("Bus 12"; express buses "X12"; horse cars on rails before buses "Route 12"); commuter rail and ferries are named after the places they serve. **No two AI companies ever use the same naming scheme**: when a company's usual one is taken it uses another (Roman numerals, trees, birds, stars, Greek letters, inventors and so on)
- AI companies work toward **permanent tax cuts**: their idle lawyers draft the permanent property tax reduction (their idle lawyers on it, for better odds; a company with 3 or more keeps a third free for lawsuits) and submit it when ready, and they lobby for it more often, until they have it
- Every AI company keeps a few **lawyers** to fight lawsuits once it makes money, whatever its focus: **1** from its 5th year, **2** from its 20th (lobbying-focused companies keep up to 3)
- **The more an AI company earns, the more it spends on lawfare** (lawyers, law drafts, lawsuits and lobbies): a year's budget of **25%** of last year's profit at a small profit, rising to **60%** at **\$100,000** (1830 money, inflated) or more. About 40% of it goes to lawyers' pay (up to **12** lawyers), the rest to up to **3** lawsuits (only against a company with fewer free lawyers) and **4** lobbies a turn. From half that profit up it also has laws drafted against a rival. It always keeps **\$10,000** (1830 money, inflated) in hand
- An AI company that is **losing money** spends nothing on lawfare. It skips lobbying and marketplace shopping (except vehicles its lines need) so its cash goes into building lines, and lets go of idle workers: lawyers not drafting laws, and engineers without a train
- AI companies stop searching once they have found enough: after **2** good new lines or extensions in a turn (plus the extra lines spare cash allows, below), after **2** line searches in a row find nothing, and each line's extension search is tried once a turn when it finds nothing (targets already turned down are not looked at again). They no longer search until their thinking time runs out
- **Light rail companies** build **short lines in the densest parts of the city** (between the most populous 10% of places, at most about **1.75 miles**, also with idle cash and extensions) with a stop about every **quarter mile** from the start. They judge a new line by what a street car costs to run and carries, not a steam train. They buy **street cars** for them: horsecars, then trolleys and streetcars, then LRVs, the best on sale that they can afford (another train only when none is to be had). A line from before the trolley gets its **overhead wire** once the company can easily pay for it
- **New AI companies expand quickly, but carefully**: in their first **6** years they may have up to **2** lines on the way at once, judged by the riders and fares expected **10** years on. They keep back **\$12,000** plus money for each line that does not earn yet (**\$22,000** for a rail line, **\$9,000** for a coach line, or **3** years of what the line lost last year if that is less). A new line must also leave the company **4** years of its losses, counting what the new line should lose at first (**2** years for a line that should earn within **3** years). A new line whose fares already pay **40%** of its costs gets **5** years to build up before it is cut back or sold
- AI companies judge a new line by what one vehicle on it would earn. A company that made money last year and can pay for them also looks at it with **3** and **6** vehicles, counting their engineers (trains only), running, upkeep and price, as frequent service brings many more riders. No more riders are counted in the peak than the vehicles have seats for
- An AI company with idle cash and no places left for its own kinds of line takes up another kind (before 1850 express and local coaches first, then commuter rail and in-city rail)
- AI companies with spare cash keep building: one extra line (or extension) a turn for every **\$15,000** above **\$30,000** (both rising with inflation), up to **10** a turn, with extra thinking time so large maps do not cut the search short
- An AI company with much idle cash (enough for **4** more lines) that builds **commuter rail** looks for a commuter line first, with thinking time of its own. After its first years, one whose cash would cover **20** years of last year's loss invests as if it had made money: it is usually the wealth tax on that idle cash that costs it
- New line ends and extension targets are drawn at random from **every population point that qualifies** (for extensions: those ahead of the line end and within reach)

### Long-distance fares
- Riders on longer lines accept higher fares: up to **3x the year's fare cap** on a line of **20 miles or more**, rising evenly from 1x on lines of 3 miles or less. Fare income uses the lower of your fare and this limit
- AI companies know this. Every turn an AI sets **every** line's fare to the most its riders accept (with the line's distance and quality), or lower when the riders it would win back are worth more

### Bus and ferry upkeep
- **Bus lines** pay no line upkeep: buses use public streets. Only **off-street stretches** are charged, at the same rate as railroad track. Bus stops cost little to maintain (**\$88.43** a stop a year, rising with inflation)
- **Ferry lines** pay no line upkeep, but boats are expensive to maintain (ferry maintenance costs are three times what they were) and each terminal costs **\$3,537** a year (rising with inflation)

### Marketplace railcars
- Railcars restock faster than other vehicles: the marketplace keeps **twice** the usual stock of loose railcars and refills twice as much of any early-game shortage each year
- Every locomotive model on sale also gets **2** more copies each year while it has fewer than **12** in stock, and the marketplace refills shortages faster than before (raised 20 December 2026)
- The **John Stephenson Horsecar** and the **2-2-2 Wood** locomotive come on sale with **8** copies (in 1830 and 1835); a ruleset can give any locomotive a starting stock with `marketplace_start_stock` in vehicles.json

### Frequency
- Riders care how often trains come **in the time period they travel**, because they have to **wait** for them. A rider arrives at a random moment, so the wait for a line that comes every H minutes is anywhere from **1 minute to H**: 1–60 minutes for a train once an hour, 1–30 for twice an hour, 1–120 for one every two hours. The wait is added to the trip time when riders choose between walking, a taxi and the lines (the game averages the choice over the possible waits), so a long wait sends riders to walk, take a taxi or use another line. A transfer adds the second line's average wait. Waiting feels longer than riding: each minute spent waiting counts as **2 minutes** of riding when riders choose, so a line that comes rarely loses even more riders. A line that does not run in a period cannot be taken then. Each period (peak, off-peak, night) uses the trains/hour the line really runs then (within what its fleet allows)
- AI companies count these extra riders when deciding whether another train on a line pays

### Capacity
- **Capacity**: in every period (peak, off-peak and night) a line carries at most its trips in that period x seats per trip, one seat per rider, however many people want to ride. A timetable's trains per hour count one direction; each of those trips is one vehicle running both ways, so it offers that vehicle's seats twice (the average vehicle's, when a line's vehicles differ). More vehicles let a line run more often; they do not add seats to each trip. For example a line whose trains have 60 seats and run 5 times a day (each way) carries at most 600 riders a day (219,000 a year) and earns at most that many riders x the fare. Seats count hour by hour (an hour's seats are its period's trains per hour x seats per trip, both ways): riders a full line turns away in any hour try another route
- **Crowding**: while the riders who want a line in an hour fill at most **60%** of its seats, they all ride. Above that, crowding puts riders off: the share who still ride falls steadily with how full the line gets, to **40%** of them on a line that would be full. Riders and crowding settle together, so a busy line earns less than in step with the riders who want it, and adding trains brings back riders the crowd put off (for example, riders who would fill the seats exactly settle at about 76% full). Riders crowding puts off walk or take a taxi; the year-end report lists the crowded lines
- Riders who do not fit try another route; if none has room they walk or drive
- AI companies always run vehicles on every finished line: at the end of each turn a line with none gets the company's spare vehicle of the right kind, else one moved from its best-served line (which keeps at least one), else one bought with any of its money, and at least a minimal timetable. When it cannot pay its engineers it takes trains off its best-served lines first, so every line keeps its last train while it can
- AI companies cutting back a timetable that loses money never go below **1** train an hour at the peak (or the line's full service, if less): riders do not wait hours for a train. At the end of each turn an AI lets go of construction workers it has no line work for, keeping as many as its queued line, extension and repair jobs use (at least one each); wages are paid for every worker still rented at the year end, and hiring again later costs nothing extra. An AI hires enough builders to finish a line in about **a year and a half**, and begins no new line while one is unfinished if it lost money last year
- AI companies hire **maintenance workers** at the end of each turn, one at a time for the line where the next one earns most, as long as the extra fares repay the hiring price within **3** years and about \$5,000 (1830 dollars) stays in hand
- AI companies also add service where it pays: a line which already runs as often as its vehicles allow gets up to **2** more vehicles a turn (keeping a year of the company's costs, at least \$5,000, in hand) until it can run **8** trains an hour at the peak, but only when the extra riders' fares would beat what the vehicles cost (below). A line that pays well on average does not get more vehicles unless they add profit. More service brings more riders, not only room for the riders a line already has
- Riders wait for a line only if it comes often: a line run rarely loses riders to walking. So an AI also gives any line running fewer than **8** trains an hour at the peak more service when the ridership model expects the extra riders' fares to beat the extra running costs, the new vehicles' upkeep and a fifth of their price a year (by **20%**): first running its own vehicles as often as they can go, then **2** more vehicles. Only lines that carried riders the year before and are running at the time qualify (not while a line's timetable is empty, for example while its vehicles change), and only while a year of the company's costs stays in hand after buying. That peak service is not cut back for **2** years, so riders have time to come; the off-peak and night timetables are not raised with it
- AI companies whose lines turned riders away, or whose crowding put off would-be riders numbering at least **10%** of a line's riders, work hard to add capacity the next year: they add railcars to every train up to its maximum (not to multiple units, whose size is fixed; an AI buys a multiple unit as large as half its money allows), put more vehicles on the line, and run as many trains/hour at the peak as the fleet allows

### Loans
- Each new loan is priced **once, when you take it**, from how likely the game predicts you are to repay it: the **very low** base rate (**0.6%** by default) for a borrower sure to repay, up to **10% more** for a very risky one, plus a little for terms over 20 years, and then the whole rate is **halved** (so 0.3% to about 6%). You choose a term of **20 to 40 years**. Every company can borrow at least **\$40,000** (rising with inflation), or more: up to **8 years** of its yearly profit plus half its vehicles' value and its lines, less what it already owes. The rate then stays fixed for the life of the loan. This applies to people and AI companies alike

### Boats on the marketplace
- Boats restock on their own each year: every boat model on sale gets **3** more copies, up to **4** in stock

### Giving money
- While AI companies take their turns, the **Finance** tab shows forecasts with the riders expected as the year began; they are updated once every AI has finished
- The New York maps show the names of boroughs, towns and neighborhoods (more of them as you zoom in); the map key can hide them
- In the **Finance** tab you can give any amount of your money to another company still in the game (it cannot be undone)

### Help for struggling companies
- Each year the government gives its grant to the companies it favours, and to each other company that did not make money last year with a chance that goes up in **tiers** with its loss compared with its year's costs: **25%** when it broke even, **40%** for a loss under 10% of its costs, **55%** for 10–25%, **70%** for 25–50%, and **85%** for a loss of half its costs or more (people and AIs alike)
- Lenders rate **Medium, Hard and Challenge** AI companies that lost money last year 20–40% more likely to repay, so they are offered **lower interest** (the bigger the loss compared with costs, the bigger the help)
- An AI company adds seats to a line that turns riders away only while those riders' fares would pay more than another vehicle costs a year (its share of running the line and its upkeep), and runs a line more often only when the extra trains would bring in more in fares than they cost to run: more service only when it adds profit
- AI companies borrow **only when they need to** (loans cost money), or for a line they are sure of (below): when their cash would not cover their losses for two years, or when they are almost broke. In the game's **first 10 years** one losing money covers **four** years of losses instead, accepts riskier loans, takes the longest term and repays nothing early
- An AI company whose cash would not last **two years** at its current losses borrows enough to cover two years, accepting riskier loans than usual
- An AI company that is **almost broke** (under about \$5,000, rising with inflation) borrows back to a safe cash level, and a **Medium or Hard** one whose money falls to zero at the year end takes any loan lenders will give it before bankruptcy is decided
- AI companies **learn from the lines that run**: each year they compare what lines of a kind (every company's) really earned with what their own estimate would have said, and correct their estimates of new lines by it (cautiously: 0.7x to 2x)
- **Loans to build a line**: an AI company that started no line in its turn, has none on the way and has no idle cash (or, in its first years, has started none for **2** years, whatever its cash) looks for one it can build with borrowed money. It borrows (for **40** years, as much as it needs) only when it is **sure** the line will pay: its expected profit **3** years on, after costs and tax, must be at least **2** times the yearly payment and earn the price back within **10** years, and lenders must rate repayment at least **40%** likely. When its own cash is enough no loan is needed, and a line expected to make a profit will do. The loan also covers the stations, the vehicles that profit counts on (up to **6**) and **2** years of the company's losses and payments. A company **stagnating** in its first **10** years (no new line for **2** years) is bolder: **1.25** times the payment and **15%** are enough. A line planned to pay with several vehicles opens with that many. If the line cannot be built after all, the loan is paid back at once; after a search that finds nothing it waits **2** years
- When lenders refuse the whole amount an AI company wants, it asks for less (70% at a time, down to the smallest loan) rather than borrowing nothing
- At the end of each turn, after its spending, an AI company checks the coming year end: if its money less its expected losses and loan payments would fall under about \$5,000 (rising with inflation), it borrows the difference now; if it would otherwise go bankrupt, it takes any loan lenders allow that keeps it above zero (the same loans a person can take during the year)

- AI companies **gang up on the leader**: the company holding more than its fair share of all the money is the target of AI lawsuits and attack lobbying far more often (up to 4×), and rival AIs sue and attack more often the further it pulls ahead. The leader itself, when an AI, aims its lawsuits and attack lobbying at **second place**

- **Rescue takeovers** (Medium, Hard and Challenge AIs only): an AI company that has run out of money and cannot get a loan offers itself to the company that becomes last place without it (the poorest AI company still playing), which takes over its lines, trains and workers if they would add to its yearly profit (their line profits less line and vehicle maintenance and wages). Otherwise it goes bankrupt

### Bankruptcy
- If money drops to $0 or below, player is eliminated
- **Last company standing wins**: when every other company has gone bankrupt, the one left wins and the game ends (no new companies join after that)
- All lines and trainsets are removed
- Player cannot continue playing

## Additional systems (not covered above)

These exist in the game and settings but are not spelled out in the core sections:

- **Bus lines** and **road-snapped** routing on supported OSM presets
- **Starting vehicles**: before the game starts each company picks its **2** starting vehicles from the vehicles on sale in the first year (repeats allowed): a train (a locomotive with a coach when it pulls cars), a **horse-drawn streetcar** (the John Stephenson Horsecar, on sale from 1830: it runs on rail lines and pulls no cars), a bus (horse-drawn omnibuses and carriages are buses and run on bus lines from the start of the game) or a ferry boat. A human player is asked in a window when the game opens (cancelling keeps the default: two steam trains with a coach each). AI companies pick to suit their line specialties, with the same move: a locomotive and coach for commuter and in-city rail, the roomiest bus for bus lines, a horsecar for light rail (a steam train when no horsecar is on sale yet), a boat for ferries (one of each with two specialties). A company that joins during the game picks in the year it joins. The pick is made once, before the company builds anything
- **Train maintenance** (each company's own event, not a government one): at each year end every train running on a line may need the workshop; it then runs on no line for the coming year. If the company has a **spare trainset** (on no line, not in the workshop, and able to run on that line), the one **most like it** (the same model first, then the same kind and fuel, then the nearest capacity, speed and number of cars) takes its place on the line at once, and the broken train comes back from the workshop as a spare. Otherwise it stays assigned to its line, cannot be moved meanwhile, and goes back on at the next year end with the line's timetable; that line's schedule shows as **temporarily limited due to equipment maintenance** for the year. The Rolling Stock tab lists a train in the workshop as **temporarily unassigned** and in its **Workshop** section. Trains go to the workshop, and come back, **after** the year end's fares are counted: a train earns for the year it ran, and nothing for the year it spent in the workshop. There is no chance in a train's first **4** years; in its fifth year the chance is **2%**, rising by **1** point a year after that, up to **30%**
- **Old trains wear out**: from **40** years old a train's wear rises evenly, reaching full wear at **100** years (and still rising after). A worn train needs the workshop more often (up to **60** points more, so a 100-year-old train is in the workshop **90%** of years); each workshop trip of a worn train costs a **repair bill** (wear² × a year's fares per train on its line, plus wear × $1,000 in 1830 dollars, inflated); and each year the **Rail Safety Board** sues over it with a chance equal to its wear (certain from 100 years), for damages of wear² × twice those fares plus wear × $3,000 (inflated). Repairs and damages are charged after the year end's fares are counted. A train pays its way until about 70 years old; at 100 it loses about three times what it takes in fares, so replace old trains. AI companies replace trains from 70 years old (a younger spare or a new train goes on the line first) and sell one older than 88 even without a replacement.
- AI players are **Hard** by default (Easy, Medium or Challenge can be chosen for each AI, or for all at once, when setting up a game). **Easy AIs play by exactly the same base rules as people**: the same prices (a line or extension costs an AI exactly what it would cost a person), lobbying odds and lenders, and no rescue from bankruptcy. Everything an AI does is an action a person can take too: the same street and water rules, a half refund when it cancels a queued build, timetables set the same way, buses and ferries put on lines with the same **Assign Bus / Ferry to Line** action (Rolling Stock tab), and a finished line goes into service only once its owner gives it vehicles and a timetable on its next turn. **Medium** AIs lobby a little better (+5 points), pay **90%** of their yearly expenses (vehicle upkeep, running costs, line upkeep, worker pay and taxes), and lenders go easier on them when they lose money; at the year end a broke one takes a rescue loan or is taken over by another AI rather than going bankrupt. **Hard** AIs get all that, pay **75%** for building and vehicles and **80%** of their yearly expenses, and lobby much better (+20 points). **Challenge** AIs get hard's bonuses, larger: they pay **65%** for building and vehicles and **70%** of their yearly expenses, and lobby better still (+30 points); and their favourable seats in the National Congress count **50% more** when the government decides whom it favours (its yearly laws, taxes and grants, and votes on laws). AI companies must also follow extra limits on where and how they build (street routes, no doubling back, station spacing, specialties)
- A game may have **no human players** at all (set the number of human players to 0): a local all-AI game plays itself and you can watch. A networked game needs at least one human seat
- An AI company changes each line's schedule **at most once a turn**, at the very end of its turn (its other decisions during the turn only plan the schedule)
- AI timetables: full service (commuter rail and express buses thinner off-peak and at night), but in any period where last year's riders paid less in fares than running the trains cost (fuel, crew and upkeep), the AI cuts the trains to what pays (never below what its riders need with seats at most 60% full, so they are not crowded, nor below the smallest service); where the period pays, service may grow again, at most doubling a year, when the extra trains would bring in more in fares than they cost to run (otherwise the timetable stays as it is). A new line starts with peak service, and off-peak or night trains only as far as the riders expected then would pay for them
- AI companies rescue a losing line before selling anything off it: when a line's fares last year did not cover a year of its costs (running its timetable plus the upkeep of its track or stops and its vehicles), the AI stops off-peak and night service where those riders paid less than running it cost (the peak keeps running; the cut service is tried again after **5** years), and sells vehicles its timetable no longer keeps busy (always keeping one). Only a line still losing money after **2** years of this is sold for scrap (half its building cost back), at most one a turn and never the company's last line. An AI company opens no new line while one of its finished lines runs no vehicles: it first puts vehicles on it (a spare one, one moved from another line, or one bought). An AI company buys a train only when it will pay: a rail line of its has no train (and no spare one fits), or the extra fares repay the price within **8** years; never while it has a spare train of its own (one running on no line once every rail line has its first). A train it owns that runs on no line and has had no profitable use for a year is sold: no line of its lacks a train or is being built for one, and none would make more money with one more, counting its other spares (a single line short of one train keeps one spare, not every spare). A train that has run on no line for **3** years in a row is sold whatever it might earn (it has shown it cannot be used, for example for want of an engineer). When a company short of money must sell vehicles off its lines, it takes them from lines being rescued first, never a line's last vehicle
- **Mergers** between players (optional rules) (the acquirer takes over the target's lines, trains, buses, boats, workers, cash and queued construction); a desperate company (under \$500 and no line that pays) may ask, in its own turn, to be taken over by the strongest AI company, which turns most such offers down (the AI merger reject chance; AI companies ask whenever they are desperate). The game merges no company on its own, apart from the medium, hard and challenge AIs' rescue at the year end and **random AI** companies joining mid-campaign (interval and difficulty configurable); a company that joins starts with the **average money of the companies still playing**. An AI company that joins **plays to win**: at the end of each turn every vehicle it owns that runs on no line is put on one of its lines that can take it (engineers are rented for the trains as usual), and while it has idle cash it keeps searching for new lines after more misses (four in a row instead of two, with twice the extra search time)
- **Map presets** (e.g. standard grid, NYC, NY Metro, and the **historical streets** versions of both, where each street, highway, bridge and park appears in the year it opened and only streets that exist can be built on): discovery-based loading—add new preset modules without editing core files
- **OSM** water/terrain for display and **ferry** validation (**60 m** near-water rule)
- **Host / game settings**: worker replenishment, natural disaster frequency, marketplace years visible, **construction cost** and **line build speed multipliers** (both **1.00** by default), **marketplace bulk discount**, **inflation rate** (scales lawsuit/lobby/etc. inflation caps), **loan interest rate**, **war** probabilities and wartime hire multiplier, **AI** options, optional **`game_seed`** for reproducible AI
- **News log** filler articles (economy/oddities pools) and war/draft headlines
- **Preset-specific timeline events** (e.g. NYC history) in addition to the global events in this document
- **Edit mode** (remove population points) and session-scoped deleted-point memory in networked play
- **Networked play**: the server plays the AI companies **as each year begins**, while the people play (as in a game on one computer); each AI's moves reach every player as it makes them (the map, the AI Watch tab and a message when an AI has finished its turn), and End Year waits for any AI still playing. If you leave or lose your connection, reconnecting to the same server from the same computer puts you back in charge of your own company (the game keeps your seat while you are away, and the year can end without you)
- In a networked lobby each window says which player it is and which company it will play (**You are Player N: you will play ...**): players take the human seats in the order they connected, as the lobby's player list shows. During the game the server decides whether a route follows the streets, so every player's routes are judged the same way whatever computer they play on
- **Server commands** (networked games): the player who started the game can type these in the chat: **/help** (the list), **/players** (each company, its money and lines, and who is connected), **/save**, **/load [save name]** (no name lists the saves; the server also saves the game after every year end as `server_autosave_<game>_<year>`, and notes it in its log), **/endyear** (end the year now without waiting for everyone), **/kick [player]** (disconnect a player; their company stays theirs to rejoin), **/changenumais [num]** (add AI companies, each with the average money of those playing, or retire the newest ones, whose lines go to the marketplace, until that many AIs play), **/addhuman [name]** (add a company, with the average money of those playing, for a new player to join from the lobby) and **/chat [player] [message]** or **/chat [message]**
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
