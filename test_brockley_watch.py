import json
import unittest
from unittest import mock

import brockley_watch as w


class TestWatch(unittest.TestCase):
    def test_outlet_domains(self):
        d = w.outlets()
        self.assertEqual(d['BBC News'], 'bbc.co.uk')
        self.assertEqual(d['Ladywell Live'], 'ladywell-live.org')
        self.assertNotIn('Salamander News', d)            # already tagged

    def fake_get(self, handles=(), actors=()):
        def get(url, headers=()):
            if 'resolveHandle' in url:
                h = url.rsplit('=', 1)[1]
                return {'did': 'did:plc:x'} if h in handles else {}
            return {'actors': list(actors)}
        return get

    def test_domain_handle_and_homepage_link_found(self):
        with mock.patch.object(w, 'outlets', return_value={'Ladywell Live': 'ladywell-live.org'}):
            found, failed = w.check_outlets(get=self.fake_get(handles={'ladywell-live.org'}),
                                            home=lambda d: ['ladywelllive.bsky.social'])
        self.assertEqual(failed, [])
        self.assertEqual(sorted(f['key'] for f in found),
                         ['outlet:ladywell-live.org', 'outlet:ladywelllive.bsky.social'])

    def test_unofficial_bots_and_bridges_ignored(self):
        actors = [{'handle': 'x.brid.gy', 'description': 'standard.co.uk'},
                  {'handle': 'bot.bsky.social', 'description': 'Unofficial feed of standard.co.uk'},
                  {'handle': 'real.bsky.social', 'displayName': 'The Standard', 'description': 'www.standard.co.uk'}]
        with mock.patch.object(w, 'outlets', return_value={'The Standard': 'standard.co.uk'}):
            found, _ = w.check_outlets(get=self.fake_get(actors=actors), home=lambda d: [])
        self.assertEqual([f['key'] for f in found], ['outlet:real.bsky.social'])

    def test_failures_are_reported(self):
        with mock.patch.object(w, 'outlets', return_value={'X': 'x.org'}):
            _, failed = w.check_outlets(get=lambda url, headers=(): None, home=lambda d: None)
        self.assertEqual(failed, ['X: homepage unreadable', 'X: Bluesky search failed'])

    def test_cameras_need_a_key_and_skip_traffic(self):
        self.assertEqual(w.check_cameras(key=lambda: '')[1][0][:28], 'cameras: no Windy API key in')
        cams = {'webcams': [{'webcamId': 1508414303, 'title': 'London: A205'},
                            {'webcamId': 1, 'title': 'Jam', 'categories': [{'id': 'traffic', 'name': 'Traffic'}]},
                            {'webcamId': 1649436182, 'title': 'Ministry Way Weather', 'location': {'city': 'London'}}]}
        found, failed = w.check_cameras(get=lambda url, headers=(): cams, key=lambda: 'k')
        self.assertEqual(([f['key'] for f in found], failed), (['camera:1649436182'], []))
        self.assertEqual(w.check_cameras(get=lambda url, headers=(): None, key=lambda: 'k')[1],
                         ['cameras: Windy did not answer'])

    def test_cameras_read_every_page(self):
        urls = []
        def get(url, headers=()):
            urls.append(url)
            off = int(url.split('offset=')[1].split('&')[0])
            page = [{'webcamId': 1508400000 + i, 'title': 'London: A2'} for i in range(off, min(off + 50, 120))]
            if off == 100:
                page[-1] = {'webcamId': 1649436182, 'title': 'Ministry Way Weather'}
            return {'total': 120, 'webcams': page}
        found, failed = w.check_cameras(get=get, key=lambda: 'k')
        self.assertEqual(([f['key'] for f in found], failed, len(urls)), (['camera:1649436182'], [], 3))

    def test_cameras_a_failed_page_is_not_checked(self):
        pages = iter([{'total': 120, 'webcams': [{'webcamId': 1, 'title': 'x'}] * 50}, None])
        found, failed = w.check_cameras(get=lambda url, headers=(): next(pages), key=lambda: 'k')
        self.assertEqual((found, failed), ([], ['cameras: Windy did not answer']))

    def run_main(self, state, outlets_result, cameras_result, tmp, sources_result=([], [], None)):
        sent = []
        path = tmp / 'watch_state.json'
        if state is not None:
            path.write_text(json.dumps(state))
        with mock.patch.object(w, 'STATE', path), \
             mock.patch.object(w, 'check_outlets', return_value=outlets_result), \
             mock.patch.object(w, 'check_cameras', return_value=cameras_result), \
             mock.patch.object(w, 'check_sources', return_value=sources_result), \
             mock.patch.object(w.subprocess, 'run', side_effect=lambda *a, **k: sent.append(k.get('input'))), \
             mock.patch('sys.argv', ['brockley_watch.py']):
            code = w.main()
        self.saved = json.loads(path.read_text())
        return code, sent, self.saved['seen']

    def test_seen_per_half_and_mail_only_when_new(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            o = ([{'key': 'outlet:a', 'what': 'A'}], [])
            c = ([], ['cameras: no Windy API key in the Keychain (windy-webcams-api)'])
            code, sent, seen = self.run_main(None, o, c, tmp)
            self.assertEqual((code, seen, len(sent)), (2, ['outlet:a'], 1))
            code, sent, seen = self.run_main({'seen': seen}, o, c, tmp)
            self.assertEqual((code, sent), (2, []))           # nothing new: no mail
            code, sent, seen = self.run_main({'seen': seen}, ([], ['X: Bluesky search failed']),
                                             ([{'key': 'camera:9', 'what': 'C'}], []), tmp)
            self.assertEqual((seen, len(sent)), (['camera:9', 'outlet:a'], 1))

    def test_sources_seen_and_datasets_remembered(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            s = ([{'key': 'account:did:1', 'what': 'account @x'}], [], ['dataset:lds:a'])
            code, sent, seen = self.run_main({'seen': []}, ([], []), ([], []), tmp, s)
            self.assertEqual((code, seen, self.saved['datasets'], len(sent)),
                             (1, ['account:did:1'], ['dataset:lds:a'], 1))
            # A failed judge returns no datasets: the remembered ones stay as they were.
            code, sent, seen = self.run_main(self.saved, ([], []), ([], []), tmp,
                                             ([], ['source judge: Claude did not answer for every candidate'], None))
            self.assertEqual((code, self.saved['datasets'], sent), (2, ['dataset:lds:a'], []))


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


NOW = w.datetime(2026, 12, 2, 10, 15, tzinfo=w.timezone.utc)


def post(uri, did, handle, text, link=None, title=''):
    embed = Obj(external=Obj(uri=link, title=title)) if link else None
    return Obj(uri=uri, author=Obj(did=did, handle=handle, display_name=handle.split('.')[0]),
               record=Obj(text=text, embed=embed, facets=None))


class FakeClient:
    def __init__(self, posts, fail=False):
        self.posts, self.fail, self.queries = posts, fail, []
        self.app = Obj(bsky=Obj(feed=Obj(search_posts=self.search), actor=Obj(get_profiles=self.profiles)))

    def search(self, params):
        if self.fail:
            raise RuntimeError('403')
        self.queries.append(params)
        return Obj(posts=[p for p in self.posts if params['q'].strip('"').lower() in p.record.text.lower()],
                   cursor=None)

    def profiles(self, params):
        return Obj(profiles=[Obj(did=d, description=f'bio of {d}', followers_count=5) for d in params['actors']])


LDS_DATA = {'result': {'result': [
    {'id': 'new1', 'title': 'Trees by ward', 'metadata_created': '2026-11-20T00:00:00Z', 'notes': '<p>ward</p>'},
    {'id': 'old1', 'title': 'Old borough totals', 'metadata_created': '2019-01-01T00:00:00Z'}]}}
DGU_DATA = {'result': {'results': [
    {'id': 'g1', 'name': 'lewisham-thing', 'title': 'Lewisham thing', 'metadata_created': '2026-11-25T00:00:00Z'}]}}


def dataset_get(url, headers=()):
    return LDS_DATA if url == w.LDS else DGU_DATA


class TestSources(unittest.TestCase):
    def posts(self):
        return [post('at://1', 'did:local', 'crofton.bsky.social', 'Crofton Park book swap Saturday',
                     link='https://www.croftonnews.org/swap', title='Book swap'),
                post('at://2', 'did:local', 'crofton.bsky.social', 'Hilly Fields clean-up'),
                post('at://3', 'did:bot', 'roadworks.bsky.social', 'Road works on Brockley Road',
                     link='https://youtube.com/x'),
                post('at://4', 'did:known', 'transpontine.bsky.social', 'Brockley gig',
                     link='https://www.brockleymax.co.uk/x'),
                post('at://5', 'did:known', 'transpontine.bsky.social', 'Brockley history',
                     link='https://transpont.blogspot.com/2026/11/x.html')]

    def judge_keep(self, keep_kinds_ids=None):
        self.asked = []

        def judge(cands):
            self.asked = cands
            return {c['id']: (c.get('handle') == 'crofton.bsky.social' or c.get('domain') == 'croftonnews.org'
                              or c.get('title') == 'Trees by ward', 'why') for c in cands}
        return judge

    def run_sources(self, seen=(), judged=None, client=None, judge=None, get=dataset_get):
        return w.check_sources(set(seen), judged, NOW, client=client or FakeClient(self.posts()),
                               get=get, judge=judge or self.judge_keep(),
                               feed=lambda d: 'https://croftonnews.org/feed/')

    def test_search_terms_skip_se4_and_quote_two_words(self):
        self.assertIn('"Crofton Park"', w.SEARCH_TERMS)
        self.assertIn('Brockley', w.SEARCH_TERMS)
        self.assertNotIn('SE4', w.SEARCH_TERMS)

    def test_kept_accounts_sites_and_datasets_are_reported(self):
        found, failed, record = self.run_sources()
        self.assertEqual(failed, [])
        self.assertEqual(sorted(f['key'] for f in found),
                         ['account:did:local', 'dataset:lds:new1', 'site:croftonnews.org'])
        what = {f['key']: f['what'] for f in found}
        self.assertIn('2 posts naming the area', what['account:did:local'])
        self.assertIn('feed https://croftonnews.org/feed/', what['site:croftonnews.org'])
        self.assertIn('https://data.london.gov.uk/dataset/new1', what['dataset:lds:new1'])
        self.assertEqual(sorted(record), ['dataset:dgu:g1', 'dataset:lds:new1', 'dataset:lds:old1'])

    def test_known_accounts_platforms_and_feeds_are_not_asked(self):
        self.run_sources()
        handles = {c.get('handle') for c in self.asked}
        domains = {c.get('domain') for c in self.asked}
        self.assertNotIn('transpontine.bsky.social', handles)      # already reposted
        self.assertNotIn('youtube.com', domains)                    # a platform
        self.assertNotIn('brockleymax.co.uk', domains)              # already a feed
        self.assertNotIn('transpont.blogspot.com', domains)         # Google-hosted: left out
        bio = next(c for c in self.asked if c.get('handle') == 'crofton.bsky.social')['bio']
        self.assertEqual(bio, 'bio of did:local')

    def test_first_run_judges_only_this_months_datasets(self):
        self.run_sources(judged=None)
        self.assertEqual(sorted(c['title'] for c in self.asked if c['kind'] == 'dataset'),
                         ['Lewisham thing', 'Trees by ward'])
        self.run_sources(judged={'dataset:lds:new1', 'dataset:lds:old1'})
        self.assertEqual([c['title'] for c in self.asked if c['kind'] == 'dataset'], ['Lewisham thing'])

    def test_seen_accounts_and_sites_are_not_asked_again(self):
        self.run_sources(seen={'account:did:local', 'site:croftonnews.org'})
        self.assertFalse(any(c.get('handle') == 'crofton.bsky.social' or c.get('domain') == 'croftonnews.org'
                             for c in self.asked))

    def test_a_failed_or_partial_judge_reports_and_records_nothing(self):
        for judge in (lambda c: None, lambda c: {c[0]['id']: (True, 'x')}):
            found, failed, record = self.run_sources(judge=judge)
            self.assertEqual((found, record), ([], None))
            self.assertEqual(failed, ['source judge: Claude did not answer for every candidate'])

    def test_failed_search_still_judges_datasets(self):
        found, failed, record = self.run_sources(client=FakeClient([], fail=True))
        self.assertEqual(failed, ['Bluesky search: RuntimeError'])
        self.assertEqual([f['key'] for f in found], ['dataset:lds:new1'])
        self.assertIsNotNone(record)

    def test_failed_portal_is_not_checked_and_records_nothing(self):
        found, failed, record = self.run_sources(get=lambda url, headers=(): None)
        self.assertEqual(failed, ['datasets: London Datastore did not answer'])
        self.assertIsNone(record)
        self.assertEqual([f['key'] for f in found], ['account:did:local', 'site:croftonnews.org'])

    def test_judge_reads_claude_json_and_rejects_bad_ids(self):
        cands = [{'id': 'a1'}, {'id': 'd2'}]
        out = json.dumps({'result': 'ok [{"id": "a1", "keep": true, "why": "local"}, '
                                    '{"id": "zz", "keep": true}, {"id": "d2", "keep": "yes"}]'})
        seen = []

        def runner(cmd, **kw):
            seen.append((cmd, kw))
            return Obj(stdout=out)
        self.assertEqual(w.judge_sources(cands, runner=runner), {'a1': (True, 'local')})
        cmd, kw = seen[0]
        self.assertEqual(cmd[:5], ['claude', '-p', '--restricted', '--tools', ''])
        self.assertIs(kw['stdin'], w.subprocess.DEVNULL)
        self.assertIsNone(w.judge_sources(cands, runner=lambda c, **k: Obj(stdout='not json')))

    def test_homepage_feed(self):
        page = '<head><link rel="alternate" type="application/rss+xml" href="/feed/"></head>'
        self.assertEqual(w.homepage_feed('x.org', fetcher=lambda u: page), 'https://x.org/feed/')
        self.assertEqual(w.homepage_feed('x.org', fetcher=lambda u: '<html></html>'), '')
        self.assertIsNone(w.homepage_feed('x.org', fetcher=lambda u: None))

    def test_links_from_card_and_text(self):
        rec = {'embed': {'external': {'uri': 'https://a.org/1', 'title': 'T'}},
               'facets': [{'features': [{'uri': 'https://b.org/2'}]}]}
        self.assertEqual(w.post_links(rec), [('https://a.org/1', 'T'), ('https://b.org/2', '')])


if __name__ == '__main__':
    unittest.main()
