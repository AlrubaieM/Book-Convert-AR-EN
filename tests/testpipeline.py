import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from pipeline import load_yaml, dump_yaml, discover, safe_doc_id, escape_text


class PipelineTests(unittest.TestCase):
    def test_complete_prompt_frontmatter_dumps_byte_for_byte(self):
        import re
        prompt=(Path(__file__).resolve().parents[1]/'Book-convert-task-ar-en.md').read_text(encoding='utf-8')
        expected=re.search(r'```markdown\n---\n(title:.*?)\n---\n',prompt,re.S).group(1)+'\n'
        self.assertEqual(dump_yaml(load_yaml(expected)),expected)

    def test_part_ranges_and_compare_sources_remain_separate_for_both_reads(self):
        import hashlib
        import pymupdf
        from pipeline import read_parts
        from scripts.primaryreader import read_pdf as primary
        from scripts.secondreader import read_pdf as second
        from scripts.verifier import _read_sources
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'input/Test-document';folder.mkdir(parents=True)
            for name in ('part.pdf','compare.pdf'):
                with pymupdf.open() as document:
                    for value in ('ONE','TWO','THREE'):
                        document.new_page().insert_text((72,100),value)
                    document.save(folder/name)
            config={'doc_id':'Test-document','source_files':[{'original_name':name,'sha256':hashlib.sha256((folder/name).read_bytes()).hexdigest(),'role':role,'pages':limits} for name,role,limits in [('part.pdf','part',[2,2]),('compare.pdf','compare',[1,3])]]}
            a=read_parts(root,config,primary)
            b=_read_sources(root,config,second)
            for data in (a,b):
                self.assertEqual([p['lines'][0]['text'] for p in data['pages']],['TWO'])
                self.assertEqual(data['pages'][0]['source_page'],2)
                self.assertEqual(data['pages'][0]['number'],1)
                self.assertEqual(len(data['comparisons']),1)
                self.assertEqual(len(data['comparisons'][0]['data']['pages']),3)
                self.assertFalse(any(i.get('kind')=='compare-source' for i in data['issues']))

    def test_yaml_rejects_duplicate_keys(self):
        with self.assertRaises(ValueError):
            load_yaml('title: one\ntitle: two\n')

    def test_yaml_flat_values_quoted_keys_plain(self):
        text = dump_yaml({'title':'العربية','pages':2,'source_files':['a.pdf']})
        self.assertEqual(text, 'title: "العربية"\npages: 2\nsource_files:\n  - "a.pdf"\n')

    def test_ids_prevent_path_traversal(self):
        for value in ('../x','lower','A/B','A_b','A--b'):
            with self.assertRaises(ValueError):
                safe_doc_id(value)
        self.assertEqual(safe_doc_id('Proof-law'), 'Proof-law')

    def test_discovery_is_recursive_deduplicates_and_preserves(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            supplied = root/'supplied'
            (supplied/'nested').mkdir(parents=True)
            (supplied/'a.pdf').write_bytes(b'%PDF-a')
            (supplied/'nested/b.PDF').write_bytes(b'%PDF-a')
            (supplied/'readme.docx').write_bytes(b'out')
            data = discover(root, supplied)
            self.assertEqual(len(data['pdfs']),2)
            self.assertEqual(data['pdfs'][1]['duplicate_of'],'a.pdf')
            self.assertEqual(data['other_files'],['readme.docx'])
            self.assertFalse(list((root/'config').rglob('*.yaml')))

    def test_escape_source_block_and_inline_syntax(self):
        self.assertEqual(escape_text('# x *y*'), '\\# x \\*y\\*')
        self.assertEqual(escape_text('[ألغيت]'), '[ألغيت]')
        self.assertEqual(escape_text('[x](url)'), '\\[x](url)')
        from markdown_it import MarkdownIt
        from scripts.verifier import _Text
        for value in ('<b>source</b>','A &amp; B','a < b > c'):
            parsed=_Text();parsed.feed(MarkdownIt().render(escape_text(value)))
            self.assertEqual(''.join(parsed.value).strip(),value)


if __name__ == '__main__':
    unittest.main()
