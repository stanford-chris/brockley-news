# Brockley Beat

A Bluesky bot posting local news for Brockley, London SE4, as [@brockleybeat.bsky.social](https://bsky.app/profile/brockleybeat.bsky.social). It is a public service: it links to the outlets' own stories and is not affiliated with any of them.

**Status (10 December 2026):** live since 29 November 2026. The job runs hourly and posts by itself. News and food premises posts were reviewed by hand in its first week (see [First-week review](#first-week-review)).

## What it posts

| Kind | When | What |
| --- | --- | --- |
| News | Hourly, as stories appear | One sentence written by Claude from the outlet's headline and summary, above the outlet's link card |
| New food places | Hourly, as they appear | A premises new to the Food Standards Agency register in SE4, with a drawn street-plate card |
| First hygiene rating | When it appears | A follow-up for a place announced while awaiting inspection |
| Weather | Daily, 5:30 a.m. London | The day's forecast as a text post with emoji lines, no card |
| Home sales | Monthly, from 9:00 London on the 1st | A drawn card of SE4 sales over three months against a year earlier |
| Planning digest | Weekly, from 9:00 London on Mondays | SE4 planning applications new or decided since the last digest, as a thread: the first post and replies, each street linked to its application |
| Windrush line | The day before a planned closure, when a disruption starts, and when delays clear | TfL's status text for the Overground line through Brockley |
| Bus disruptions | When one near Brockley appears | TfL's notice for routes 122, 171, 172, 343, 484, N171 and N343, when it names the area or a road they use nearby |
| Southern trains | When a disruption on Brockley's route appears | National Rail's one-line summary of a Southern disruption naming a station between London Bridge and West Croydon |
| Thames Water spills | When an overflow starts or stops discharging (off until registered) | Storm overflows on the Ravensbourne and the Quaggy |
| Road works | When they appear | TfL main-road works within 1.5 km of Brockley station with closures or more than minimal impact |
| Ward police | New events and priorities as listed; crime monthly from 9:00 London | For Brockley, Crofton Park, Ladywell and Telegraph Hill wards: police events such as ward panel meetings, each neighbourhood's priorities, and a monthly count of recorded crime against a year earlier |
| Library reposts | As they appear | Plain reposts of Calico Libraries posts that name Crofton Park Library |
| Transpontine reposts | As they appear | Plain reposts of Transpontine's posts that name the Brockley area |
| Southeastern reposts | As they appear | Plain reposts of Southeastern's posts that name Ladywell, St Johns, New Cross or Lewisham |
| Friends of Honor Oak reposts | As they appear | Plain reposts of every Friends of Honor Oak post |
| Geograph photo | Weekly, from 10:00 London on Wednesdays | A photograph of the area from Geograph, recent and old in turn, credited |
| FixMyStreet count | Weekly, from 10:00 London on Saturdays | How many problems were reported in the four SE4 wards, by kind and ward |
| iNaturalist sighting | Weekly, from 10:00 London on Sundays | One wildlife or plant observation from within 1.5 km of Brockley station, with its photo |
| Animal rescues | Checked daily from 10:00 London; about one a month | London Fire Brigade animal rescues in Brockley, Crofton Park, Ladywell and Telegraph Hill wards, with ward, date and the crew's description |
| Air pollution | When it rises to Moderate or worse, and when it is back to Low | London Air's hourly index at its Honor Oak Park site |
| Flood warnings | When raised, changed or lifted | Environment Agency alerts and warnings for the areas around Brockley |
| Weather warnings | When issued or changed in colour | Met Office yellow, amber and red warnings whose area covers Brockley |

Posts go out between 7:00 and 22:59 London time, at most three a run. Flood and weather warnings, TfL posts (trains, buses, road works), Southern disruptions, Thames Water spills and air pollution alerts are the exception: they go out at once, at any hour. The daily weather is the other exception: it goes out at 5:30 a.m. London. The job runs at 13:30 and 14:30 Seoul as well as hourly at :07, so one of the two lands on 5:30 London in winter and in British summer time.

### News

Stories come only from these outlets' own RSS feeds, never from Google News:

The Lewisham Letter, Ladywell Live, Eastlondonlines (Lewisham section), My London (Lewisham and Brockley tags), Southwark News, Greenwich Wire, BBC News London, The Standard, Salamander News, SE Londoner, From the Murky Depths (Lewisham section) and Brockley Max (the festival's own news).

A story qualifies in one of two ways:

- **It names the Brockley area:** Brockley, Crofton Park, Hilly Fields, Honor Oak, Ladywell, Telegraph Hill or SE4, or one of the area's ward councillors.
- **It is a Lewisham story that affects Brockley:** council decisions, borough services, health, transport, schools and Lewisham town centre. A Sonnet check decides this, once per story (`BOROUGH_SYSTEM`, `borough_probe.py`). Crime, events and sites elsewhere in the borough are left out.

Stories older than 48 hours are never posted.

Each news post:

- carries a sentence by Claude telling the reader something the headline does not, marked "A.I. summary";
- uses only that story's own text, and a line with a number, weekday or month missing from that text is dropped (`untraced_facts`). Any line that fails falls back to a "Place · Outlet" label;
- has obvious typos in local names, months and days fixed, straight quotes curled and amounts spelled out (£64.5 million, not £64.5m);
- tags the outlet's own Bluesky account where one is confirmed (`OUTLET_ACCOUNTS`: Salamander News and Greenwich Wire);
- is skipped if another outlet's version of the same story was posted in the last two weeks.

### Food premises

New SE4 premises come from the FSA register (Lewisham is local authority 110). Each post links to the place's rating page and carries a card drawn by `brockley_card.py`. If one of the bot's own feeds has a story naming the place and its street, the post links it ("Covered by ..."). A place announced while awaiting inspection is followed for a year, so its first rating can get a post of its own.

### Flood warnings

From the Environment Agency's open flood-monitoring API, for five areas that touch Brockley (`FLOOD_AREAS`): the Ravensbourne at Lewisham (including Ladywell), the Ravensbourne alert area, the Ravensbourne at Deptford, and the two tidal Thames areas covering Deptford, New Cross Gate and Lewisham. A post goes out when a warning is raised or changes level, and when one the bot announced is lifted. Alerts and warnings give the time the level changed, in London time; an all-clear gives none and names the level last announced ("Flood alert no longer in force"). It uses the Agency's own words and links the GOV.UK page for the area. Flood posts skip the first-week review and posting hours: a warning that waits for approval or for morning is late, and the text is the Agency's own. This uses Environment Agency flood and river level data from the real-time data API (Beta), under the Open Government Licence v3.0.

### Planning digest

From the [London Planning Datahub](https://planningdata.london.gov.uk) (its open `api-guest` search, no key), Lewisham applications whose site address contains SE4 (the postcode field is empty in the data). Once a week it lists what was submitted or decided since the last digest: new applications first (still open to comment), then refusals, then approvals. Each line names the street, not the house, and the street links to the application's own page on Lewisham's portal (the portal's search results can't be linked to). What fits beside the tags goes in the first post, which ends "🧵 More below"; the rest follow as replies, the last crediting the Datahub. Descriptions are given in full, without the council's preamble or the house address, running over as many replies as needed and never ending in an ellipsis. Only the first line of the New, Refused and Approved groups carries an emoji. Also, procedural applications (conditions, amendments, certificates) are named by type. What is new is tracked by application id, because the Datahub's `last_updated` changes for every record on a bulk sync. The first check records everything submitted or decided before the last seven days, so the first digest covers one week. The Datahub's API states no licence.

### Windrush line and road works

From TfL's Unified API (no key). TfL's open data licence asks for the statement "Powered by TfL Open Data": every TfL post carries it on its link card, not in the text (since 1 December 2026). The same goes for the bus and Southern posts below.

**Windrush line:** a disruption posts once, when it first appears, if it names Brockley's stretch of the line, the whole line or no station (`windrush_here`). A notice already seen in the last seven days, by its wording or its start time, does not post again, and the nightly "Service Closed" never posts. When every disruption the bot announced has cleared, one "good service" post follows, but only after delays: a planned closure's notice already says when it ends. Planned closures are announced the day before they start, from 9:00 London. A notice too long for one post continues in replies.

**Road works:** from TfL's main-road disruptions (`ROADS_KM`, `ROAD_QUIET`); minimal lane restrictions are left out.

Both use TfL's own notices, tidied by rule and not by A.I. A disruption held until morning is late, so they skip the first-week review and posting hours. The first check of each records what is in force and posts nothing.

### Buses

The routes with stops within 600 m of Brockley station (`BUS_ROUTES`), from TfL's status API. TfL's notice covers a route's whole length (on 29 November 2026 the 171 and 343 were diverted in Peckham), so a notice counts only when it names the area (`PLACES`) or a road the routes use near Brockley (`BUS_ROADS`, from their TfL stop names within 1.5 km, New Cross left out). One post per notice, naming the routes it affects, keyed on the notice's text; TfL rewording a notice posts it again. Nothing when it clears. TfL's words, so it skips the review and posting hours. The first check records what is in force and posts nothing.

The notice is tidied for the post (the place moves to the heading, "Routes 484 and P4", "between 9 p.m. and 5 a.m.", "5 December", no "Please allow extra time"), and the link goes to TfL's status page for the first route named, which opens on that route's notice and map.

The link card's picture is a diversion map (`brockley_map.py`): the usual route in red, the stops the notice says are missed crossed out (named one by one, or a range such as "stops between Lewisham Centre and Morley Road", marked along the route's own stop order), and the roads it says buses go "via" in blue, over OpenStreetMap tiles. TfL publishes a diversion only as words, so the map draws what the words name: the routes and stops from TfL's Route/Sequence, the roads from Nominatim (each within 3 km of the route or of a road named before it). The notice lists the roads in the order buses take them, so each road is cut to the stretch between where it meets the road before it (or the usual route) and the road after it (or the route again). A notice naming neither stops nor roads, or none found, posts without a picture.

### Southern trains

Brockley is served by Southern as well as the Windrush line. TfL's API gives Southern's status for its whole network, and each disruption only as a link to a National Rail page; the bot reads that page's heading ("Disruption between Tonbridge and Sevenoaks expected until 09:00") and place (from `og:title`). A disruption posts when either, or the page's slug, names a station on Brockley's route (`SOUTHERN_STATIONS`: London Bridge to Norwood Junction and West Croydon), linked to the National Rail page, with "National Rail Enquiries" credited on the link card; one elsewhere on Southern is remembered and never posted. Nothing is posted when it clears, since the summary says when it should end. Urgent, like the Windrush line. The first check records what is in force and posts nothing.

### Thames Water storm overflows

From Thames Water's open data API (`THAMES_API`), which gives every storm overflow's live status (573 on 29 November 2026). A post goes out when an overflow discharging into the Ravensbourne or the Quaggy (`THAMES_RIVERS`) starts discharging, and one when it stops; "Offline" changes nothing. On 29 November that meant two outlets: Deptford Creek (Ravensbourne, last discharge 23 June 2026) and Well Hall Road, Eltham (Quaggy, none on record), so expect a few posts a year. Thames Water's licence allows reuse with credit, a link to the licence and a note of changes: posts credit "Thames Water open data", link the licence and say the text is written from the data. The API's times carry no time zone, so posts give none. Its terms ask users to register, so `THAMES_ON` is False until that is done. Urgent, like floods. The first check records each outlet's status and posts nothing.

### Ward police

From data.police.uk (no key, Open Government Licence v3.0), for the Met neighbourhoods of the four SE4 wards (`POLICE_WARDS`): Brockley, Crofton Park, Ladywell and Telegraph Hill. For each ward, an event (a ward panel meeting, a crime prevention stall) posts once when it is first listed. A new set of priorities posts when it is issued, as many whole items as fit, with the whole list in the link card. When police.uk publishes a new month of street-level crime (about two months behind), one post per ward counts what was recorded inside the ward boundary, with the three biggest categories, each against the same month a year earlier. These go through the first-week review and posting hours, and are tagged with the ward. Each links the ward's Met area page from the API's own `url_force`; those sit behind a bot check, so the bot cannot confirm they open.

### Weather warnings

From the Met Office's National Severe Weather Warnings Service (NSWWS) on the Weather DataHub (`MET_FEED`), free plan, 20,000 calls a day. It needs a key in the Keychain: service `metoffice-datahub-warnings-key`, account `brockley-news`. Each run reads the Atom feed, follows its link to the latest snapshot of every warning in force, and keeps a warning when its outline covers Brockley station (`MET_POINT`); a warning with no outline counts when its areas name Greater London or Lewisham. A post goes out when a warning is issued or changes colour, with the Met Office's own headline and its valid-from and valid-to times in London time, linked to the warning on the Met Office site. Nothing is posted when a warning ends, since each one runs to a stated time. Like flood posts, they skip the first-week review and posting hours. The first check records what is in force and posts nothing. The DataHub terms ask for the warnings to be called “Met Office Weather Warnings” and for “Powered by Met Office data”: the post ends with the first, the card carries the second. Until 29 November 2026 this read the regional RSS feed, which named areas but gave no outline; the warning ids are the same, so saved state carried over.

### Reposts

Plain reposts, the other account's own words, with no A.I. and no text added. A reply in the account's own thread is reposted when the bot reposted the post it answers, whatever it says, so ONGOING, UPDATE and CLEARED notices follow their first notice; a reply to anything not reposted, or rejected in review, is skipped. The account's own reposts are skipped, and the first check of each account records the time so nothing older is reposted (`REPOSTS`):

- **Calico Libraries** (@calicolibraries.com), which runs Crofton Park Library: posts that name Crofton Park.
- **Transpontine** (@transpontine.bsky.social), a New Cross and Deptford history and culture account: posts that name the Brockley area, using the same place list as the news. 9 of its 88 own posts from August 2025 to November 2026 would have qualified.
- **Southeastern** (@serailway.bsky.social): posts naming Ladywell, St Johns, New Cross or Lewisham, the nearby stations it serves (it does not serve Brockley). It posts about six times a day, almost all elsewhere.
- **Friends of Honor Oak** (@friends.honoroak.org): every post, about one a month.

The same text from any account is reposted only once in two weeks, since Southeastern repeats its engineering notices word for word.

Reposts skip the first-week review and posting hours (his calls, 30 November 2026: a Southeastern disruption held for approval or until morning is late).

### Fire brigade animal rescues

From London Fire Brigade's animal rescue data on the London Datastore (Open Government Licence v3.0), updated monthly; the file's address is looked up from the dataset (`RESCUE_DATASET`) each time. Rescues in the four wards (`RESCUE_WARDS`): 9 in 2024, 12 in 2025. Each new one is a post giving the ward, the date and the first clause of the crew's description in lower case ("kitten trapped in engine of car"); the street and the rest of the description, which is crews' notes, are left out. A "Redacted" description or a rescue more than 90 days old is recorded and not posted. Checked once a day from 10:00 London, through the review and posting hours. The first check records everything.

### Air pollution

From [London Air](https://www.londonair.org.uk)'s hourly index for its Honor Oak Park site (HP1), Lewisham's only open site, about 1.5 km south of Brockley station. The index runs from 1 to 10 in four bands (Low, Moderate, High, Very High), and the worst pollutant sets it. A post goes out when the band rises to Moderate or worse past the last band announced, naming the pollutant. Once it has read Low for 24 hours (`AIR_CLEAR_HOURS`), one "back to Low" post follows, so an index flickering between 3 and 4 does not post every hour, and ozone falling overnight does not end a summer spell. Over the year to 28 November 2026 the site was Moderate or worse on 50 days in 18 spells, mostly ozone from April to August. A fall from High to Moderate posts nothing. A bulletin more than six hours old is ignored. The text is templated from the data, so these skip the first-week review and posting hours. The first check records the band and posts nothing. London Air's API is under the Open Government Licence v2.0.

### Weekly: Geograph, FixMyStreet and iNaturalist

Each posts at most once a week, through the first-week review and posting hours. A week with nothing to post is skipped.

- **Geograph** (Wednesdays): the newest-submitted photo not yet posted one week and the earliest the next, from within 1.5 km of Brockley station, from Geograph's syndicator for the nine 1 km grid squares around it (about 100 photos, 1998 to 2026). Each photo's page is read for the picture, the date taken and the licence, which must be CC BY-SA. Credited "Photo © name, CC BY-SA 2.0, via Geograph".
- **FixMyStreet** (Saturdays): a count of the problems reported since the last post in the Brockley, Crofton Park, Ladywell and Telegraph Hill wards, by kind and by ward, from FixMyStreet's per-ward RSS. Reports are counted, never quoted. The feeds are read once a day, three seconds apart, as FixMyStreet's robots.txt asks.
- **iNaturalist** (Sundays): the most-faved research-grade observation of the last seven days within 1.5 km of Brockley station whose photo is CC BY or CC0, skipping species already posted and observations with hidden locations. Credited with iNaturalist's own attribution line.

### Weather and home sales

- **Weather:** the day's forecast from [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
- **Home sales:** HM Land Registry price paid data, through its open query service. The figures are standard sales of flats and houses, for the three months ending four months back, since recent sales take months to be registered. Contains HM Land Registry data © Crown copyright and database right, Open Government Licence v3.0.

## First-week review

This ended at midnight London time going into 5 December 2026 (`REVIEW_UNTIL` in `brockley_review.py`). Until then, news posts and new food places and their ratings (`REVIEWED_KINDS`) went out only with approval; every other kind posted by itself. It worked like this:

1. Each run drafted what it would post and mailed every undecided draft, drawn as it would look in the feed ("[brockley beat] review: N posts").
2. The answer was given in Claude Code with the `bb` skill. Numbers REJECT: `bb 2, 4` rejected those two and approved the rest, and `bb none` approved everything. The skill runs `brockley_post.py --decide`.
3. Approved posts went out exactly as mailed, on the next run in posting hours.

A rejected story never comes back. A draft still undecided when the week ended stays held until decided. Only the bot itself can send a review mail: a test once sent one.

## Running it

```
python3 brockley_post.py             # one run: post (or draft) what is new
python3 brockley_post.py --dry-run   # print what it would do; post, mail and save nothing
python3 brockley_post.py --decide "2, 4"
python3 brockley_watch.py --stdout   # the monthly watch, print only
```

The first run on an empty state records what is already out there and posts nothing.

### Setup

- **Bluesky:** an app password in the Keychain, `security add-generic-password -a brockleybeat.bsky.social -s brockleynews-bluesky -w`. The session is saved to `data/session.txt` (mode 600) so the password is used only when it expires.
- **Claude:** the `claude` CLI, called as `claude -p --restricted --tools ''`, with no tools and stdin from /dev/null.
- **Card drawing:** Google Chrome (headless) and Pillow. Mail goes through `~/Scripts/estate_mail.py`.
- **Schedule:** `com.chrisstanford.brockleynews.plist` (hourly at :07) and `com.chrisstanford.brockleywatch.plist` (the 2nd of each month, 10:15). Both are copied into `~/Library/LaunchAgents` and loaded from there, never from this folder.

`data/` is gitignored and holds the state, the session and the review drafts' pictures.

## Monthly watch

`brockley_watch.py` mails only when something new turns up, and changes nothing in the bot:

- **Outlet accounts:** whether an outlet the bot does not yet tag has gained a Bluesky account. A handle on its own domain or a profile its homepage links to counts as confirmed; a bio naming the domain is a candidate to check. Only confirmed accounts are added, by hand.
- **Sources:** who on Bluesky posted about the area in the last 35 days (Brockley, Crofton Park, Hilly Fields, Honor Oak, Ladywell, Telegraph Hill; not SE4, which is mostly a Swedish electricity price zone), which sites those posts linked, and every dataset newly published on the London Datastore or data.gov.uk (searched for Brockley and Lewisham). One Claude call (Sonnet, no tools) keeps a local account worth reposting, a local outlet (with its feed, if its homepage names one) or a dataset with Brockley-level detail (ward, small area or located records), and the mail lists only those. Accounts and outlets already used are not asked about. Accounts judged noise are asked about again next month; datasets are remembered once judged. The first run records the whole dataset catalogue and judges only the last 35 days' datasets. The first real sweep, 29 November 2026, judged 96 candidates for $0.14 and kept one site.
- **Cameras:** new non-TfL webcams within 7 km, from Windy's webcam API. It needs a free key in the Keychain as `windy-webcams-api`. No sky camera exists in SE4 today; the nearest is a private one about 6 km east, in SE9.

## Files

| File | What |
| --- | --- |
| `brockley_post.py` | The bot: feeds, checks, composing, posting |
| `brockley_review.py` | The first-week review: drafts, preview pictures, mail, `--decide` |
| `brockley_card.py` | Drawn cards for food premises and home sales |
| `brockley_watch.py` | The monthly watch |
| `borough_probe.py` | Live probe of the borough check on stories it has never seen (11 cases) |
| `test_brockley_post.py`, `test_brockley_watch.py` | The tests: `python3 -m unittest` |
| `avatar.png`, `avatar-source.html` | The avatar, a street-name plate |
