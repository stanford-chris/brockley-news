import json
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest import mock

import brockley_post as bp

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def rss(*items):
    body = ''.join(
        f'<item><title>{it[0]}</title><link>{it[1]}</link>'
        f'<pubDate>{it[2].strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate>'
        f'<description>{it[3] if len(it) > 3 else ""}</description></item>'
        for it in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'


def fetcher_for(feeds):
    """feeds: {url: rss text}; every other feed fails."""
    return lambda url, headers=(): feeds.get(url)


def sources_off():
    """Stubs the borough check and every source main() calls beyond the news
    and food register, in one context: a with-statement nesting each patch
    separately hit Python's limit of 20 blocks when the 9th source was added."""
    import contextlib
    stack = contextlib.ExitStack()
    for name in SOURCES_OFF:
        stack.enter_context(mock.patch.object(bp, name))
    return stack


SOURCES_OFF = ('judge_borough', 'use_outlet_posts', 'add_scheduled', 'add_reposts', 'add_floods', 'add_met_warnings', 'add_air',
               'add_planning', 'add_windrush', 'add_windrush_ahead', 'add_roadworks', 'add_police', 'add_weeklies',
               'add_southern', 'add_thames', 'add_buses', 'add_rescues')


LETTER = bp.FEEDS[0][1]
STANDARD = 'https://www.standard.co.uk/news/london/rss'


def premise(i, name='Cafe', btype='Restaurant/Cafe/Canteen', pc='SE4 1AA',
            rating='AwaitingInspection', rating_date='1901-01-01T00:00:00'):
    return {'FHRSID': i, 'BusinessName': name, 'BusinessType': btype,
            'AddressLine1': f'{i} Brockley Road', 'AddressLine2': 'London', 'PostCode': pc,
            'RatingValue': rating, 'RatingDate': rating_date}


class TestNews(unittest.TestCase):
    def test_lewisham_alone_is_not_enough(self):
        f = fetcher_for({LETTER: rss(('Lewisham council budget agreed', 'https://lewishamletter.co.uk/a', NOW),
                                     ('Catford pub closes', 'https://lewishamletter.co.uk/b', NOW),
                                     ('Brockley pub reopens', 'https://lewishamletter.co.uk/c', NOW))})
        stories, _ = bp.collect_news(NOW, f)
        scopes = {s['title']: s['scope'] for s in stories}
        self.assertEqual(scopes, {'Lewisham council budget agreed': 'borough',
                                  'Catford pub closes': 'borough',
                                  'Brockley pub reopens': 'brockley'})

    def test_london_feed_story_needs_lewisham_to_be_a_candidate(self):
        f = fetcher_for({STANDARD: rss(('Tube strike called', 'https://standard.co.uk/a', NOW),
                                       ('Lewisham bin strike called', 'https://standard.co.uk/b', NOW))})
        stories, _ = bp.collect_news(NOW, f)
        self.assertEqual([(s['title'], s['scope']) for s in stories],
                         [('Lewisham bin strike called', 'borough')])

    def test_place_in_summary_counts(self):
        f = fetcher_for({STANDARD: rss(('Thieves pinch car bonnet', 'https://standard.co.uk/a', NOW,
                                        'The car was parked in Telegraph Hill overnight.'))})
        stories, _ = bp.collect_news(NOW, f)
        self.assertEqual(len(stories), 1)

    def test_wordpress_footer_naming_outlet_does_not_count(self):
        f = fetcher_for({LETTER: rss(('Goldsmiths scraps Catford campus', 'https://l.co.uk/g', NOW,
                                      'Plans dropped. The post Goldsmiths scraps Catford campus '
                                      'appeared first on Ladywell Live .'))})
        stories, _ = bp.collect_news(NOW, f)
        self.assertEqual([s['scope'] for s in stories], ['borough'])

    def test_councillor_counts_in_lewisham_context_only(self):
        f = fetcher_for({
            LETTER: rss(('Councillors back new crossing', 'https://l.co.uk/x', NOW,
                         'Cllr Rotimi Skyers said residents had waited years.')),
            STANDARD: rss(('Kate Anderson wins award', 'https://standard.co.uk/k', NOW,
                           'The Hackney baker was honoured.'),
                          ('Ed Sutton on the Lewisham budget', 'https://standard.co.uk/e', NOW)),
        })
        stories, _ = bp.collect_news(NOW, f)
        self.assertEqual({s['title']: s['scope'] for s in stories},
                         {'Councillors back new crossing': 'brockley',
                          'Ed Sutton on the Lewisham budget': 'brockley'})

    def test_councillor_full_name_only(self):
        self.assertFalse(bp.is_local('Hannah Fry switches on lights', in_lewisham=True))
        self.assertTrue(bp.is_local('El Fry questions the mayor', in_lewisham=True))

    def test_obituary_excluded(self):
        self.assertFalse(bp.is_local('M. Brockley obituary (2026)'))

    def test_place_needs_word_boundary(self):
        self.assertFalse(bp.is_local('Brockleyhurst wins'))
        self.assertTrue(bp.is_local('Crime in SE4 falls'))

    def test_old_and_duplicate_stories_dropped(self):
        old = NOW - timedelta(hours=bp.WINDOW_HOURS + 1)
        f = fetcher_for({
            LETTER: rss(('Old story in Brockley', 'https://lewishamletter.co.uk/old', old),
                        ('Brockley market returns', 'https://lewishamletter.co.uk/m', NOW)),
            STANDARD: rss(('Brockley Market Returns', 'https://standard.co.uk/m', NOW)),
        })
        stories, _ = bp.collect_news(NOW, f)
        self.assertEqual([s['outlet'] for s in stories], ['The Lewisham Letter'])

    def test_failed_feeds_reported(self):
        stories, failed = bp.collect_news(NOW, fetcher_for({}))
        self.assertEqual(stories, [])
        self.assertEqual(len(failed), len(bp.FEEDS))

    def test_utm_stripped(self):
        self.assertEqual(bp.clean_link('https://x.co.uk/a/?utm_source=rss&amp;utm_medium=rss&p=2'),
                         'https://x.co.uk/a/?p=2')


def make_story(title, link='https://lewishamletter.co.uk/x', scope='brockley', summary=''):
    return {'title': title, 'link': link, 'published': NOW, 'outlet': 'The Lewisham Letter',
            'summary': summary, 'scope': scope,
            'keys': sorted({bp.title_key(title), bp.link_key(link)})}


class TestPlan(unittest.TestCase):
    def story(self, title, link='https://lewishamletter.co.uk/x', scope='brockley'):
        return make_story(title, link, scope)

    def test_first_run_posts_nothing_and_records_all(self):
        queue, state = bp.plan(None, [self.story('A Lewisham story')], {1: premise(1)}, NOW)
        self.assertEqual(queue, [])
        self.assertEqual(state['fsa_seen'], [1])
        queue, _ = bp.plan(state, [self.story('A Lewisham story')], {1: premise(1)}, NOW)
        self.assertEqual(queue, [])

    def test_new_story_and_new_premises_queued(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        queue, state = bp.plan(state, [self.story('New Lewisham story', 'https://l.co.uk/n')],
                               {1: premise(1), 2: premise(2, 'Brockley Bakes')}, NOW)
        self.assertEqual([q['kind'] for q in queue], ['news', 'opening'])
        self.assertEqual(queue[1]['text'], 'New in SE4: Brockley Bakes, a restaurant or café '
                                           'on Brockley Road.')
        self.assertEqual(queue[1]['url'], 'https://ratings.food.gov.uk/business/2')

    def test_posted_is_not_queued_again_and_pending_survives(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        s = self.story('Lewisham story', 'https://l.co.uk/s')
        queue, state = bp.plan(state, [s], {1: premise(1), 2: premise(2)}, NOW)
        bp.mark_posted(state, queue[0], NOW)
        queue, state = bp.plan(state, [s], {1: premise(1), 2: premise(2)}, NOW)
        self.assertEqual([q['kind'] for q in queue], ['opening'])   # still pending, not re-added
        bp.mark_posted(state, queue[0], NOW)
        queue, _ = bp.plan(state, [s], {1: premise(1), 2: premise(2)}, NOW)
        self.assertEqual(queue, [])

    def test_same_link_new_headline_not_reposted(self):
        _, state = bp.plan(None, [self.story('First headline Brockley', 'https://l.co.uk/s')], None, NOW)
        queue, _ = bp.plan(state, [self.story('Updated headline Lewisham', 'https://l.co.uk/s')], None, NOW)
        self.assertEqual(queue, [])

    def test_register_reload_posts_nothing(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        many = {i: premise(i) for i in range(1, bp.FSA_MAX_NEW + 3)}
        queue, state = bp.plan(state, [], many, NOW)
        self.assertEqual(queue, [])
        self.assertEqual(len(state['fsa_seen']), len(many))

    def test_register_down_on_first_run_seeds_later(self):
        _, state = bp.plan(None, [], None, NOW)
        queue, state = bp.plan(state, [], {1: premise(1)}, NOW)
        self.assertEqual(queue, [])
        self.assertEqual(state['fsa_seen'], [1])

    def test_old_posted_keys_pruned(self):
        _, state = bp.plan(None, [self.story('Old Lewisham')], None, NOW - timedelta(days=bp.KEEP_DAYS + 1))
        _, state = bp.plan(state, [], None, NOW)
        self.assertEqual(state['posted'], {})


WORDS = {'tuesday', 'sundae', 'saunders', 'the', 'max', 'fund', 'raiser', 'on'}


class TestTidy(unittest.TestCase):
    def test_obvious_typos_fixed(self):
        self.assertEqual(bp.fix_typos('Brockly Max fund-raiser on Tuesday Novermber 24', WORDS),
                         'Brockley Max fund-raiser on Tuesday November 24')

    def test_swapped_letters_and_case_kept(self):
        self.assertEqual(bp.fix_typos('LADYWLEL and lewisahm', WORDS), 'LADYWELL and lewisham')

    def test_short_and_dictionary_words_left_alone(self):
        # Avril and Marcy are one slip from April and March but too short;
        # sundae is one slip from Sunday but a real word.
        self.assertEqual(bp.fix_typos('Avril, Marcy and a sundae', WORDS), 'Avril, Marcy and a sundae')

    def test_no_word_list_means_no_changes(self):
        self.assertEqual(bp.fix_typos('Brockly', set()), 'Brockly')

    def test_ambiguous_word_left_alone(self):
        with mock.patch.object(bp, 'TYPO_VOCAB', ('Brockley', 'Brockles')):
            self.assertEqual(bp.fix_typos('Brockle', WORDS), 'Brockle')

    def test_real_word_list_keeps_ordinary_words(self):
        text = 'Council homes empty for nearly five months as thousands wait'
        self.assertEqual(bp.fix_typos(text), text)

    def test_curly_quotes(self):
        self.assertEqual(bp.curly('Wing\'s of King\'s "best" (\'new\')'),
                         'Wing’s of King’s “best” (‘new’)')

    def test_outlet_trimmed_from_card_title(self):
        self.assertEqual(bp.strip_outlet('Big news - Ladywell Live', 'Ladywell Live'), 'Big news')
        self.assertEqual(bp.strip_outlet('Big news | Salamander News', 'Salamander News'), 'Big news')
        self.assertEqual(bp.strip_outlet('Live music in Ladywell', 'Ladywell Live'),
                         'Live music in Ladywell')
        self.assertEqual(bp.strip_outlet('Clock Tower restored - Murky Depths', 'From the Murky Depths'),
                         'Clock Tower restored')
        self.assertEqual(bp.strip_outlet('Big news – The Standard', 'The Standard'), 'Big news')

    def test_news_card_fields_tidied(self):
        page = ('<meta property="og:title" content="Show in Brockly Max - Ladywell Live">'
                '<meta property="og:description" content="It\'s on">')
        item = {'kind': 'news', 'url': 'https://x', 'title': 'Show', 'outlet': 'Ladywell Live'}
        with mock.patch.object(bp, '_words', WORDS | {'show', 'in'}):
            title, desc, _ = bp.card_fields(item, lambda url: page)
        self.assertEqual((title, desc), ('Show in Brockley Max', 'It’s on'))

    def test_uk_written_with_stops(self):
        # His call 3 December 2026: "U.K.", never "UK", in every post.
        self.assertEqual(bp.uk_dots('The UK Health Security Agency (UKHSA), see co.uk'),
                         'The U.K. Health Security Agency (UKHSA), see co.uk')
        self.assertEqual(bp.uk_dots('Born in the UK. Then UK-wide, the UK’s best'),
                         'Born in the U.K. Then U.K.-wide, the U.K.’s best')
        self.assertEqual(bp.uk_dots('Already U.K. style'), 'Already U.K. style')
        self.assertEqual(bp.fit('A UK story'), 'A U.K. story')
        # A draft held before the change still posts as U.K.
        item = {'kind': 'news', 'ai': True, 'text': 'The UK Health Security Agency reports cases.',
                'tags': ['Lewisham']}
        self.assertTrue(bp.post_text(item).build_text().startswith('The U.K. Health Security Agency'))
        page = ('<meta property="og:title" content="UK first">'
                '<meta property="og:description" content="Across the UK.">')
        card = {'kind': 'news', 'url': 'https://x', 'title': 'UK first', 'outlet': 'Ladywell Live'}
        with mock.patch.object(bp, '_words', WORDS | {'first', 'across', 'the'}):
            self.assertEqual(bp.card_fields(card, lambda url: page)[:2], ('U.K. first', 'Across the U.K.'))

    def test_pounds_spelled_out(self):
        for raw, want in (
                ('£64.5m between 2027 and 2031', '£64.5 million between 2027 and 2031'),
                ('almost £17m.', 'almost £17 million.'), ('£2bn and £1.2BN', '£2 billion and £1.2 billion'),
                ('£5 m, £3mn', '£5 million, £3 million'), ('up to £60k', 'up to £60,000'),
                ('£1.5k', '£1,500'), ('£5m-£10m', '£5 million-£10 million'),
                ('£5-10m', '£5-10 million'), ('£20k to £30k', '£20,000 to £30,000'),
                ('£20-30k', '£20,000-30,000')):
            self.assertEqual(bp.spell_pounds(raw), want)
        for same in ('£64.5 million', '£60,000 per flat', '£5 more', '£1 a pop', '£5 billion',
                     'a 5m wall', '£20 between 2 men', 'from £5 to 10 men', '£500'):
            self.assertEqual(bp.spell_pounds(same), same)
        self.assertEqual(bp.fit('A £17m cut'), 'A £17 million cut')
        # A draft held before the change still posts spelled out.
        item = {'kind': 'news', 'ai': True, 'text': 'The plan needs £64.5m.', 'tags': ['Lewisham']}
        self.assertTrue(bp.post_text(item).build_text().startswith('The plan needs £64.5 million.'))
        page = ('<meta property="og:title" content="A £17m cut">'
                '<meta property="og:description" content="Against £20.9m.">')
        card = {'kind': 'news', 'url': 'https://x', 'title': 'A £17m cut', 'outlet': 'Ladywell Live'}
        self.assertEqual(bp.card_fields(card, lambda url: page)[:2],
                         ('A £17 million cut', 'Against £20.9 million.'))

    def test_typo_place_still_labels_and_keys_untouched(self):
        _, state = bp.plan(None, [], None, NOW)
        s = make_story("Brockly's show", 'https://l.co.uk/t')
        with mock.patch.object(bp, '_words', WORDS):
            queue, _ = bp.plan(state, [s], None, NOW)
        self.assertEqual(queue[0]['text'], 'Brockley · The Lewisham Letter')
        self.assertEqual(queue[0]['keys'], s['keys'])


class TestLabelAndTags(unittest.TestCase):
    def story(self, title, summary='', outlet='Ladywell Live'):
        return dict(make_story(title, summary=summary), outlet=outlet)

    def test_place_from_headline_then_summary(self):
        s = self.story('Christmas market returns to church in Ladywell')
        self.assertEqual((bp.news_label(s), bp.news_tags(s)),
                         ('Ladywell · Ladywell Live', ['Ladywell', 'Lewisham']))
        s = self.story('Parcel thieves on CCTV', 'Thieves struck in Honor Oak and Brockley')
        self.assertEqual(bp.news_tags(s), ['HonorOak', 'Lewisham'])

    def test_se4_reads_as_brockley(self):
        self.assertEqual(bp.story_place(self.story('New bins for SE4')), 'Brockley')

    def test_borough_and_town_centre(self):
        s = self.story('Shopping centre plans halted', 'Plans for Lewisham shopping centre stop',
                       'From the Murky Depths')
        self.assertEqual((bp.news_label(s), bp.news_tags(s)),
                         ('Lewisham town centre · From the Murky Depths', ['Lewisham']))
        s = self.story('Cancer waits in Lewisham and Greenwich', outlet='Eastlondonlines')
        self.assertEqual(bp.news_label(s), 'Lewisham · Eastlondonlines')

    def test_queue_items_carry_tags(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        queue, _ = bp.plan(state, [self.story('Ladywell news')], {1: premise(1), 2: premise(2)}, NOW)
        self.assertEqual([q['tags'] for q in queue],
                         [['Ladywell', 'Lewisham'], ['Brockley', 'Lewisham']])

    def test_ai_line_carries_marker_and_tags_stay_facets(self):
        item = {'text': 'A plain sentence about Ladywell.', 'tags': ['Ladywell', 'Lewisham'], 'ai': True}
        tb = bp.post_text(item)
        self.assertEqual(tb.build_text(),
                         'A plain sentence about Ladywell.\nA.I. summary · #Ladywell #Lewisham')
        raw = tb.build_text().encode()
        self.assertEqual([raw[f.index.byte_start:f.index.byte_end].decode() for f in tb.build_facets()],
                         ['#Ladywell', '#Lewisham'])

    def test_marker_only_where_claude_wrote_the_line(self):
        items = [news_item('A'), news_item('B'), {'kind': 'opening', 'text': 'New in SE4: X.', 'tags': ['Brockley']}]
        bp.add_lines(items, writer=lambda news, recent: {0: ('A line about A that is long enough.', None)})
        texts = [bp.post_text(i).build_text() for i in items]
        self.assertIn('A.I. summary', texts[0])
        self.assertNotIn('A.I. summary', texts[1])          # kept its label
        self.assertNotIn('A.I. summary', texts[2])          # premises post

    def test_longest_post_fits(self):
        item = {'text': bp.fit('x' * 400), 'tags': ['TelegraphHill', 'Lewisham'], 'ai': True}
        self.assertLessEqual(len(bp.post_text(item).build_text()), bp.POST_LIMIT)

    def test_outlet_with_an_account_is_mentioned(self):
        item = {'kind': 'news', 'text': 'A sentence about the Greenwich Wire story here.',
                'tags': ['Lewisham'], 'ai': True, 'outlet': 'Greenwich Wire'}
        tb = bp.post_text(item)
        self.assertEqual(tb.build_text(), 'A sentence about the Greenwich Wire story here.\n'
                                          'via @greenwichwire.bsky.social\nA.I. summary · #Lewisham')
        raw = tb.build_text().encode()
        mention = [f for f in tb.build_facets() if hasattr(f.features[0], 'did')]
        self.assertEqual([(raw[f.index.byte_start:f.index.byte_end].decode(), f.features[0].did) for f in mention],
                         [('@greenwichwire.bsky.social', 'did:plc:2nang2sb5dfcxauzol2znz3l')])
        self.assertNotIn('via @', bp.post_text(dict(item, outlet='Ladywell Live')).build_text())

    def test_longest_tagged_post_fits(self):
        item = {'kind': 'news', 'text': 'x' * bp.LINE_MAX, 'tags': ['TelegraphHill', 'Lewisham'],
                'ai': True, 'outlet': 'Greenwich Wire'}
        self.assertLessEqual(len(bp.post_text(item).build_text()), bp.POST_LIMIT)

    def test_tags_are_facets_not_plain_text(self):
        item = {'text': 'Ladywell · Ladywell Live', 'tags': ['Ladywell', 'Lewisham']}
        tb = bp.post_text(item)
        self.assertEqual(tb.build_text(), 'Ladywell · Ladywell Live\n#Ladywell #Lewisham')
        facets = tb.build_facets()
        self.assertEqual([f.features[0].tag for f in facets], ['Ladywell', 'Lewisham'])
        raw = tb.build_text().encode()
        self.assertEqual([raw[f.index.byte_start:f.index.byte_end].decode() for f in facets],
                         ['#Ladywell', '#Lewisham'])

    def test_news_without_a_line_posts_only_its_tags(self):
        # His call 30 November 2026: no "Lewisham · Eastlondonlines" label.
        item = {'kind': 'news', 'text': 'Lewisham · Eastlondonlines', 'tags': ['Lewisham'],
                'outlet': 'Eastlondonlines'}
        self.assertEqual(bp.post_text(item).build_text(), '#Lewisham')
        item = dict(item, outlet='Greenwich Wire', text='Lewisham · Greenwich Wire')
        self.assertEqual(bp.post_text(item).build_text(), 'via @greenwichwire.bsky.social\n#Lewisham')
        item = dict(item, coverage=('Ladywell Live', 'https://example.com/x'))
        self.assertEqual(bp.post_text(item).build_text(),
                         'Covered by Ladywell Live\nvia @greenwichwire.bsky.social\n#Lewisham')


class TestReplies(unittest.TestCase):
    def note(self, uri, reason, text='', handle='reader.bsky.social', parent=None, subject=None):
        from types import SimpleNamespace as NS     # Mock(parent=...) means something else
        rec = NS(text=text, reply=NS(parent=NS(uri=parent)) if parent else None)
        return NS(uri=uri, reason=reason, record=rec, reason_subject=subject,
                  indexed_at='2026-11-30T10:00:00Z', author=NS(handle=handle, display_name='A Reader'))

    def client(self, notes):
        c = mock.Mock()
        c.app.bsky.notification.list_notifications.return_value = mock.Mock(notifications=notes)
        return c

    def test_mails_replies_mentions_and_quotes_once(self):
        notes = [self.note('at://did:plc:r/app.bsky.feed.post/1', 'reply', 'That date is wrong',
                           parent='at://did:plc:bot/app.bsky.feed.post/9'),
                 self.note('at://did:plc:r/app.bsky.feed.post/2', 'mention', 'hey @brockleybeat'),
                 self.note('at://did:plc:r/app.bsky.feed.like/3', 'like'),
                 self.note('at://did:plc:r/app.bsky.feed.post/4', 'reply', 'own thread', handle=bp.HANDLE)]
        sent = []
        send = lambda cmd, **kw: sent.append((cmd, kw['input'])) or mock.Mock(returncode=0)
        state = {}
        self.assertEqual(bp.check_replies(state, self.client(notes), send=send), 2)
        self.assertEqual(sent[0][0][2], '[brockley beat] reply: 2 new')
        body = sent[0][1]
        self.assertIn('That date is wrong', body)
        self.assertIn('https://bsky.app/profile/did:plc:r/post/1', body)
        self.assertIn('about: https://bsky.app/profile/did:plc:bot/post/9', body)
        self.assertNotIn('own thread', body)
        self.assertEqual(bp.check_replies(state, self.client(notes), send=send), 0)
        self.assertEqual(len(sent), 1)

    def test_failed_mail_marks_nothing_seen(self):
        notes = [self.note('at://did:plc:r/app.bsky.feed.post/1', 'quote', 'look')]
        state = {}
        send = lambda cmd, **kw: mock.Mock(returncode=1, stderr='smtp down')
        self.assertEqual(bp.check_replies(state, self.client(notes), send=send, log=lambda m: None), 0)
        self.assertNotIn('replies_seen', state)

    def test_never_mails_outside_the_bot(self):
        logged = []
        self.assertEqual(bp.check_replies({}, self.client([]), log=logged.append), 0)
        self.assertIn('NOT sent', logged[0])


class TestPremises(unittest.TestCase):
    def test_street_from_address(self):
        self.assertEqual(bp.street_of({'AddressLine1': '50A Turnham Road'}), 'Turnham Road')
        self.assertEqual(bp.street_of({'AddressLine1': 'St Andrews United Reformed Church',
                                       'AddressLine2': 'Brockley Road'}), 'Brockley Road')
        self.assertEqual(bp.street_of({'AddressLine1': 'UNIT 3, 12-14 COULGATE STREET'}),
                         'Coulgate Street')
        self.assertEqual(bp.street_of({'AddressLine1': 'Foo Court', 'AddressLine2': 'London'}), '')

    def test_opening_without_street_gives_address(self):
        p = bp.premises_info(dict(premise(7), AddressLine1='Foo Court'))
        self.assertEqual(bp.opening_text(p), 'New in SE4: Cafe, a restaurant or café, Foo Court.')

    def announced(self):
        """State after LYS (id 2) was announced while awaiting inspection."""
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        queue, state = bp.plan(state, [], {1: premise(1), 2: premise(2, 'LYS')}, NOW)
        bp.mark_posted(state, queue[0], NOW)
        return state

    def test_first_rating_queues_follow_up_once(self):
        state = self.announced()
        self.assertIn('2', state['fsa_awaiting'])
        queue, state = bp.plan(state, [], {1: premise(1), 2: premise(2, 'LYS')}, NOW)
        self.assertEqual(queue, [])                       # still awaiting
        rated = {1: premise(1), 2: premise(2, 'LYS', rating='5', rating_date='2026-11-12T00:00:00')}
        queue, state = bp.plan(state, [], rated, NOW)
        self.assertEqual([q['kind'] for q in queue], ['rating'])
        self.assertEqual(queue[0]['text'],
                         'LYS on Brockley Road just got its first food hygiene rating: 5 out of 5.')
        self.assertEqual(bp.card_fields(queue[0])[:2],
                         ('LYS', 'Food hygiene rating: 5 out of 5, inspected 12 November 2026.'))
        bp.mark_posted(state, queue[0], NOW)
        queue, _ = bp.plan(state, [], rated, NOW)
        self.assertEqual(queue, [])

    def test_awaiting_publication_is_not_a_rating(self):
        state = self.announced()
        queue, _ = bp.plan(state, [], {1: premise(1), 2: premise(2, rating='AwaitingPublication')}, NOW)
        self.assertEqual(queue, [])

    def test_place_rated_before_announcement_gets_no_follow_up(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        regs = {1: premise(1), 2: premise(2, rating='4')}
        queue, state = bp.plan(state, [], regs, NOW)
        self.assertEqual(bp.card_fields(queue[0])[1],
                         'Restaurant or café on Brockley Road. Food hygiene rating: 4 out of 5.')
        self.assertIn('4 out of 5', bp.card_info(queue[0])['status'])
        bp.mark_posted(state, queue[0], NOW)
        self.assertEqual(state.get('fsa_awaiting', {}), {})

    def test_pending_opening_picks_up_a_rating(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        _, state = bp.plan(state, [], {1: premise(1), 2: premise(2)}, NOW)   # queued, not posted
        queue, state = bp.plan(state, [], {1: premise(1), 2: premise(2, rating='3')}, NOW)
        self.assertEqual(queue[0]['premises']['rating'], '3')
        bp.mark_posted(state, queue[0], NOW)
        self.assertEqual(state.get('fsa_awaiting', {}), {})

    def test_awaiting_given_up_after_a_year(self):
        state = self.announced()
        later = NOW + timedelta(days=bp.AWAIT_DAYS + 1)
        _, state = bp.plan(state, [], {1: premise(1)}, later)     # gone from the register
        self.assertEqual(state['fsa_awaiting'], {})

    def test_register_down_keeps_awaiting(self):
        state = self.announced()
        _, state = bp.plan(state, [], None, NOW + timedelta(days=bp.AWAIT_DAYS + 1))
        self.assertIn('2', state['fsa_awaiting'])


class TestDrawnCard(unittest.TestCase):
    def test_name_escaped(self):
        import brockley_card
        page = brockley_card.card_html({'mode': 'opening', 'name': '<b>Cafe</b> & Co',
                                        'kind': 'takeaway', 'street': 'Brockley Road'})
        self.assertIn('&lt;b&gt;Cafe&lt;/b&gt; &amp; Co', page)
        self.assertIn('BROCKLEY ROAD <span>SE4</span>', page)

    def test_failed_render_is_none(self):
        import brockley_card
        self.assertIsNone(brockley_card.render({'mode': 'rating', 'name': 'X', 'kind': 'shop',
                                                'street': '', 'rating': '5'},
                                               runner=lambda *a, **k: None))

    @unittest.skipUnless(Path('/Applications/Google Chrome.app').exists(), 'needs Chrome')
    def test_real_render_is_a_card_sized_png(self):
        import brockley_card, struct
        png = brockley_card.render({'mode': 'rating', 'name': 'LYS', 'kind': 'pub or bar',
                                    'street': 'Turnham Road', 'rating': '5'})
        self.assertTrue(png and png.startswith(b'\x89PNG'))
        self.assertEqual(struct.unpack('>II', png[16:24]), (1200, 628))
        self.assertLess(len(png), bp.MAX_IMAGE_BYTES)


class TestCardFallbacks(unittest.TestCase):
    """Eastlondonlines' pages carry no og tags, only itemprop="image"."""
    ITEM = {'kind': 'news', 'url': 'https://e.co.uk/a', 'title': 'Bakerloo money',
            'outlet': 'Eastlondonlines',
            'summary': 'Report by Elia Kabanov and Alisha Pediaksheva A third of patients waited.'}

    def test_itemprop_image_used_when_no_og_image(self):
        page = '<meta itemprop="image" content="https://e.co.uk/p.jpg" />'
        self.assertEqual(bp.og_tags(page)['og:image'], 'https://e.co.uk/p.jpg')

    def test_og_image_wins_over_the_others(self):
        page = ('<meta itemprop="image" content="/i.jpg"><meta name="twitter:image" content="/t.jpg">'
                '<meta property="og:image" content="/o.jpg">')
        self.assertEqual(bp.og_tags(page)['og:image'], '/o.jpg')
        self.assertEqual(bp.og_tags(page[:-len('<meta property="og:image" content="/o.jpg">')])['og:image'],
                         '/t.jpg')

    def test_feed_summary_used_without_byline(self):
        title, desc, image = bp.card_fields(self.ITEM, lambda url: '<meta itemprop="image" content="/p.jpg">')
        self.assertEqual((title, desc, image), ('Bakerloo money', 'A third of patients waited.', '/p.jpg'))

    def test_outlet_name_last_resort(self):
        item = dict(self.ITEM, summary='')
        self.assertEqual(bp.card_fields(item, lambda url: None)[1], 'Eastlondonlines')

    def test_summary_cut_at_a_word(self):
        line = bp.summary_line('word ' * 100)
        self.assertLessEqual(len(line), bp.SUMMARY_LIMIT + 1)
        self.assertTrue(line.endswith('word…'))

    def test_byline_rule_leaves_ordinary_openings(self):
        for s in ('Reports by residents show a rise', 'A Lewisham club by the river'):
            self.assertEqual(bp.summary_line(s), s)

    def test_queued_news_carries_summary(self):
        _, state = bp.plan(None, [], None, NOW)
        s = make_story('Brockley thing', 'https://l.co.uk/q', summary='What happened.')
        queue, _ = bp.plan(state, [s], None, NOW)
        self.assertEqual(queue[0]['summary'], 'What happened.')

    def test_failed_shrink_is_none(self):
        self.assertIsNone(bp.shrink_image(b'x' * 10, runner=lambda *a, **k: None))

    def test_real_shrink_of_a_big_picture(self):
        import os, struct, zlib
        w = h = 1100
        raw = b''.join(b'\0' + os.urandom(w * 3) for _ in range(h))
        def chunk(k, d):
            return struct.pack('>I', len(d)) + k + d + struct.pack('>I', zlib.crc32(k + d))
        png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
               + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
        self.assertGreater(len(png), bp.MAX_IMAGE_BYTES)
        small = bp.shrink_image(png)
        self.assertTrue(small and small.startswith(b'\xff\xd8'))
        self.assertLessEqual(len(small), bp.MAX_IMAGE_BYTES)


def claude_reply(result, cost=0.01, is_error=False):
    import json
    out = json.dumps({'result': result, 'total_cost_usd': cost, 'is_error': is_error})
    return lambda *a, **k: mock.Mock(stdout=out)


class TestBoroughCheck(unittest.TestCase):
    def setUp(self):
        self.a = make_story('Council tax to rise in Lewisham', 'https://l.co.uk/a', 'borough')
        self.b = make_story('Catford man jailed', 'https://l.co.uk/b', 'borough')

    def test_reply_parsed(self):
        r = claude_reply('Here: [{"n": 1, "affects_brockley": true, "why": "tax"},'
                         ' {"n": 2, "affects_brockley": false, "why": "crime"}]')
        ans = bp.ask_claude([self.a, self.b], runner=r)
        self.assertEqual(ans, {bp.title_key(self.a['title']): (True, 'tax'),
                               bp.title_key(self.b['title']): (False, 'crime')})

    def test_call_is_confined(self):
        calls = []
        def runner(cmd, **kw):
            calls.append((cmd, kw))
            return mock.Mock(stdout='{"result": "[]"}')
        bp.ask_claude([self.a], runner=runner)
        cmd, kw = calls[0]
        self.assertIn('--restricted', cmd)
        self.assertEqual(cmd[cmd.index('--tools') + 1], '')
        self.assertEqual(kw['stdin'], bp.subprocess.DEVNULL)

    def test_failures_are_none_never_yes(self):
        for r in (claude_reply('no json here'), claude_reply('[]', is_error=True),
                  lambda *a, **k: mock.Mock(stdout='not json'),
                  mock.Mock(side_effect=bp.subprocess.TimeoutExpired('claude', 300))):
            self.assertIsNone(bp.ask_claude([self.a], runner=r))

    def test_bad_entries_ignored(self):
        r = claude_reply('[{"n": 9, "affects_brockley": true}, {"n": 1, "affects_brockley": "yes"},'
                         ' {"n": 2, "affects_brockley": false}]')
        self.assertEqual(list(bp.ask_claude([self.a, self.b], runner=r).values()), [(False, '')])

    def state(self):
        _, st = bp.plan(None, [], None, NOW - timedelta(hours=1))
        return st

    def test_only_yes_answers_are_queued(self):
        st = self.state()
        asker = lambda todo: {bp.title_key(self.a['title']): (True, 'tax'),
                              bp.title_key(self.b['title']): (False, 'crime')}
        self.assertEqual(bp.judge_borough(st, [self.a, self.b], NOW, asker), 2)
        queue, _ = bp.plan(st, [self.a, self.b], None, NOW)
        self.assertEqual([q['title'] for q in queue], [self.a['title']])

    def test_failed_call_queues_nothing_and_retries(self):
        st = self.state()
        bp.judge_borough(st, [self.a], NOW, lambda todo: None)
        queue, st = bp.plan(st, [self.a], None, NOW)
        self.assertEqual(queue, [])
        asked = []
        bp.judge_borough(st, [self.a], NOW, lambda todo: asked.append(todo) or {})
        self.assertEqual(len(asked), 1)

    def test_each_story_judged_once(self):
        st = self.state()
        asked = []
        asker = lambda todo: asked.append(len(todo)) or {bp.title_key(t['title']): (False, '') for t in todo}
        bp.judge_borough(st, [self.a, self.b], NOW, asker)
        bp.judge_borough(st, [self.a, self.b], NOW, asker)
        self.assertEqual(asked, [2])

    def test_new_prompt_version_rejudges(self):
        st = self.state()
        bp.judge_borough(st, [self.a], NOW, lambda todo: {bp.title_key(self.a['title']): (True, '')})
        with mock.patch.object(bp, 'BOROUGH_VERSION', bp.BOROUGH_VERSION + 1):
            queue, _ = bp.plan(st, [self.a], None, NOW)
            self.assertEqual(queue, [])          # old answer not trusted
            asked = []
            bp.judge_borough(st, [self.a], NOW, lambda todo: asked.append(1) or {})
            self.assertEqual(asked, [1])

    def test_brockley_stories_never_sent_to_claude(self):
        st = self.state()
        asked = []
        bp.judge_borough(st, [make_story('Brockley pub reopens')], NOW, lambda t: asked.append(t) or {})
        self.assertEqual(asked, [])

    def test_seeding_run_marks_borough_stories_posted(self):
        _, st = bp.plan(None, [self.a], None, NOW)
        asked = []
        bp.judge_borough(st, [self.a], NOW, lambda t: asked.append(t) or {})
        self.assertEqual(asked, [])


class FakeSession:
    def __init__(self, text):
        self.text = text

    def export(self):
        return self.text


def fake_client_class(log, bad_sessions=(), refresh_to=None):
    """A stand-in for atproto's Client that records what login used."""
    from atproto import exceptions

    class Fake:
        def __init__(self):
            self.callbacks = []

        def on_session_change(self, cb):
            self.callbacks.append(cb)

        def login(self, login=None, password=None, session_string=None):
            if session_string is not None:
                log.append(('session', session_string))
                if session_string in bad_sessions:
                    raise exceptions.UnauthorizedError(None)
                new = refresh_to or session_string
                if refresh_to:
                    for cb in self.callbacks:
                        cb('refresh', FakeSession(new))
                return
            log.append(('password', login, password))
            for cb in self.callbacks:
                cb('create', FakeSession('created-session'))
    return Fake


class TestLogin(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / 'session.txt'
        self.pw = lambda account, service: 'pw'

    def tearDown(self):
        self.dir.cleanup()

    def test_first_login_uses_password_and_saves_session_privately(self):
        log = []
        bp.login(client_class=fake_client_class(log), password_for=self.pw, session_path=self.path)
        self.assertEqual(log, [('password', bp.HANDLE, 'pw')])
        self.assertEqual(self.path.read_text(), 'created-session')
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_saved_session_reused_without_password(self):
        self.path.write_text('saved')
        log = []
        def no_password(*a):
            raise AssertionError('password read')
        bp.login(client_class=fake_client_class(log), password_for=no_password, session_path=self.path)
        self.assertEqual(log, [('session', 'saved')])

    def test_refreshed_session_is_saved(self):
        self.path.write_text('old')
        bp.login(client_class=fake_client_class([], refresh_to='refreshed'),
                 password_for=self.pw, session_path=self.path)
        self.assertEqual(self.path.read_text(), 'refreshed')

    def test_refused_session_falls_back_to_password_once(self):
        self.path.write_text('revoked')
        log = []
        bp.login(client_class=fake_client_class(log, bad_sessions={'revoked'}),
                 password_for=self.pw, session_path=self.path)
        self.assertEqual(log, [('session', 'revoked'), ('password', bp.HANDLE, 'pw')])
        self.assertEqual(self.path.read_text(), 'created-session')


class TestPremises(unittest.TestCase):
    def test_filters_district_and_type(self):
        data = {'establishments': [premise(1), premise(2, pc='SE14 1AA'),
                                   premise(3, btype='Caring Premises'), premise(4, pc='se4 2xx')]}
        f = lambda url, headers=(): __import__('json').dumps(data)
        self.assertEqual(sorted(bp.current_premises(f)), [1, 4])

    def test_empty_register_is_unreadable(self):
        f = lambda url, headers=(): '{"establishments": []}'
        self.assertIsNone(bp.current_premises(f))


class TestCard(unittest.TestCase):
    def test_og_tags_either_order(self):
        page = ('<meta content="Pic" property="og:image">'
                '<meta property="og:title" content="A &amp; B">')
        self.assertEqual(bp.og_tags(page), {'og:image': 'Pic', 'og:title': 'A & B'})

    def test_card_falls_back_to_headline(self):
        item = {'kind': 'news', 'url': 'https://x', 'title': 'Headline', 'outlet': 'My London'}
        self.assertEqual(bp.card_fields(item, lambda url: None), ('Headline', 'My London', ''))

    def test_long_text_trimmed(self):
        self.assertEqual(len(bp.fit('x' * 400)), bp.POST_LIMIT - bp.TAG_LIMIT)


def news_item(title='Brockley thing', url='https://l.co.uk/a'):
    return {'kind': 'news', 'title': title, 'summary': 'What happened.', 'outlet': 'Ladywell Live',
            'url': url, 'text': 'Brockley · Ladywell Live', 'keys': [bp.title_key(title)],
            'card': (title, 'Card text.', '')}


def line_reply(rows, cost=0.02):
    import json
    return claude_reply(json.dumps(rows), cost)


class TestPostLines(unittest.TestCase):
    def test_lines_and_same_as_parsed(self):
        items = [news_item('A'), news_item('B'), news_item('C')]
        rows = [{'n': 1, 'line': 'Something concrete happened on Brockley Road.', 'same_as': None},
                {'n': 2, 'line': 'Another concrete thing happened in Ladywell.', 'same_as': 'P1'},
                {'n': 3, 'line': "The same market as before, it's back again.", 'same_as': 'N1'}]
        got = bp.write_lines(items, [{'title': 'Old', 'summary': ''}], runner=line_reply(rows))
        self.assertEqual(got[0], ('Something concrete happened on Brockley Road.', None))
        self.assertEqual(got[1][1], 'P1')
        self.assertEqual(got[2], ('The same market as before, it’s back again.', 'N1'))

    def test_line_with_a_borrowed_date_or_figure_dropped(self):
        a = dict(news_item('Market is back on December 5'), summary='At St Mary’s Church.')
        b = dict(news_item('Council homes empty'), card=('Council homes empty', '142 days in 2025/26.', ''))
        rows = [{'n': 1, 'line': 'The market runs on Saturday 5 December at St Mary’s.', 'same_as': None},
                {'n': 2, 'line': 'Relets took 142 days in 2025/26, up from 80 days.', 'same_as': None}]
        got = bp.write_lines([a, b], runner=line_reply(rows))
        self.assertEqual([got[0][0], got[1][0]], [None, None])   # Saturday; 80

    def test_untraced_facts(self):
        src = ('Children admitted', 'Mums for Lungs found 5,805 children in 2025.', '£3.4m unit, 66.5%')
        self.assertEqual(bp.untraced_facts('5805 children in 2025, a £3.4m unit, 66.5 percent.', src), [])
        self.assertEqual(bp.untraced_facts('On Monday 4 March, 12 more.', src), ['4', '12', 'Monday', 'March'])
        self.assertEqual(bp.untraced_facts('Lewisham may see more of it.', src), [])   # "may" is not May

    def test_same_as_must_name_something_real(self):
        items = [news_item('A'), news_item('B')]
        rows = [{'n': 1, 'line': 'A plain enough sentence here.', 'same_as': 'N2'},     # not earlier
                {'n': 2, 'line': 'A plain enough sentence here.', 'same_as': 'P4'}]     # no P4
        got = bp.write_lines(items, [{'title': 'Old', 'summary': ''}], runner=line_reply(rows))
        self.assertEqual([got[0][1], got[1][1]], [None, None])

    def test_bad_lines_dropped(self):
        items = [news_item(str(i)) for i in range(4)]
        rows = [{'n': 1, 'line': 'short'}, {'n': 2, 'line': 'x' * 250},
                {'n': 3, 'line': 'Has a #hashtag in a sentence here'}, {'n': 4, 'line': 'Two lines\nof text here, too long'}]
        got = bp.write_lines(items, runner=line_reply(rows))
        self.assertEqual([v[0] for v in got.values()], [None] * 4)

    def test_call_is_confined_and_posted_stories_sent(self):
        seen = {}
        def runner(cmd, **kw):
            seen['cmd'], seen['kw'] = cmd, kw
            return line_reply([])()
        bp.write_lines([news_item('New one')], [{'title': 'Posted one', 'summary': 'S'}], runner=runner)
        self.assertIn('--restricted', seen['cmd'])
        self.assertEqual(seen['cmd'][seen['cmd'].index('--tools') + 1], '')
        self.assertIs(seen['kw']['stdin'], bp.subprocess.DEVNULL)
        self.assertIn('P1. Posted one: S', seen['cmd'][-1])
        self.assertIn('N1. Headline: New one', seen['cmd'][-1])

    def test_failed_call_keeps_labels(self):
        items = [news_item()]
        bp.add_lines(items, writer=lambda news, recent: {})
        self.assertEqual(items[0]['text'], 'Brockley · Ladywell Live')
        self.assertNotIn('duplicate_of', items[0])
        self.assertEqual(bp.write_lines(items, runner=lambda *a, **k: mock.Mock(stdout='not json')), {})

    def test_add_lines_sets_text_and_duplicates_only_for_news(self):
        items = [news_item('A'), news_item('B'), {'kind': 'opening', 'text': 'New in SE4: X.'}]
        bp.add_lines(items, writer=lambda news, recent: {0: ('A line about A that is long enough.', None),
                                                         1: (None, 'N1')})
        self.assertEqual(items[0]['text'], 'A line about A that is long enough.')
        self.assertEqual((items[1]['text'], items[1]['duplicate_of']), ('Brockley · Ladywell Live', 'N1'))
        self.assertEqual(items[2]['text'], 'New in SE4: X.')

    def test_posted_news_remembered_then_pruned(self):
        _, state = bp.plan(None, [], None, NOW)
        item = dict(news_item(), summary='A long summary. ' * 40)
        bp.mark_posted(state, item, NOW)
        self.assertEqual(state['recent'][0]['title'], 'Brockley thing')
        self.assertLessEqual(len(state['recent'][0]['summary']), 301)
        _, state = bp.plan(state, [], None, NOW + timedelta(days=bp.KEEP_DAYS + 1))
        self.assertEqual(state['recent'], [])

    def test_duplicate_is_recorded_but_not_sent(self):
        dup = dict(news_item('Same market'), duplicate_of='P1')
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': []}
        with mock.patch.object(bp, 'collect_news', return_value=([], [])), \
             mock.patch.object(bp, 'current_premises', return_value={1: premise(1)}), \
             mock.patch.object(bp, 'load_state', return_value=state), \
             sources_off(), \
             mock.patch.object(bp, 'plan', return_value=([dup], state)), \
             mock.patch.object(bp, 'add_lines'), \
             mock.patch.object(bp, 'save_state'), \
             mock.patch.object(bp, 'login') as login, mock.patch.object(bp, 'send') as send, \
             mock.patch.object(bp, 'POST_HOURS', range(0, 24)), mock.patch('sys.argv', ['x']):
            self.assertEqual(bp.main(), 0)
        send.assert_not_called()
        login.assert_not_called()
        self.assertIn(bp.title_key('Same market'), state['posted'])


class TestCoverage(unittest.TestCase):
    P = {'name': 'Wing’s of King’s', 'street': 'Brockley Road', 'fhrsid': 9}

    def story(self, title, summary='', days=0, outlet='Ladywell Live', link='https://ll/x'):
        return {'title': title, 'summary': summary, 'outlet': outlet, 'link': link,
                'published': NOW - timedelta(days=days)}

    def test_name_and_street_needed(self):
        self.assertIsNone(bp.find_coverage(self.P, [self.story("Wing's of King's opens in Catford")]))
        self.assertIsNone(bp.find_coverage(self.P, [self.story('New shop on Brockley Road')]))
        self.assertEqual(bp.find_coverage(self.P, [self.story("Wing's of King's opens", 'On Brockley Road.')]),
                         ('Ladywell Live', 'https://ll/x'))

    def test_newest_story_wins(self):
        old = self.story('Wing’s of King’s on Brockley Road', days=5, outlet='Old', link='https://o')
        new = self.story('Wing’s of King’s on Brockley Road', days=1, outlet='New', link='https://n')
        self.assertEqual(bp.find_coverage(self.P, [old, new]), ('New', 'https://n'))

    def test_short_name_or_no_street_never_searched(self):
        s = [self.story('JO on Brockley Road')]
        self.assertIsNone(bp.find_coverage(dict(self.P, name='JO'), s))
        self.assertIsNone(bp.find_coverage(dict(self.P, street=''), [self.story("Wing's of King's")]))

    def test_name_needs_word_boundary(self):
        p = dict(self.P, name='LYS', street='Turnham Road')
        self.assertIsNone(bp.find_coverage(p, [self.story('Analysis of Turnham Road traffic')]))

    def test_covered_line_is_a_link(self):
        item = {'text': 'New in SE4: LYS, a pub or bar on Turnham Road.', 'tags': ['Brockley'],
                'coverage': ('Ladywell Live', 'https://ll/lys')}
        tb = bp.post_text(item)
        self.assertEqual(tb.build_text(),
                         'New in SE4: LYS, a pub or bar on Turnham Road.\nCovered by Ladywell Live\n#Brockley')
        links = [f for f in tb.build_facets() if hasattr(f.features[0], 'uri')]
        raw = tb.build_text().encode()
        self.assertEqual([(raw[f.index.byte_start:f.index.byte_end].decode(), f.features[0].uri) for f in links],
                         [('Ladywell Live', 'https://ll/lys')])

    def test_only_premises_items_searched(self):
        calls = []
        def fetcher(url, **kw):
            calls.append(url)
            return None
        bp.add_coverage([news_item()], fetcher)
        self.assertEqual(calls, [])
        item = {'kind': 'opening', 'premises': dict(self.P)}
        bp.add_coverage([item], fetcher)
        self.assertEqual(len(calls), len(bp.FEEDS))
        self.assertNotIn('coverage', item)


import brockley_review as rv


class TestReview(unittest.TestCase):
    def test_parse_rejects(self):
        self.assertEqual(rv.parse_rejects('none', 4), set())
        self.assertEqual(rv.parse_rejects('2, 4', 4), {2, 4})
        self.assertEqual(rv.parse_rejects('1-3', 4), {1, 2, 3})
        self.assertEqual(rv.parse_rejects('1, 2 & 3', 4), {1, 2, 3})
        for bad in ('', '5', '0', '2-1', 'two', '1;2'):
            with self.assertRaises(ValueError):
                rv.parse_rejects(bad, 4)

    def held_state(self, *items):
        state = {'posted': {}, 'fsa_seen': [], 'fsa_pending': [], 'recent': []}
        r = rv.review_state(state)
        for it in items:
            r['held'][rv.item_id(it)] = it
        r['last_mail'] = {'sent_at': 'x', 'ids': [rv.item_id(i) for i in items]}
        return state

    def test_decide_rejects_named_and_approves_rest(self):
        a, b = news_item('A', 'https://a'), dict(news_item('B', 'https://b'), keys=[bp.title_key('B')])
        state = self.held_state(a, b)
        out = rv.decide(state, '2', NOW, lambda st, it: bp.reject_item(st, it, NOW))
        self.assertEqual([d for _, _, d in out], ['approved', 'rejected'])
        self.assertEqual([i['title'] for i in state['review']['approved']], ['A'])
        self.assertIn(bp.title_key('B'), state['posted'])          # never comes back
        self.assertEqual(state['review']['held'], {})

    def test_bad_answer_changes_nothing(self):
        state = self.held_state(news_item('A'))
        with self.assertRaises(ValueError):
            rv.decide(state, '3', NOW, lambda st, it: None)
        self.assertEqual(len(state['review']['held']), 1)
        with self.assertRaises(ValueError):
            rv.decide({'review': {'held': {}, 'approved': [], 'last_mail': None}}, 'none', NOW, None)

    def test_deciding_twice_is_harmless(self):
        state = self.held_state(news_item('A'))
        rv.decide(state, 'none', NOW, lambda st, it: None)
        out = rv.decide(state, 'none', NOW, lambda st, it: None)
        self.assertEqual(out[0][2], 'already decided')
        self.assertEqual(len(state['review']['approved']), 1)

    def test_rejected_opening_is_not_followed_for_a_rating(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        queue, state = bp.plan(state, [], {1: premise(1), 2: premise(2)}, NOW)
        bp.reject_item(state, queue[0], NOW)
        self.assertEqual(state['fsa_pending'], [])
        self.assertEqual(state.get('fsa_awaiting', {}), {})

    def run_main(self, state, queue, now, mail_ok=True):
        saved = {}
        def save(st, path=None):
            saved['state'] = st
        with mock.patch.object(bp, 'collect_news', return_value=([], [])), \
             mock.patch.object(bp, 'current_premises', return_value={1: premise(1)}), \
             mock.patch.object(bp, 'load_state', return_value=state), \
             sources_off(), \
             mock.patch.object(bp, 'plan', return_value=(queue, state)), \
             mock.patch.object(bp, 'add_lines'), mock.patch.object(bp, 'add_coverage'), \
             mock.patch.object(bp, 'save_state', side_effect=save), \
             mock.patch.object(bp, 'review_mail', side_effect=lambda st, new, n: (
                 [rv.review_state(st)['held'].__setitem__(rv.item_id(i), i) for i in new], mail_ok)[1]
                 if mail_ok else False) as mail, \
             mock.patch.object(bp, 'login'), mock.patch.object(bp, 'send') as send, \
             mock.patch.object(bp, 'datetime') as dt, mock.patch('sys.argv', ['x']):
            dt.now.return_value = now
            self.assertEqual(bp.main(), 0)
        return send, mail

    def test_first_week_holds_new_posts_and_sends_only_approved(self):
        noon = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        approved = news_item('Approved one', 'https://ap')
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [approved], 'last_mail': None}}
        new = news_item('Brand new', 'https://new')
        send, mail = self.run_main(state, [new], noon)
        self.assertEqual([c.args[1]['title'] for c in send.call_args_list], ['Approved one'])
        self.assertEqual(state['review']['approved'], [])
        self.assertIn(rv.item_id(new), state['review']['held'])
        mail.assert_called_once()

    def test_held_drafts_not_drafted_again(self):
        noon = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        held = news_item('Held one', 'https://h')
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {rv.item_id(held): held}, 'approved': [], 'last_mail': None}}
        send, mail = self.run_main(state, [dict(held)], noon)
        send.assert_not_called()
        mail.assert_not_called()

    def test_failed_mail_holds_nothing(self):
        noon = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, mail = self.run_main(state, [news_item('New')], noon, mail_ok=False)
        self.assertEqual(state['review']['held'], {})
        send.assert_not_called()

    def test_after_the_week_new_posts_go_out_directly(self):
        noon = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, mail = self.run_main(state, [news_item('Later', 'https://l')], noon)
        self.assertEqual([c.args[1]['title'] for c in send.call_args_list], ['Later'])
        mail.assert_not_called()

    def test_nothing_posts_outside_hours(self):
        night = datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc)
        approved = news_item('Approved one', 'https://ap')
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [approved], 'last_mail': None}}
        send, _ = self.run_main(state, [], night)
        send.assert_not_called()
        self.assertEqual(len(state['review']['approved']), 1)

    def test_weather_posts_at_half_five_before_posting_hours(self):
        half_five = datetime(2026, 12, 6, 5, 30, tzinfo=timezone.utc)
        weather = {'kind': 'weather', 'for': '2026-12-06', 'text': 'x', 'tags': [], 'url': None}
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, _ = self.run_main(state, [news_item('Story', 'https://s'), dict(weather)], half_five)
        self.assertEqual([c.args[1]['kind'] for c in send.call_args_list], ['weather'])

    def test_approved_weather_posts_before_posting_hours_in_review(self):
        half_five = datetime(2026, 12, 1, 5, 30, tzinfo=timezone.utc)
        weather = {'kind': 'weather', 'for': '2026-12-01', 'text': 'x', 'tags': [], 'url': None}
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [news_item('Approved', 'https://a'), weather],
                            'last_mail': None}}
        send, _ = self.run_main(state, [], half_five)
        self.assertEqual([c.args[1]['kind'] for c in send.call_args_list], ['weather'])
        self.assertEqual(len(state['review']['approved']), 1)

    def test_review_mail_covers_food_premises_drafts(self):
        _, state = bp.plan(None, [], {1: premise(1)}, NOW)
        queue, state = bp.plan(state, [], {1: premise(1), 2: premise(2, 'JOVA')}, NOW)
        sent = {}
        with mock.patch.object(rv, 'mail', side_effect=lambda rows, previews: sent.update(rows=rows) or True), \
             mock.patch.object(rv, 'preview_png', return_value=None), \
             mock.patch.object(bp, 'card_image', return_value=None):
            self.assertTrue(bp.review_mail(state, queue, NOW))
        self.assertEqual(sent['rows'][0][1]['card'][0], 'JOVA')
        self.assertIn(rv.item_id(queue[0]), state['review']['held'])

    def test_mail_refuses_outside_the_bot(self):
        # The test runner's argv[0] is not brockley_post.py, so a real send is refused.
        with mock.patch.object(rv.subprocess, 'run') as run:
            self.assertFalse(rv.mail([('news:x', news_item(), 'text')], {}, send=rv.subprocess.run))
        run.assert_not_called()

    def test_flood_skips_review_and_hours(self):
        night = datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc)
        flood = bp.flood_item({'floodAreaID': '064FWF43Lewisham', 'severityLevel': 2,
                               'timeSeverityChanged': '2026-11-30T01:50:00Z', 'description': 'Ravensbourne at Lewisham'})
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [], 'floods': {},
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, mail = self.run_main(state, [flood, news_item('Story', 'https://s')], night)
        self.assertEqual([c.args[1]['kind'] for c in send.call_args_list], ['flood'])
        self.assertEqual(state['floods'], {'064FWF43Lewisham': 2})
        self.assertNotIn(rv.item_id(flood), state['review']['held'])

    def test_tfl_skips_review_and_hours(self):
        tfl = {'kind': 'roadworks', 'for': 'TIMS-1', 'text': 'x', 'tags': [], 'url': 'https://t', 'card': ('a', 'b', '')}
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, _ = self.run_main(state, [dict(tfl), news_item('Story', 'https://s')],
                                datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc))
        self.assertEqual([c.args[1]['kind'] for c in send.call_args_list], ['roadworks'])
        self.assertNotIn('roadworks:TIMS-1', state['review']['held'])
        self.assertEqual(state['roadworks'], ['TIMS-1'])

    def test_templated_kinds_skip_review_but_keep_posting_hours(self):
        police = {'kind': 'police', 'ward': 'Brockley', 'for': 'Brockley:2026-09', 'text': 'x',
                  'tags': [], 'url': 'https://p'}
        news = news_item('Story', 'https://s')
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [], 'last_mail': None}}
        send, _ = self.run_main(state, [dict(police), news],
                                datetime(2026, 11, 30, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(send.call_args_list, [])
        self.assertNotIn(rv.item_id(police), state['review']['held'])
        self.assertIn(rv.item_id(news), state['review']['held'])
        state['review']['held'].clear()
        send, _ = self.run_main(state, [dict(police), news],
                                datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
        self.assertEqual([c.args[1]['kind'] for c in send.call_args_list], ['police'])
        self.assertNotIn(rv.item_id(police), state['review']['held'])
        self.assertIn(rv.item_id(news), state['review']['held'])

    def test_review_ends_on_5_december_london(self):
        self.assertTrue(rv.in_review(datetime(2026, 12, 4, 23, 59, tzinfo=timezone.utc)))
        self.assertFalse(rv.in_review(datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)))


class TestScheduled(unittest.TestCase):
    WEATHER = {'daily': {'time': ['2026-11-30'], 'weather_code': [63], 'temperature_2m_max': [10.6],
                         'temperature_2m_min': [5.1], 'precipitation_probability_max': [100],
                         'sunrise': ['2026-11-30T07:41'], 'sunset': ['2026-11-30T15:56'],
                         'wind_speed_10m_max': [14.3]}}

    def test_weather_item(self):
        import json
        it = bp.weather_item(NOW, lambda url: json.dumps(self.WEATHER))
        self.assertEqual(it['text'], 'Forecast for Monday, 30 November:\n\n🌡️ High 11°C, low 5°C\n🌧️ Rain\n'
                                     '☔ 100% chance of rain\n🍃 Wind up to 14 m.p.h.\n\n'
                                     '🌅 Sunrise 7:41 a.m.\n🌇 Sunset 3:56 p.m.')
        self.assertEqual((it['for'], it['tags'], it['url']), ('2026-11-30', ['Brockley', 'Lewisham'], None))
        self.assertTrue(bp.post_text(it).build_text().endswith('3:56 p.m.\n\n#Brockley #Lewisham'))
        self.assertEqual((bp.card_fields(it), bp.card_image(it, '')), (('', '', ''), None))
        self.assertIsNone(bp.weather_item(NOW, lambda url: None))
        self.assertIsNone(bp.weather_item(NOW, lambda url: '{"daily": {}}'))

    def test_clock(self):
        self.assertEqual([bp.clock(f'2026-11-30T{t}') for t in ('00:05', '07:41', '12:00', '15:56')],
                         ['12:05 a.m.', '7:41 a.m.', '12:00 p.m.', '3:56 p.m.'])

    def test_property_period(self):
        from datetime import date
        self.assertEqual(bp.property_period(date(2026, 12, 1)),
                         ('2026-08', 'June to August 2026', ('2026-06-01', '2026-09-01'),
                          ('2025-06-01', '2025-09-01')))
        self.assertEqual(bp.property_period(date(2027, 2, 1))[:2], ('2026-10', 'August to October 2026'))
        self.assertEqual(bp.property_period(date(2027, 4, 1))[:3],
                         ('2026-12', 'October to December 2026', ('2026-10-01', '2027-01-01')))
        self.assertEqual(bp.property_period(date(2027, 5, 1))[1], 'November 2026 to January 2027')

    def test_property_item(self):
        now_sales = [(400000, 'flat-maisonette', True, 'Breakspears Road'),
                     (500000, 'flat-maisonette', False, 'Breakspears Road'),
                     (800000, 'terraced', False, 'Wickham Road'),
                     (9000000, 'otherPropertyType', True, 'Breakspears Road')]
        then_sales = [(450000, 'flat-maisonette', False, 'X'), (700000, 'semi-detached', False, 'Y')]
        it = bp.property_item(datetime(2026, 12, 1, 10, tzinfo=timezone.utc),
                              lambda s, e: now_sales if s.startswith('2026') else then_sales)
        self.assertEqual(it['text'], 'Home sales in SE4, June to August 2026:\n\n🏠 3 sales, median £500,000\n'
                                     '📉 Down 13 percent on 2025’s £575,000 (2 sales)\n'
                                     '📆 Down 13 percent on 2016’s £575,000 (2 sales)\n\n'
                                     '🏢 Flats: 2 at £450,000\n🏡 Houses: 1 at £800,000 (1 terraced)\n'
                                     '🏗️ New builds: 1')                # 'other' types are not counted
        self.assertEqual((it['for'], it['draw']['flats'], it['draw']['houses']),
                         ('2026-08', (2, 450000), (1, 800000)))
        self.assertIn('Open Government Licence', it['card'][1])
        self.assertNotIn('Flats', it['card'][1])
        self.assertEqual(it['card'][0], 'HM Land Registry price paid data')
        self.assertIsNone(bp.property_item(NOW, lambda s, e: None))
        self.assertIsNone(bp.property_item(NOW, lambda s, e: []))

    def property_text(self, sales):
        return bp.property_item(datetime(2026, 12, 1, 10, tzinfo=timezone.utc),
                                lambda s, e: sales if s.startswith('2026') else [])['text']

    def test_busiest_street_needs_three_or_more_and_no_tie(self):
        four = [(500000, 'terraced', False, 'Breakspears Road')] * 4
        self.assertIn('📍 Most sales: Breakspears Road, 4', self.property_text(four))
        three = [(500000, 'terraced', False, 'Breakspears Road')] * 3
        self.assertIn('📍 Most sales: Breakspears Road, 3', self.property_text(three))
        two = [(500000, 'terraced', False, 'Breakspears Road')] * 2
        self.assertNotIn('Most sales', self.property_text(two))
        tie = four + [(500000, 'terraced', False, 'Wickham Road')] * 4
        self.assertNotIn('Most sales', self.property_text(tie))

    def test_ten_years_back_asks_for_the_same_months(self):
        asked = []

        def sales_for(s, e):
            asked.append((s, e))
            return [(500000, 'terraced', False, 'X')] if s.startswith('2026') else [(250000, 'terraced', False, 'Y')]
        text = bp.property_item(datetime(2026, 12, 1, 10, tzinfo=timezone.utc), sales_for)['text']
        self.assertEqual(asked[2], ('2016-06-01', '2016-09-01'))
        self.assertIn('📆 Up 100 percent on 2016’s £250,000 (1 sales)', text)

    def test_a_failed_ten_year_query_leaves_the_line_out(self):
        def sales_for(s, e):
            if s.startswith('2016'):
                return None
            return [(500000, 'terraced', False, 'X')]
        it = bp.property_item(datetime(2026, 12, 1, 10, tzinfo=timezone.utc), sales_for)
        self.assertNotIn('📆', it['text'])
        self.assertIn('📈 Unchanged on 2025', it['text'])

    def test_no_year_earlier_line_without_sales_then(self):
        text = self.property_text([(500000, 'flat-maisonette', False, 'X')])
        self.assertNotIn('percent', text)
        self.assertIn('🏗️ New builds: none', text)

    def test_a_long_month_drops_street_then_new_builds(self):
        long = [(500000, k, False, 'Breakspears Road') for k in ('terraced', 'semi-detached', 'detached')] * 2
        with mock.patch.object(bp, 'POST_LIMIT', 200):
            text = self.property_text(long)
        self.assertNotIn('Most sales', text)
        self.assertIn('New builds', text)
        with mock.patch.object(bp, 'POST_LIMIT', 170):
            text = self.property_text(long)
        self.assertNotIn('New builds', text)
        self.assertTrue(text.endswith('2 detached)'))

    def test_se4_sales_keeps_standard_se4_sales_only(self):
        import json
        def row(pc, p, t, cat):
            return {'pc': {'value': pc}, 'p': {'value': str(p)},
                    'type': {'value': 'http://landregistry.data.gov.uk/def/common/' + t},
                    'cat': {'value': 'http://landregistry.data.gov.uk/def/ppi/' + cat}}
        out = json.dumps({'results': {'bindings': [
            row('SE4 1AA', 500000, 'terraced', 'standardPricePaidTransaction'),
            row('SE4 1AB', 900000, 'terraced', 'additionalPricePaidTransaction'),
            row('SE13 5AA', 400000, 'flat-maisonette', 'standardPricePaidTransaction'),
            dict(row('SE4 2BB', 600000, 'flat-maisonette', 'standardPricePaidTransaction'),
                 nb={'value': 'true'}, st={'value': 'BREAKSPEARS ROAD'})]}})
        got = bp.se4_sales('2026-06-01', '2026-09-01', runner=lambda *a, **k: mock.Mock(stdout=out))
        self.assertEqual(got, [(500000, 'terraced', False, ''), (600000, 'flat-maisonette', True, 'Breakspears Road')])
        self.assertIsNone(bp.se4_sales('a', 'b', runner=lambda *a, **k: mock.Mock(stdout='')))

    def schedule(self, state, when, held=()):
        queue = []
        bp.add_scheduled(state, queue, when, set(held),
                         weather=lambda now: {'kind': 'weather', 'for': now.astimezone(bp.LONDON).date().isoformat()},
                         homes=lambda now: {'kind': 'property', 'for': 'K'})
        return [i['kind'] for i in queue]

    def test_due_times(self):
        early = datetime(2026, 12, 1, 5, 29, tzinfo=timezone.utc)
        half_five = datetime(2026, 12, 1, 5, 30, tzinfo=timezone.utc)
        summer = datetime(2026, 7, 1, 4, 30, tzinfo=timezone.utc)     # 5:30 British summer time
        eight = datetime(2026, 12, 1, 8, 7, tzinfo=timezone.utc)
        ten = datetime(2026, 12, 1, 10, 7, tzinfo=timezone.utc)
        self.assertEqual(self.schedule({}, early), [])
        self.assertEqual(self.schedule({}, half_five), ['weather'])
        self.assertEqual(self.schedule({}, summer), ['weather'])
        self.assertEqual(self.schedule({}, eight), ['weather'])
        self.assertEqual(self.schedule({}, ten), ['property', 'weather'])
        self.assertEqual(self.schedule({'weather_for': '2026-12-01', 'property_for': '2026-08'}, ten), [])
        self.assertEqual(self.schedule({}, ten, held={'weather:2026-12-01', 'property:2026-08'}), [])

    def test_posting_records_them(self):
        state = {'posted': {}}
        bp.mark_posted(state, {'kind': 'weather', 'for': '2026-12-01'}, NOW)
        bp.reject_item(state, {'kind': 'property', 'for': '2026-08'}, NOW)
        self.assertEqual((state['weather_for'], state['property_for']), ('2026-12-01', '2026-08'))

    def test_review_ids_and_card(self):
        it = {'kind': 'property', 'for': '2026-08', 'card': ('T', 'D', ''), 'draw': {'mode': 'property'}}
        self.assertEqual((rv.item_id(it), rv.item_id({'kind': 'weather', 'for': '2026-12-01'})),
                         ('property:2026-08', 'weather:2026-12-01'))
        self.assertEqual(bp.card_fields(it), ('T', 'D', ''))
        self.assertEqual(bp.card_image(it, '', renderer=lambda info: info['mode'].encode()), b'property')

    def test_weather_sends_without_a_card(self):
        client = mock.Mock()
        bp.send(client, {'kind': 'weather', 'text': 'Monday\n\n☀️ Clear sky', 'tags': ['Brockley'], 'url': None})
        self.assertNotIn('embed', client.send_post.call_args.kwargs)
        self.assertEqual(client.send_post.call_args.kwargs['text'].build_text(),
                         'Monday\n\n☀️ Clear sky\n\n#Brockley')

    def test_weather_emoji(self):
        self.assertEqual([bp.weather_emoji(c) for c in (0, 2, 3, 45, 61, 73, 81, 95)],
                         ['☀️', '⛅', '☁️', '🌫️', '🌧️', '🌨️', '🌦️', '⛈️'])

    def test_stale_approved_weather_not_posted(self):
        noon = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        old = {'kind': 'weather', 'for': '2026-11-29', 'text': 'x', 'tags': [], 'url': 'u', 'card': ('t', 'd', '')}
        state = {'posted': {}, 'fsa_seen': [1], 'fsa_pending': [], 'recent': [],
                 'review': {'held': {}, 'approved': [old], 'last_mail': None}}
        send, _ = TestReview.run_main(self, state, [], noon)
        send.assert_not_called()
        self.assertEqual((state['review']['approved'], state['weather_for']), ([], '2026-11-29'))


class TestReposts(unittest.TestCase):
    SINCE = '2026-11-28T12:00:00+00:00'
    BOTH = {'calicolibraries.com': SINCE, 'transpontine.bsky.social': SINCE}

    def feed(self, *posts, who='calico'):
        import json
        out = []
        for uri, when, text, *reason in posts:
            entry = {'post': {'uri': f'at://did:plc:{who}/app.bsky.feed.post/{uri}', 'cid': 'cid' + uri,
                              'record': {'createdAt': when, 'text': text}}}
            if reason and reason[0] == 'repost':
                entry['reason'] = {'$type': 'app.bsky.feed.defs#reasonRepost'}
            elif reason:                                  # ('reply', parent rkey)
                parent = {'uri': f'at://did:plc:{who}/app.bsky.feed.post/{reason[1]}', 'cid': 'cid' + reason[1]}
                entry['post']['record']['reply'] = {'parent': parent, 'root': parent}
            out.append(entry)
        return json.dumps({'feed': list(reversed(out))})

    def feeds(self, calico='{"feed": []}', transpontine='{"feed": []}'):
        return lambda url: calico if 'calicolibraries' in url else transpontine

    def test_first_check_records_time_and_reposts_nothing(self):
        state, queue = {}, []
        bp.add_reposts(state, queue, NOW, set(), fetcher=lambda url: self.fail('fetched'))
        self.assertEqual((queue, state['repost_since']),
                         ([], {h: NOW.isoformat() for h in bp.REPOSTS}))

    def test_new_account_seeds_alone(self):
        state, queue = {'repost_since': {'calicolibraries.com': self.SINCE}}, []
        calico = self.feed(('a', '2026-11-29T10:00:00Z', 'Crofton Park Library closed on Monday'))
        bp.add_reposts(state, queue, NOW, set(), fetcher=lambda url: (
            calico if 'calicolibraries' in url else self.fail('fetched transpontine')))
        self.assertEqual([i['name'] for i in queue], ['Calico Libraries'])
        self.assertEqual(state['repost_since']['transpontine.bsky.social'], NOW.isoformat())

    def test_only_new_crofton_park_posts(self):
        state, queue = {'repost_since': dict(self.BOTH)}, []
        bp.add_reposts(state, queue, NOW, set(), fetcher=self.feeds(calico=self.feed(
            ('old', '2026-11-20T10:00:00Z', 'Zines at Crofton Park Library'),
            ('a', '2026-11-29T10:00:00Z', 'Crofton Park Library closed on Monday'),
            ('b', '2026-11-29T11:00:00Z', 'New books at Forest Hill'),
            ('c', '2026-11-29T12:00:00Z', 'Crofton Park book club', 'repost'),
            ('d', '2026-11-30T09:00:00Z', 'Book club at crofton  park tonight'))))
        self.assertEqual([i['for'].rsplit('/', 1)[1] for i in queue], ['a', 'd'])
        self.assertEqual(queue[0]['url'], 'https://bsky.app/profile/calicolibraries.com/post/a')
        self.assertTrue(queue[0]['text'].startswith('Repost of Calico Libraries (@calicolibraries.com):'))
        self.assertEqual(rv.item_id(queue[0]), 'repost:' + queue[0]['for'])

    def test_transpontine_posts_naming_the_area(self):
        state, queue = {'repost_since': dict(self.BOTH)}, []
        bp.add_reposts(state, queue, NOW, set(), fetcher=self.feeds(transpontine=self.feed(
            ('a', '2026-11-29T10:00:00Z', 'New track namechecks barbers at Brockley cross'),
            ('b', '2026-11-29T11:00:00Z', 'Critical Mass on New Cross Road tonight'),
            ('c', '2026-11-29T12:00:00Z', 'Telegraph Hill Festival events this month'),
            ('d', '2026-11-29T13:00:00Z', 'Brockley Max is back', 'repost'),
            ('e', '2026-11-29T14:00:00Z', 'Gig at the Rivoli in Crofton Park'), who='tp')))
        self.assertEqual([i['for'].rsplit('/', 1)[1] for i in queue], ['a', 'c', 'e'])
        self.assertEqual(queue[0]['url'], 'https://bsky.app/profile/transpontine.bsky.social/post/a')
        self.assertTrue(queue[0]['text'].startswith('Repost of Transpontine (@transpontine.bsky.social):'))
        self.assertEqual({i['name'] for i in queue}, {'Transpontine'})

    def test_done_and_held_are_skipped(self):
        uri = 'at://did:plc:calico/app.bsky.feed.post/a'
        feed = self.feeds(calico=self.feed(('a', '2026-11-29T10:00:00Z', 'Crofton Park Library closed')))
        for state, held in (({'repost_since': dict(self.BOTH), 'repost_done': [uri]}, set()),
                            ({'repost_since': dict(self.BOTH)}, {'repost:' + uri})):
            queue = []
            bp.add_reposts(state, queue, NOW, held, fetcher=feed)
            self.assertEqual(queue, [])

    def test_unreadable_feed_queues_nothing(self):
        queue = []
        bp.add_reposts({'repost_since': dict(self.BOTH)}, queue, NOW, set(), fetcher=lambda url: None)
        self.assertEqual(queue, [])

    def test_one_unreadable_feed_does_not_stop_the_other(self):
        queue = []
        tp = self.feed(('a', '2026-11-29T10:00:00Z', 'Hilly Fields stone circle at dawn'), who='tp')
        bp.add_reposts({'repost_since': dict(self.BOTH)}, queue, NOW, set(),
                       fetcher=self.feeds(calico=None, transpontine=tp))
        self.assertEqual([i['name'] for i in queue], ['Transpontine'])

    def test_send_reposts_and_marks_done(self):
        item = {'kind': 'repost', 'for': 'at://x/app.bsky.feed.post/a', 'cid': 'c1', 'text': 't', 'tags': []}
        client = mock.Mock()
        bp.send(client, item)
        client.repost.assert_called_once_with('at://x/app.bsky.feed.post/a', 'c1')
        client.send_post.assert_not_called()
        state = {'posted': {}}
        bp.mark_posted(state, item, NOW)
        self.assertEqual(state['repost_done'], ['at://x/app.bsky.feed.post/a'])
        self.assertEqual((bp.card_fields(item), bp.card_image(item, '')), (('', '', ''), None))

    def test_thread_updates_follow_a_reposted_notice(self):
        se = {'serailway.bsky.social': self.SINCE}
        feed = self.feed(('n', '2026-11-29T13:26:00Z', 'NEW: signalling fault at #Lewisham'),
                         ('u1', '2026-11-29T15:28:00Z', 'ONGOING: trains still cannot stop', 'reply', 'n'),
                         ('u2', '2026-11-29T20:12:00Z', 'CLEARED: trains back to normal', 'reply', 'u1'),
                         ('x', '2026-11-29T21:05:00Z', 'UPDATE: Slade Green train moving', 'reply', 'other'),
                         who='se')
        # The notice and its whole thread in one run, in order; a reply to a
        # post never reposted is skipped though it is Southeastern's own.
        queue = []
        bp.add_reposts({'repost_since': dict(se)}, queue, NOW, set(), fetcher=lambda url: feed)
        self.assertEqual([i['for'].rsplit('/', 1)[1] for i in queue], ['n', 'u1', 'u2'])
        # A later run: the notice is done, so its updates still follow.
        queue = []
        bp.add_reposts({'repost_since': dict(se), 'repost_done': ['at://did:plc:se/app.bsky.feed.post/n']},
                       queue, NOW, set(), fetcher=lambda url: feed)
        self.assertEqual([i['for'].rsplit('/', 1)[1] for i in queue], ['u1', 'u2'])

    def test_thread_updates_of_a_notice_not_reposted_are_skipped(self):
        # The 29 November signalling fault: the notice was rejected in review
        # (not in repost_done) and is now older than the account's first check.
        se = {'serailway.bsky.social': '2026-11-29T14:00:00+00:00'}
        feed = self.feed(('n', '2026-11-29T13:26:00Z', 'NEW: signalling fault at #Lewisham'),
                         ('u1', '2026-11-29T15:28:00Z', 'ONGOING: Lewisham still skipped', 'reply', 'n'),
                         who='se')
        queue = []
        bp.add_reposts({'repost_since': dict(se)}, queue, NOW, set(), fetcher=lambda url: feed)
        self.assertEqual(queue, [])
        # Rejected in review: recorded in repost_done, but its thread is not followed.
        state = {'repost_since': dict(se), 'posted': {}}
        bp.reject_item(state, {'kind': 'repost', 'for': 'at://did:plc:se/app.bsky.feed.post/n'}, NOW)
        self.assertIn('at://did:plc:se/app.bsky.feed.post/n', state['repost_done'])
        bp.add_reposts(state, queue, NOW, set(), fetcher=lambda url: feed)
        self.assertEqual(queue, [])

    def test_thread_rule_holds_for_every_account(self):
        for handle in bp.REPOSTS:
            who = handle.split('.')[0]
            feed = self.feed(('u', '2026-11-29T15:00:00Z', 'zzz', 'reply', 'n'), who=who)
            queue = []
            bp.add_reposts({'repost_since': {h: self.SINCE for h in bp.REPOSTS},
                            'repost_done': [f'at://did:plc:{who}/app.bsky.feed.post/n']},
                           queue, NOW, set(), fetcher=lambda url, h=handle, f=feed: f if h in url else '{"feed": []}')
            self.assertEqual([i['for'].rsplit('/', 1)[1] for i in queue], ['u'], handle)

    def test_reposts_skip_the_review_week(self):
        # His call, 30 November 2026: reposts go out at once during the review.
        self.assertNotIn('repost', rv.REVIEWED_KINDS)
        self.assertIn('repost', bp.URGENT_KINDS)    # and posting hours


class TestAir(unittest.TestCase):
    # NOW is 28 November 2026, 12:00 GMT.
    def reading(self, *species, bulletin='2026-11-28 11:00:00', key='species'):
        import json
        sp = [{'@SpeciesName': name, '@SpeciesCode': name[:4], '@AirQualityIndex': str(i),
               '@AirQualityBand': band} for name, i, band in species]
        return json.dumps({'HourlyAirQualityIndex': {'LocalAuthority': {'Site': {
            '@SiteCode': 'HP1', '@BulletinDate': bulletin, key: sp}}}})

    def run_air(self, state, text, now=NOW, held=()):
        queue = []
        bp.add_air(state, queue, now, set(held), fetcher=lambda url: text)
        return queue

    LOW = (('Nitrogen Dioxide', 1, 'Low'), ('PM2.5 Particulate', 3, 'Low'))
    MODERATE = (('Nitrogen Dioxide', 2, 'Low'), ('PM2.5 Particulate', 5, 'Moderate'))

    def test_reading_takes_the_worst_and_skips_no_data(self):
        r = bp.air_reading(self.reading(('Ozone', 2, 'Low'), ('PM10 Particulate', 0, 'No data'),
                                        ('PM2.5 Particulate', 4, 'Moderate'), key='Species'), NOW)
        self.assertEqual((r['band'], r['index'], r['pollutants']), ('Moderate', 4, ['PM2.5 Particulate']))
        self.assertIsNone(bp.air_reading(self.reading(('PM10 Particulate', 0, 'No data')), NOW))
        self.assertIsNone(bp.air_reading('<html>', NOW))
        self.assertIsNone(bp.air_reading(self.reading(*self.LOW, bulletin='2026-11-28 04:00:00'), NOW))

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_air(state, self.reading(*self.MODERATE)), [])
        self.assertEqual(state['air'], {'band': 'Moderate', 'low_since': None})

    def test_rise_posts_once(self):
        state = {'air': {'band': 'Low', 'low_since': None}}
        q = self.run_air(state, self.reading(*self.MODERATE))
        self.assertEqual(len(q), 1)
        self.assertEqual(q[0]['text'], '🟠 Air pollution at Honor Oak Park is moderate, index 5 of 10, '
                                       'from PM2.5 particulate.')
        self.assertEqual(q[0]['url'], bp.AIR_LINK)
        self.assertIn('air', bp.URGENT_KINDS)
        self.assertEqual(rv.item_id(q[0]), 'air:' + q[0]['for'])
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(self.run_air(state, self.reading(*self.MODERATE)), [])

    def test_higher_band_posts_again_and_a_fall_to_moderate_does_not(self):
        state = {'air': {'band': 'Moderate', 'low_since': None}}
        q = self.run_air(state, self.reading(('PM2.5 Particulate', 8, 'High'), ('PM10 Particulate', 8, 'High')))
        self.assertTrue(q[0]['text'].startswith('🔴 Air pollution at Honor Oak Park is high, index 8 of 10, '
                                                'from PM2.5 particulate and PM10 particulate.'))
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(self.run_air(state, self.reading(*self.MODERATE)), [])
        self.assertEqual(state['air']['band'], 'High')

    def test_back_to_low_waits_and_a_flicker_resets(self):
        def at(t, species):                   # a bulletin an hour before the run, as London writes it
            return self.reading(*species, bulletin=(t - timedelta(hours=1)).astimezone(bp.LONDON)
                                .strftime('%Y-%m-%d %H:%M:%S'))
        state = {'air': {'band': 'Moderate', 'low_since': None}}
        self.assertEqual(self.run_air(state, at(NOW, self.LOW)), [])
        self.assertEqual(state['air']['low_since'], NOW.isoformat())
        later = NOW + timedelta(hours=1)
        self.assertEqual(self.run_air(state, at(later, self.MODERATE), later), [])
        self.assertIsNone(state['air']['low_since'])
        t = NOW + timedelta(hours=2)
        self.assertEqual(self.run_air(state, at(t, self.LOW), t), [])
        almost = t + timedelta(hours=bp.AIR_CLEAR_HOURS - 1)
        self.assertEqual(self.run_air(state, at(almost, self.LOW), almost), [])
        t2 = t + timedelta(hours=bp.AIR_CLEAR_HOURS)
        q = self.run_air(state, at(t2, self.LOW), t2)
        self.assertEqual(q[0]['text'], '✅ Air pollution at Honor Oak Park is back to low.')
        bp.mark_posted(state, q[0], t2)
        self.assertEqual(state['air'], {'band': 'Low', 'low_since': None})
        t3 = t2 + timedelta(hours=1)
        self.assertEqual(self.run_air(state, at(t3, self.LOW), t3), [])

    def test_a_spell_waits_a_full_day(self):
        self.assertEqual(bp.AIR_CLEAR_HOURS, 24)

    def test_low_when_nothing_announced_posts_nothing(self):
        state = {'air': {'band': 'Low', 'low_since': None}}
        self.assertEqual(self.run_air(state, self.reading(*self.LOW)), [])
        self.assertIsNone(state['air']['low_since'])

    def test_unreadable_changes_nothing(self):
        state = {'air': {'band': 'Moderate', 'low_since': None}}
        self.assertEqual(self.run_air(state, None), [])
        self.assertEqual(state['air'], {'band': 'Moderate', 'low_since': None})

    def test_held_draft_not_queued_again(self):
        state = {'air': {'band': 'Low', 'low_since': None}}
        item = bp.air_item(bp.air_reading(self.reading(*self.MODERATE), NOW))
        self.assertEqual(self.run_air(state, self.reading(*self.MODERATE), held={'air:' + item['for']}), [])


class TestFloods(unittest.TestCase):
    def warning(self, area='064FWF43Lewisham', level=3, when='2026-11-30T15:15:00'):     # the feed gives no zone
        return {'floodAreaID': area, 'severityLevel': level, 'timeSeverityChanged': when,
                'description': 'Ravensbourne at Lewisham, Including Ladywell, London Borough of Lewisham'}

    def feed(self, *warnings):
        import json
        return lambda url: json.dumps({'items': list(warnings)})

    def run_floods(self, state, *warnings):
        queue = []
        bp.add_floods(state, queue, NOW, set(), fetcher=self.feed(*warnings))
        return queue

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_floods(state, self.warning()), [])
        self.assertEqual(state['floods'], {'064FWF43Lewisham': 3})

    def test_new_warning_and_text(self):
        q = self.run_floods({'floods': {}}, self.warning(), self.warning(area='064FWF43Catford'))
        self.assertEqual(len(q), 1)                                   # Catford is not watched
        self.assertEqual(q[0]['text'], '🟡 Flood alert: Ravensbourne at Lewisham and Ladywell'
                                       '\n\nFlooding is possible. Be prepared.'
                                       '\n\n30 November, 3:15 p.m.')
        self.assertEqual((q[0]['tags'], q[0]['url']), (['Ladywell', 'Lewisham'],
                         'https://check-for-flooding.service.gov.uk/target-area/064FWF43Lewisham'))

    def test_same_level_is_quiet_and_change_posts(self):
        state = {'floods': {'064FWF43Lewisham': 3}}
        self.assertEqual(self.run_floods(state, self.warning()), [])
        q = self.run_floods(state, self.warning(level=2))
        self.assertTrue(q[0]['text'].startswith('🟠 Flood warning:'))
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(state['floods'], {'064FWF43Lewisham': 2})

    def test_lifted_posts_only_if_announced(self):
        self.assertEqual(self.run_floods({'floods': {}}, self.warning(level=4)), [])
        q = self.run_floods({'floods': {'064FWF43Lewisham': 3}}, self.warning(level=4))
        self.assertEqual(q[0]['text'], '✅ Flood alert no longer in force: Ravensbourne at Lewisham and Ladywell'
                                       '\n\nThe Environment Agency has lifted it.')      # no time

    def test_lifted_names_the_level_announced(self):
        for was, name in ((1, 'Severe flood warning'), (2, 'Flood warning'), (3, 'Flood alert')):
            q = self.run_floods({'floods': {'064FWF43Lewisham': was}}, self.warning(level=4))
            self.assertTrue(q[0]['text'].startswith(f'✅ {name} no longer in force: '), q[0]['text'])

    def test_times_without_a_zone_are_london(self):
        self.assertEqual(bp.london_when('2026-12-20T08:49:00'), '20 December, 8:49 a.m.')
        self.assertEqual(bp.london_when('2026-07-20T08:49:00'), '20 July, 8:49 a.m.')
        self.assertEqual(bp.london_when('2026-07-20T08:49:00Z'), '20 July, 9:49 a.m.')

    def test_gone_from_feed_is_forgotten(self):
        state = {'floods': {'064FWF43Lewisham': 4}}
        self.assertEqual(self.run_floods(state), [])
        self.assertEqual(state['floods'], {})

    def test_unreadable_feed_changes_nothing(self):
        state = {'floods': {'064FWF43Lewisham': 3}}
        queue = []
        bp.add_floods(state, queue, NOW, set(), fetcher=lambda url: None)
        self.assertEqual((queue, state['floods']), ([], {'064FWF43Lewisham': 3}))

    def test_card_and_review_id(self):
        it = bp.flood_item(self.warning())
        self.assertEqual(bp.card_fields(it)[0], 'Ravensbourne at Lewisham and Ladywell: flood information')
        self.assertIsNone(bp.card_image(it, ''))
        self.assertEqual(rv.item_id(it), 'flood:064FWF43Lewisham:3:2026-11-30T15:15:00')


MET_FEED_XML = ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
                '<title>Met Office Warnings Feed</title>'
                '<link rel="self" type="application/atom+xml" href="https://x/nswws/v1.1/objects/feed/"/>'
                '<link rel="related" type="application/vnd.geo+json" href="https://x/nswws/v1.1/objects/issued/s1/"/>'
                '</feed>')
# A square around Brockley station (51.4645, -0.0375) and one far away in Cumbria.
LONDON_BOX = [[[-0.2, 51.3], [0.1, 51.3], [0.1, 51.6], [-0.2, 51.6], [-0.2, 51.3]]]
CUMBRIA_BOX = [[[-3.5, 54.2], [-2.5, 54.2], [-2.5, 55.0], [-3.5, 55.0], [-3.5, 54.2]]]


def met_feature(wid='aaaa-1', level='YELLOW', kinds=('WIND',), rings=LONDON_BOX, areas=(), status='ISSUED',
                start='2026-11-30T03:00:00Z', end='2026-12-01T12:30:00Z',
                headline='Strong winds may bring some disruption on Monday'):
    return {'type': 'Feature',
            'geometry': {'type': 'Polygon', 'coordinates': rings} if rings else None,
            'properties': {'warningId': wid, 'warningLevel': level, 'weatherType': list(kinds),
                           'warningStatus': status, 'warningHeadline': headline,
                           'validFromDate': start, 'validToDate': end,
                           'affectedAreas': [{'regionName': r, 'regionCode': 'X', 'subRegions': list(s)}
                                             for r, s in areas]}}


class TestMetWarnings(unittest.TestCase):
    def fetcher(self, *features, feed=MET_FEED_XML, seen=None):
        def f(url, headers=()):
            if seen is not None:
                seen.append((url, headers))
            if url == bp.MET_FEED:
                return feed
            if url == 'https://x/nswws/v1.1/objects/issued/s1/':
                return json.dumps({'type': 'FeatureCollection', 'features': list(features)})
            return None
        return f

    def run_met(self, state, *features):
        queue = []
        bp.add_met_warnings(state, queue, NOW, set(), fetcher=self.fetcher(*features), key='k')
        return queue

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_met(state, met_feature()), [])
        self.assertEqual(state['met_warnings'], {'aaaa-1': 'Yellow'})

    def test_key_goes_in_the_apikey_header_for_feed_and_snapshot(self):
        seen = []
        bp.add_met_warnings({}, [], NOW, set(), fetcher=self.fetcher(met_feature(), seen=seen), key='k')
        self.assertEqual(seen, [(bp.MET_FEED, ('apikey: k',)),
                                ('https://x/nswws/v1.1/objects/issued/s1/', ('apikey: k',))])

    def test_new_warning_text_link_and_outline_filter(self):
        q = self.run_met({'met_warnings': {}}, met_feature(),
                         met_feature(wid='bbbb-2', kinds=('RAIN',), rings=CUMBRIA_BOX))
        self.assertEqual(len(q), 1)                                 # only the outline covering Brockley
        self.assertEqual(q[0]['text'], '🟡 Yellow warning of wind: Strong winds may bring some disruption on '
                                       'Monday\n\nFrom 3 a.m. Monday, 30 November to 12:30 p.m. Tuesday, 1 December'
                                       '\n\nMet Office Weather Warnings')
        self.assertEqual(q[0]['url'], 'https://www.metoffice.gov.uk/weather/warnings-and-advice/uk-warnings'
                                      '#?date=2026-11-30&id=aaaa-1')
        self.assertEqual(q[0]['tags'], ['Lewisham'])

    def test_british_summer_time_and_two_weather_types(self):
        q = self.run_met({'met_warnings': {}}, met_feature(kinds=('RAIN', 'WIND'), start='2026-07-08T11:00:00Z',
                                                           end='2026-07-08T22:59:59Z'))
        self.assertIn('Yellow warning of rain and wind:', q[0]['text'])
        self.assertIn('From 12 p.m. Wednesday, 8 July to 11:59 p.m. Wednesday, 8 July', q[0]['text'])

    def test_hole_in_outline_excludes_brockley(self):
        hole = [[-0.1, 51.4], [0.0, 51.4], [0.0, 51.5], [-0.1, 51.5], [-0.1, 51.4]]
        self.assertEqual(self.run_met({'met_warnings': {}}, met_feature(rings=LONDON_BOX + [hole])), [])

    def test_multipolygon_with_brockley_in_second_part(self):
        f = met_feature()
        f['geometry'] = {'type': 'MultiPolygon', 'coordinates': [CUMBRIA_BOX, LONDON_BOX]}
        self.assertEqual(len(self.run_met({'met_warnings': {}}, f)), 1)

    def test_no_outline_falls_back_to_area_names(self):
        q = self.run_met({'met_warnings': {}},
                         met_feature(wid='l', rings=None, areas=[('London & South East England',
                                                                  ['Greater London', 'Kent'])]),
                         met_feature(wid='k', rings=None, areas=[('London & South East England', ['Kent'])]))
        self.assertEqual([i['id'] for i in q], ['l'])

    def test_same_colour_is_quiet_and_upgrade_posts(self):
        state = {'met_warnings': {'aaaa-1': 'Yellow'}}
        self.assertEqual(self.run_met(state, met_feature()), [])
        q = self.run_met(state, met_feature(level='AMBER'))
        self.assertTrue(q[0]['text'].startswith('🟠 Amber warning of wind:'))
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(state['met_warnings'], {'aaaa-1': 'Amber'})

    def test_gone_from_snapshot_is_forgotten_without_a_post(self):
        state = {'met_warnings': {'aaaa-1': 'Yellow'}}
        self.assertEqual(self.run_met(state), [])
        self.assertEqual(state['met_warnings'], {})

    def test_cancelled_or_unknown_level_is_skipped(self):
        self.assertEqual(self.run_met({'met_warnings': {}}, met_feature(status='CANCELLED'),
                                      met_feature(wid='b', level='GREEN')), [])

    def test_unreadable_feed_snapshot_or_key_changes_nothing(self):
        bads = [self.fetcher(feed=None), self.fetcher(feed='not xml'),
                self.fetcher(feed=MET_FEED_XML.replace('rel="related"', 'rel="other"')),
                lambda url, headers=(): MET_FEED_XML if url == bp.MET_FEED else 'not json',
                lambda url, headers=(): MET_FEED_XML if url == bp.MET_FEED else None]
        for bad in bads:
            state, queue = {'met_warnings': {'aaaa-1': 'Yellow'}}, []
            bp.add_met_warnings(state, queue, NOW, set(), fetcher=bad, key='k')
            self.assertEqual((queue, state['met_warnings']), ([], {'aaaa-1': 'Yellow'}))
        state, queue = {'met_warnings': {'aaaa-1': 'Yellow'}}, []
        with mock.patch.object(bp, 'keychain_password', side_effect=RuntimeError('no key')):
            bp.add_met_warnings(state, queue, NOW, set(), fetcher=self.fetcher(met_feature()))
        self.assertEqual((queue, state['met_warnings']), ([], {'aaaa-1': 'Yellow'}))

    def test_long_headline_is_fitted(self):
        text = self.run_met({'met_warnings': {}}, met_feature(headline='word ' * 80))[0]['text']
        self.assertLessEqual(len(text), bp.POST_LIMIT - bp.TAG_LIMIT)

    def test_card_review_id_and_reject(self):
        it = self.run_met({'met_warnings': {}}, met_feature())[0]
        self.assertEqual(bp.card_fields(it)[0], 'Met Office: Yellow warning of wind')
        self.assertIn('Powered by Met Office data', bp.card_fields(it)[1])
        self.assertIsNone(bp.card_image(it, ''))
        self.assertEqual(rv.item_id(it), 'metwarning:aaaa-1:Yellow')
        state = {'posted': {}}
        bp.reject_item(state, it, NOW)
        self.assertEqual(state['met_warnings'], {'aaaa-1': 'Yellow'})


def planning_hit(pid, site, desc, valid, decided=None, decision=None, kind='Householder planning permission'):
    return {'_source': {'id': pid, 'site_name': site, 'description': desc, 'valid_date': valid,
                        'decision_date': decided, 'decision': decision, 'application_type_full': kind,
                        'url_planning_app': f'https://planning.lewisham.gov.uk/{pid}'}}


class TestPlanning(unittest.TestCase):
    MONDAY = datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)

    def feed(self, *hits):
        import json
        return lambda query: json.dumps({'hits': {'hits': list(hits)}})

    OLD = planning_hit('L-1', '1 OLD ROAD, LONDON, SE4 1AA', 'Schedule 1 application for a rear extension at 1 Old Road, SE4.',
                       '01/10/2026')
    NEW = planning_hit('L-2', '82 MERRITT ROAD, LONDON, SE4 1DX', 'Schedule 1 application for construction of a single '
                       'storey rear extension at 82 Merritt Road, SE4.', '25/11/2026')
    REFUSED = planning_hit('L-3', '99 CROFTON PARK ROAD, LONDON, SE4 1AJ', 'Application for a Lawful Development Certificate',
                           '07/08/2026', '26/11/2026', 'Refused', 'Lawful development: Proposed use')
    ELSEWHERE = planning_hit('L-4', '5 SOME ROAD, LONDON, SE13 1AA', 'Rear extension at 5 Some Road', '26/11/2026')

    def test_first_digest_covers_the_last_week(self):
        state = {}
        it = bp.planning_item(self.MONDAY, state, self.feed(self.OLD, self.NEW, self.REFUSED, self.ELSEWHERE))
        self.assertEqual(it['text'], '🏗️ SE4 planning, week to 29 November: 1 new application, 1 decided (1 refused).\n\n'
                                     '🆕 Merritt Road: single-storey rear extension\n'
                                     '❌ Refused: Crofton Park Road, certificate of lawful development\n\n'
                                     'From the London Planning Datahub.')
        self.assertEqual(it['replies'], [])
        self.assertEqual((it['new_ids'], it['decided_ids'], it['for']), (['L-2'], ['L-3'], '2026-11-30'))
        self.assertEqual(state['planning_new'], ['L-1', 'L-3'])   # seeded: submitted before the week

    def test_posted_ids_are_not_repeated_and_empty_week_is_marked(self):
        state = {}
        feed = self.feed(self.OLD, self.NEW, self.REFUSED)
        it = bp.planning_item(self.MONDAY, state, feed)
        bp.mark_posted(state, it, self.MONDAY)
        self.assertEqual(state['planning_for'], '2026-11-30')
        q = []
        bp.add_planning(state, q, self.MONDAY + timedelta(days=7), set(), item_for=lambda n, s: bp.planning_item(n, s, feed))
        self.assertEqual((q, state['planning_for']), ([], '2026-12-07'))

    def test_decision_moves_a_seen_application(self):
        state = {'planning_new': ['L-2'], 'planning_decided': []}
        decided = planning_hit('L-2', '82 MERRITT ROAD, LONDON, SE4 1DX', 'rear extension at 82 Merritt Road',
                               '25/11/2026', '27/11/2026', 'Approved')
        it = bp.planning_item(self.MONDAY, state, self.feed(decided))
        self.assertIn('0 new applications, 1 decided (1 approved)', it['text'])
        self.assertIn('✅ Approved: Merritt Road, rear extension', it['text'])

    def long_week(self):
        hits = [planning_hit(f'L-{n}', f'{n} LONG STREET NAME ROAD, LONDON, SE4 1AA',
                             f'Single storey rear extension with roof terrace at {n} Long Street Name Road', '25/11/2026')
                for n in range(10, 20)]
        return bp.planning_item(self.MONDAY, {'planning_new': [], 'planning_decided': []}, self.feed(*hits))

    def test_long_week_threads_every_application(self):
        it = self.long_week()
        self.assertLessEqual(len(it['text']), bp.POST_LIMIT - bp.TAG_LIMIT)
        self.assertTrue(it['text'].endswith('🧵 More below'))
        self.assertTrue(it['replies'])
        for r in it['replies']:
            self.assertLessEqual(len(r['text']), bp.POST_LIMIT)
        posts = [it] + it['replies']
        self.assertEqual(sum(p['text'].count('🆕') for p in posts), 1)           # the group's first line only
        self.assertEqual(sum(p['text'].count('Long Street Name Road:') for p in posts), 10)  # every one, once
        self.assertEqual(sum(len(p['links']) for p in posts), 10)
        self.assertTrue(it['replies'][-1]['text'].endswith('From the London Planning Datahub.'))
        self.assertNotIn('url', it)                                             # no link card

    def test_thread_posts_each_reply_under_the_last(self):
        it = self.long_week()
        from atproto import models

        class Client:
            def __init__(self):
                self.sent = []

            def send_post(self, text, langs, reply_to=None, embed=None):
                n = len(self.sent)
                self.sent.append((text, reply_to, embed))
                if n == 2:
                    raise RuntimeError('network')
                return models.ComAtprotoRepoCreateRecord.Response(uri=f'at://did:x/app.bsky.feed.post/{n}', cid=f'c{n}')

        c = Client()
        bp.send(c, it)
        self.assertGreaterEqual(len(it['replies']), 2)
        self.assertEqual((c.sent[0][1], c.sent[0][2]), (None, None))           # no card, not a reply
        self.assertEqual((c.sent[1][1].root.uri, c.sent[1][1].parent.uri), ('at://did:x/app.bsky.feed.post/0',) * 2)
        self.assertEqual((c.sent[2][1].root.uri, c.sent[2][1].parent.uri),
                         ('at://did:x/app.bsky.feed.post/0', 'at://did:x/app.bsky.feed.post/1'))
        self.assertEqual(len(c.sent), 3)            # the failed reply stops the thread, nothing raised

    def test_long_description_runs_on_in_full(self):
        desc = 'Alterations, ' + ', '.join(f'repair of part {n} of the roof' for n in range(40))
        it = bp.planning_item(self.MONDAY, {}, self.feed(planning_hit(
            'L-9', '1 LONG ROAD, LONDON, SE4 1AA', desc, '25/11/2026')))
        texts = [it['text']] + [r['text'] for r in it['replies']]
        self.assertTrue(all(len(x) <= bp.POST_LIMIT for x in texts))
        self.assertNotIn('…', ''.join(texts))
        self.assertIn('repair of part 39 of the roof', ' '.join(texts))

    def test_one_emoji_per_group(self):
        hits = [planning_hit(f'L-{n}', f'{n} A ROAD, LONDON, SE4 1AA', 'Rear extension', '07/08/2026', '26/11/2026', d)
                for n, d in enumerate(['Approved', 'Refused', 'Approved', 'Refused'])]
        it = bp.planning_item(self.MONDAY, {'planning_new': [], 'planning_decided': []}, self.feed(*hits))
        text = '\n'.join([it['text']] + [r['text'] for r in it['replies']])
        self.assertEqual((text.count('❌'), text.count('✅')), (1, 1))

    def test_only_mondays_from_nine(self):
        called = []
        for when in (self.MONDAY - timedelta(days=1), self.MONDAY.replace(hour=7)):   # Sunday; Monday 7:30 London
            bp.add_planning({}, [], when, set(), item_for=lambda n, s: called.append(n))
        self.assertEqual(called, [])

    def test_unreadable_changes_nothing(self):
        state = {}
        bp.add_planning(state, [], self.MONDAY, set(), item_for=lambda n, s: bp.planning_item(n, s, lambda q: None))
        self.assertEqual(state, {})

    def test_short_what(self):
        cases = [('Schedule 1 application forthe raising of the roof at 59 Chalsey Road', '59 Chalsey Road',
                  'raising of the roof'),
                 ('Schedule 1 application for construction a single-storey rear extension at 55 Gordonbrock Road, SE4.',
                  '55 Gordonbrock Road', 'single-storey rear extension'),
                 ('Schedule 1 application for the construction of an outbuilding to the rear of the garden of Flat A, '
                  '24 Tressillian Road, SE4.', '24A Tressillian Road', 'outbuilding'),
                 ('Schedule 2 application for discharge of details submitted pursuant to condition 3', '164A Lewisham Way',
                  'details for planning conditions')]
        for desc, address, want in cases:
            self.assertEqual(bp.short_what(desc, address), want)
        self.assertEqual(bp.short_what('Construction of a Two Storey side and single storey rear extension '
                                       'at 4 Avignon Road', '4 Avignon Road'),
                         'two-storey side and single-storey rear extension')
        self.assertEqual(bp.short_what('Rear extension at 46 Brockley Grove, SE4 and three rooflights.',
                                       '46 Brockley Grove'), 'rear extension and three rooflights')
        self.assertEqual(bp.short_what('New cladding,new units at 234A - 245 Lewisham Way SE4. (Please note the type '
                                       'has changed)', 'Lewisham Way'), 'new cladding, new units')
        self.assertEqual(bp.short_address('RETAIL UNIT, 16 COULGATE STREET, LONDON, SE4 '), 'Retail Unit, 16 Coulgate Street')

    def test_each_street_links_to_its_application(self):
        it = bp.planning_item(self.MONDAY, {}, self.feed(self.OLD, self.NEW, self.REFUSED))
        self.assertEqual(it['links'], [['Merritt Road', 'https://planning.lewisham.gov.uk/L-2'],
                                       ['Crofton Park Road', 'https://planning.lewisham.gov.uk/L-3']])
        tb = bp.post_text(it)
        self.assertEqual(tb.build_text().split('\n\n')[1], '🆕 Merritt Road: single-storey rear extension\n'
                                                            '❌ Refused: Crofton Park Road, certificate of lawful development')
        links = [(f.features[0].uri, tb.build_text().encode()[f.index.byte_start:f.index.byte_end].decode())
                 for f in tb.build_facets() if hasattr(f.features[0], 'uri')]
        self.assertEqual(links, [('https://planning.lewisham.gov.uk/L-2', 'Merritt Road'),
                                 ('https://planning.lewisham.gov.uk/L-3', 'Crofton Park Road')])

    def test_lines_name_the_street_not_the_house(self):
        for address, want in [('12 Darfield Road', 'Darfield Road'), ('85A Foxberry Road', 'Foxberry Road'),
                              ('Lower Flat, 28 Vesta Road', 'Vesta Road'), ('240-242 Brockley Road', 'Brockley Road'),
                              ('Flat 15, Leigh Court, 213 Lewisham Way', 'Lewisham Way'),
                              ('Craig Court, Wickham Road', 'Wickham Road'), ('St Asaph Road', 'St Asaph Road'),
                              ('1 And A Half Wickham Road', 'Wickham Road')]:
            self.assertEqual(bp.planning_street(address), want)

    def test_card_review_id(self):
        it = bp.planning_item(self.MONDAY, {}, self.feed(self.NEW))
        self.assertEqual(rv.item_id(it), 'planning:2026-11-30')
        self.assertIsNone(bp.card_image(it, ''))


class TestTfL(unittest.TestCase):
    def setUp(self):
        # These notices date from late 2026: tidy them as read then, or the
        # expected text gains years from 1 January 2027.
        real = bp.tfl_tidy
        patcher = mock.patch.object(bp, 'tfl_tidy', lambda text, year=2026: real(text, year))
        patcher.start()
        self.addCleanup(patcher.stop)

    def line(self, *statuses):
        import json
        return lambda url: json.dumps([{'lineStatuses': list(statuses)}])

    PART = {'statusSeverity': 5, 'statusSeverityDescription': 'Part Closure',
            'reason': 'WINDRUSH LINE: Saturday 28 and Sunday 29 November, no service between Highbury & Islington and New Cross Gate.',
            'validityPeriods': [{'fromDate': '2026-11-28T01:00:00Z'}]}
    GOOD = {'statusSeverity': 10, 'statusSeverityDescription': 'Good Service'}

    def run_line(self, state, *statuses):
        q = []
        bp.add_windrush(state, q, NOW, set(), fetcher=self.line(*statuses))
        return q

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_line(state, self.PART), [])
        self.assertEqual(state['windrush'], ['Part Closure:2026-11-28T01:00:00Z'])

    def test_new_disruption_posts_once_in_tfl_words(self):
        state = {'windrush': []}
        q = self.run_line(state, self.PART)
        self.assertEqual(q[0]['text'], '🚆 Windrush line: part closure\n\nSaturday, 28 November and Sunday, 29 November, no service '
                                       'between Highbury & Islington and New Cross Gate.')
        bp.mark_posted(state, q[0], NOW)
        reworded = dict(self.PART, reason='WINDRUSH LINE: reworded, same closure.')
        self.assertEqual(self.run_line(state, reworded), [])

    NIGHTLY = {'statusSeverity': 5, 'statusSeverityDescription': 'Part Closure',
               'reason': 'WINDRUSH LINE: Monday 30 November, Tuesday 1, Wednesday 2 and Thursday 3 December, after 2215 '
                         'each evening, no service between Sydenham and West Croydon.',
               'validityPeriods': [{'fromDate': '2026-11-30T22:15:00Z'}]}
    CLOSED = {'statusSeverity': 20, 'statusSeverityDescription': 'Service Closed',
              'reason': 'Service will resume later this morning.'}
    DELAYS = {'statusSeverity': 9, 'statusSeverityDescription': 'Minor Delays',
              'reason': 'WINDRUSH LINE: Minor delays due to an earlier signal failure.',
              'validityPeriods': [{'fromDate': '2026-11-30T08:00:00Z'}]}

    def test_a_nightly_closure_posts_once_with_no_all_clear(self):
        # 30 November and 1 December as they happened: six posts then, one now.
        state = {'windrush': []}
        posts = []
        night2 = dict(self.NIGHTLY, validityPeriods=[{'fromDate': '2026-12-01T22:15:00Z'}])
        for statuses in [(self.NIGHTLY,), (dict(self.NIGHTLY, validityPeriods=[{'fromDate': '2026-12-01T00:00:00Z'}]),),
                         (self.CLOSED,), (self.GOOD,), (night2,), (self.CLOSED,), (self.GOOD,)]:
            for item in self.run_line(state, *statuses):
                posts.append(item['text'])
                bp.mark_posted(state, item, NOW)
        self.assertEqual(posts, ['🚆 Windrush line: part closure\n\nMonday, 30 November, Tuesday, 1 December, Wednesday, 2 December and '
                                 'Thursday, 3 December, after 10:15 p.m. each evening, no service between Sydenham '
                                 'and West Croydon.'])

    ELSEWHERE = {'statusSeverity': 5, 'statusSeverityDescription': 'Part Closure',
                 'reason': 'WINDRUSH LINE: Sunday 13 December, from 2200, no service between Surrey Quays and New Cross. '
                           'Customers should use Windrush Line services to New Cross Gate and then walk.',
                 'validityPeriods': [{'fromDate': '2026-12-13T22:00:00Z'}]}
    WHOLE = {'statusSeverity': 4, 'statusSeverityDescription': 'Planned Closure',
             'reason': 'WINDRUSH LINE: Christmas Day, 25 December, no service throughout the line.',
             'validityPeriods': [{'fromDate': '2026-12-25T01:30:00Z'}]}

    def test_a_delay_reads_as_one_sentence(self):
        # 5 December 2026, his wording.
        severe = {'statusSeverity': 6, 'statusSeverityDescription': 'Severe Delays',
                  'reason': 'WINDRUSH LINE: Severe delays between Highbury & Islington and West Croydon/Crystal Palace '
                            'due to an earlier customer incident at Dalston Junction. GOOD SERVICE on the rest of the line.',
                  'validityPeriods': [{'fromDate': '2026-12-05T08:00:00Z'}]}
        self.assertEqual([i['text'] for i in self.run_line({'windrush': []}, severe)],
                         ['🚆 Windrush line: There are severe delays between Highbury & Islington and West Croydon/Crystal '
                          'Palace due to an earlier customer incident at Dalston Junction. There is good service on the '
                          'rest of the line.'])
        self.assertEqual([i['text'] for i in self.run_line({'windrush': []}, self.DELAYS)],
                         ['🚆 Windrush line: There are minor delays due to an earlier signal failure.'])

    def test_a_notice_without_a_full_stop_gets_one(self):
        # 9 December 2026: TfL's notice ended "GOOD SERVICE on the rest of the line" with no full stop.
        severe = {'statusSeverity': 6, 'statusSeverityDescription': 'Severe Delays',
                  'reason': 'WINDRUSH LINE: Severe delays between Sydenham and West Croydon due to an earlier '
                            'customer incident. GOOD SERVICE on the rest of the line',
                  'validityPeriods': [{'fromDate': '2026-12-09T07:00:00Z'}]}
        self.assertEqual([i['text'] for i in self.run_line({'windrush': []}, severe)],
                         ['🚆 Windrush line: There are severe delays between Sydenham and West Croydon due to an '
                          'earlier customer incident. There is good service on the rest of the line.'])

    def test_only_brockleys_stretch(self):
        self.assertEqual(self.run_line({'windrush': []}, self.ELSEWHERE), [])
        self.assertEqual(len(self.run_line({'windrush': []}, self.WHOLE)), 1)
        self.assertEqual(len(self.run_line({'windrush': []}, self.DELAYS)), 1)       # names no station: counts
        self.assertEqual(len(self.run_line({'windrush': []}, self.PART)), 1)         # ...and New Cross Gate.

    def ahead(self, today, tomorrow):
        import json
        def f(url):
            day = url.split('/Status/')[1][:10]
            return json.dumps([{'lineStatuses': list(today if day == '2026-11-30' else tomorrow)}])
        return f

    def run_ahead(self, state, today, tomorrow, at=datetime(2026, 11, 30, 9, 7, tzinfo=timezone.utc)):
        q = []
        bp.add_windrush_ahead(state, q, at, set(), fetcher=self.ahead(today, tomorrow))
        return q

    def test_planned_closure_posted_the_day_before_then_quiet(self):
        state = {'windrush': []}
        q = self.run_ahead(state, [], [self.NIGHTLY, self.ELSEWHERE])
        self.assertEqual(len(q), 1)
        self.assertTrue(q[0]['text'].startswith(
            '🗓️ Windrush line: Part closure\n\nFrom Monday to Thursday this week, after 10:15 p.m. each day, '
            'there will be no service between Sydenham and West Croydon.'))
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(state['windrush'], [])
        self.assertEqual(self.run_ahead(state, [], [self.NIGHTLY]), [])                  # once a day
        self.assertEqual(self.run_line(state, self.NIGHTLY), [])                         # quiet when it starts

    def test_ahead_thread_in_his_wording(self):
        # Posted 6 December 2026 as "Monday, 7 November, Tuesday, 8 November..."
        # (TfL's own month slip), "The 2232 and...", "(Arr 01:27)"; his rewrite.
        reason = ('WINDRUSH LINE: Monday 7, Tuesday 8, Wednesday 9 and Thursday 10 November, after 2330 each evening, '
                  'no service between New Cross Gate and West Croydon / Crystal Palace. Rail replacement buses will '
                  'run as follows: The bus for Crystal Palace will depart London Bridge at 2358 calling at New Cross '
                  'Gate, Brockley, Honor Oak Park, Forest Hill, Sydenham, Crystal Palace, Gipsy Hill, West Norwood, '
                  'Tulse Hill and Streatham Hill. The bus for East Croydon will depart London Bridge at 0035 calling '
                  'at New Cross Gate, Brockley, Honor Oak Park, Forest Hill, Sydenham, Norwood Junction and East '
                  'Croydon (Arr 01:27). One return bus from Crystal Palace departs at 2359, calling at all stations '
                  'to London Bridge via New Cross Gate. Alternatively, use local buses or trams via any reasonable '
                  'route. The 2232 and 2247 trains from Highbury & Islington to West Croydon will both divert to '
                  'Crystal Palace. The 2338 train from Dalston Junction to New Cross Gate will not run')
        q = self.run_ahead({'windrush': []}, [], [dict(self.NIGHTLY, reason=reason)])
        self.assertEqual(bp.post_text(q[0]).build_text(),
                         '🗓️ Windrush line: Part closure\n\nFrom Monday to Thursday this week, after 11:30 p.m. each '
                         'day, there will be no service between New Cross Gate and West Croydon / Crystal Palace.'
                         '\n\n#Brockley #Lewisham')
        self.assertEqual([r['text'] for r in q[0]['replies']], [
            '🚌 Rail replacement buses will run as follows:\n\nThe bus for Crystal Palace will depart London Bridge '
            'at 11:58 p.m., calling at New Cross Gate, Brockley, Honor Oak Park, Forest Hill, Sydenham, Crystal '
            'Palace, Gipsy Hill, West Norwood, Tulse Hill and Streatham Hill.',
            '🚌 The bus for East Croydon will depart London Bridge at 12:35 a.m., calling at New Cross Gate, '
            'Brockley, Honor Oak Park, Forest Hill, Sydenham, Norwood Junction and East Croydon.',
            '🚌 One return bus from Crystal Palace departs at 11:59 p.m., calling at all stations to London Bridge '
            'via New Cross Gate. Alternatively, use local buses or trams via any reasonable route.',
            '🚆 The 10:32 p.m. and 10:47 p.m. trains from Highbury & Islington to West Croydon will both divert to '
            'Crystal Palace.',
            '🚆 The 11:38 p.m. train from Dalston Junction to New Cross Gate will not run.'])
        self.assertTrue(all(len(r['text']) <= bp.POST_LIMIT for r in q[0]['replies']))

    def test_ahead_days(self):
        self.assertEqual(bp.windrush_ahead_body('Saturday 5 and Sunday 6 December, a reduced service operates.'),
                         'On Saturday and Sunday this week, a reduced service operates.')
        for s in ('Friday 11, Saturday 12, Sunday 13 and Monday 14 December, x.',     # runs into next week
                  'Saturday 12 December, x.', 'Monday 7 and Wednesday 9 December, x.'):  # one day; not consecutive
            self.assertEqual(bp.windrush_ahead_body(s), s)
        self.assertEqual(bp.clock_times('The 2232 and 2247 trains; the 2338 train; in 2026 trains ran'),
                         'The 10:32 p.m. and 10:47 p.m. trains; the 11:38 p.m. train; in 2026 trains ran')

    def test_ahead_waits_for_nine_and_skips_what_is_already_on(self):
        self.assertEqual(self.run_ahead({}, [], [self.NIGHTLY], at=datetime(2026, 11, 30, 8, 7, tzinfo=timezone.utc)), [])
        self.assertEqual(self.run_ahead({}, [self.NIGHTLY], [self.NIGHTLY]), [])         # a later night of the same one

    def test_ahead_unreadable_tries_again(self):
        state = {}
        bp.add_windrush_ahead(state, [], datetime(2026, 11, 30, 9, 7, tzinfo=timezone.utc), set(), fetcher=lambda u: None)
        self.assertNotIn('windrush_ahead_for', state)

    def test_service_closed_alone_is_not_news(self):
        self.assertEqual(self.run_line({'windrush': []}, self.CLOSED), [])

    def test_seen_notices_are_forgotten_after_a_week(self):
        state = {'windrush': [], 'windrush_seen': {'Part Closure:x': '2026-11-01'}}
        self.run_line(state, self.GOOD)
        self.assertEqual(state['windrush_seen'], {})

    def test_good_service_after_delays(self):
        state = {'windrush': []}
        q = self.run_line(state, self.DELAYS)
        bp.mark_posted(state, q[0], NOW)
        q = self.run_line(state, self.GOOD)
        self.assertTrue(q[0]['text'].startswith('✅ Windrush line: good service'))

    def test_cut_ends_on_a_whole_word(self):
        long = dict(self.PART, reason='WINDRUSH LINE: ' + 'divert ' * 60)
        text = self.run_line({'windrush': []}, long)[0]['text']
        self.assertTrue(text.endswith('divert…'))

    def test_bare_and_colon_times(self):
        self.assertEqual(bp.clock_times('Nightly, between 21:00 - 05:00 from 30 November 2026, route 2215'),
                         'Nightly, between 9 p.m. - 5 a.m. from 30 November 2026, route 2215')
        self.assertEqual(bp.clock_times('after 2215 each evening, until 0530'), 'after 10:15 p.m. each evening, until 5:30 a.m.')
        self.assertEqual(bp.clock_times('Until 29 November, 4:00 p.m.'), 'Until 29 November, 4:00 p.m.')

    def test_good_service_after_an_announced_disruption(self):
        state = {'windrush': ['Minor Delays:2026-11-28T01:00:00Z']}
        q = self.run_line(state, self.GOOD)
        self.assertTrue(q[0]['text'].startswith('✅ Windrush line: good service'))
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual((state['windrush'], self.run_line(state, self.GOOD)), ([], []))

    def test_long_reason_goes_on_in_replies(self):
        # The weekend closure posted 4 December 2026 as "...New Cross / New…".
        reason = ('WINDRUSH LINE: From 0100 Saturday 5 and all day Sunday 6 December, including Friday and Saturday '
                  'Night Overground, no service between Highbury & Islington and Battersea Park / Clapham Junction / '
                  'New Cross / New Cross Gate. Use MILDMAY LINE services between Highbury & Islington, Canonbury and '
                  'Dalston Kingsland. Replacement bus services operate.')
        item = self.run_line({'windrush': []}, dict(self.PART, reason=reason))[0]
        self.assertEqual(item['text'].split('\n\n')[1],                          # his wording, 4 December 2026
                         'From 1 a.m. Saturday, 5 December and all day Sunday, 6 December, including Friday and '
                         'Saturday night Overground, no service between Highbury & Islington and Battersea Park / '
                         'Clapham Junction / New Cross / New Cross Gate.')      # "a.m." is not a sentence end
        self.assertEqual([r['text'] for r in item['replies']],
                         ['Use MILDMAY LINE services between Highbury & Islington, Canonbury and Dalston Kingsland. '
                          'Replacement bus services operate.'])
        self.assertLessEqual(len(item['text']) + 2 + len('#Brockley #Lewisham'), bp.POST_LIMIT)

    def test_short_reason_has_no_replies(self):
        self.assertEqual(self.run_line({'windrush': []}, self.PART)[0]['replies'], [])

    def test_one_long_sentence_is_cut_on_a_word_and_carried_on(self):
        text, replies = bp.tfl_thread('🚆 Windrush line: part closure', 'word ' * 120, bp.SCHEDULED_TAGS)
        self.assertTrue(text.endswith('word…'))
        self.assertTrue(all(len(r['text']) <= bp.POST_LIMIT for r in replies))
        words = (text.split('\n\n', 1)[1] + ' ' + ' '.join(r['text'] for r in replies)).replace('…', ' ').split()
        self.assertEqual(len(words), 120)                                         # every word, none lost

    def test_long_reason_credit_is_in_the_card(self):
        long = dict(self.PART, reason='WINDRUSH LINE: ' + 'word ' * 120)
        text = self.run_line({'windrush': []}, long)[0]['text']
        self.assertTrue(text.endswith('…'))
        self.assertNotIn('Powered by', text)

    def roads(self, *items):
        import json
        return lambda url: json.dumps(list(items))

    def road(self, rid='TIMS-1', point='[-0.0332,51.4740]', severity='Moderate', closures=False):
        return {'id': rid, 'point': point, 'severity': severity, 'hasClosures': closures,
                'location': '[A2] NEW CROSS ROAD (SE14 ) (Lewisham)', 'comments': 'Lane restrictions for Thames Water works.',
                'endDateTime': '2026-11-29T16:00:00Z'}

    def test_road_works_near_and_not_minimal(self):
        q = []
        bp.add_roadworks({'roadworks': []}, q, NOW, set(), fetcher=self.roads(
            self.road(), self.road('TIMS-2', severity='Minimal'), self.road('TIMS-3', severity='Minimal', closures=True),
            self.road('TIMS-4', point='[-0.1276,51.5072]')))            # Westminster: too far
        self.assertEqual([i['for'] for i in q], ['TIMS-3', 'TIMS-1'])
        self.assertEqual(q[1]['text'], '🚧 New Cross Road\n\n💧 Lane restrictions for Thames Water works. '
                                       'Until 29 November, 4:00 p.m.')

    def test_road_notice_as_one_sentence(self):
        """His rewrite, 5 December 2026, of the New Cross Road signal fault."""
        q = []
        x = dict(self.road(), location='[A2] NEW CROSS ROAD (SE14 ,SE8 ) (Lewisham)', endDateTime='2026-12-04T23:59:00Z',
                 comments='[A2] New Cross Road (All approaches) at the junction of [A20] Amersham Road - '
                          'Traffic signals are out of order.')
        bp.add_roadworks({'roadworks': []}, q, NOW, set(), fetcher=self.roads(x))
        self.assertEqual(q[0]['text'], '🚧 New Cross Road\n\n🚦 All traffic signals are out of order at the junction '
                                       'of New Cross Road (A2) and Amersham Road (A20) until 4 December, 11:59 p.m.')
        self.assertEqual(bp.road_sentence('[A2] Old Kent Road (Eastbound) at the junction of Devon Street - Lane one '
                                          '(of two) is closed due to Thames Water works.', ''),
                         '🚧 Old Kent Road\n\n💧 Lane one (of two) is closed due to Thames Water works at the junction of Old Kent Road (A2) '
                         'and Devon Street, eastbound.')
        self.assertIsNone(bp.road_sentence('Lane restrictions for Thames Water works.', ''))
        self.assertEqual(bp.road_sentence('[A1080] Westbury Avenue (Both directions) between [A105] Green Lanes and '
                                          'Crawley Road - Road is closed due to Thames Water works.', '11 December, 11:59 p.m.'),
                         '🚧 Westbury Avenue\n\n💧 Road is closed due to Thames Water works on Westbury Avenue (A1080) '
                         'between Green Lanes (A105) and Crawley Road until 11 December, 11:59 p.m.')
        self.assertEqual(bp.road_sentence('[A40] Westway (Westbound) between [A5] Edgware Road and [A3220] Northern '
                                          'Roundabout - [A40] Westway (Westbound) between [A5] Edgware Road and [A3220] '
                                          'Northern Roundabout is reduced to two lanes.', '5 December, 11:59 p.m.'),
                         '🚧 Westway\n\n🦺 Westway (A40) is reduced to two lanes between Edgware Road (A5) and Northern '
                         'Roundabout (A3220), westbound, until 5 December, 11:59 p.m.')
        self.assertEqual(bp.road_sentence('[A297] St Helier Avenue (Both directions) between Rose Hill Roundabout and '
                                          'Dore Gardens. - Various lane closures from 9 November to 16 February 2027 '
                                          'between Boxley Road and Newhouse Walk.', '16 February, 6:00 p.m.'),
                         '🚧 St Helier Avenue\n\n🦺 Various lane closures from 9 November to 16 February 2027 on St '
                         'Helier Avenue (A297) between Boxley Road and Newhouse Walk.')
        self.assertEqual(bp.road_sentence('[A297] St Helier Avenue (Both directions) between Morden Roundabout and Rose '
                                          'Hill Roundabout - Nightly road closure between 20:30 – 05:30 to facilitate '
                                          'resurfacing works.', ''),
                         '🚧 St Helier Avenue\n\n🛣️ Nightly road closure between 8:30 p.m. and 5:30 a.m. to facilitate '
                         'resurfacing works on St Helier Avenue (A297) between Morden Roundabout and Rose Hill Roundabout.')
        self.assertEqual(bp.road_sentence('Robin Hood Way (Northbound) at Robin Hood Roundabout - Robin Hood Roundabout '
                                          'is blocked due to a collision. Additionally, the A3 is down to one lane.', ''),
                         '🚧 Robin Hood Way\n\n💥 Robin Hood Roundabout is blocked due to a collision on Robin Hood Way, '
                         'northbound. Additionally, the A3 is down to one lane.')
        self.assertEqual(bp.road_sentence('[A2] Lewisham Way (Both directions) at Brockley Cross - The road is closed for an '
                                          'event taking place at this location.', ''),
                         '🚧 Lewisham Way\n\n🎪 The road is closed for an event taking place at Brockley Cross on '
                         'Lewisham Way (A2).')
        self.assertIsNone(bp.road_sentence('Winter Wonderland - Hyde Park - [A4202] Park Lane (All approaches) at Hyde '
                                           'Park - Winter Wonderland is taking place at this location.', ''))
        self.assertEqual(bp.road_fallback({'location': '[A40] WESTWAY (W2 ) (Westminster)', 'subCategory': 'TfL works'},
                                          'Something TfL wrote.', ''), '🚧 Westway\n\n🦺 Something TfL wrote.')
        self.assertEqual(bp.road_emoji('Temporary traffic signals in operation due to gas works.'), '🔥')
        self.assertEqual(bp.road_emoji('The lights are all out at this location.', 'Traffic signal fault'), '🚦')
        self.assertEqual(bp.road_emoji('Lane restriction in place due to works.'), '🦺')

    def test_road_first_check_and_unreadable(self):
        state = {}
        bp.add_roadworks(state, [], NOW, set(), fetcher=self.roads(self.road()))
        self.assertEqual(state, {'roadworks': ['TIMS-1']})
        q = []
        bp.add_roadworks(state, q, NOW, set(), fetcher=lambda url: None)
        self.assertEqual((q, state), ([], {'roadworks': ['TIMS-1']}))


class TestPolice(unittest.TestCase):
    AFTER_NINE = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    EVENT = {'title': '?? Brockley Ward Panel Meeting', 'start_date': '2026-12-09T19:00:00',
             'address': "Saint John's Vale London, SE8 4EA", 'description': None}
    PRIORITIES = [{'issue': '<p>Reduce violence in the Lewisham Way corridor.</p>', 'issue-date': '2026-09-16T00:00:00'},
                  {'issue': '<p>Target shoplifters &amp; repeat offenders.</p>', 'issue-date': '2026-09-16T00:00:00'},
                  {'issue': '<p>An old one.</p>', 'issue-date': '2026-06-01T00:00:00'}]
    WARDS = ['Brockley', 'Crofton Park', 'Ladywell', 'Telegraph Hill']

    def fetcher(self, events=None, priorities=None, month='2026-09-01', only='E05013716'):
        """Brockley's pages answer; the other wards have nothing listed."""
        import json
        def get(url):
            if url.endswith('crime-last-updated'):
                return json.dumps({'date': month})
            if url.endswith('/boundary'):
                return json.dumps([{'latitude': '51.46', 'longitude': '-0.03'}, {'latitude': '51.47', 'longitude': '-0.04'}])
            mine = f'/{only}/' in url
            if url.endswith('/events'):
                return json.dumps(([self.EVENT] if events is None else events) if mine else [])
            if url.endswith('/priorities'):
                return json.dumps((self.PRIORITIES if priorities is None else priorities) if mine else [])
        return get

    def poster(self, url, form):
        import json
        cats = {'2026-09': ['violent-crime'] * 3 + ['shoplifting'] * 2 + ['drugs'] + ['burglary'],
                '2025-09': ['violent-crime'] * 2 + ['shoplifting'] * 4}[form['date']]
        return json.dumps([{'category': c} for c in cats])

    def run_police(self, state, **kw):
        q = []
        bp.add_police(state, q, self.AFTER_NINE, set(), fetcher=self.fetcher(**kw), poster=self.poster)
        return q

    def seen(self, events=None, priorities='2026-06-01T00:00:00', crime='2026-08'):
        return {'police_events': {w: list(events or []) for w in self.WARDS},
                'police_priorities': {w: priorities for w in self.WARDS},
                'police_crime_for': {w: crime for w in self.WARDS}}

    def test_four_wards(self):
        self.assertEqual(list(bp.POLICE_WARDS), self.WARDS)

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_police(state), [])
        self.assertEqual(state['police_events']['Brockley'], ['Brockley:?? Brockley Ward Panel Meeting:2026-12-09T19:00:00'])
        self.assertEqual(state['police_priorities'], {'Brockley': '2026-09-16T00:00:00', 'Crofton Park': '',
                                                      'Ladywell': '', 'Telegraph Hill': ''})
        self.assertEqual(state['police_crime_for'], {w: '2026-09' for w in self.WARDS})

    def test_new_meeting_priorities_and_month(self):
        state = self.seen()
        q = self.run_police(state)
        brockley = [i['text'] for i in q if i['ward'] == 'Brockley']
        self.assertEqual(brockley, [
            "👮 Brockley Ward Panel Meeting: Wednesday, 9 December, 7:00 p.m., Saint John's Vale London, SE8 4EA.",
            '👮 Brockley ward police priorities, set 16 September:\n\n• Reduce violence in the Lewisham Way corridor.'
            '\n• Target shoplifters & repeat offenders.',
            '👮 Brockley ward, September 2026: 7 crimes and anti-social behaviour reports (6 in September 2025).'
            '\n\nMost recorded (a year earlier):\nViolence and sexual offences: 3 (2)\nShoplifting: 2 (4)\nDrugs: 1 (0)'])
        others = [i for i in q if i['ward'] != 'Brockley']
        self.assertEqual(sorted(i['ward'] for i in others), ['Crofton Park', 'Ladywell', 'Telegraph Hill'])   # crime only
        self.assertEqual([i['tags'] for i in others if i['ward'] == 'Crofton Park'], [['CroftonPark', 'Lewisham']])
        self.assertTrue(all(i['url'].endswith(i['ward'].replace(' ', '-')) for i in q))
        for i in q:
            bp.mark_posted(state, i, self.AFTER_NINE)
        self.assertEqual(state['police_crime_for'], {w: '2026-09' for w in self.WARDS})
        self.assertEqual(self.run_police(state), [])                     # nothing twice

    def test_long_priorities_keep_whole_items_and_card_has_all(self):
        long = [{'issue': f'<p>Priority number {n} ' + 'with many words ' * 6 + '</p>', 'issue-date': '2026-09-16T00:00:00'}
                for n in range(3)]
        it = [i for i in self.run_police(self.seen(), priorities=long) if i['for'].startswith('priorities:')][0]
        self.assertTrue(it['text'].endswith('…and 2 more') or it['text'].endswith('…and 1 more'))
        self.assertNotIn('…\n', it['text'])
        self.assertEqual(it['card'][1].count('Priority number'), 3)

    def test_crime_waits_for_nine_and_unreadable_changes_nothing(self):
        state = self.seen(priorities='2026-09-16T00:00:00')
        state['police_events']['Brockley'] = ['Brockley:?? Brockley Ward Panel Meeting:2026-12-09T19:00:00']
        q = []
        bp.add_police(state, q, self.AFTER_NINE.replace(hour=7), set(), fetcher=self.fetcher(), poster=self.poster)
        self.assertEqual(q, [])                                          # 7:00 UTC is 7:00 London: before 9
        bp.add_police(state, q, self.AFTER_NINE, set(), fetcher=lambda url: None, poster=self.poster)
        self.assertEqual((q, state['police_crime_for']['Ladywell']), ([], '2026-08'))

    def test_review_id_and_card(self):
        state = self.seen(priorities='2026-09-16T00:00:00', crime='2026-09')
        q = self.run_police(state)
        self.assertEqual(rv.item_id(q[0]), 'police:Brockley:?? Brockley Ward Panel Meeting:2026-12-09T19:00:00')
        self.assertIsNone(bp.card_image(q[0], ''))
        self.assertTrue(bp.card_fields(q[0])[1].endswith('Open Government Licence v3.0.'))


class TestSourcesOffCoversMain(unittest.TestCase):
    def test_every_source_main_calls_is_stubbed(self):
        # On 29 November 2026 a new source missing from SOURCES_OFF made the
        # main() tests fetch live feeds (and hang on the crawl delays).
        import inspect, re
        called = set(re.findall(r'^\s+(add_\w+|judge_borough)\(state', inspect.getsource(bp.main), re.M))
        self.assertTrue(called)
        self.assertEqual(called - set(SOURCES_OFF), set())


class TestCardKinds(unittest.TestCase):
    def test_every_linked_kind_has_a_card(self):
        # 'air' was missing on 29 November 2026: its first post would have
        # been drawn as a food premises card and crashed.
        linked = set(bp.KEYED_KINDS) - {'weather', 'repost'}
        self.assertEqual(linked - set(bp.TEMPLATED_CARD) - set(bp.PHOTO_CARD), set())

    def test_air_card_and_no_picture(self):
        item = bp.air_item({'band': 'Moderate', 'index': 4, 'pollutants': ['Ozone'], 'bulletin': 'x'})
        self.assertEqual(bp.card_fields(item)[0], 'Lewisham - Honor Oak Park: London Air')
        self.assertIsNone(bp.card_image(item, ''))

    def test_photo_card_fetches_its_picture(self):
        item = {'kind': 'geograph', 'url': 'https://www.geograph.org.uk/photo/1',
                'card': ('T', 'D', 'https://t0.geograph.org.uk/x.jpg')}
        self.assertEqual(bp.card_fields(item), ('T', 'D', 'https://t0.geograph.org.uk/x.jpg'))
        got = []
        bp.card_image(item, 'https://t0.geograph.org.uk/x.jpg',
                      fetcher=lambda url, binary=False: got.append((url, binary)) or b'img')
        self.assertEqual(got, [('https://t0.geograph.org.uk/x.jpg', True)])

    def test_send_air_builds_a_link_card(self):
        item = bp.air_item({'band': 'High', 'index': 7, 'pollutants': ['Ozone'], 'bulletin': 'x'})
        client = mock.Mock()
        bp.send(client, item)
        embed = client.send_post.call_args.kwargs['embed']
        self.assertEqual(embed.external.uri, bp.AIR_LINK)

    def test_send_card_post_threads_its_replies(self):
        # Windrush notices carry a link card AND replies; only card-less
        # posts sent replies before 4 December 2026.
        item = {'kind': 'windrush', 'for': 'k', 'text': 'head\n\nfirst.', 'tags': ['Brockley'],
                'url': bp.WINDRUSH_LINK, 'card': ('Windrush line status', 'TfL.', ''),
                'replies': [{'text': 'second.'}]}
        client = mock.Mock()
        client.send_post.return_value = mock.Mock(uri='at://did:plc:x/app.bsky.feed.post/1', cid='bafyx')
        bp.send(client, item)
        self.assertEqual(client.send_post.call_count, 2)
        reply = client.send_post.call_args_list[1].kwargs
        self.assertEqual(reply['reply_to'].parent.uri, 'at://did:plc:x/app.bsky.feed.post/1')
        self.assertEqual(reply['text'].build_text(), 'second.')

    def test_brockley_max_is_a_lewisham_feed(self):
        self.assertIn(('Brockley Max', 'https://brockleymax.co.uk/feed/'), bp.FEEDS)
        self.assertIn('https://brockleymax.co.uk/feed/', bp.LEWISHAM_FEEDS)


class TestNewReposts(unittest.TestCase):
    SINCE = '2026-11-28T12:00:00+00:00'

    def feeds(self, by_handle):
        import json
        def fetcher(url):
            for handle, posts in by_handle.items():
                if handle in url:
                    return json.dumps({'feed': [{'post': {'uri': f'at://did:plc:{handle}/app.bsky.feed.post/{u}',
                                                          'cid': 'c' + u, 'record': {'createdAt': w, 'text': t}}}
                                                for u, w, t in reversed(posts)]})
            return json.dumps({'feed': []})
        return fetcher

    def run_reposts(self, by_handle, state=None):
        state = state or {'repost_since': {h: self.SINCE for h in bp.REPOSTS}}
        queue = []
        bp.add_reposts(state, queue, NOW, set(), fetcher=self.feeds(by_handle))
        return queue, state

    def test_southeastern_only_nearby_stations_and_no_repeats(self):
        notice = 'Engineering work: buses replace trains between New Cross & Dartford'
        q, state = self.run_reposts({'serailway': [
            ('a', '2026-11-29T09:00:00Z', 'A train has broken down at #StoneCrossing'),
            ('b', '2026-11-29T10:00:00Z', notice),
            ('c', '2026-11-29T11:00:00Z', notice),
            ('d', '2026-11-29T12:00:00Z', 'Signal fault at Lewisham, trains delayed'),
            ('e', '2026-11-29T13:00:00Z', "Lifts out of order at St John's station")]})
        self.assertEqual([i['for'][-1] for i in q], ['b', 'd', 'e'])
        self.assertEqual(q[0]['name'], 'Southeastern')
        bp.mark_posted(state, q[0], NOW)
        q2, _ = self.run_reposts({'serailway': [('f', '2026-11-30T10:00:00Z', notice)]}, state)
        self.assertEqual(q2, [])

    def test_repeat_forgotten_after_two_weeks(self):
        state = {'repost_since': {h: self.SINCE for h in bp.REPOSTS},
                 'repost_texts': {bp.repost_textkey('Old notice about Lewisham'): '2026-11-01T00:00:00+00:00'}}
        bp.mark_posted(state, {'kind': 'repost', 'for': 'x', 'textkey': 'new'}, NOW)
        self.assertEqual(set(state['repost_texts']), {'new'})

    def test_friends_of_honor_oak_every_own_post(self):
        q, _ = self.run_reposts({'friends.honoroak': [
            ('a', '2026-11-29T09:00:00Z', 'Opening this winter: a new cafe on Brockley Rise'),
            ('b', '2026-11-29T10:00:00Z', 'One Tree Hill Allotments open day, this Sunday')]})
        self.assertEqual([(i['name'], i['for'][-1]) for i in q],
                         [('Friends of Honor Oak', 'a'), ('Friends of Honor Oak', 'b')])


def fms_feed(*items):
    body = ''.join(f'<item><title>{t}</title><link>https://www.fixmystreet.com/report/{i}</link>'
                   f'<category>{c}</category></item>' for i, t, c in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'


class TestFixMyStreet(unittest.TestCase):
    def fetcher(self, by_ward):
        import urllib.parse
        return lambda url: by_ward.get(urllib.parse.unquote(url.rsplit('/', 1)[1]), fms_feed())

    def test_first_check_records_then_counts_new_once_a_day(self):
        state, sleeps = {}, []
        first = {'Brockley': fms_feed((1, 'Rubbish', 'Fly Tipping'))}
        bp.check_fixmystreet(state, NOW, fetcher=self.fetcher(first), sleep=sleeps.append)
        self.assertEqual((state['fms_pending'], sleeps), ([], [3, 3, 3]))
        second = {'Brockley': fms_feed((1, 'Rubbish', 'Fly Tipping'), (2, 'Sofa', 'Flytipping - General (Estates)')),
                  'Ladywell': fms_feed((3, 'Day burning', 'Light on during daylight hours'))}
        bp.check_fixmystreet(state, NOW + timedelta(hours=1), fetcher=lambda url: self.fail('read twice'),
                             sleep=lambda s: None)
        bp.check_fixmystreet(state, NOW + timedelta(days=1), fetcher=self.fetcher(second), sleep=lambda s: None)
        self.assertEqual(sorted(r['id'] for r in state['fms_pending']), ['2', '3'])

    def test_unreadable_ward_changes_nothing(self):
        state = {'fms_seen': {'1': '2026-11-27'}, 'fms_pending': []}
        bp.check_fixmystreet(state, NOW, fetcher=lambda url: None, sleep=lambda s: None)
        self.assertNotIn('fms_checked', state)

    def test_digest_counts_by_kind_and_ward(self):
        pending = ([{'id': str(i), 'ward': 'Brockley', 'kind': 'Fly-tipping'} for i in range(5)]
                   + [{'id': 'L', 'ward': 'Ladywell', 'kind': 'Street lights'},
                      {'id': 'O', 'ward': 'Telegraph Hill', 'kind': 'Other'}])
        item = bp.fixmystreet_item({'fms_pending': pending}, '2026-11-28', NOW)
        self.assertEqual(item['text'], '📋 7 problems reported on FixMyStreet this week in the four SE4 wards\n\n'
                                       '🛋️ Fly-tipping 5\n💡 Street lights 1\n➕ Other 1\n\n'
                                       '📍 Brockley 5\n📍 Ladywell 1\n📍 Telegraph Hill 1')
        state = {'fms_pending': pending + [{'id': 'late', 'ward': 'Brockley', 'kind': 'Graffiti'}]}
        bp.mark_posted(state, item, NOW)
        self.assertEqual(([r['id'] for r in state['fms_pending']], state['fixmystreet_for']), (['late'], '2026-11-28'))
        self.assertEqual(bp.fixmystreet_item({'fms_pending': []}, 'k', NOW), {'empty': True})

    def test_digest_draws_a_card(self):
        pending = ([{'id': str(i), 'ward': 'Crofton Park', 'kind': 'Fly-tipping'} for i in range(3)]
                   + [{'id': 'L', 'ward': 'Ladywell', 'kind': 'Litter'}, {'id': 'O', 'ward': 'Brockley', 'kind': 'Other'}])
        item = bp.fixmystreet_item({'fms_pending': pending}, 'k', NOW)
        self.assertEqual(item['draw'], {'mode': 'fixmystreet', 'n': 5, 'kinds': [('Fly-tipping', 3), ('Litter', 1)],
                                        'ward': ('Crofton Park', 3)})
        drew = []
        bp.card_image(item, '', renderer=lambda info: drew.append(info) or b'png')
        self.assertEqual(drew, [item['draw']])

    def test_every_kind_has_an_emoji_and_a_long_digest_folds_into_other(self):
        self.assertEqual({n for _, n in bp.FMS_KINDS} | {'Other'}, set(bp.FMS_EMOJI))
        names = ['Abandoned vehicles', 'Street cleaning', 'Street lights', 'Fly-tipping', 'Pavements', 'Graffiti']
        pending = [{'id': f'{k}{i}', 'ward': w, 'kind': k} for k in names for i in range(120)
                   for w in bp.FMS_WARDS[:1]] + [{'id': f'w{w}', 'ward': w, 'kind': 'Bins'} for w in bp.FMS_WARDS]
        text = bp.fixmystreet_item({'fms_pending': pending}, 'k', NOW)['text']
        self.assertLessEqual(len(text), bp.POST_LIMIT - bp.TAG_LIMIT)
        self.assertFalse(text.endswith('…'))
        self.assertIn('➕ Other ', text)
        self.assertIn('📍 Telegraph Hill 1', text)

    def test_kinds(self):
        self.assertEqual([bp.fms_kind(c) for c in ('Fly Tipping', 'Light on during daylight hours',
                                                    'Graffiti / Flyposting on stop', 'Abandoned vehicles', 'Weeding Request')],
                         ['Fly-tipping', 'Street lights', 'Graffiti', 'Abandoned vehicles', 'Other'])


class TestWeekly(unittest.TestCase):
    SAT_10 = datetime(2026, 11, 28, 10, 30, tzinfo=timezone.utc)      # GMT, so 10:30 London

    def test_due_only_on_its_day_from_its_hour_once(self):
        self.assertEqual(bp.weekly_due({}, self.SAT_10, set(), 'fixmystreet'), '2026-11-28')
        self.assertIsNone(bp.weekly_due({}, self.SAT_10 - timedelta(hours=1), set(), 'fixmystreet'))
        self.assertIsNone(bp.weekly_due({}, self.SAT_10, set(), 'inaturalist'))
        self.assertIsNone(bp.weekly_due({'fixmystreet_for': '2026-11-28'}, self.SAT_10, set(), 'fixmystreet'))
        self.assertIsNone(bp.weekly_due({}, self.SAT_10, {'fixmystreet:2026-11-28'}, 'fixmystreet'))

    def test_empty_week_is_marked_done(self):
        state, queue = {}, []
        bp.add_weekly(state, queue, self.SAT_10, set(), 'fixmystreet', lambda st, k, n: {'empty': True})
        self.assertEqual((queue, state['fixmystreet_for']), ([], '2026-11-28'))


class TestINaturalist(unittest.TestCase):
    def obs(self, oid, taxon, licence='cc-by', **extra):
        o = {'id': oid, 'observed_on': '2026-11-27', 'user': {'login': 'jamie-aa'},
             'taxon': {'id': taxon, 'name': 'Clematis vitalba', 'preferred_common_name': "old man's beard",
                       'iconic_taxon_name': 'Plantae'},
             'photos': [{'license_code': licence, 'attribution': '(c) jamie-aa, some rights reserved (CC BY)',
                         'url': 'https://static.inaturalist.org/photos/1/square.jpg'}]}
        o.update(extra)
        return o

    def run_item(self, results, state=None):
        import json
        return bp.inaturalist_item(state or {}, '2026-11-29', NOW, fetcher=lambda url: json.dumps({'results': results}))

    def test_first_usable_observation(self):
        item = self.run_item([self.obs(1, 10, licence='cc-by-nc'), self.obs(2, 11, obscured=True),
                              self.obs(3, 12, geoprivacy='private'), self.obs(4, 13)])
        self.assertEqual(item['pick'], 4)
        self.assertEqual(item['text'], "🌿 Spotted near Brockley on 27 November: Old man's beard (Clematis vitalba)"
                                       '\n\nPhoto (c) jamie-aa, some rights reserved (CC BY), via iNaturalist')
        self.assertEqual(item['card'][2], 'https://static.inaturalist.org/photos/1/medium.jpg')
        self.assertEqual(item['url'], 'https://www.inaturalist.org/observations/4')

    def test_cc0_credits_the_observer(self):
        item = self.run_item([self.obs(4, 13, licence='cc0')])
        self.assertTrue(item['text'].endswith('Photo by jamie-aa (CC0), via iNaturalist'))

    def test_posted_observation_and_species_skipped(self):
        self.assertEqual(self.run_item([self.obs(4, 13)], {'inaturalist_done': [4]}), {'empty': True})
        self.assertEqual(self.run_item([self.obs(5, 13)], {'inaturalist_taxa': [13]}), {'empty': True})
        self.assertIsNone(bp.inaturalist_item({}, 'k', NOW, fetcher=lambda url: None))

    def test_mark_posted_records_species(self):
        item = self.run_item([self.obs(4, 13)])
        state = {}
        bp.mark_posted(state, item, NOW)
        self.assertEqual((state['inaturalist_done'], state['inaturalist_taxa'], state['inaturalist_for']),
                         ([4], [13], '2026-11-29'))


GEO_RSS = """<?xml version="1.0" encoding="ISO-8859-1"?>
<rdf:RDF xmlns="http://purl.org/rss/1.0/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns:georss="http://www.georss.org/georss" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item rdf:about="x"><title>TQ3675 : Brockley station</title><link>https://www.geograph.org.uk/photo/200</link>
<dc:creator>Derek Harper</dc:creator><georss:point>51.4646 -0.0376</georss:point></item>
<item rdf:about="y"><title>TQ3675 : Platform 1</title><link>https://www.geograph.org.uk/photo/100</link>
<dc:creator>A Person</dc:creator><georss:point>51.4647 -0.0377</georss:point></item>
<item rdf:about="z"><title>TQ3874 : Far away</title><link>https://www.geograph.org.uk/photo/50</link>
<dc:creator>B Person</dc:creator><georss:point>51.43 -0.01</georss:point></item>
</rdf:RDF>"""


def geo_page(licence='http://creativecommons.org/licenses/by-sa/2.0/', image=True):
    return ((f'<meta property="og:image" content="https://t0.geograph.org.uk/stamped/1.jpg" />' if image else '')
            + '<dt>Date Taken</dt> <dd class=numeric title="16 years ago">Friday, 11 March, 2011 &nbsp;'
            + f'<a href="{licence}">Creative Commons Licence</a>')


class TestGeograph(unittest.TestCase):
    def fetcher(self, pages):
        def get(url, binary=False):
            if 'postcodes.io' in url:
                return '{"status":200,"result":[{"postcode":"SE4 1UT","admin_ward":"Brockley"}]}'
            return pages.get(url, GEO_RSS.encode('latin-1') if 'syndicator' in url else None)
        return get

    def test_pool_is_near_and_earliest_unposted_is_picked(self):
        pages = {'https://www.geograph.org.uk/photo/100': geo_page(image=False),
                 'https://www.geograph.org.uk/photo/200': geo_page()}
        sleeps = []
        item = bp.geograph_item({}, '2026-12-02', NOW, fetcher=self.fetcher(pages), sleep=sleeps.append)
        self.assertEqual(len(sleeps), len(bp.GEOGRAPH_SQUARES) - 1)
        self.assertEqual(item['pick'], 200)            # 100 has no picture; 50 is too far
        self.assertEqual(item['text'], '📷 Brockley station, 11 March 2011\n📍 SE4, Brockley ward'
                                       '\n\nPhoto © Derek Harper, CC BY-SA 2.0, via Geograph')
        self.assertEqual(item['tags'], ['Brockley', 'history'])
        self.assertEqual(item['card'][2], 'https://t0.geograph.org.uk/stamped/1.jpg')

    def test_newest_and_earliest_take_turns(self):
        pages = {f'https://www.geograph.org.uk/photo/{i}': geo_page() for i in (100, 200)}
        for done, want in (([], 100), ([1], 200), ([1, 2], 100), ([1, 2, 3], 200), ([1, 2, 200], 100)):
            item = bp.geograph_item({'geograph_done': done}, 'k', NOW, fetcher=self.fetcher(pages), sleep=lambda s: None)
            self.assertEqual(item['pick'], want, done)

    def test_other_licence_and_posted_skipped(self):
        pages = {'https://www.geograph.org.uk/photo/100': geo_page(licence='http://creativecommons.org/licenses/by-nc/2.0/'),
                 'https://www.geograph.org.uk/photo/200': geo_page()}
        item = bp.geograph_item({'geograph_done': [200]}, 'k', NOW, fetcher=self.fetcher(pages), sleep=lambda s: None)
        self.assertEqual(item, {'empty': True})
        self.assertIsNone(bp.geograph_item({}, 'k', NOW, fetcher=lambda url, binary=False: None, sleep=lambda s: None))

    def test_no_place_line_when_the_lookup_fails(self):
        self.assertEqual(bp.where_is(51.46, -0.03, fetcher=lambda url: None), '')
        self.assertEqual(bp.where_is(51.46, -0.03, fetcher=lambda url: '{"status":200,"result":null}'), '')

    def test_date_taken_as_given(self):
        for dd, want in (('Friday, 11 March, 2011 &nbsp;', '11 March 2011'), ('September 2003 &nbsp;', 'September 2003'),
                         ('2003 &nbsp;', '2003')):
            self.assertEqual(bp.geograph_page(f'<dt>Date Taken</dt>\n\t<dd class=numeric title="x">{dd}</dd>')[2], want)

    def test_latin1_page_decoded(self):
        page = geo_page().replace('Friday, 11 March', 'Friday, 11 March').encode('latin-1') + 'Café £'.encode('latin-1')
        pages = {'https://www.geograph.org.uk/photo/100': page, 'https://www.geograph.org.uk/photo/200': page}
        item = bp.geograph_item({}, 'k', NOW, fetcher=self.fetcher(pages), sleep=lambda s: None)
        self.assertEqual(item['pick'], 100)


class TestDryRun(unittest.TestCase):
    def test_dry_run_writes_no_state(self):
        with mock.patch.object(bp, 'collect_news', return_value=([], [])), \
             mock.patch.object(bp, 'current_premises', return_value={1: premise(1)}), \
             mock.patch.object(bp, 'save_state') as save, \
             mock.patch.object(bp, 'load_state', return_value=None), \
             mock.patch('sys.argv', ['x', '--dry-run']):
            self.assertEqual(bp.main(), 0)
            save.assert_not_called()


SOUTHERN_STATUS = json.dumps([{'lineStatuses': [
    {'statusSeverity': 9, 'reason': 'https://www.nationalrail.co.uk/service-disruptions/forest-hill-20261201/'},
    {'statusSeverity': 9, 'reason': 'https://www.nationalrail.co.uk/service-disruptions/horsham-20261201/'}]}])
NR_PAGE = ('<html><head><meta property="og:title" content="Incident: {place} | National Rail"></head>'
           '<body><h1 class="x">{summary}</h1></body></html>')


def nr_fetcher(status=SOUTHERN_STATUS, pages=None):
    pages = pages if pages is not None else {
        'forest-hill-20261201': NR_PAGE.format(place='Forest Hill',
                                               summary='Disruption between London Bridge and Norwood Junction expected until 18:00'),
        'horsham-20261201': NR_PAGE.format(place='Horsham', summary='Disruption between Horsham and Three Bridges')}
    def f(url, headers=()):
        if url == bp.SOUTHERN_API:
            return status
        for slug, page in pages.items():
            if slug in url:
                return page
        return None
    return f


class TestSouthern(unittest.TestCase):
    def test_times_in_house_style(self):
        self.assertEqual(bp.clock_times('No trains until approximately 10:30.'),
                         'No trains until approximately 10:30 a.m.')
        self.assertEqual(bp.clock_times('expected until 18:00'), 'expected until 6 p.m.')
        self.assertEqual(bp.clock_times('from 00:00 to 12:00, the 07:42'), 'from 12 a.m. to 12 p.m., the 7:42 a.m.')
        self.assertEqual(bp.clock_times('ref 10:30:00 and 25:00'), 'ref 10:30:00 and 25:00')   # not clock times

    def run_s(self, state, **kw):
        queue = []
        bp.add_southern(state, queue, NOW, set(), fetcher=nr_fetcher(**kw))
        return queue

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_s(state), [])
        self.assertEqual(sorted(state['southern']), ['forest-hill-20261201', 'horsham-20261201'])

    def test_only_brockley_route_disruptions_post(self):
        state = {'southern': []}
        q = self.run_s(state)
        self.assertEqual([i['for'] for i in q], ['forest-hill-20261201'])
        self.assertEqual(q[0]['text'], '🚆 Southern: Disruption between London Bridge and Norwood Junction '
                                       'expected until 6 p.m.')
        self.assertEqual(q[0]['url'], 'https://www.nationalrail.co.uk/disruptions/forest-hill-20261201/')
        self.assertEqual(bp.card_fields(q[0])[0], 'Southern: Forest Hill')
        self.assertIn('horsham-20261201', state['southern'])          # elsewhere: remembered, never posted
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(self.run_s(state), [])

    def test_unreadable_page_is_tried_again(self):
        state = {'southern': []}
        self.assertEqual(self.run_s(state, pages={}), [])
        self.assertEqual(state['southern'], [])
        self.assertEqual(len(self.run_s(state)), 1)

    def test_ended_disruption_forgotten_and_status_unreadable_changes_nothing(self):
        state = {'southern': ['old-20261101']}
        self.run_s(state, status=json.dumps([{'lineStatuses': [{'statusSeverity': 10}]}]))
        self.assertEqual(state['southern'], [])
        state = {'southern': ['x']}
        self.assertEqual(self.run_s(state, status='not json'), [])
        self.assertEqual(state['southern'], ['x'])

    def test_urgent_review_id_and_reject(self):
        it = self.run_s({'southern': []})[0]
        self.assertIn('southern', bp.URGENT_KINDS)
        self.assertEqual(rv.item_id(it), 'southern:forest-hill-20261201')
        state = {'posted': {}}
        bp.reject_item(state, it, NOW)
        self.assertEqual(state['southern'], ['forest-hill-20261201'])


def outlet(uid, status, river='River Ravensbourne / Deptford Creek', name='Deptford Creek CSO'):
    return {'uniqueId': uid, 'alertStatus': status, 'receivingWaterCourse': river, 'locationName': name}


def thames_fetcher(*outlets, pages=None):
    def f(url, headers=()):
        if pages is not None:
            return pages(url)
        return json.dumps({'items': list(outlets)})
    return f


class TestThames(unittest.TestCase):
    def run_t(self, state, *outlets, on=True, pages=None):
        queue = []
        bp.add_thames(state, queue, NOW, set(), fetcher=thames_fetcher(*outlets, pages=pages), on=on)
        return queue

    def test_off_until_registered(self):
        self.assertFalse(bp.THAMES_ON)
        state = {}
        self.assertEqual(self.run_t(state, outlet('A', 'Discharging'), on=None), [])
        self.assertEqual(state, {})

    def test_first_check_records_only_our_rivers(self):
        state = {}
        self.assertEqual(self.run_t(state, outlet('A', 'Discharging'),
                                    outlet('Q', 'Not discharging', 'Quaggy', 'Well Hall Road Eltham'),
                                    outlet('T', 'Discharging', 'River Thames', 'Greenwich CSO')), [])
        self.assertEqual(state['thames'], {'A': 'Discharging', 'Q': 'Not discharging'})

    def test_start_and_stop_post_once_each(self):
        state = {'thames': {'A': 'Not discharging'}}
        q = self.run_t(state, outlet('A', 'Discharging'))
        self.assertEqual(q[0]['text'], '🟤 Sewage spill: Thames Water’s Deptford Creek storm overflow is '
                                       'discharging into the River Ravensbourne / Deptford Creek now.'
                                       '\n\nThames Water open data')
        self.assertEqual(q[0]['url'], bp.THAMES_LICENCE)
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(self.run_t(state, outlet('A', 'Discharging')), [])
        q = self.run_t(state, outlet('A', 'Not discharging'))
        self.assertTrue(q[0]['text'].startswith('✅ Thames Water’s Deptford Creek storm overflow has stopped'))
        self.assertIn('thames', bp.URGENT_KINDS)
        self.assertIn('written from it', bp.card_fields(q[0])[1])

    def test_offline_and_new_quiet_outlets_post_nothing(self):
        state = {'thames': {'A': 'Discharging'}}
        self.assertEqual(self.run_t(state, outlet('A', 'Offline'), outlet('B', 'Not discharging')), [])
        self.assertEqual(state['thames'], {'A': 'Discharging', 'B': 'Not discharging'})

    def test_pages_are_all_read_and_a_bad_page_changes_nothing(self):
        full = [outlet(f'X{i}', 'Not discharging', 'River Thames') for i in range(bp.THAMES_PAGE)]
        seen = []

        def pages(url):
            seen.append(url)
            return json.dumps({'items': full if url.endswith('offset=0') else [outlet('A', 'Discharging')]})
        q = self.run_t({'thames': {'A': 'Not discharging'}}, pages=pages)
        self.assertEqual((len(seen), len(q)), (2, 1))
        state = {'thames': {'A': 'Not discharging'}}
        self.assertEqual(self.run_t(state, pages=lambda url: json.dumps({'items': full}) if url.endswith('=0') else None), [])
        self.assertEqual(state['thames'], {'A': 'Not discharging'})


def bus_status(*rows):
    return json.dumps([{'name': name, 'lineStatuses': [{'statusSeverity': sev, 'reason': reason}]}
                       for name, sev, reason in rows])


PECKHAM = 'RYE LANE: ROUTES 12,36,171,343 are on diversion due to a collision blocking Rye Lane.'
LOCAL = 'BROCKLEY ROAD: Routes 171 and 172 are diverted due to roadworks at Brockley Cross.'


class TestBuses(unittest.TestCase):
    def setUp(self):
        # These notices date from late 2026: tidy them as read then, or the
        # expected text gains years from 1 January 2027.
        real = bp.tfl_tidy
        patcher = mock.patch.object(bp, 'tfl_tidy', lambda text, year=2026: real(text, year))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_b(self, state, status):
        queue = []
        bp.add_buses(state, queue, NOW, set(), fetcher=lambda url, headers=(): status)
        return queue

    def test_first_check_records_and_posts_nothing(self):
        state = {}
        self.assertEqual(self.run_b(state, bus_status(('171', 6, LOCAL))), [])
        self.assertEqual(state['buses'], [bp.bus_key(LOCAL)])

    def test_only_local_disruptions_post_once_per_notice(self):
        state = {'buses': []}
        q = self.run_b(state, bus_status(('171', 6, PECKHAM), ('343', 6, PECKHAM),
                                          ('172', 6, LOCAL), ('171', 6, LOCAL), ('N171', 6, LOCAL),
                                          ('122', 10, '')))
        self.assertEqual(len(q), 1)
        self.assertTrue(q[0]['text'].startswith('🚌 Buses 171, 172, N171: Brockley Road are diverted due to'))
        # Brockley Cross is named, Brockley Road isn't: the place stays
        self.assertNotIn('Powered by', q[0]['text'])
        self.assertEqual(q[0]['url'], 'https://tfl.gov.uk/bus/status/?input=171&lineIds=171')
        self.assertIn('Powered by TfL Open Data', bp.card_fields(q[0])[1])
        self.assertEqual(bp.card_fields(q[0])[0], 'Bus status')
        bp.mark_posted(state, q[0], NOW)
        self.assertEqual(self.run_b(state, bus_status(('171', 6, LOCAL))), [])

    def test_a_road_near_brockley_counts(self):
        q = self.run_b({'buses': []}, bus_status(('484', 6, 'Route 484 diverted away from Endwell Road.')))
        self.assertTrue(q[0]['text'].startswith('🚌 Bus 484'))

    def test_ended_forgotten_and_unreadable_changes_nothing(self):
        state = {'buses': ['old']}
        self.run_b(state, bus_status(('171', 10, '')))
        self.assertEqual(state['buses'], [])
        state = {'buses': ['x']}
        self.assertEqual(self.run_b(state, 'not json'), [])
        self.assertEqual(state['buses'], ['x'])

    def test_the_484_diversion_tidied(self):
        # the notice as posted 30 November 2026, shouting and 24-hour
        reason = ('LEWISHAM HIGH STREET, SE13 - Nightly, between 21:00 - 05:00 from 30 November 2026 until '
                  '05 December 2026, ROUTES 484 P4 will be on diversion via Lee High Road. '
                  'Please allow extra time for your journey.')
        q = self.run_b({'buses': []}, bus_status(('484', 6, reason.replace('Lee High', 'Brockley'))))
        self.assertEqual(q[0]['text'], '🚌 Bus 484: Lewisham High Street\n\nNightly, between 9 p.m. and 5 a.m. '
                                       'from 30 November until 5 December, Routes 484 and P4 will be on '
                                       'diversion via Brockley Road.')
        self.assertEqual(q[0]['url'], 'https://tfl.gov.uk/bus/status/?input=484&lineIds=484')

    def test_the_484_at_sprules_road_reads_as_one_line(self):
        # TfL's notice of 9 November 2026, as it stood on 1 December
        reason = ("SPRULES ROAD, SE4: ROUTE 484 is on diversion towards Camberwell Green until 17:00 on "
                  "16 December 2026 due to carriageway resurfacing works. Buses are diverted via Shardeloes "
                  "Road and Vesta Road, missing the stops 'Endwell Road' and 'Sprules Road'. Please allow "
                  "extra time for your journey.")
        q = self.run_b({'buses': []}, bus_status(('484', 6, reason)))
        self.assertEqual(q[0]['text'], '🚌 Bus 484 is on diversion towards Camberwell Green until '
                                       '5 p.m. on 16 December due to carriageway resurfacing works. Buses are '
                                       'diverted via Shardeloes Road and Vesta Road, missing the stops Endwell '
                                       'Road and Sprules Road.')

    def test_the_172_at_new_year_reads_as_one_line(self):
        # as he reworded the post of 31 December 2026
        reason = ('NEW YEARS EVE AND NEW YEARS DAY: Route 172: From 0430 New Years Eve until 0600 New Years Day, '
                  'buses operate between Brockley Rise and Elephant & Castle only. No service between Elephant & '
                  'Castle and Aldwych.')
        q = self.run_b({'buses': []}, bus_status(('172', 6, reason)))
        self.assertEqual(q[0]['text'], '🚌 Bus 172: From 4:30 a.m. New Year’s Eve until 6 a.m. New Year’s Day, '
                                       'buses operate between Brockley Rise and Elephant & Castle only. No service '
                                       'between Elephant & Castle and Aldwych.')

    def test_a_labelled_notice_keeps_what_the_heading_lacks(self):
        q = self.run_b({'buses': []}, bus_status(('172', 6, 'NEW YEARS EVE AND NEW YEARS DAY: Route 172: No service '
                                                            'to Brockley Rise on New Years Eve.')))
        self.assertEqual(q[0]['text'], '🚌 Bus 172: New Year’s Eve and New Year’s Day\n\nNo service to Brockley '
                                       'Rise on New Year’s Eve.')
        self.assertIsNone(bp.bus_label('Routes 484 and P4: No service', ['484']))    # would lose the P4
        self.assertIsNone(bp.bus_label('From 4 p.m.: no service', ['484']))

    def test_the_place_stays_when_named_only_past_the_cut(self):
        # TfL's full notice, read for 1 December 2026 overnight
        reason = ("LEWISHAM HIGH STREET, SE13 - Nightly, between 21:00 - 05:00 from 30 November 2026 until "
                  "05 December 2026, ROUTES 484 P4 will be on diversion via Lee High Road, Eltham Road, A20 Sidcup "
                  "Road, Westhorne Avenue, St Mildreds Road, Brownhill Road, Plassy Road, Sangley Road, Rushey "
                  "Green, Lewisham High Street and Ladywell Road in both directions due to resurfacing works. Bus "
                  "stops between Lewisham Centre and Morley Road will be missed in both directions. Please check "
                  "with the driver, plan ahead and allow extra time for your journey.")
        q = self.run_b({'buses': []}, bus_status(('484', 6, reason)))
        self.assertEqual(q[0]['text'], '🚌 Bus 484: Lewisham High Street\n\nNightly, between 9 p.m. and 5 a.m. from '
                                       '30 November until 5 December, Routes 484 and P4 will be on diversion in '
                                       'both directions due to resurfacing works. Bus stops between Lewisham '
                                       'Centre and Morley Road will be missed in both directions.')

    def test_the_subject_goes_only_when_the_heading_names_it(self):
        self.assertEqual(bp.bus_subject('ROUTE 484 is on diversion', ['484']), 'is on diversion')
        self.assertEqual(bp.bus_subject('Routes 171 and 172 are diverted', ['171', '172', 'N171']), 'are diverted')
        self.assertIsNone(bp.bus_subject('ROUTES 484 P4 will be on diversion', ['484']))     # would lose the P4
        self.assertIsNone(bp.bus_subject('Nightly, between 9 p.m. and 5 a.m.', ['484']))
        self.assertEqual(bp.tfl_tidy("King's College Hospital, missing 'Endwell Road'", year=2026),
                         "King's College Hospital, missing Endwell Road")

    def test_tidy_leaves_other_years_and_plain_text(self):
        self.assertEqual(bp.tfl_tidy('until 3 January 2027, 9 p.m. - 5 a.m.', year=2026),
                         'until 3 January 2027, 9 p.m. to 5 a.m.')
        self.assertEqual(bp.tfl_tidy('London Buses are accepting tickets. Buses are diverted.', year=2026),
                         'London buses are accepting tickets. Buses are diverted.')
        self.assertEqual(bp.tfl_tidy('ROUTE 484 is on diversion', year=2026), 'Route 484 is on diversion')
        self.assertEqual(bp.tfl_tidy('Missed both ways. Please check with the driver, plan ahead and allow extra '
                                     'time for your journey.', year=2026), 'Missed both ways.')
        self.assertEqual(bp.bus_place('Route 484 diverted away from Endwell Road.'),
                         ('', 'Route 484 diverted away from Endwell Road.'))
        self.assertEqual(bp.bus_place("SPRULES ROAD, SE4: ROUTE 484 is on diversion")[0], 'Sprules Road')
        self.assertEqual(bp.bus_link('N171'), 'https://tfl.gov.uk/bus/status/?input=N171&lineIds=n171')

    def test_the_card_draws_the_diversion_map(self):
        it = self.run_b({'buses': []}, bus_status(('171', 6, LOCAL), ('172', 6, LOCAL)))[0]
        self.assertEqual(it['map'], {'routes': ['171', '172'], 'reason': LOCAL})
        self.assertEqual(bp.card_image(it, '', renderer=lambda spec: b'map:' + spec['reason'].encode()),
                         b'map:' + LOCAL.encode())
        self.assertIsNone(bp.card_image({'kind': 'buses'}, ''))          # queued before the map: none

    def test_urgent_and_review_id(self):
        it = self.run_b({'buses': []}, bus_status(('171', 6, LOCAL)))[0]
        self.assertIn('buses', bp.URGENT_KINDS)
        self.assertEqual(rv.item_id(it), f'buses:{bp.bus_key(LOCAL)}')


def rescue_xlsx(*rows):
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['IncidentNumber', 'DateTimeOfCall', 'CalYear', 'Borough', 'Ward', 'Street', 'FinalDescription'])
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


RESCUE_ROWS = [
    ('1', datetime(2026, 11, 20, 20, 18), 2026, 'LEWISHAM', 'LADYWELL', 'ADELAIDE AVENUE',
     'KITTEN TRAPPED IN ENGINE OF CAR - OWNER ON SCENE'),
    ('2', datetime(2026, 11, 21, 9, 0), 2026, 'LEWISHAM', 'BROCKLEY', 'X ROAD', 'Redacted'),
    ('3', datetime(2026, 11, 22, 9, 0), 2026, 'LEWISHAM', 'CATFORD SOUTH', 'Y ROAD', 'CAT UP TREE'),
    ('4', datetime(2026, 11, 23, 17, 2), 2026, 'LEWISHAM', 'TELEGRAPH HILL', 'DRAKEFELL ROAD',
     'CAT STUCK IN CRAWL SPACE  - NEAR THE BATH - FLAT C'),
    ('5', datetime(2026, 3, 1, 9, 0), 2026, 'LEWISHAM', 'BROCKLEY', 'Z ROAD', 'OLD ONE'),
]


def rescue_fetcher(rows=RESCUE_ROWS, dataset=None):
    def f(url, headers=(), binary=False):
        if url == bp.RESCUE_DATASET:
            return dataset if dataset is not None else json.dumps(
                {'result': {'resources': [{'url': 'https://x/download/2ogkn/abc/Animal%20Rescue.csv.xlsx'}]}})
        return rescue_xlsx(*rows) if binary else None
    return f


class TestRescues(unittest.TestCase):
    ELEVEN = datetime(2026, 11, 29, 11, 0, tzinfo=timezone.utc)

    def run_r(self, state, when=None, **kw):
        queue = []
        bp.add_rescues(state, queue, when or self.ELEVEN, set(), fetcher=rescue_fetcher(**kw))
        return queue

    def test_description_first_clause_lower_case(self):
        self.assertEqual(bp.rescue_description('KITTEN TRAPPED IN ENGINE OF CAR - OWNER ON SCENE'),
                         'kitten trapped in engine of car')
        self.assertEqual(bp.rescue_description('PARROT TRAPPED ON ROOF - TRAPPED BY LEG     ***PLEASE'),
                         'parrot trapped on roof')
        self.assertEqual(bp.rescue_description('FOX CUB STUCK RIVER BANK       NEAR   GREEN BRIDGE'),
                         'fox cub stuck river bank')

    def test_first_check_records_everything(self):
        state = {}
        self.assertEqual(self.run_r(state), [])
        self.assertEqual(state['rescues'], ['1', '2', '4', '5'])          # four wards only

    def test_new_rescues_post_ward_and_date_not_street(self):
        state = {'rescues': []}
        q = self.run_r(state)
        self.assertEqual([i['for'] for i in q], ['1', '4'])                 # redacted and old ones skipped
        self.assertEqual(q[0]['text'], '🚒 Fire brigade animal rescue, Ladywell, Friday, 20 November: '
                                       'kitten trapped in engine of car.\n\n'
                                       'London Fire Brigade data, Open Government Licence')
        self.assertTrue(q[1]['text'].startswith('🚒 Fire brigade animal rescue, Telegraph Hill, Monday, '
                                                '23 November: cat stuck in crawl space.'))
        self.assertNotIn('DRAKEFELL', q[1]['text'].upper())
        self.assertEqual(sorted(state['rescues']), ['2', '5'])
        bp.mark_posted(state, q[0], NOW)
        self.assertIn('1', state['rescues'])

    def test_once_a_day_from_ten(self):
        state = {'rescues': []}
        self.assertEqual(self.run_r(state, when=datetime(2026, 11, 29, 9, 30, tzinfo=timezone.utc)), [])
        self.assertNotIn('rescues_checked', state)
        self.assertEqual(len(self.run_r(state)), 2)
        self.assertEqual(self.run_r({'rescues': [], 'rescues_checked': '2026-11-29'}), [])

    def test_unreadable_changes_nothing(self):
        for kw in ({'dataset': 'not json'}, {'dataset': json.dumps({'result': {'resources': []}})}):
            state = {'rescues': ['x']}
            self.assertEqual(self.run_r(state, **kw), [])
            self.assertEqual(state, {'rescues': ['x']})
        state = {'rescues': ['x']}
        bp.add_rescues(state, [], self.ELEVEN, set(),
                       fetcher=lambda url, headers=(), binary=False: rescue_fetcher()(url) if not binary else b'junk')
        self.assertEqual(state, {'rescues': ['x']})

    def test_card_review_id_and_not_urgent(self):
        it = self.run_r({'rescues': []})[0]
        self.assertNotIn('rescue', bp.URGENT_KINDS)
        self.assertEqual(rv.item_id(it), 'rescue:1')
        self.assertEqual(bp.card_fields(it)[0], 'London Fire Brigade animal rescues')

if __name__ == '__main__':
    unittest.main()


class TestOutletPosts(unittest.TestCase):
    NOW = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    SAL = 'https://www.salamandernews.org/2026-11-library-contract/'

    def news(self, link, hours_old, outlet='Salamander News', title='Library contract'):
        return {'kind': 'news', 'text': 'Lewisham · ' + outlet, 'tags': ['Lewisham'], 'url': link,
                'keys': sorted({bp.title_key(title), bp.link_key(link)}), 'outlet': outlet,
                'title': title, 'summary': 's',
                'published': (self.NOW - timedelta(hours=hours_old)).isoformat()}

    def feed(self, link):
        post = {'uri': 'at://did:plc:sal/app.bsky.feed.post/abc', 'cid': 'c1',
                'record': {'text': 'Our story', 'embed': {'external': {'uri': link}}}}
        return json.dumps({'feed': [{'post': post}]})

    def test_outlet_post_becomes_a_repost(self):
        queue = [self.news(self.SAL, 2)]
        bp.use_outlet_posts({}, queue, self.NOW, fetcher=lambda u: self.feed(self.SAL + '?utm=x'),
                            asker=lambda s: self.fail('asked'))
        self.assertEqual((queue[0]['kind'], queue[0]['for'], queue[0]['cid']),
                         ('repost', 'at://did:plc:sal/app.bsky.feed.post/abc', 'c1'))
        state = {'posted': {}}
        bp.mark_posted(state, queue[0], self.NOW)
        self.assertTrue(all(k in state['posted'] for k in queue[0]['keys']))

    def test_waits_under_a_day_unless_breaking(self):
        state = {}
        queue = [self.news(self.SAL, 2), self.news(self.SAL + 'b', 3, title='Fire on Brockley Road')]
        asked = []
        def asker(stories):
            asked.append(len(stories))
            return {bp.title_key('Library contract'): False, bp.title_key('Fire on Brockley Road'): True}
        bp.use_outlet_posts(state, queue, self.NOW, fetcher=lambda u: '{"feed": []}', asker=asker)
        self.assertEqual([i['title'] for i in queue], ['Fire on Brockley Road'])
        queue = [self.news(self.SAL, 3)]                  # next run: answer remembered
        bp.use_outlet_posts(state, queue, self.NOW, fetcher=lambda u: '{"feed": []}', asker=asker)
        self.assertEqual((queue, asked), ([], [2]))

    def test_after_a_day_posts_our_own(self):
        queue = [self.news(self.SAL, 25)]
        bp.use_outlet_posts({}, queue, self.NOW, fetcher=lambda u: '{"feed": []}',
                            asker=lambda s: self.fail('asked'))
        self.assertEqual(queue[0]['kind'], 'news')

    def test_failed_check_waits_and_unreadable_feed_does_not(self):
        queue = [self.news(self.SAL, 2)]
        bp.use_outlet_posts({}, queue, self.NOW, fetcher=lambda u: '{"feed": []}', asker=lambda s: None)
        self.assertEqual(queue, [])
        queue = [self.news(self.SAL, 2)]
        bp.use_outlet_posts({}, queue, self.NOW, fetcher=lambda u: None, asker=lambda s: self.fail('asked'))
        self.assertEqual(queue[0]['kind'], 'news')

    def test_other_outlets_untouched(self):
        queue = [self.news('https://ladywell.live/x', 1, outlet='Ladywell Live')]
        bp.use_outlet_posts({}, queue, self.NOW, fetcher=lambda u: self.fail('fetched'))
        self.assertEqual(queue[0]['kind'], 'news')


import io
import urllib.parse

import brockley_map as bm

SPRULES = ("SPRULES ROAD, SE4: ROUTE 484 is on diversion towards Camberwell Green until 17:00 on 16 December 2026 "
           "due to carriageway resurfacing works. Buses are diverted via Shardeloes Road and Vesta Road, missing "
           "the stops 'Endwell Road' and 'Sprules Road'. Please allow extra time for your journey.")
LEWISHAM = ("LEWISHAM HIGH STREET, SE13 - Nightly, between 21:00 - 05:00 from 30 November 2026 until 05 December "
            "2026, ROUTES 484 P4 will be on diversion via Lee High Road, Eltham Road, A20 Sidcup Road, Westhorne "
            "Avenue and Lee High Road.")


def map_fetcher(roads, log=None):
    """TfL's 484 both ways (a line along -0.04, two stops a side), and
    Nominatim answering from `roads`: {name: [(name, lon, lat), ...]}."""
    def seq(direction):
        line = [[-0.04, 51.46], [-0.04, 51.47]]
        return json.dumps({'lineStrings': [json.dumps([line])], 'stopPointSequences': [{'stopPoint': [
            {'name': 'Endwell Road', 'lat': 51.4655, 'lon': -0.0383 + (0.0003 if direction == 'inbound' else 0)},
            {'name': 'Sprules Road', 'lat': 51.4677, 'lon': -0.0399},
            {'name': 'Brockley Station', 'lat': 51.464, 'lon': -0.037}]}]})

    def f(url, binary=False):
        if log is not None:
            log.append(url)
        if 'api.tfl.gov.uk' in url:
            return seq(url.rsplit('/', 1)[1])
        if 'nominatim' in url:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)['q'][0].replace(', London', '')
            return json.dumps([{'category': 'highway', 'name': n,
                                'geojson': {'type': 'LineString', 'coordinates': [[lo, la], [lo + 0.002, la]]}}
                               for n, lo, la in roads.get(q, [])])
        if 'tile.openstreetmap' in url:
            from PIL import Image
            out = io.BytesIO()
            Image.new('RGB', (256, 256), '#f2efe9').save(out, 'PNG')
            return out.getvalue()
    return f


class TestDiversionMap(unittest.TestCase):
    def test_what_the_notice_names(self):
        self.assertEqual(bm.named(SPRULES), {'missed': ['Endwell Road', 'Sprules Road'], 'ranges': [],
                                             'via': ['Shardeloes Road', 'Vesta Road']})
        self.assertEqual(bm.named(LEWISHAM), {'missed': [], 'ranges': [], 'via': ['Lee High Road', 'Eltham Road',
                                                                                  'Sidcup Road', 'Westhorne Avenue']})
        self.assertEqual(bm.named(LOCAL), {'missed': [], 'ranges': [], 'via': []})

    def test_stops_and_roads_found(self):
        roads = {'Shardeloes Road': [('Shardeloes Road', -0.036, 51.465), ('Shardeloes Road', -0.5, 51.6),  # far: dropped
                                     ('Shardeloes Lane', -0.036, 51.466)],                                   # other name
                 'Vesta Road': [('Vesta Road', -0.042, 51.468)]}
        shapes = bm.gather(['484'], SPRULES, map_fetcher(roads), pause=0)
        self.assertEqual(len(shapes['missed']), 2)          # one mark for each road side's pair
        self.assertEqual({k: len(v) for k, v in shapes['via'].items()}, {'Shardeloes Road': 1, 'Vesta Road': 1})

    def test_a_range_of_missed_stops(self):
        reason = ('Diverted via Shardeloes Road in both directions. Bus stops between Endwell Road and '
                  'Brockley Station will be missed in both directions.')
        self.assertEqual(bm.named(reason)['ranges'], [('Endwell Road', 'Brockley Station')])
        self.assertEqual(bm.named('Stops between Endwell Road and Brockley Station are open.')['ranges'], [])
        shapes = bm.gather(['484'], reason, map_fetcher({'Shardeloes Road': [('Shardeloes Road', -0.036, 51.465)]}),
                           pause=0)
        # Endwell Road (both sides, one mark), Sprules Road between them, Brockley Station
        self.assertEqual(len(shapes['missed']), 3)

    def test_a_road_counts_near_the_one_before_it(self):
        # Westhorne Avenue is 5 km from the 484, but runs on from Eltham Road
        roads = {'Eltham Road': [('Eltham Road', -0.02, 51.46), ('Eltham Road', 0.0, 51.46)],
                 'Westhorne Avenue': [('Westhorne Avenue', 0.035, 51.455)]}
        shapes = bm.gather(['484'], 'ROUTE 484 is diverted via Eltham Road and Westhorne Avenue.',
                           map_fetcher(roads), pause=0)
        self.assertEqual(list(shapes['via']), ['Eltham Road', 'Westhorne Avenue'])

    def test_nothing_named_or_found_draws_nothing(self):
        log = []
        self.assertIsNone(bm.render({'routes': ['171'], 'reason': LOCAL}, map_fetcher({}, log), pause=0))
        self.assertEqual(log, [])                           # not even asked
        self.assertIsNone(bm.render({'routes': ['484'], 'reason': 'Diverted via Nowhere Road.'},
                                    map_fetcher({}), pause=0))

    def test_draws_a_card_sized_jpeg(self):
        from PIL import Image
        roads = {'Shardeloes Road': [('Shardeloes Road', -0.036, 51.465)]}
        data = bm.render({'routes': ['484'], 'reason': SPRULES}, map_fetcher(roads), pause=0)
        self.assertTrue(data.startswith(b'\xff\xd8'))
        self.assertEqual(Image.open(io.BytesIO(data)).size, (1200, 628))

    def test_a_missing_tile_means_no_map(self):
        roads = {'Shardeloes Road': [('Shardeloes Road', -0.036, 51.465)]}
        f = map_fetcher(roads)
        self.assertIsNone(bm.render({'routes': ['484'], 'reason': SPRULES},
                                    lambda url, binary=False: None if 'tile' in url else f(url, binary), pause=0))


class TestDiversionClip(unittest.TestCase):
    # A road along y = 51.47 from x = -0.06 to 0.0, in three joined pieces;
    # the route meets it at x = -0.05, the next road crosses at x = -0.02.
    ROAD = [[(-0.06, 51.47), (-0.05, 51.47), (-0.04, 51.47)],
            [(-0.04, 51.47), (-0.03, 51.47), (-0.02, 51.47)],
            [(-0.02, 51.47), (-0.01, 51.47), (0.0, 51.47)]]
    NEXT = [[(-0.02, 51.47), (-0.02, 51.48)]]
    ROUTE = [[(-0.05, 51.46), (-0.05, 51.469)]]

    def test_a_road_is_cut_between_its_neighbours(self):
        out = bm.clip_roads({'Shardeloes Road': self.ROAD, 'Vesta Road': self.NEXT}, self.ROUTE)
        self.assertEqual(out['Shardeloes Road'], [[(-0.05, 51.47), (-0.04, 51.47), (-0.03, 51.47), (-0.02, 51.47)]])

    def test_unjoined_sides_keep_only_the_stretch_between(self):
        apart = [self.ROAD[0], [(-0.04, 51.4701), (-0.03, 51.4701), (-0.02, 51.4701)], self.ROAD[2]]   # a gap
        self.assertIsNone(bm.walk(apart, (-0.05, 51.47), (-0.02, 51.4701)))
        kept = bm.between(apart, (-0.05, 51.47), (-0.02, 51.4701))
        xs = [p[0] for run in kept for p in run]
        self.assertTrue(min(xs) >= -0.05 and max(xs) <= -0.02)

    def test_names_match_without_apostrophes(self):
        self.assertEqual(bm.plain("St Mildred's Road"), bm.plain('St Mildreds Road'))
