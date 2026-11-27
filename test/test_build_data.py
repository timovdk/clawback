"""Tests for the parts of scripts/build_data.py that decide which trips and stop names end up in the app."""
import csv
import io
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import build_data as bd  # noqa: E402


def stop(name, platform='', lat=52.0, lon=5.0, town='Utrecht'):
    return {'town': town, 'name': name, 'platform': platform, 'lat': lat, 'lon': lon}


class UovTripTest(unittest.TestCase):
    def test_uov_agency_with_known_operator(self):
        self.assertTrue(bd.is_uov_trip('UOV', 'CXX:U028:1001'))
        self.assertTrue(bd.is_uov_trip('UOV', 'KEOLIS:5302:12'))

    def test_night_lines_filed_under_transdev(self):
        self.assertTrue(bd.is_uov_trip('TRANSDEV', 'CXX:U409:6001'))  # N9

    def test_other_transdev_concessions_stay_out(self):
        self.assertFalse(bd.is_uov_trip('TRANSDEV', 'CXX:F200:1'))  # Gooi en Vechtstreek
        self.assertFalse(bd.is_uov_trip('TRANSDEV', 'CXX:Z436:1'))

    def test_unknown_operator(self):
        self.assertFalse(bd.is_uov_trip('UOV', 'ARR:U1:1'))


class StopNameTest(unittest.TestCase):
    def test_strip_platform(self):
        self.assertEqual(bd.strip_platform('CS Jaarbeurszijde (C2)', 'C2'), 'CS Jaarbeurszijde')
        self.assertEqual(bd.strip_platform('Marconi (hoog)', ''), 'Marconi (hoog)')
        self.assertEqual(bd.strip_platform('Busstation Lekbrug (Oost)', 'G'), 'Busstation Lekbrug (Oost)')

    def test_platform_in_name_merges_with_the_rest(self):
        stops = [stop('CS Jaarbeurszijde', 'C3'), stop('CS Jaarbeurszijde (C2)', 'C2', lat=52.001)]
        bd.merge_place_names(stops)
        self.assertEqual({s['name'] for s in stops}, {'CS Jaarbeurszijde'})

    def test_close_spellings_of_one_place_merge(self):
        stops = [
            stop('Busstat. Lekbrug Oost (E)', 'E', 52.0, 5.0, 'Vianen'),
            stop('Busstation Lekbrug (Oost)', 'G', 52.00005, 5.0, 'Vianen'),  # ~6 m
            stop('Station', 'A', 52.1, 5.1, 'Houten'),
            stop('Station Houten', 'C', 52.10006, 5.1, 'Houten'),  # ~7 m
        ]
        bd.merge_place_names(stops)
        self.assertEqual([s['name'] for s in stops],
                         ['Busstation Lekbrug (Oost)', 'Busstation Lekbrug (Oost)', 'Station Houten', 'Station Houten'])

    def test_distinct_nearby_stops_stay_apart(self):
        stops = [
            stop('Marconi (hoog)', '', 52.0, 5.0),
            stop('Marconi (laag)', '', 52.0005, 5.0),  # ~55 m
            stop('Kerkplein', '', 52.0, 5.0001),  # close, but another name
            stop('Station', '', 52.0, 5.0, town='Bunnik'),  # other town
        ]
        bd.merge_place_names(stops)
        self.assertEqual([s['name'] for s in stops], ['Marconi (hoog)', 'Marconi (laag)', 'Kerkplein', 'Station'])


def write_feed(path, tables):
    """A minimal GTFS zip: {file name: [row dicts]}."""
    with zipfile.ZipFile(path, 'w') as zf:
        for name, rows in tables.items():
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
            zf.writestr(name, buf.getvalue())


class DateWindowTest(unittest.TestCase):
    """The national feed can cover a whole year; a build only uses the weeks around today."""

    def test_window(self):
        self.assertEqual(bd.date_window(date(2026, 11, 27)), ('20261120', '20270108'))

    def test_trips_outside_the_window_are_left_out(self):
        route = {'route_id': '', 'agency_id': 'UOV', 'route_short_name': '', 'route_long_name': '',
                 'route_type': '3', 'route_color': '', 'route_text_color': ''}
        trip = {'route_id': '', 'service_id': '', 'trip_id': '', 'realtime_trip_id': '', 'trip_headsign': 'Eind',
                'direction_id': '0'}
        st = {'trip_id': '', 'stop_id': 'S1', 'departure_time': '', 'pickup_type': '0', 'stop_headsign': ''}
        tables = {
            'feed_info.txt': [{'feed_version': '1', 'feed_start_date': '20261125', 'feed_end_date': '20271211'}],
            'routes.txt': [{**route, 'route_id': 'R1', 'route_short_name': '1'},
                           {**route, 'route_id': 'R2', 'route_short_name': '2'}],
            'trips.txt': [
                {**trip, 'route_id': 'R1', 'service_id': 'now', 'trip_id': 'T1', 'realtime_trip_id': 'CXX:U001:1'},
                {**trip, 'route_id': 'R1', 'service_id': 'later', 'trip_id': 'T2', 'realtime_trip_id': 'CXX:U001:2',
                 'trip_headsign': 'Verder'},
                {**trip, 'route_id': 'R2', 'service_id': 'later', 'trip_id': 'T3', 'realtime_trip_id': 'CXX:U002:1'},
            ],
            'calendar_dates.txt': [
                {'service_id': 'now', 'date': '20261130', 'exception_type': '1'},
                {'service_id': 'later', 'date': '20270601', 'exception_type': '1'},
            ],
            'stop_times.txt': [{**st, 'trip_id': 'T1', 'departure_time': '10:00:00'},
                               {**st, 'trip_id': 'T2', 'departure_time': '11:00:00'},
                               {**st, 'trip_id': 'T3', 'departure_time': '12:00:00'}],
            'stops.txt': [{'stop_id': 'S1', 'stop_code': '', 'stop_name': 'Utrecht, Halte', 'stop_lat': '52.09',
                           'stop_lon': '5.12', 'platform_code': '', 'stop_ifopt': 'NL:Q:1'}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = Path(tmp) / 'feed.zip'
            write_feed(zip_path, tables)
            data, times = bd.build(zip_path, date(2026, 11, 27))
        self.assertEqual(list(data['routes']), ['R1'], 'line 2 only runs next year')
        self.assertEqual(data['stops'][0]['lines'], [['R1', 'Eind', '0']], 'no destination from next year')
        self.assertEqual(times['dates'], ['20261130'])
        self.assertEqual(times['k']['NL:Q:1|R1|0']['p'], [[600]])


if __name__ == '__main__':
    unittest.main()
