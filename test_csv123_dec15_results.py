"""Portable release checks of the empty December 15 range extension."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import unittest


class December15Results(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parent/'results'
        cls.current=cls.root/'csv123_20250322_20261215'
        cls.prior=cls.root/'csv123_20250322_20261214'
        cls.report=json.loads((cls.current/'validation.json').read_text(encoding='utf8'))
        cls.tables=[];cls.old=[]
        csv.field_size_limit(128*1024**2)
        for name,h in cls.report['output_sha256'].items():
            p=cls.current/name
            if hashlib.sha256(p.read_bytes()).hexdigest()!=h:raise AssertionError('Published hash mismatch')
            for dest,path in [(cls.tables,p),(cls.old,cls.prior/name.replace('20261215','20261214'))]:
                with path.open(encoding='utf-8-sig',newline='') as f:
                    r=csv.DictReader(f,strict=True);rows=list(r)
                    if any(None in x or None in x.values() for x in rows):raise AssertionError('Broken CSV record')
                    dest.append((r.fieldnames,rows))

    def test_original_headers_events_and_new_range(self):
        self.assertEqual([len(h) for h,_ in self.tables],[45,47,46])
        self.assertEqual([h for h,_ in self.tables],[h for h,_ in self.old])
        one=self.tables[0][1];prior=self.old[0][1]
        fills=[r for r in one if r['记录类型']=='fill'];oldfills=[r for r in prior if r['记录类型']=='fill']
        self.assertEqual(len(fills),22744)
        self.assertEqual(len({r['接管事件编号'] for r in fills}),22744)
        self.assertEqual(len([r for r in one if r['记录类型']=='issue']),7)
        self.assertEqual(sum(not r['区块号'] for r in fills),249)
        ignored={'运行编号','数据结束时间UTC（不含）','正式结束时间UTC（含）'}
        for old,new in zip(oldfills,fills):
            self.assertEqual({k:v for k,v in old.items() if k not in ignored},{k:v for k,v in new.items() if k not in ignored})
            self.assertEqual(new['数据结束时间UTC（不含）'],'2026-12-15T09:00:00.000Z')
            self.assertEqual(new['正式结束时间UTC（含）'],'2026-12-15T08:00:00.000Z')
        self.assertEqual(max(r['接管时间UTC'] for r in fills),'2026-12-09T01:52:32.853Z')

    def test_every_book_and_la_field_preserved_except_declared_metadata(self):
        changed=[]
        for i,ignored in [(1,{'issues_json'}),(2,{'issues_json','csv2_row_hash'})]:
            current=self.tables[i][1];prior=self.old[i][1]
            self.assertEqual(len(current),478);self.assertEqual(len(current),len(prior))
            found=[]
            for old,new in zip(prior,current):
                self.assertEqual({k:v for k,v in old.items() if k not in ignored},{k:v for k,v in new.items() if k not in ignored})
                if old!=new:found.append(new['episode_id'])
            changed.append(found)
        expected=[f'EP{i:06d}' for i in range(453,479)]
        self.assertEqual(changed,[expected,expected])
        self.assertEqual(Counter(r['status'] for r in self.tables[1][1]),{'book_ready':476,'skipped':2})
        self.assertEqual(Counter(r['status'] for r in self.tables[2][1]),{'calculated_full':279,'calculated_partial':197,'skipped':2})

    def test_updated_dependency_hashes_and_empty_increment_claim(self):
        sources=self.tables[1][1];results=self.tables[2][1]
        self.assertEqual([r['episode_id'] for r in sources],[f'EP{i:06d}' for i in range(1,479)])
        for source,result in zip(sources,results):
            encoded=json.dumps(source,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
            self.assertEqual(result['csv2_row_hash'],hashlib.sha256(encoded).hexdigest())
            for row in [source,result]:
                for note in json.loads(row['issues_json']):
                    if note.get('code')=='RUN_END_DAY_INCOMPLETE':
                        self.assertIn('2026-12-15 09:00 UTC',note['message'])
                        self.assertIn('08:00 UTC',note['message'])
        self.assertEqual(self.report['new_fills'],0);self.assertEqual(self.report['new_episodes'],0)
        self.assertEqual(self.report['official_wallets_with_empty_exhausted_responses'],4)
        self.assertEqual(self.report['archive_wallets_with_empty_exhausted_responses'],4)
        self.assertEqual(self.report['book_source_requests'],0)


if __name__=='__main__':unittest.main()
