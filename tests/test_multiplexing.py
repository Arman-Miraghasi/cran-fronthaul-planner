"""Multiplexing results for the published layouts and network bound."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from traffic_planning.multiplexing import run


class GainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        rows, cls.pools = run(cls.folder)
        cls.summary = {(r['k'], r['method']): r for r in rows}

    def test_baseline_pool_capacities(self):
        for k, expected in [(20, (29793728,)*3), (35, (29825811, 29809215, 29810729)),
                            (50, (29837474, 29867394, 29832766))]:
            for method, peak in zip(('MD', 'CB', 'TB'), expected):
                self.assertEqual(self.summary[k, method]['pooled_mbph'], peak)

    def test_fixed_population_and_weighted_gain(self):
        self.assertEqual(len(self.pools), 420)
        for (k, m), r in self.summary.items():
            group = [p for p in self.pools if (p['k'], p['method']) == (k, m)]
            self.assertEqual(len(group), k)
            self.assertEqual(sum(p['rrhs'] for p in group), 1220)
            self.assertEqual(sum(p['dedicated_mbph'] for p in group), 31464495)
            self.assertEqual(sum(p['pooled_mbph'] for p in group), r['pooled_mbph'])
            self.assertAlmostEqual(r['gain'], 31464495 / r['pooled_mbph'])
            self.assertAlmostEqual(r['saving_pct'], 100*(1-1/r['gain']))

    def test_model_bound_and_peak_cap(self):
        for k in (20, 35, 50):
            mg, tb = self.summary[k, 'MG'], self.summary[k, 'TB']
            self.assertEqual(mg['pooled_mbph'], 29793728)
            self.assertEqual(mg['gap_mbph'], 0)
            self.assertLessEqual(mg['busiest_mbph'], tb['busiest_mbph'])
            self.assertTrue(all(p['peak_hour'] == '15:00' for p in self.pools
                                if p['k'] == k and p['method'] == 'MG'))

    def test_replay_moves_and_links(self):
        with (self.folder / 'moves.csv').open() as f:
            moves = list(csv.DictReader(f))
        with (self.folder / 'mg_assignments.csv').open() as f:
            records = list(csv.DictReader(f))
        for k, count in [(20, 0), (35, 3), (50, 6)]:
            group = [r for r in records if int(r['k']) == k]
            start = {r['record_id']: r['tb_pool'] for r in group}
            self.assertEqual(len(start), 1220)
            self.assertTrue(all(float(r['km']) <= 4.5 and float(r['rtt_us']) < 200 for r in group))
            delta = 0
            for move in moves:
                if int(move['k']) == k:
                    self.assertEqual(start[move['record_id']], move['source'])
                    start[move['record_id']] = move['destination']
                    self.assertGreater(float(move['reduction_mbph']), 0)
                    delta += float(move['reduction_mbph'])
            self.assertEqual(start, {r['record_id']: r['mg_pool'] for r in group})
            self.assertEqual(delta, self.summary[k, 'TB']['gap_mbph'])
            self.assertEqual(sum(r['tb_pool'] != r['mg_pool'] for r in group), count)
