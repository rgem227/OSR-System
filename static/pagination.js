/* Shared local pagination for list tables. */
(function () {
  'use strict';
  window.TablePagination = function (id, renderRows) {
    this.element = document.getElementById(id);
    this.rows = [];
    this.page = 1;
    this.pageSize = 10;
    this.renderRows = renderRows;
    this.element.classList.add('table-pagination');
    this.element.setAttribute('role', 'navigation');
    this.element.innerHTML =
      '<span class="pagination-total" role="status" aria-live="polite"></span>' +
      '<label>每页 <select aria-label="每页条数">' +
      [10, 20, 30, 50, 100, 200].map(function (size) {
        return '<option value="' + size + '">' + size + '</option>';
      }).join('') + '</select> 条</label>' +
      '<div class="pagination-controls">' +
      '<button type="button" data-page="first">首页</button>' +
      '<button type="button" data-page="previous">上一页</button>' +
      '<span class="pagination-position"></span>' +
      '<button type="button" data-page="next">下一页</button>' +
      '<button type="button" data-page="last">末页</button></div>' +
      '<form class="pagination-jump"><label>跳至 <input type="number" min="1" step="1" value="1" aria-label="跳转页码"> 页</label>' +
      '<button type="submit">跳转</button></form>';
    var self = this;
    this.element.querySelector('select').addEventListener('change', function (event) {
      self.pageSize = Number(event.target.value);
      self.page = 1;
      self.render();
    });
    this.element.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-page]');
      if (!button || button.disabled) return;
      var action = button.dataset.page;
      self.page = action === 'first' ? 1 : action === 'last' ? self.pageCount() :
        self.page + (action === 'next' ? 1 : -1);
      self.render();
    });
    this.element.querySelector('form').addEventListener('submit', function (event) {
      event.preventDefault();
      var value = Number(self.element.querySelector('input').value);
      if (!Number.isInteger(value) || value < 1 || value > self.pageCount()) return;
      self.page = value;
      self.render();
    });
  };
  TablePagination.prototype.pageCount = function () {
    return Math.max(1, Math.ceil(this.rows.length / this.pageSize));
  };
  TablePagination.prototype.setData = function (rows, resetPage) {
    this.rows = rows;
    if (resetPage !== false) this.page = 1;
    this.render();
  };
  TablePagination.prototype.render = function () {
    var total = this.rows.length;
    var pages = this.pageCount();
    this.page = Math.min(Math.max(1, this.page), pages);
    var start = (this.page - 1) * this.pageSize;
    this.renderRows(this.rows.slice(start, start + this.pageSize));
    this.element.querySelector('.pagination-total').textContent = '共 ' + total + ' 条，显示 ' +
      (total ? start + 1 : 0) + '–' + Math.min(start + this.pageSize, total) + ' 条';
    this.element.querySelector('.pagination-position').textContent = '第 ' + this.page + ' / ' + pages + ' 页';
    this.element.querySelector('[data-page="first"]').disabled = this.page === 1;
    this.element.querySelector('[data-page="previous"]').disabled = this.page === 1;
    this.element.querySelector('[data-page="next"]').disabled = this.page === pages;
    this.element.querySelector('[data-page="last"]').disabled = this.page === pages;
    var input = this.element.querySelector('input');
    input.max = pages;
    input.value = this.page;
    input.disabled = total === 0;
    this.element.querySelector('button[type="submit"]').disabled = total === 0;
  };
})();
