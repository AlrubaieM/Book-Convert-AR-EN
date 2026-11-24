import unittest
from scripts.provenance import scoped


class ProvenanceTests(unittest.TestCase):
    def test_range_drops_occurrences_but_relocates_font_representatives(self):
        glyph=dict(font='Test',gid=4,x0=10,x1=20,top=30,bottom=40,text='س')
        data=dict(pages=[dict(number=1,lines=[]),dict(number=2,lines=[dict(glyphs=[glyph])])],
                  issues=[dict(kind='layout',page=1),dict(kind='layout',page=2),dict(kind='glyph',page=1,font='Test',gid=4)],
                  repairs=[dict(page=1,font='Test',gid=4),dict(page=2,font='Test',gid=4)],
                  glyph_audit=[dict(page=1,font='Test',gid=4)],
                  audit=dict(duplicate_locations=[dict(page=1,font='Test',gid=4),dict(page=2,font='Test',gid=4)],duplicate_glyphs=2))
        selected=scoped(data,2,2,-1,'part.pdf')
        self.assertEqual(len(selected['issues']),2)
        self.assertTrue(all(i['page']==1 and i['source_page']==2 for i in selected['issues']))
        self.assertEqual(len(selected['repairs']),1)
        self.assertEqual(selected['audit']['duplicate_glyphs'],1)
        self.assertEqual(selected['glyph_audit'][0]['bbox'],[10,30,20,40])
        self.assertEqual(data['glyph_audit'][0]['page'],1)


if __name__=='__main__': unittest.main()
