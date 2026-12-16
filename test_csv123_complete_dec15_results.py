"""Read back the complete-day delivery; no raw files, network or credentials."""
from collections import Counter
import csv,hashlib,json
from pathlib import Path
import unittest

FIELDS=('schema_version run_id record_type episode_id status reason_code reason_message error_file error_member error_line '
    'error_block issues_json event_id event_time block_number coin direction price qty source_file source_member source_line '
    'source_event_index data_start data_end_exclusive formal_start_inclusive formal_end_inclusive is_formal_event segment_id '
    'episode_start episode_end start_block end_block event_count formal_event_count buffer_event_count duration_ms total_qty '
    'entry_notional entry_vwap partial_episode partial_reason split_before split_after episode_input_hash').split()

def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class CompleteDayResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parent/'results'
        dest=root/'csv123_complete_20261215';base=root/'csv123_gap_repair_20261215'
        cls.report=json.loads((dest/'validation.json').read_text(encoding='utf8'))
        cls.current=[];cls.old=[];csv.field_size_limit(128*1024**2)
        for name,h in cls.report['output_sha256'].items():
            if hashlib.sha256((dest/name).read_bytes()).hexdigest()!=h:raise AssertionError('CSV byte hash mismatch')
            for target,path in [(cls.current,dest/name),(cls.old,base/name)]:
                with path.open(encoding='utf-8-sig',newline='') as f:
                    reader=csv.DictReader(f,strict=True);rows=list(reader)
                    if any(None in r or None in r.values() for r in rows):raise AssertionError('Malformed CSV')
                    target.append((reader.fieldnames,rows))
        cls.one=[dict(zip(FIELDS,[r[k] for k in cls.current[0][0]])) for r in cls.current[0][1]]
        cls.oldone=[dict(zip(FIELDS,[r[k] for k in cls.old[0][0]])) for r in cls.old[0][1]]

    def test_complete_day_scope_preserves_all_events_and_249_repaired_blocks(self):
        self.assertEqual([len(h) for h,_ in self.current],[45,47,46])
        self.assertEqual([h for h,_ in self.current],[h for h,_ in self.old])
        current=[r for r in self.one if r['record_type']=='fill'];old=[r for r in self.oldone if r['record_type']=='fill']
        self.assertEqual(len(current),22744);self.assertEqual(len({r['event_id'] for r in current}),22744)
        allowed={'run_id','data_end_exclusive','formal_end_inclusive'}
        for a,b in zip(old,current):
            self.assertEqual({k:v for k,v in a.items() if k not in allowed},{k:v for k,v in b.items() if k not in allowed})
            self.assertEqual(b['data_end_exclusive'],'2026-12-16T00:00:00.000Z')
            self.assertEqual(b['formal_end_inclusive'],'2026-12-15T23:00:00.000Z');self.assertTrue(b['block_number'])
        self.assertEqual(self.report['repaired_fill_blocks_preserved'],249)
        self.assertFalse(self.report['end_day_incomplete'])

    def test_only_scope_diagnostics_and_dependency_hashes_change_in_books_and_la(self):
        changed=[]
        for a,b,c,d in zip(self.old[1][1],self.current[1][1],self.old[2][1],self.current[2][1]):
            delta2={k for k in a if a[k]!=b[k]};delta3={k for k in c if c[k]!=d[k]}
            self.assertLessEqual(delta2,{'issues_json'});self.assertLessEqual(delta3,{'issues_json','csv2_row_hash'})
            if delta2 or delta3:changed.append(b['episode_id'])
            self.assertEqual(d['csv2_row_hash'],digest(b));self.assertTrue(b['target_block'])
        self.assertEqual(changed,[f'EP{i:06d}' for i in range(453,479)])
        self.assertEqual(Counter(r['status'] for r in self.current[2][1]),{'calculated_full':279,'calculated_partial':197,'skipped':2})

    def test_historical_gaps_and_exact_archive_boundary_limitation_are_disclosed(self):
        current=[r for r in self.one if r['record_type']=='issue'];old=[r for r in self.oldone if r['record_type']=='issue']
        self.assertEqual(len(current),7)
        for a,b in zip(old[:5],current[:5]):
            self.assertEqual({k:v for k,v in a.items() if k!='run_id'},{k:v for k,v in b.items() if k!='run_id'})
        self.assertEqual(current[5]['reason_code'],'REQUESTED_END_DAY_AVAILABLE')
        self.assertIn('final 1 ms',current[5]['reason_message'])
        self.assertEqual(self.report['archive_terminal_unverified_ms'],1)
        self.assertTrue(self.report['official_terminal_ms_checked'])
        self.assertEqual(self.report['source_requests'],9)
        self.assertEqual(self.report['archive_date_gate_refusals'],1)
        self.assertEqual(self.report['new_fills'],0);self.assertEqual(self.report['aws_requests'],0)
        skips=[r for r in self.current[2][1] if r['status']=='skipped']
        self.assertEqual([r['episode_id'] for r in skips],['EP000353','EP000354'])
        self.assertTrue(all(r['la']=='' for r in skips))

if __name__=='__main__':unittest.main()
