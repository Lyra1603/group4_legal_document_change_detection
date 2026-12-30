import {createGraphOverview} from './document-graph-overview.js';

import {relationGroups, relationStyles} from './document-graph-renderer.js';

const labels = Object.fromEntries(Object.entries(relationStyles).map(([key, value]) => [key, value.label]));
const statuses = {AVAILABLE:'Có toàn văn DOCX', MISSING_FULL_TEXT:'Chưa có toàn văn', READ_ERROR:'Không đọc được DOCX'};
const endpoint = '/api/demo/document-graph';

export function mountDocumentGraph(make, request, {retrievalEnabled = false} = {}) {
  const panel = make('section', undefined, 'workspace document-graph');
  const heading = make('h2', 'Đồ thị quan hệ văn bản pháp luật');
  heading.id = 'document-graph-title';
  panel.setAttribute('aria-labelledby', heading.id);
  const totals = make('p', 'Đang tải đồ thị…', 'meta');
  totals.setAttribute('role', 'status');
  const coverage = make('p', undefined, 'meta graph-semantic-coverage');
  const form = make('form', undefined, 'graph-search');
  const guide = make('p', 'Tìm theo số hiệu hoặc tên để đọc danh sách quan hệ mà không cần dùng sơ đồ. Quan hệ trực tiếp có đoạn dẫn trong văn bản; quan hệ ngữ nghĩa cần đọc các đoạn đối chiếu, không tự xác nhận tác động pháp lý.', 'meta');
  const label = make('label', 'Tìm theo số hiệu hoặc tên văn bản');
  label.htmlFor = 'graph-search';
  const input = make('input');
  input.id = 'graph-search';
  input.type = 'search';
  input.maxLength = 240;
  input.placeholder = 'Ví dụ 08/2014/TT-BTP';
  form.append(label, input, make('button', 'Tìm văn bản', 'secondary'));
  const results = make('div', undefined, 'graph-results');
  results.setAttribute('aria-live', 'polite');
  const neighborhood = make('div', undefined, 'graph-neighborhood');
  neighborhood.setAttribute('aria-live', 'polite');
  const evidence = make('section', undefined, 'graph-evidence');
  evidence.tabIndex = -1;
  evidence.hidden = true;
  const switcher = make('div', undefined, 'graph-overview-tools graph-view-controls');
  const fullView = make('div', undefined, 'graph-overview');
  const filters = make('div');
  const review = make('p', undefined, 'meta');
  review.hidden = true;
  panel.append(heading, totals, coverage, guide, form, results, switcher, filters, review, fullView, neighborhood, evidence);
  document.querySelector('[aria-labelledby="upload-title"]').before(panel);

  const number = new Intl.NumberFormat('vi-VN');
  const title = node => node.number || node.number_raw || node.title || node.id;
  const status = node => statuses[node.full_text_status] || 'Chưa xác định nguồn';
  let selectionRun = 0;
  let searchRun = 0;
  let selectionId;
  let fullMode = true;

  function button(text, action, css = 'secondary') {
    const control = make('button', text, css);
    control.type = 'button';
    control.addEventListener('click', action);
    return control;
  }

  const overview = createGraphOverview(fullView, make, request, id => setMode(false, id),
    filters, () => { if (!fullMode) select(selectionId); });
  const fullButton = button('Toàn bộ đồ thị', () => setMode(true));
  const detailButton = button('Quanh một văn bản', () => setMode(false));
  switcher.append(fullButton, detailButton);
  fullView.addEventListener('graph-retry', () => setMode(true));

  function showTotals(data) {
    const {node_count: nodes, edge_count: edges, semantic_review: issues = [],
      full_text_counts: counts = {}, direct_edge_count: direct = edges, semantic_edge_count: semantic = 0} = data;
    const available = (counts.AVAILABLE || 0) + (counts.AVAILABLE_IN_PILOT || 0) + (counts.AVAILABLE_OUTSIDE_PILOT || 0);
    const readError = counts.READ_ERROR || 0;
    totals.textContent = number.format(nodes) + ' nút · ' + number.format(available) + ' có DOCX · '
      + number.format(counts.MISSING_FULL_TEXT || 0) + ' thiếu toàn văn'
      + (readError ? ' · ' + number.format(readError) + ' lỗi đọc' : '') + ' | '
      + number.format(direct) + ' cạnh trực tiếp · ' + number.format(semantic) + ' cạnh ngữ nghĩa';
    totals.textContent += data.snapshot_status === 'MATCHED'
      ? ' · Kho và đồ thị cùng snapshot' : ' · Chưa xác minh snapshot kho và đồ thị';
    if (!nodes) totals.textContent = 'Chưa có dữ liệu đồ thị trong bản chạy này.';
    const scope = data.semantic_coverage;
    if (scope) {
      const scanned = Number.isInteger(scope.files_matched)
        ? number.format(scope.files_matched) + '/' + number.format(scope.files_in_snapshot) + ' DOCX khớp bản quét thuộc tính'
        : number.format(scope.files_in_snapshot) + ' DOCX trong snapshot (chưa nạp bản quét thuộc tính)';
      const citations = Number.isInteger(scope.direct_citations_checked)
        ? ' · ' + number.format(scope.direct_citations_checked) + ' dẫn chiếu đã sàng lọc' : '';
      coverage.textContent = 'Ngữ nghĩa theo quy tắc · ' + scanned + citations + ' · '
        + number.format(scope.docs_with_verified_edge) + ' nút có cạnh kiểm chứng · '
        + (Number.isInteger(scope.edges_without_document_relation) ? number.format(scope.edges_without_document_relation) + ' cạnh ngữ nghĩa không có cạnh văn bản · ' : '')
        + number.format(scope.review_decisions) + ' quyết định cần rà soát'
        + ' · Không có cạnh không có nghĩa là không liên quan.';
    } else {
      coverage.textContent = data.semantic_data_status === 'PILOT'
        ? 'Ngữ nghĩa: chỉ nạp các ca pilot.'
        : data.semantic_data_status === 'REVIEW_REQUIRED'
          ? 'Ngữ nghĩa: kết quả quét cần kiểm tra lại trước khi dùng.'
          : 'Ngữ nghĩa: chưa nạp kết quả quét kho theo quy tắc.';
    }
    review.hidden = !issues.length;
    review.textContent = issues.length ? 'Quan hệ ngữ nghĩa cần rà soát · ' + issues.join(' · ') : '';
  }

  async function setMode(full, id = selectionId) {
    fullMode = full;
    fullView.hidden = !full;
    neighborhood.hidden = full;
    evidence.hidden = true;
    fullButton.setAttribute('aria-pressed', String(full));
    detailButton.setAttribute('aria-pressed', String(!full));
    if (full) {
      const snapshot = await overview.load();
      if (fullMode && snapshot) showTotals(snapshot);
      else if (fullMode) totals.textContent = 'Chưa tải được khung đồ thị. Bạn vẫn có thể tìm văn bản hoặc mở danh sách quan hệ.';
    } else {
      await select(id);
    }
  }

  function addPaging(parent, data, update) {
    if (data.total <= data.limit) return;
    const nav = make('div', undefined, 'graph-paging');
    const previous = button('Trang trước', () => update(data.offset - data.limit));
    previous.disabled = data.offset === 0;
    const next = button('Trang sau', () => update(data.offset + data.limit));
    next.disabled = data.offset + data.limit >= data.total;
    const range = (data.offset + 1) + '–' + Math.min(data.offset + data.limit, data.total);
    nav.append(previous, make('span', range + ' / ' + number.format(data.total)), next);
    parent.append(nav);
  }

  function showEvidence(edge, source, target) {
    evidence.hidden = false;
    const separator = edge.directed === false ? ' ↔ ' : ' → ';
    evidence.replaceChildren(make('h3', title(source) + separator + title(target)),
      make('p', labels[edge.relation] || edge.relation));
    if (edge.scope?.length) evidence.append(make('p', 'Phạm vi ' + edge.scope.join(' · '), 'meta'));
    if (edge.target_resolution === 'OUTSIDE_CATALOG') {
      evidence.append(make('p', 'Đích ngoài danh mục. Số hiệu được giữ theo đoạn nguồn.', 'meta'));
    }
    const semantic = edge.relation === 'SEMANTIC';
    if (edge.target_locator) {
      const {article, clause, point} = edge.target_locator;
      evidence.append(make('p', 'Đích dẫn chiếu: '
        + [point && 'Điểm ' + point, clause && 'Khoản ' + clause, 'Điều ' + article]
          .filter(Boolean).join(' · '), 'meta'));
    }
    if (semantic && edge.semantic_basis) evidence.append(make('p',
      edge.semantic_basis === 'EXPLICIT_OPERATIVE_DEPENDENCY' ? 'Phụ thuộc điều khoản có dẫn chiếu' :
        'Quan hệ theo quy tắc thuộc tính' + (edge.has_document_relation === false ? ' · Không có cạnh văn bản trong đồ thị' : ''), 'meta'));
    if (semantic) evidence.append(make('p', edge.case_id || edge.rule_id, 'meta'), make('p', edge.explanation),
      make('p', 'Quan hệ giữa hai quy định. Đánh giá tác động của một chỉ dẫn S cần đối chiếu trước–sau riêng.', 'meta'));
    else evidence.append(make('p', 'Nguồn ' + (source.source?.path || source.id), 'meta'));
    for (const [index, entry] of edge.evidence.entries()) {
      if (semantic) {
        const locator = [entry.article && 'Điều ' + entry.article, entry.clause && 'Khoản ' + entry.clause,
          entry.point && 'Điểm ' + entry.point].filter(Boolean).join(' · ');
        const document = entry.document_id === source.id ? source : target;
        evidence.append(make('h4', (index < 2 ? 'Quy định · ' : 'Điều kiện liên quan · ') + title(document)),
          make('p', locator, 'meta'), make('p', entry.path, 'meta'));
        if (entry.version_sha256) evidence.append(make('p', 'SHA-256 ' + entry.version_sha256, 'meta'));
      }
      evidence.append(make('p', entry.document_id + ' · ' + entry.source_refs.join(', '), 'meta'),
        make('blockquote', entry.quote, 'instruction'));
    }
    evidence.focus();
    evidence.scrollIntoView({block:'nearest'});
  }

  function drawNetwork(node, neighbors, byNeighbor) {
    const ns = 'http://www.w3.org/2000/svg';
    function svgElement(tag, attrs, text) {
      const element = document.createElementNS(ns, tag);
      for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
      if (text) element.textContent = text;
      return element;
    }
    function interactive(element, label, action) {
      element.setAttribute('tabindex', '0');
      element.setAttribute('role', 'button');
      element.setAttribute('aria-label', label);
      element.addEventListener('click', action);
      element.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          action();
        }
      });
    }

    const network = svgElement('svg', {viewBox:'0 0 1000 530', class:'graph-network',
      role:'group', 'aria-label':'Sơ đồ nút và mũi tên quan hệ văn bản'});
    const defs = svgElement('defs', {});
    for (const [type, style] of Object.entries(relationStyles)) {
      const marker = svgElement('marker', {id:'document-graph-arrow-' + type, viewBox:'0 0 10 10',
        refX:9, refY:5, markerWidth:7, markerHeight:7, orient:'auto-start-reverse'});
      marker.append(svgElement('path', {d:'M 0 0 L 10 5 L 0 10 z', fill:style.color}));
      defs.append(marker);
    }
    network.append(defs);
    const cx = 500;
    const cy = 265;
    const points = neighbors.map((peer, i) => {
      const angle = 2 * Math.PI * i / neighbors.length - Math.PI / 2;
      return {peer, x:cx + 362 * Math.cos(angle), y:cy + 196 * Math.sin(angle)};
    });

    for (const {peer, x, y} of points) {
      const dx = x - cx;
      const dy = y - cy;
      const length = Math.hypot(dx, dy);
      const ux = dx / length;
      const uy = dy / length;
      const edges = byNeighbor.get(peer.id);
      const outgoing = edges.find(edge => edge.source_id === node.id);
      const incoming = edges.find(edge => edge.target_id === node.id);
      for (const edge of [outgoing, incoming].filter(Boolean)) {
        const fromCurrent = edge === outgoing;
        const offset = outgoing && incoming ? (fromCurrent ? -9 : 9) : 0;
        const shiftX = -uy * offset;
        const shiftY = ux * offset;
        const a = [cx + ux * 46 + shiftX, cy + uy * 46 + shiftY];
        const b = [x - ux * 30 + shiftX, y - uy * 30 + shiftY];
        const [from, to] = fromCurrent ? [a, b] : [b, a];
        const group = svgElement('g', {class:'graph-network-link'});
        const coords = {x1:from[0], y1:from[1], x2:to[0], y2:to[1]};
        const edgeLabel = relationGroups.find(group => group.types.includes(edge.relation))?.label || edge.relation;
        const style = relationStyles[edge.relation];
        if (style) group.style.setProperty('--relation-color', style.color);
        group.append(svgElement('line', {...coords, class:'graph-link-hit'}),
          svgElement('line', {...coords, class:'graph-link-stroke',
            'stroke-dasharray':style?.dash.join(' ') || 'none',
            ...(edge.directed === false ? {} : {'marker-end':'url(#document-graph-arrow-' + edge.relation + ')'})}),
          svgElement('title', {}, title(fromCurrent ? node : peer) +
            (edge.directed === false ? ' ↔ ' : ' → ') + title(fromCurrent ? peer : node) + ' · ' + edgeLabel));
        const mx = (a[0] + b[0]) / 2 - uy * (offset ? Math.sign(offset) * 8 : 0);
        const my = (a[1] + b[1]) / 2 + ux * (offset ? Math.sign(offset) * 8 : 0);
        const count = edges.filter(item => (item.source_id === node.id) === fromCurrent).length;
        group.append(svgElement('text', {x:mx, y:my - 5, 'text-anchor':'middle', class:'graph-link-label'},
          edgeLabel + (count > 1 ? ' +' + (count - 1) : '')));
        interactive(group, edgeLabel + ' · ' + title(peer),
          () => showEvidence(edge, fromCurrent ? node : peer, fromCurrent ? peer : node));
        network.append(group);
      }
    }

    for (const {peer, x, y} of points) {
      const label = title(peer);
      const group = svgElement('g', {class:'graph-network-node'});
      group.append(svgElement('circle', {cx:x, cy:y, r:28}),
        svgElement('text', {x, y:y + 45, 'text-anchor':'middle'}, label.length > 32 ? label.slice(0, 30) + '…' : label),
        svgElement('title', {}, label + ' · ' + status(peer)));
      interactive(group, 'Chọn ' + label, () => select(peer.id));
      network.append(group);
    }
    network.append(svgElement('circle', {cx, cy, r:42, class:'graph-network-focus'}),
      svgElement('text', {x:cx, y:cy + 60, 'text-anchor':'middle', class:'graph-network-title'}, title(node)));
    const viewport = make('div', undefined, 'graph-network-viewport');
    viewport.append(network);
    return viewport;
  }

  function retrievalControls(data, parent) {
    const {node} = data;
    const box = make('section', undefined, 'graph-corpus-retrieval');
    box.append(make('h4', 'Ngữ cảnh từ chỉ mục LightRAG'));
    if (!data.retrieval_coverage?.indexed) {
      box.append(make('p', 'Văn bản này chưa có đoạn trong chỉ mục mẫu; không đồng nghĩa thiếu toàn văn.'));
      parent.append(box); return;
    }
    box.append(make('p', 'Chỉ truy xuất các đoạn đã index; kết quả liên quan chưa phải kết luận tác động pháp lý.'));
    const query = make('textarea'); query.rows = 3; query.maxLength = 1000;
    query.setAttribute('aria-label', 'Câu hỏi ngữ cảnh cho ' + title(node));
    query.value = [title(node), node.title].filter(Boolean).join(' ').slice(0, 420);
    const output = make('div'); output.setAttribute('aria-live', 'polite');
    const action = button('Truy xuất ngữ cảnh của văn bản', async () => {
      const selected = node.id;
      action.disabled = true; output.replaceChildren(make('p', 'Đang truy xuất và kiểm tra nguồn…'));
      try {
        const result = await request(endpoint + '/retrieve', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({node_id:selected,query:query.value})});
        if (selectionId !== selected) return;
        output.replaceChildren(make('p', 'Đã kiểm tra ID/hash/nguyên văn nguồn · snapshot ' + result.corpus_snapshot_id),
          make('p','Các đoạn là ứng viên ngữ cảnh; chưa xác nhận trả lời đúng câu hỏi hoặc chứng minh tác động pháp lý.','meta'));
        output.append(make('p', 'Các đoạn dưới đây là ứng viên ngữ cảnh, không xác nhận văn bản bị ảnh hưởng.'));
        for (const ref of result.evidence) {
          const card = make('article', undefined, 'result-card');
          card.append(make('h5', (ref.selected_document ? 'Văn bản đang chọn · ' : 'Nguồn liên quan · ') + (ref.number || ref.document_id)),
            make('p',ref.document_id + ' · ' + ref.source_refs.join(', '),'meta'));
          const detail = make('div');
          card.append(button('Mở bằng chứng ' + (ref.number || ref.document_id), async () => {
            try {
              const checked = await request('/api/demo/corpus/evidence/' + encodeURIComponent(ref.evidence_id));
              if (selectionId !== selected) return;
              detail.replaceChildren(make('p','SHA-256 ' + checked.version,'meta'),make('p',checked.relative_path,'meta'),make('blockquote',checked.quote));
            } catch (e) {detail.replaceChildren(make('p',e.message,'message error'));}
          }),detail); output.append(card);
        }
        output.append(button('Tải kết quả truy xuất (JSON)', () => {
          const url = URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
          const a = document.createElement('a'); a.href=url;a.download='corpus-retrieval.json';a.click();URL.revokeObjectURL(url);
        }));
      } catch (e) {if (selectionId === selected) output.replaceChildren(make('p',e.message,'message error'));}
      finally {action.disabled=false;}
    });
    box.append(query,action,output);parent.append(box);
  }

  function attributeControls(parent, selected) {
    const section = make('details');
    section.append(make('summary', 'Thuộc tính trích từ văn bản'));
    const content = make('div');
    content.setAttribute('aria-live', 'polite');
    section.append(content);
    parent.append(section);
    let loaded = false;
    async function load(offset) {
      content.replaceChildren(make('p', 'Đang kiểm tra nguồn…'));
      try {
        const query = new URLSearchParams({node_id:selected.id, offset});
        const result = await request(endpoint + '/attributes?' + query);
        if (!section.isConnected) return;
        const items = result.items || [];
        content.replaceChildren(make('p', result.status === 'EXTRACTED'
          ? number.format(result.total) + ' đoạn có thuộc tính từ quy tắc hiện có.'
          : 'Chưa thể hiển thị thuộc tính đã xác minh cho văn bản này.'));
        for (const item of items) {
          const location = [item.article && 'Điều ' + item.article, item.clause && 'Khoản ' + item.clause,
            item.point && 'Điểm ' + item.point, item.source_ref].filter(Boolean).join(' · ');
          const detail = make('details');
          detail.append(make('summary', location), make('blockquote', item.quote));
          for (const [field, value] of Object.entries(item.values)) {
            if (value.status === 'FOUND') detail.append(make('p', field + ' · ' + value.value, 'meta'));
          }
          content.append(detail);
        }
        if (items.length) addPaging(content, result, load);
        loaded = true;
      } catch (error) {
        if (section.isConnected) content.replaceChildren(make('p', error.message, 'message error'));
      }
    }
    section.addEventListener('toggle', () => { if (section.open && !loaded) load(0); });
  }

  function renderNeighborhood(data) {
    neighborhood.replaceChildren();
    const {node} = data;
    if (!node) {
      neighborhood.append(make('p', 'Đồ thị chưa có văn bản.'));
      return;
    }
    const current = make('div', undefined, 'graph-current');
    current.append(make('h3', title(node)));
    if (node.title && node.title !== title(node)) current.append(make('p', node.title));
    current.append(make('p', status(node) + ' · ' + number.format(data.total) + ' cạnh đi/đến', 'meta'));
    current.append(make('p', [node.id, node.source?.path].filter(Boolean).join(' · '), 'meta'));
    if (data.semantic_coverage) current.append(make('p', data.semantic_count
      ? number.format(data.semantic_count) + ' cạnh ngữ nghĩa đã kiểm chứng cho nút này.'
      : 'Chưa có cạnh kiểm chứng theo các quy tắc đang nạp; không kết luận văn bản không liên quan.', 'meta'));
    neighborhood.append(current);
    if (data.knowledge_results_loaded) attributeControls(neighborhood, node);
    if (retrievalEnabled) retrievalControls(data, neighborhood);
    if (!data.total) {
      neighborhood.append(drawNetwork(node, [], new Map()), make('p', 'Văn bản này chưa có cạnh theo bộ lọc đang chọn.'));
      return;
    }
    const connections = make('div', undefined, 'graph-connections');
    const byNeighbor = new Map(data.neighbors.map(neighbor => [neighbor.id, []]));
    for (const edge of data.edges) {
      const neighbor = edge.source_id === node.id ? edge.target_id : edge.source_id;
      byNeighbor.get(neighbor).push(edge);
    }
    const diagram = make('details');
    diagram.open = true;
    diagram.append(make('summary', 'Sơ đồ quanh văn bản (có thể thu gọn)'), drawNetwork(node, data.neighbors, byNeighbor));
    for (const other of data.neighbors) {
      const card = make('div', undefined, 'graph-neighbor');
      const linked = button(title(other), () => select(other.id), 'graph-node');
      linked.title = other.title || title(other);
      card.append(linked, make('span', status(other), 'meta'));
      if (other.title && other.title !== title(other)) card.append(make('p', other.title));
      const relations = make('div', undefined, 'graph-relations');
      for (const edge of byNeighbor.get(other.id)) {
        const fromCurrent = edge.source_id === node.id;
        const name = labels[edge.relation] || edge.relation;
        const relation = button(edge.directed === false ? '↔ ' + name : fromCurrent ? '→ ' + name : name + ' →',
          () => showEvidence(edge, fromCurrent ? node : other, fromCurrent ? other : node), 'graph-edge');
        const style = relationStyles[edge.relation];
        if (style) relation.style.setProperty('--relation-color', style.color);
        relation.title = (edge.directed === false ? 'Quan hệ ngữ nghĩa' : fromCurrent ? 'Cạnh đi' : 'Cạnh đến') +
          (edge.scope?.length ? ' · ' + edge.scope.join(' · ') : '');
        relation.setAttribute('aria-label', name + ' · ' + title(other) + ' · ' + relation.title);
        relations.append(relation);
      }
      card.append(relations);
      connections.append(card);
    }
    neighborhood.append(make('p', '→ Nhãn là cạnh đi · Nhãn → là cạnh đến', 'meta'), connections);
    addPaging(neighborhood, data, next => select(node.id, next));
    neighborhood.append(diagram);
  }

  async function select(id, offset = 0) {
    const run = ++selectionRun;
    const params = new URLSearchParams({offset, relations:overview.enabledRelations().join(',')});
    if (id) params.set('node_id', id);
    evidence.hidden = true;
    neighborhood.replaceChildren(make('p', 'Đang đọc quan hệ…', 'meta'));
    try {
      const data = await request(endpoint + '?' + params);
      if (run !== selectionRun) return;
      selectionId = data.node?.id;
      if (!fullMode) showTotals(data);
      renderNeighborhood(data);
    } catch (error) {
      if (run !== selectionRun) return;
      if (!id) totals.textContent = '';
      neighborhood.replaceChildren(make('p', error.message, 'message error'),
        button('Thử tải lại quan hệ', () => select(id, offset)));
    }
  }

  async function search(query, offset = 0) {
    const run = ++searchRun;
    results.replaceChildren(make('p', 'Đang tìm…', 'meta'));
    try {
      const params = new URLSearchParams({q:query, offset, limit:12});
      const data = await request(endpoint + '?' + params);
      if (run !== searchRun) return;
      results.replaceChildren();
      if (!data.total) {
        results.append(make('p', 'Không tìm thấy văn bản phù hợp.'));
        return;
      }
      results.append(make('p', number.format(data.total) + ' văn bản tìm thấy', 'meta'));
      const list = make('ul');
      for (const node of data.matches) {
        const row = make('li');
        const text = [...new Set([title(node), node.title, status(node)].filter(Boolean))].join(' · ');
        row.append(button(text, async () => {
          selectionId = node.id;
          if (fullMode) { if (!(await overview.focus(node.id)) && fullMode) setMode(false, node.id); }
          else select(node.id);
        }, 'graph-node'));
        row.append(button('Đọc quan hệ của ' + title(node), async () => {
          await setMode(false, node.id);
          const current = neighborhood.querySelector('h3');
          if (current && !fullMode && selectionId === node.id) { current.tabIndex = -1; current.focus(); }
        }));
        list.append(row);
      }
      results.append(list);
      addPaging(results, data, next => search(query, next));
    } catch (error) {
      if (run === searchRun) results.replaceChildren(make('p', error.message, 'message error'),
        button('Thử tìm lại', () => search(query, offset)));
    }
  }

  input.addEventListener('input', () => {
    // A delayed response must never repopulate matches for a previous query.
    searchRun++;
    results.replaceChildren();
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    const query = input.value.trim();
    if (query) search(query);
    else { searchRun++; results.replaceChildren(make('p', 'Nhập số hiệu hoặc tên văn bản để tìm.', 'meta')); input.focus(); }
  });
  setMode(true);
  return panel;
}
