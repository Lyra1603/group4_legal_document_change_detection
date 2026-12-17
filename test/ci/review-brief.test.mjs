import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source = await readFile(new URL('../../frontend/src/pages/review-brief.js', import.meta.url), 'utf8');
const {renderReviewBrief} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const data = {
  analysis_id: 'analysis-test', status: 'PARTIAL', amendment_document: {filename:'<script>name</script>', content_sha256:'1234'},
  targets:[
    {document_number:'22/2019/TT-NHNN', report:{status:'PARTIAL', results:[{text_diff:{},amendment:{
      operation:'ADD',target_locator:'Điều 10a',before_text:'',after_text:'<img src=x onerror=bad()>',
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
assert.match(html,/&lt;img/);
assert.match(html,/&amp; nguyên văn/);
assert.doesNotMatch(html,/<script>|<img|Nguồn không được xác minh/);
assert.throws(() => renderReviewBrief({analysis_id:'x'}), /báo cáo cấp S/);
console.log('Review brief: OK');
