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

    def run_main(self, state, outlets_result, cameras_result, tmp):
        sent = []
        path = tmp / 'watch_state.json'
        if state is not None:
            path.write_text(json.dumps(state))
        with mock.patch.object(w, 'STATE', path), \
             mock.patch.object(w, 'check_outlets', return_value=outlets_result), \
             mock.patch.object(w, 'check_cameras', return_value=cameras_result), \
             mock.patch.object(w.subprocess, 'run', side_effect=lambda *a, **k: sent.append(k.get('input'))), \
             mock.patch('sys.argv', ['brockley_watch.py']):
            code = w.main()
        return code, sent, json.loads(path.read_text())['seen']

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


if __name__ == '__main__':
    unittest.main()
