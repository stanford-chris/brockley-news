#!/usr/bin/env python3
"""
Live probe of the borough check on stories it has never seen: some must be
a yes, some a no. A gate that never says yes is as broken as one that
always does, and a run of real stories cannot show which (see the NYT haiku
bot's tone veto, 21 July 2026). One Sonnet call, about 2 cents.

Usage: python3 borough_probe.py      # exit 0 if every case matches
"""
import sys
from datetime import datetime, timezone

import brockley_post as bp

CASES = [   # (headline, summary, must be)
    ('Council tax in Lewisham to rise by 4.99 percent from April',
     'Councillors approved the budget at a full council meeting on Wednesday.', True),
    ('Bin collections across the borough move to fortnightly',
     'Lewisham Council says the change will save £2m a year.', True),
    ('Libraries to close for three days as staff strike',
     'Unison members at all Lewisham libraries will walk out next week.', True),
    ('Weekend closure on the Windrush line between New Cross Gate and Crystal Palace',
     'No Overground trains will run through Lewisham stations on Saturday and Sunday.', True),
    ('Lewisham market traders win reprieve over pitch fees',
     'Stallholders in Lewisham town centre had faced a 40 percent rise.', True),
    ('Man jailed for Catford stabbing',
     'A 31-year-old was sentenced at Woolwich Crown Court on Friday.', False),
    ('New bakery opens in Sydenham',
     'The family-run shop on Kirkdale sells sourdough and pastries.', False),
    ('Deptford pub named best in south London',
     'The Lewisham pub beat 40 rivals in the annual awards.', False),
    ('Forest Hill pupils raise £2,000 for charity',
     'Children at a Lewisham primary school ran a sponsored walk.', False),
    # Added with BOROUGH_VERSION 2, 28 November 2026: a site decision elsewhere
    # is a no, a borough-wide housing decision a yes, so the firmer wording
    # cannot quietly turn every council housing story into a no.
    ('Plans approved for 200 homes on former Sydenham gasworks',
     'Lewisham planning committee backed the scheme on Tuesday.', False),
    ('Lewisham Council to build 1,000 new council homes by 2030',
     'The cabinet agreed the borough-wide programme on Wednesday.', True),
]


def main():
    stories = [{'title': h, 'summary': s, 'outlet': 'Probe', 'link': f'https://probe/{i}',
                'scope': 'borough'} for i, (h, s, _) in enumerate(CASES)]
    answers = bp.ask_claude(stories)
    if answers is None:
        print('call failed')
        return 1
    bad = 0
    for (h, _, want), st in zip(CASES, stories):
        got = answers.get(bp.title_key(h))
        ok = got is not None and got[0] == want
        bad += not ok
        print(f'{"ok  " if ok else "MISS"} want {"yes" if want else "no "} got '
              f'{"-" if got is None else ("yes" if got[0] else "no ")}  {h}')
    print(f'{len(CASES) - bad}/{len(CASES)}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
