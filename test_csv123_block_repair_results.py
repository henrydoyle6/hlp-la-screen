"""Portable checks of curated block repairs; no raw data or API credentials."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import csv
import hashlib
import json
from pathlib import Path
import unittest

F1=('schema_version run_id record_type episode_id status reason_code reason_message error_file error_member error_line '
    'error_block issues_json event_id event_time block_number coin direction price qty source_file source_member source_line '
    'source_event_index data_start data_end_exclusive formal_start_inclusive formal_end_inclusive is_formal_event segment_id '
    'episode_start episode_end start_block end_block event_count formal_event_count buffer_event_count duration_ms total_qty '
    'entry_notional entry_vwap partial_episode partial_reason split_before split_after episode_input_hash').split()

def digest(row):return hashlib.sha256(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


class BlockRepairResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parent/'results'
        cls.dest=root/'csv123_gap_repair_20261215';cls.base=root/'csv123_20250322_20261215'
        cls.report=json.loads((cls.dest/'validation.json').read_text(encoding='utf8'))
        cls.current=[];cls.old=[];csv.field_size_limit(128*1024**2)
        for name,h in cls.report['output_sha256'].items():
            path=cls.dest/name
            if hashlib.sha256(path.read_bytes()).hexdigest()!=h:raise AssertionError('Curated CSV hash mismatch')
            for target,p in [(cls.current,path),(cls.old,cls.base/name)]:
                with p.open(encoding='utf-8-sig',newline='') as f:
                    r=csv.DictReader(f,strict=True);rows=list(r)
                    if any(None in x or None in x.values() for x in rows):raise AssertionError('Malformed CSV')
                    target.append((r.fieldnames,rows))
        cls.one=[dict(zip(F1,[r[k] for k in cls.current[0][0]])) for r in cls.current[0][1]]
        cls.oldone=[dict(zip(F1,[r[k] for k in cls.old[0][0]])) for r in cls.old[0][1]]

    def test_all_249_overlay_heights_and_39_target_blocks_bind_original_events(self):
        self.assertEqual([len(h) for h,_ in self.current],[45,47,46])
        self.assertEqual([h for h,_ in self.current],[h for h,_ in self.old])
        fills=[r for r in self.one if r['record_type']=='fill'];old=[r for r in self.oldone if r['record_type']=='fill']
        self.assertEqual(len(fills),22744);self.assertEqual([r['event_id'] for r in fills],[r['event_id'] for r in old])
        self.assertEqual(len({r['event_id'] for r in fills}),22744)
        proofs={r['event_id']:r for r in self.report['repaired_event_blocks']}
        self.assertEqual(len(proofs),249);self.assertEqual(sum(not r['block_number'] for r in old),249)
        self.assertEqual(sum(not r['block_number'] for r in fills),0)
        ignored={'run_id','block_number','start_block','end_block','episode_input_hash','issues_json'}
        groups=defaultdict(list)
        for before,after in zip(old,fills):
            self.assertEqual({k:v for k,v in before.items() if k not in ignored},{k:v for k,v in after.items() if k not in ignored})
            groups[after['episode_id']].append(after)
            if before['block_number']:
                self.assertEqual(after['block_number'],before['block_number']);continue
            p=proofs[after['event_id']]
            self.assertEqual(after['block_number'],str(p['block_number']))
            self.assertEqual(after['coin'],p['coin']);self.assertEqual(after['event_time'],p['event_time'])
            d=datetime.fromisoformat(after['event_time'].replace('Z','+00:00'))-datetime(1970,1,1,tzinfo=timezone.utc)
            self.assertEqual(p['official_time'],(d.days*86400+d.seconds)*1000+d.microseconds//1000)
            note=next(x for x in json.loads(after['issues_json']) if x['code']=='BLOCK_NUMBER_CONFIRMED_OFFICIAL_TX_DETAILS')
            self.assertEqual(note['tx_hash'],p['tx_hash']);self.assertEqual(note['source_response_sha256'],p['source_sha256'])
        self.assertEqual(self.report['block_updated_episode_ids'],[f'EP{i:06d}' for i in range(1,40)])
        for b in self.current[1][1]:
            self.assertTrue(b['target_block'])
            if b['episode_id'] in self.report['block_updated_episode_ids']:
                g=groups[b['episode_id']]
                self.assertEqual(b['target_block'],g[-1]['block_number'])
                self.assertEqual(b['episode_input_hash'],g[0]['episode_input_hash'])
                heights=[int(r['block_number']) for r in g];self.assertEqual(heights,sorted(heights))

    def test_all_book_and_la_values_preserved_and_dependency_hashes_updated(self):
        changed=set(self.report['block_updated_episode_ids']);skips={'EP000353','EP000354'}
        for index in [1,2]:
            self.assertEqual(len(self.current[index][1]),478)
            for old,new in zip(self.old[index][1],self.current[index][1]):
                eid=new['episode_id'];allowed=set()
                if eid in changed:allowed={'episode_input_hash','target_block','issues_json'}|({'csv2_row_hash'} if index==2 else set())
                elif eid in skips:allowed={'issues_json'}|({'csv2_row_hash'} if index==2 else set())
                self.assertEqual({k:v for k,v in old.items() if k not in allowed},{k:v for k,v in new.items() if k not in allowed})
        for source,result in zip(self.current[1][1],self.current[2][1]):
            self.assertEqual(result['csv2_row_hash'],digest(source))
        self.assertEqual(Counter(r['status'] for r in self.current[1][1]),{'book_ready':476,'skipped':2})
        self.assertEqual(Counter(r['status'] for r in self.current[2][1]),{'calculated_full':279,'calculated_partial':197,'skipped':2})

    def test_unresolved_gaps_books_and_prior_waivers_are_not_silently_removed(self):
        current=[r for r in self.one if r['record_type']=='issue'];old=[r for r in self.oldone if r['record_type']=='issue']
        self.assertEqual(len(current),7)
        self.assertEqual([r['reason_code'] for r in current],[r['reason_code'] for r in old])
        for before,after in zip(old[:5],current[:5]):
            a=json.loads(after['issues_json']);b=json.loads(before['issues_json']);self.assertEqual(a[:len(b)],b)
            repair=next(x for x in a if x['code']=='FILLS_GAP_REPAIR_ATTEMPT_REMAINS_UNRESOLVED')
            self.assertIs(repair['raw_fills_restored'],False);self.assertIs(repair['no_historical_takeovers_asserted'],False)
        waived=[]
        for r in self.current[2][1]:
            if r['status']=='skipped':
                self.assertIn(r['episode_id'],{'EP000353','EP000354'});self.assertEqual(r['la'],'')
                self.assertTrue(any(n['code']=='ORDERBOOK_REPAIR_RECHECK_EMPTY_ALLOWED_WINDOW' for n in json.loads(r['issues_json'])))
            if any(n['code']=='CSV1_CSV2_INPUT_HASH_MISMATCH_IGNORED' for n in json.loads(r['issues_json'])):waived.append(r['episode_id'])
        self.assertEqual(waived,[f'EP{i:06d}' for i in range(355,411)])
        self.assertTrue(self.report['extra_block_metadata_rate_limited'])
        self.assertFalse(self.report['full_block_metadata_scan_performed'])
        self.assertEqual(self.report['official_tn_block_controls'],4)


if __name__=='__main__':unittest.main()
