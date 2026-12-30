const OPERATIONS = [['', 'Tất cả thao tác'], ['ADD', 'Bổ sung'], ['AMEND', 'Sửa đổi'], ['REPEAL', 'Bãi bỏ']];

function foldVietnamese(value) {
  return String(value ?? '').toLowerCase().normalize('NFD')
    .replace(/\p{M}/gu, '').replace(/đ/g, 'd').replace(/\s+/g, ' ').trim();
}

/** Filter canonical amendment rows for one report; never replace quoted legal text. */
export function mountReviewerWorkbench({ container, rows }) {
  const make = (tag, text) => {
    const node = container.ownerDocument.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const panel = make('section');
  panel.className = 'reviewer-workbench';
  panel.setAttribute('aria-label', 'Lọc kết quả rà soát');

  const controls = make('div');
  controls.className = 'reviewer-workbench-controls';
  const labeled = (name, control) => {
    const label = make('label');
    label.append(make('span', name), control);
    return label;
  };
  const search = make('input');
  search.type = 'search';
  search.placeholder = 'Ví dụ: Điều 12, đăng ký';
  const operation = make('select');
  for (const [value, label] of OPERATIONS) {
    const option = make('option', label);
    option.value = value;
    operation.append(option);
  }
  const review = make('input');
  review.type = 'checkbox';
  const reviewLabel = make('label');
  reviewLabel.append(review, make('span', 'Chỉ hiện mục cần rà soát'));
  const reset = make('button', 'Xóa bộ lọc');
  reset.type = 'button';
  controls.append(labeled('Tìm trong kết quả và trích dẫn', search),
    labeled('Thao tác', operation), reviewLabel, reset);

  const status = make('p');
  status.className = 'reviewer-workbench-status';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  status.setAttribute('aria-atomic', 'true');
  const empty = make('p', 'Không có mục phù hợp với bộ lọc. Hãy xóa bộ lọc hoặc thử từ khóa khác.');
  empty.className = 'reviewer-workbench-empty';
  panel.append(controls, status, empty);
  container.prepend(panel);

  const index = rows.map(({ element, operation: type, needsReview, searchText }) => ({
    element, type, needsReview,
    searchable: foldVietnamese([element.textContent, searchText].filter(Boolean).join(' ')),
    originallyHidden: element.hidden,
  }));

  function update() {
    const terms = foldVietnamese(search.value).split(' ').filter(Boolean);
    let visible = 0;
    for (const row of index) {
      const matches = !row.originallyHidden
        && (!operation.value || row.type === operation.value)
        && (!review.checked || row.needsReview === true)
        && terms.every(term => row.searchable.includes(term));
      row.element.hidden = !matches;
      row.element.classList.toggle('reviewer-workbench-filtered', !matches && !row.originallyHidden);
      if (matches) visible += 1;
    }
    const count = `Đang hiển thị ${visible}/${index.length} mục.`;
    if (status.textContent !== count) status.textContent = count;
    empty.hidden = visible !== 0 || index.length === 0;
  }

  search.addEventListener('input', update);
  operation.addEventListener('change', update);
  review.addEventListener('change', update);
  reset.addEventListener('click', () => {
    search.value = '';
    operation.value = '';
    review.checked = false;
    update();
    search.focus();
  });
  update();

  return () => {
    for (const row of index) {
      row.element.hidden = row.originallyHidden;
      row.element.classList.remove('reviewer-workbench-filtered');
    }
    panel.remove();
  };
}
