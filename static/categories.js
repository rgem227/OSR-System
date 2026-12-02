// Shared category controls. Build labels with DOM APIs so names remain plain text.
async function categoryRequest(url, method, data) {
  var response = await fetch(url, {
    method: method || 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data)
  });
  var result = await response.json();
  if (!response.ok) throw new Error(result.error || '操作失败，请重试');
  return result;
}

function fillCategorySelect(id, categories, placeholder, history) {
  var select = document.getElementById(id);
  if (!select) return;
  var previous = select.value;
  select.replaceChildren();
  if (placeholder) select.add(new Option(placeholder, ''));
  categories.forEach(function(category) {
    var value = history ? (category.name ? 'name:' + category.name : 'empty:') : String(category.id);
    select.add(new Option(category.name || '未分类（历史记录）', value));
  });
  if (Array.from(select.options).some(function(option) { return option.value === previous; })) select.value = previous;
  else if (!placeholder) {
    var office = categories.find(function(category) { return category.name === '办公用品'; });
    if (office) select.value = String(office.id);
  }
}

function appendCategoryFilter(params, id) {
  var value = document.getElementById(id).value;
  if (value === 'empty:') params.push('category_empty=1');
  else if (value.indexOf('name:') === 0) params.push('category=' + encodeURIComponent(value.slice(5)));
}

async function loadHistoryCategories(id, scope) {
  try {
    var categories = await categoryRequest('/api/categories?scope=' + scope);
    fillCategorySelect(id, categories, '全部分类', true);
  } catch (error) {
    console.error(error);
  }
}

function appendProjectFilters(params, id) {
  var input = document.getElementById(id);
  if (input && input.value.trim()) params.push('project_keyword=' + encodeURIComponent(input.value.trim()));
}
