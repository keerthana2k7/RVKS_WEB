// RVKS WEB - Declarative Event Delegation (replaces inline on* handlers for strict CSP script-src 'self')

const CLICK_HANDLERS = {
  logout: () => window.logout && window.logout(),
  revokeAllSessions: () => window.revokeAllSessions && window.revokeAllSessions(),
  navigateTo: (el) => window.navigateTo && window.navigateTo(el.dataset.arg),
  openMakePayment: (el) => {
    if (!window.openMakePayment) return;
    const id = el.dataset.id;
    window.openMakePayment(id === undefined || id === "" || id === "null" ? null : Number(id));
  },
  openHistoryMakePayment: () => {
    if (window.closeModal) window.closeModal("modalWorkerPaymentHistory");
    if (window.openMakePayment) window.openMakePayment(window.activeHistoryWorkerId);
  },
  loadPayments: () => window.loadPayments && window.loadPayments(),
  resetPayrollFilters: () => window.resetPayrollFilters && window.resetPayrollFilters(),
  toggleAllPaymentsList: () => window.toggleAllPaymentsList && window.toggleAllPaymentsList(),
  loadPurchases: () => window.loadPurchases && window.loadPurchases(),
  openNewDealModal: () => window.openNewDealModal && window.openNewDealModal(),
  resetDealFilters: () => window.resetDealFilters && window.resetDealFilters(),
  printReport: () => window.printReport && window.printReport(),
  exportReportCSV: () => window.exportReportCSV && window.exportReportCSV(),
  viewWorkerHistory: (el) => window.viewWorkerHistory && window.viewWorkerHistory(Number(el.dataset.id)),
  editWorker: (el) => window.editWorker && window.editWorker(Number(el.dataset.id)),
  toggleWorkerStatus: (el) => window.toggleWorkerStatus && window.toggleWorkerStatus(Number(el.dataset.id), el.dataset.status),
  deleteWorker: (el) => window.deleteWorker && window.deleteWorker(Number(el.dataset.id), el.dataset.name || ""),
  viewWorkerPaymentHistory: (el) => window.viewWorkerPaymentHistory && window.viewWorkerPaymentHistory(Number(el.dataset.id)),
  viewSupplierHistory: (el) => window.viewSupplierHistory && window.viewSupplierHistory(Number(el.dataset.id)),
  openRecordDealPayment: (el) => window.openRecordDealPayment && window.openRecordDealPayment(Number(el.dataset.id)),
  openDealPaymentHistory: (el) => window.openDealPaymentHistory && window.openDealPaymentHistory(Number(el.dataset.id)),
  quickProduceFromRecipe: (el) =>
    window.quickProduceFromRecipe &&
    window.quickProduceFromRecipe(Number(el.dataset.id), el.dataset.feedType || "", el.dataset.recipeName || ""),
};

const CHANGE_HANDLERS = {
  navigateTo: (el) => window.navigateTo && window.navigateTo(el.dataset.arg),
  filterPayroll: () => window.filterPayroll && window.filterPayroll(),
  filterDeals: () => window.filterDeals && window.filterDeals(),
  filterWorkers: () => window.filterWorkers && window.filterWorkers(),
  updateDealPreview: () => window.updateDealPreview && window.updateDealPreview(),
  onDealMaterialSelected: () => window.onDealMaterialSelected && window.onDealMaterialSelected(),
  onPayWorkerSelected: () => window.onPayWorkerSelected && window.onPayWorkerSelected(),
  updatePayFormPreview: () => window.updatePayFormPreview && window.updatePayFormPreview(),
  markAttendance: (el) => window.markAttendance && window.markAttendance(Number(el.dataset.id), el.dataset.status || el.value),
};

const INPUT_HANDLERS = {
  filterPayroll: () => window.filterPayroll && window.filterPayroll(),
  filterDeals: () => window.filterDeals && window.filterDeals(),
  filterWorkers: () => window.filterWorkers && window.filterWorkers(),
  updateDealPreview: () => window.updateDealPreview && window.updateDealPreview(),
  updateDealPaymentPreview: () => window.updateDealPaymentPreview && window.updateDealPaymentPreview(),
  updatePayFormPreview: () => window.updatePayFormPreview && window.updatePayFormPreview(),
};

const BLUR_HANDLERS = {
  updateAttTime: (el) => window.updateAttTime && window.updateAttTime(Number(el.dataset.id), el.dataset.field, el.value),
  updateAttNotes: (el) => window.updateAttNotes && window.updateAttNotes(Number(el.dataset.id), el.value),
};

const SUBMIT_HANDLERS = {
  handleLogin: (form, e) => window.handleLogin && window.handleLogin(e),
  handleChangePassword: (form, e) => window.handleChangePassword && window.handleChangePassword(e),
  submitRecordDeal: (form, e) => window.submitRecordDeal && window.submitRecordDeal(e),
  submitRecordDealPayment: (form, e) => window.submitRecordDealPayment && window.submitRecordDealPayment(e),
  submitRecordPayment: (form, e) => window.submitRecordPayment && window.submitRecordPayment(e),
};

let _initialized = false;

export function initDelegatedEvents() {
  if (_initialized) return;
  _initialized = true;

  document.addEventListener("click", (e) => {
    const el = e.target.closest("[data-click]");
    if (!el) return;
    const fn = CLICK_HANDLERS[el.dataset.click];
    if (fn) {
      fn(el, e);
    }
  });

  document.addEventListener("change", (e) => {
    const el = e.target.closest("[data-change]");
    if (!el) return;
    const fn = CHANGE_HANDLERS[el.dataset.change];
    if (fn) {
      fn(el, e);
    }
  });

  document.addEventListener("input", (e) => {
    const el = e.target.closest("[data-input]");
    if (!el) return;
    const fn = INPUT_HANDLERS[el.dataset.input];
    if (fn) {
      fn(el, e);
    }
  });

  document.addEventListener(
    "blur",
    (e) => {
      const el = e.target && e.target.closest ? e.target.closest("[data-blur]") : null;
      if (!el) return;
      const fn = BLUR_HANDLERS[el.dataset.blur];
      if (fn) {
        fn(el, e);
      }
    },
    true
  );

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!form || !form.dataset) return;
    const key = form.dataset.submit;
    if (!key) return;
    e.preventDefault();
    const fn = SUBMIT_HANDLERS[key];
    if (fn) {
      fn(form, e);
    }
  });
}
