"""A removed frontier item is not proof that readable source has been acquired."""
import unittest
from backend.app.context.corpus_frontier import frontier_rows
from backend.corpus_frontier_cli import compare

class CorpusFrontierTests(unittest.TestCase):
 def row(self,reason='TARGET_WITHOUT_READABLE_DOCX'):
  return frontier_rows([dict(source_id='s1',reason=reason,mentioned_numbers=['01/2020/NĐ-CP'],relation='AMENDS',candidate_dataset_ids=['id1'],evidence=[dict(source_refs=['block:2'],quote='Sửa đổi')])])[0]
 def test_only_complete_source_links_resolve_acquisition(self):
  old=[self.row()];key=('01/2020/NĐ-CP','TARGET_WITHOUT_READABLE_DOCX')
  pending={key:{('s1',key[0],'AMENDS'),('s2',key[0],'SUPPLEMENTS')}}
  partial={('s1',key[0],'AMENDS')}
  self.assertEqual(list(compare(old,[],partial,pending))[0]['change'],'NO_LONGER_REPORTED')
  self.assertEqual(list(compare(old,[],pending[key],pending))[0]['change'],'LINKED_TO_READABLE_DOCX')
 def test_ambiguity_is_review_not_success(self):
  old=[self.row()];new=[self.row('AMBIGUOUS_DOCUMENT_NUMBER')]
  result=list(compare(old,new,set(),{}))
  self.assertIn('NOW_AMBIGUOUS',{r['change'] for r in result})
  self.assertEqual(new[0]['action'],'REVIEW')
 def test_count_unique_source_documents_and_keep_literal_evidence(self):
  item=dict(source_id='s1',reason='TARGET_OUTSIDE_CATALOG',mentioned_numbers=['A','A'],relation='CITES',evidence=[dict(source_refs=['block:1'],quote='Bằng chứng')])
  rows=frontier_rows([item,item]);self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]['source_documents'],1);self.assertEqual(rows[0]['references'],2)
  self.assertEqual(rows[0]['sample_quote'],'Bằng chứng')

if __name__=='__main__':unittest.main()
