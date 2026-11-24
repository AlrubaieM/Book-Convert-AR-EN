from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from PIL import Image

from scripts.ocrreview import apply_corrections
from scripts.ocr import normalize_ocr


class OCRReviewTests(unittest.TestCase):
    def test_correction_is_bound_to_bytes_geometry_observation_and_visual_outcome(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);Image.new('RGB',(20,20),'white').save(root/'crop.png')
            reading=dict(clip=[0,0,100,100],issues=[],lines=[dict(model='ara',text='قراءة خاطئة',bbox=[10,20,80,40]),dict(model='script/Arabic',text='قراءة أخرى',bbox=[10,20,80,40])])
            before=deepcopy(reading)
            correction=dict(page=1,bbox=[10,20,80,40],observed_text='قراءة خاطئة',text='قراءة صحيحة ١٢',source_sha256='source-test',crop='crop.png',outcome='Synthetic review fixture',status='resolved')
            result=apply_corrections(reading,1,'source-test',[correction],root)
            self.assertEqual(result['source_lines'][0]['text'],'قراءة صحيحة 12')
            self.assertEqual(reading,before)
            self.assertEqual(result['lines'],reading['lines'])
            self.assertEqual(len(result['manual_corrections']),1)
            self.assertTrue(any(i['kind']=='ocr-manual-correction' for i in result['issues']))
            for changed,kind in (({'source_sha256':'changed'},'ocr-correction-source-mismatch'),({'bbox':[1,2,3,4]},'ocr-correction-observation-mismatch'),({'observed_text':'another'},'ocr-correction-observation-mismatch'),({'outcome':''},'ocr-correction-missing-evidence')):
                bad=apply_corrections(reading,1,'source-test',[{**correction,**changed}],root)
                self.assertEqual(bad['source_lines'][0]['text'],'قراءة خاطئة')
                self.assertTrue(any(i['kind']==kind for i in bad['issues']))
            inserted={**correction,'action':'insert','bbox':[10,60,80,80],'observed_text':'','text':'سطر أغفله النموذجان ٣٤'}
            fixed=apply_corrections(reading,1,'source-test',[inserted],root)
            self.assertEqual(fixed['source_lines'][1]['model'],'manual')
            self.assertEqual(fixed['source_lines'][1]['text'],'سطر أغفله النموذجان 34')
            bad=apply_corrections(reading,1,'source-test',[{**inserted,'bbox':[10,20,80,40]}],root)
            self.assertEqual(len(bad['source_lines']),1)
            self.assertTrue(any(i['kind']=='ocr-insertion-geometry-mismatch' for i in bad['issues']))

    def test_ocr_normalization_keeps_letters_distinct_and_folds_digits_and_controls(self):
        self.assertEqual(normalize_ocr('١٢ ۳۴ \u200fتقديــــم أإآ ةه ى'),'12 34 تقديم أإآ ةه ى')


if __name__=='__main__': unittest.main()
