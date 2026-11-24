import hashlib
from pathlib import Path
import tempfile
import unittest
import pymupdf
from PIL import Image

from scripts.primaryreader import read_pdf
from scripts.renderreview import render_blocks,render_evidence


class RenderReviewTests(unittest.TestCase):
    def test_complete_block_can_span_sources_and_a_rotated_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);pages=[];mapping={}
            for number,color,rotation in ((1,(0,0,1),0),(2,(1,0,0),90)):
                path=root/f'source-{number}.pdf'
                with pymupdf.open() as document:
                    page=document.new_page(width=300,height=200)
                    page.insert_text((50,80),'FIRST' if number==1 else 'SECOND',color=color,fontsize=18)
                    page.set_rotation(rotation);document.save(path)
                data=read_pdf(path);page=data['pages'][0];page['number']=number;pages.append(page)
                mapping[number]={'path':path,'source_page':1}
            block=dict(text='FIRST SECOND',kind='paragraph',page=1,lines=[0],line_refs=[dict(page=1,line=0),dict(page=2,line=0)])
            assembly=dict(cover=[],units=[dict(id='text',title='نص المصدر',page=1,heading_lines=[],blocks=[block])])
            hashes={str(record['path']):hashlib.sha256(record['path'].read_bytes()).hexdigest() for record in mapping.values()}
            samples=render_blocks(root/'source-1.pdf',pages,assembly,root/'renders','abc123',page_sources=mapping)
            self.assertEqual(len(samples),1)
            self.assertEqual(samples[0]['source_lines'],block['line_refs'])
            with Image.open(samples[0]['crop_path']) as image:
                pixels=list(image.convert('RGB').get_flattened_data())
                self.assertTrue(any(b>r+100 and b>g+100 for r,g,b in pixels))
                self.assertTrue(any(r>g+100 and r>b+100 for r,g,b in pixels))
            for name,digest in hashes.items(): self.assertEqual(hashlib.sha256(Path(name).read_bytes()).hexdigest(),digest)


if __name__=='__main__': unittest.main()
