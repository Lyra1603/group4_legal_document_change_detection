import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source = await readFile(new URL('../../frontend/src/pages/review-brief.js', import.meta.url), 'utf8');
const {renderReviewBrief} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const data = {
  analysis_id: 'analysis-test', status: 'PARTIAL', amendment_document: {filename:'<script>name</script>', content_sha256:'1234'},
  targets:[
    {document_number:'22/2019/TT-NHNN', report:{status:'PARTIAL', results:[{text_diff:{},amendment:{
      operation:'ADD',target_locator:'Điều 10a',before_text:null,after_text:'<img src=x onerror=bad()>',
      evidence:[{document_id:'s',source_refs:['s:block:1'],quote:'Đoạn trích thật & nguyên văn'}],
    }}]}, retrieval:{state:'READY',items:[{verified:true,evidence:[{document_id:'v1',source_refs:['v1:block:4'],quote:'Bằng chứng được xác minh'}]},{verified:false,evidence:[{quote:'Nguồn không được xác minh'}]}]}},
    {document_number:'2/2010', status:'NOT_RUN', error:{message:'Chưa có V1'}},
  ],
};
const html = renderReviewBrief(data);
assert.match(html,/1\/2 đích có Text Diff/);
assert.match(html,/Cần rà soát thêm/);
assert.match(html,/Đơn vị mới chưa tồn tại trong V1/);
assert.match(html,/Bằng chứng được xác minh/);
assert.match(html,/chưa có báo cáo đối chiếu/);
assert.match(html,/s:block:1/);
const noRetrieval = renderReviewBrief({...data, targets: [{...data.targets[0],
  retrieval: {state:'PARTIAL', items:[]},
}]});
assert.match(noRetrieval, /Nguồn đối chiếu trực tiếp/);
assert.match(noRetrieval, /Đoạn trích thật &amp; nguyên văn/);
assert.doesNotMatch(noRetrieval, /Bằng chứng được xác minh/);
assert.match(html,/&lt;img/);
assert.match(html,/&amp; nguyên văn/);
assert.doesNotMatch(html,/<script>|<img|Nguồn không được xác minh/);
assert.throws(() => renderReviewBrief({analysis_id:'x'}), /báo cáo cấp S/);
console.log('Review brief: OK');
const pairFixture = JSON.parse(await readFile(new URL('../../data/demo-results/case_02.json', import.meta.url), 'utf8'));
const realistic = {
  analysis_id: 'offline-fixture', status: 'PARTIAL', amendment_document: pairFixture.amendment_document,
  corpus_snapshot_id: 'catalog-sha256:fixture',
  coverage: {source_kind:'LOCAL_V1_CATALOG', catalog_candidates:0, indirect_analysis:'PARTIAL'},
  scope_check: {reason:'Danh mục không đầy đủ', targets:[{reason:'Chưa xác định', instruction_quote:'<iframe>', instruction_refs:['s:124']}]},
  version_check: {limits:['Không hợp nhất nội dung']},
  targets: [{document_number:'22/2019/TT-NHNN', report:pairFixture,
    related_review: {items:[], references:[{impact_status:'NOT_ASSESSED', reason:'Chỉ trích dẫn',
      related_provision:{document_number:'B', article:'2', quote:'Đoạn trích dẫn'}}]}}],
  unresolved_amendments: [{instruction_id:'s:unresolved', target_id:null, reason:'MISSING_V1', detail:'Chưa chọn nguồn',
    mentioned_numbers:['22/2010/TT-BTP'], instruction:{document_id:'s', source_refs:['s:unknown'], quote:'</blockquote><svg onload=boom()>'}}],
  indirect_impacts:[{status:'POTENTIALLY_AFFECTED', related_document_number:'B', related_locator:'Điều 2',
    reason:'Hai mốc cần đối chiếu', needs_review:true, evidence:[{role:'B', document_id:'b', source_refs:['b:2'], quote:'Đoạn B'}]}],
};
const rendered = renderReviewBrief(realistic);
assert.match(rendered,/Chưa đánh giá · Cần rà soát/);
assert.match(rendered,/Có thể bị ảnh hưởng/);
assert.match(rendered,/Hai mốc cần đối chiếu/);
assert.match(rendered,/MISSING_V1/);
assert.match(rendered,/22\/2010\/TT-BTP/);
assert.match(rendered,/&lt;\/blockquote&gt;&lt;svg/);
assert.doesNotMatch(rendered,/<script|<iframe|<svg/);
assert.match(rendered,/default-src 'none'/);
assert.match(rendered,/href="#unresolved"/);
assert.match(renderReviewBrief({...realistic, indirect_impacts:null}),/Chưa có kết quả rà tác động gián tiếp/);
assert.match(renderReviewBrief({...realistic, indirect_impacts:[]}),/Không có mục tác động gián tiếp được trả về trong phạm vi đã rà/);
assert.match(renderReviewBrief({...data,targets:[{report:{results:[{text_diff:{},amendment:{
  applicability:'OTHER_DOCUMENT', after_text:'NOT_THIS_TARGET',
}}]}}]}),/0\/1 đích có Text Diff/);
assert.doesNotMatch(renderReviewBrief({...data,targets:[{report:{results:[{text_diff:{},amendment:{
  applicability:'OTHER_DOCUMENT', after_text:'NOT_THIS_TARGET',
}}]}}]}),/NOT_THIS_TARGET/);
console.log('Review brief S-schema and pair fixture: OK');

const semanticReport = {analysis_id:'semantic-test', targets:[{retrieval:{state:'PARTIAL', issues:['PINNED_SOURCE_SCOPE_LIMITED']}, report:{results:[{text_diff:{},amendment:{operation:'AMEND'},semantic_diff:{changes:[{change_id:'c1',is_meaningful_change:true,diff_details:'SEMANTIC_SENTINEL'}]},scoring:[{change_id:'c1',significance:'CRITICAL',reason:'SCORE_SENTINEL'}]}]}}]};
const semanticHtml = renderReviewBrief(semanticReport);
for (const marker of ['SEMANTIC_SENTINEL','CRITICAL','SCORE_SENTINEL','PINNED_SOURCE_SCOPE_LIMITED']) assert.ok(semanticHtml.includes(marker), marker);
