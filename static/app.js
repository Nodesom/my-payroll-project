(function () {
  function prepEmployee(dlg, d) {
    var form = dlg.querySelector('form');
    var pw = form.elements.password;
    form.reset();
    if (!d) {
      form.action = form.dataset.addAction;
      dlg.querySelector('#empTitle').textContent = 'Add New Employee';
      dlg.querySelector('#pwHint').textContent = '';
      pw.required = true;
      return;
    }
    form.action = form.dataset.editAction.replace(/\/0\//, '/' + d.id + '/');
    dlg.querySelector('#empTitle').textContent = 'Edit Employee';
    dlg.querySelector('#pwHint').textContent = '(leave empty to keep the current one)';
    pw.required = false;
    form.elements.full_name.value = d.name || '';
    form.elements.job_title.value = d.title || '';
    form.elements.department.value = d.dept || '';
    form.elements.username.value = d.username || '';
    form.elements.base_salary.value = d.base || 0;
    form.elements.deductions.value = d.ded || 0;
    form.elements.payment_method.value = d.method || 'Bank transfer';
    form.elements.account_last4.value = d.last4 || '';
  }

  document.addEventListener('click', function (e) {
    var open = e.target.closest('[data-open]');
    if (open) {
      e.preventDefault();
      var dlg = document.getElementById(open.dataset.open);
      if (open.dataset.mode === 'add') prepEmployee(dlg, null);
      if (open.dataset.mode === 'edit') prepEmployee(dlg, open.dataset);
      dlg.showModal();
      return;
    }
    var close = e.target.closest('[data-close]');
    if (close) { close.closest('dialog').close(); return; }
    if (e.target.tagName === 'DIALOG') { e.target.close(); return; }
    var eye = e.target.closest('[data-toggle-pass]');
    if (eye) {
      var input = document.getElementById(eye.dataset.togglePass);
      input.type = input.type === 'password' ? 'text' : 'password';
    }
  });

  var pool = document.getElementById('poolInput');
  if (pool) {
    var n = +pool.form.dataset.count;
    var fmt = function (x) {
      return x.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    };
    var calc = function () {
      var cents = Math.round((parseFloat(pool.value) || 0) * 100);
      var per = n ? Math.floor(cents / n) : 0;
      document.getElementById('perShare').textContent = '$' + fmt(per / 100);
      document.getElementById('distTotal').value = '$' + fmt(per * n / 100);
      document.getElementById('remainder').value = '$' + fmt((cents - per * n) / 100);
    };
    pool.addEventListener('input', calc);
    calc();
  }
})();