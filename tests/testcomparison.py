import unittest
from unittest.mock import patch
from scripts.comparison import compare,compare_published


def unit(id_,text,blocks=None):
 return {'id':id_,'title':'Heading','kind':'article','page':1,'blocks':blocks if blocks is not None else [{'kind':'paragraph','text':text}]}

class ComparisonTests(unittest.TestCase):
 def run_compare(self,main,other,count=2):
  config={'source_files':[{'role':'part'}]+[{'role':'compare'}]*(count-1)}
  with patch('scripts.structure.assemble',return_value={'units':other}):
   return compare(config,{'units':main},[],'alternate.pdf')
 def test_identical(self):
  result=self.run_compare([unit('art1','A B')],[unit('art1','A B')])
  self.assertEqual(result['matched'],1);self.assertEqual(result['differences'],[])
 def test_one_word(self):
  result=self.run_compare([unit('art1','A B')],[unit('art1','A C')])
  self.assertEqual(result['differences'][0]['affected_id'],'art1')
  self.assertEqual(result['notes'][0]['phrase'],'اختلاف بين ملفَّي المصدر')
 def test_missing(self):
  result=self.run_compare([unit('art1','A')],[])
  self.assertEqual(result['differences'][0]['kind'],'missing-in-compare')
 def test_paragraph_boundary(self):
  a=unit('art1','',blocks=[{'kind':'paragraph','text':'A B'}])
  b=unit('art1','',blocks=[{'kind':'paragraph','text':'A'},{'kind':'paragraph','text':'B'}])
  self.assertEqual(self.run_compare([a],[b])['differences'][0]['kind'],'paragraph-boundaries')
 def test_bis_and_order(self):
  a=[unit('art2','A'),unit('art2bis1','B'),unit('art3','C')]
  result=self.run_compare(a,[a[0],a[2],a[1]],3)
  self.assertTrue(any(d['kind']=='unit-order' for d in result['differences']))
  self.assertEqual(result['notes'][0]['phrase'],'اختلاف بين ملفات المصدر')
 def test_generated_footnote_page_prefix_does_not_change_wording(self):
  a=unit('art1','Text[^p2-1]')
  b=unit('art1','Text[^p8-1]')
  self.assertEqual(self.run_compare([a],[b])['differences'],[])
 def test_no_input_mutation(self):
  from copy import deepcopy
  a=[unit('art1','Original')];before=deepcopy(a)
  self.run_compare(a,[unit('art1','Changed')])
  self.assertEqual(a,before)
 def test_duplicate_ids_are_not_silently_collapsed(self):
  with self.assertRaises(ValueError):self.run_compare([unit('art1','A'),unit('art1','B')],[])
 def test_rendered_markdown_formatting_does_not_make_word_changes(self):
  old='<a id="art1"></a>\n### Title — art1\n\nA **bold** word &amp; more.\n'
  new='<a data-pages="1" id="art1"></a>\n### Title — art1\n\nA bold word & more.\n'
  self.assertEqual(compare_published(old,new)['changed'],[])
 def test_added_units_keep_source_order_including_bis(self):
  new=''.join('<a id="'+id_+'"></a>\n### Title — '+id_+'\n\nWord.\n\n' for id_ in ('art2','art2bis1','art3'))
  self.assertEqual([u['id'] for u in compare_published('',new)['added']],['art2','art2bis1','art3'])
 def test_published_word_diff(self):
  old='<a id="art1"></a>\n### Article — art1\n\nOld text.\n\n<a id="art2"></a>\n### Next — art2\n\nGone.\n'
  new='<a id="art1"></a>\n### Article — art1\n\nNew text.\n\n<a id="art3"></a>\n### Next — art3\n\nAdded.\n'
  result=compare_published(old,new)
  self.assertEqual([u['id'] for u in result['added']],['art3'])
  self.assertEqual([u['id'] for u in result['removed']],['art2'])
  self.assertEqual(result['changed'][0]['id'],'art1')
  self.assertTrue(result['changed'][0]['word_diff'])

if __name__=='__main__':unittest.main()
