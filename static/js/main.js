// ── THEME & DARK MODE ──────────────────────────────────────────────────────
const savedTheme = localStorage.getItem('theme') || 'light';
document.documentElement.setAttribute('data-theme', savedTheme);

function toggleDarkMode() {
  const current = document.documentElement.getAttribute('data-theme');
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('theme', next);
  const icon = document.getElementById('themeIcon');
  if (icon) icon.className = next === 'dark' ? 'bi bi-sun' : 'bi bi-moon';
}

// ── TOAST SYSTEM ────────────────────────────────────────────────────────────
function showToast(message, type = 'info', duration = 5000) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const icons = { success: 'check-circle', danger: 'x-circle', warning: 'exclamation-triangle', info: 'info-circle', primary: 'bell' };
  const toast = document.createElement('div');
  toast.className = `toast-item toast-${type}`;
  toast.innerHTML = `<i class="bi bi-${icons[type] || 'info-circle'}" style="flex-shrink:0;font-size:16px;margin-top:1px"></i><span style="flex:1;font-size:13px;font-weight:500">${message}</span><button onclick="this.closest('.toast-item').remove()" style="background:none;border:none;color:rgba(255,255,255,0.8);cursor:pointer;font-size:16px;padding:0;margin-left:8px;line-height:1">&times;</button>`;
  container.appendChild(toast);
  setTimeout(() => toast.style.opacity = '0', duration - 300);
  setTimeout(() => toast.remove(), duration);
}

// ── WEBSOCKET ────────────────────────────────────────────────────────────────
let socket = null;

function initSocket() {
  try {
    socket = io({ reconnection: true, reconnectionDelay: 2000 });
    socket.on('connect', () => { updateOnlineStatus(true); });
    socket.on('disconnect', () => { updateOnlineStatus(false); });
    socket.on('task_updated', (data) => {
      updateTaskCardStatus(data.task_id, data.status, data.completion_percentage);
      showToast(`Task updated by ${data.updated_by}`, 'info', 3000);
    });
    socket.on('task_created', (data) => {
      showToast(`New task created: "${data.title}"`, 'primary', 4000);
    });
    socket.on('new_comment', (data) => {
      showToast(`${data.user} commented: "${data.content}"`, 'info', 4000);
    });
    socket.on('user_connected', (data) => {
      showToast(`${data.user} is online`, 'success', 2000);
    });
  } catch (e) {
    console.log('WebSocket init failed:', e);
  }
}

function updateOnlineStatus(online) {
  const dot = document.getElementById('onlineDot');
  if (dot) {
    dot.style.background = online ? 'var(--success)' : 'var(--text-muted)';
    dot.title = online ? 'Connected' : 'Disconnected';
  }
}

// ── TASK STATUS UPDATES ──────────────────────────────────────────────────────
function updateTaskCardStatus(taskId, status, pct) {
  const card = document.querySelector(`[data-task-id="${taskId}"]`);
  if (!card) return;
  const statusBadge = card.querySelector('.task-status-badge');
  if (statusBadge) {
    statusBadge.className = `badge-status badge-${status}`;
    statusBadge.textContent = status.replace('_', ' ');
  }
  const progressBar = card.querySelector('.progress-fill');
  if (progressBar && pct !== undefined) {
    progressBar.style.width = pct + '%';
    progressBar.className = `progress-fill${pct >= 100 ? ' complete' : ''}`;
  }
  if (status === 'completed') card.classList.add('fade-in');
}

// ── KANBAN DRAG & DROP ───────────────────────────────────────────────────────
function initKanban() {
  const cards = document.querySelectorAll('.kanban-card');
  const columns = document.querySelectorAll('.kanban-tasks');

  cards.forEach(card => {
    card.setAttribute('draggable', true);
    card.addEventListener('dragstart', e => {
      card.classList.add('dragging');
      e.dataTransfer.setData('text/plain', card.dataset.taskId);
      e.dataTransfer.setData('application/status', card.dataset.status);
    });
    card.addEventListener('dragend', () => card.classList.remove('dragging'));
  });

  columns.forEach(col => {
    col.addEventListener('dragover', e => {
      e.preventDefault();
      col.classList.add('drag-over');
    });
    col.addEventListener('dragleave', () => col.classList.remove('drag-over'));
    col.addEventListener('drop', e => {
      e.preventDefault();
      col.classList.remove('drag-over');
      const taskId = e.dataTransfer.getData('text/plain');
      const newStatus = col.dataset.status;
      const card = document.querySelector(`[data-task-id="${taskId}"]`);
      if (card && card.dataset.status !== newStatus) {
        card.dataset.status = newStatus;
        col.appendChild(card);
        updateKanbanCounts();
        updateTaskStatusAjax(taskId, newStatus);
      }
    });
  });
}

function updateKanbanCounts() {
  document.querySelectorAll('.kanban-column').forEach(col => {
    const count = col.querySelector('.kanban-tasks').children.length;
    const badge = col.querySelector('.kanban-count');
    if (badge) badge.textContent = count;
  });
}

function updateTaskStatusAjax(taskId, status) {
  const form = new FormData();
  form.append('status', status);
  fetch(`/tasks/${taskId}/update`, {
    method: 'POST',
    headers: { 'X-Requested-With': 'XMLHttpRequest' },
    body: form
  })
  .then(r => r.json())
  .then(data => {
    if (data.success) showToast(`Task moved to ${status.replace('_', ' ')}`, 'success', 2500);
  })
  .catch(() => showToast('Failed to update task status', 'danger'));
}

// ── CHECKLIST TOGGLE ─────────────────────────────────────────────────────────
function toggleChecklist(itemId, btn) {
  fetch(`/checklists/${itemId}/toggle`, { method: 'POST' })
  .then(r => r.json())
  .then(data => {
    if (data.success) {
      const label = btn.closest('.checklist-item').querySelector('.checklist-label');
      btn.checked = data.is_done;
      if (label) label.style.textDecoration = data.is_done ? 'line-through' : 'none';
      updateChecklistProgress();
    }
  });
}

function updateChecklistProgress() {
  const items = document.querySelectorAll('.checklist-item input[type="checkbox"]');
  if (!items.length) return;
  const done = Array.from(items).filter(i => i.checked).length;
  const pct = Math.round((done / items.length) * 100);
  const bar = document.getElementById('checklistProgressBar');
  const label = document.getElementById('checklistProgressLabel');
  if (bar) bar.style.width = pct + '%';
  if (label) label.textContent = `${done}/${items.length} done (${pct}%)`;
}

// ── NOTIFICATIONS PANEL ──────────────────────────────────────────────────────
function toggleNotifPanel() {
  const panel = document.getElementById('notifPanel');
  if (panel) panel.classList.toggle('open');
}

function markNotifRead(id, el) {
  fetch(`/notifications/${id}/read`, { method: 'POST' })
  .then(r => r.json())
  .then(data => {
    if (data.success) {
      const item = el.closest('.notif-item');
      if (item) { item.classList.remove('unread'); const dot = item.querySelector('.notif-read-dot'); if (dot) dot.remove(); }
      updateNotifBadge(-1);
    }
  });
}

function updateNotifBadge(delta) {
  const dot = document.getElementById('notifDot');
  if (!dot) return;
  const current = parseInt(dot.textContent || '0');
  const next = Math.max(0, current + delta);
  dot.textContent = next;
  dot.style.display = next > 0 ? '' : 'none';
}

// ── TASK STATUS QUICK UPDATE ─────────────────────────────────────────────────
function quickUpdateStatus(taskId, status) {
  const form = new FormData();
  form.append('status', status);
  fetch(`/tasks/${taskId}/update`, {
    method: 'POST',
    headers: { 'X-Requested-With': 'XMLHttpRequest' },
    body: form
  })
  .then(r => r.json())
  .then(data => {
    if (data.success) {
      showToast(`Status updated to "${status.replace('_', ' ')}"`, 'success');
      setTimeout(() => location.reload(), 800);
    }
  });
}

// ── ONBOARDING WIZARD ────────────────────────────────────────────────────────
let currentStep = 0;

function showOnboarding() {
  const overlay = document.getElementById('onboardingOverlay');
  if (overlay) { overlay.style.display = 'flex'; showStep(0); }
}

function showStep(n) {
  document.querySelectorAll('.onboarding-step').forEach((s, i) => s.classList.toggle('active', i === n));
  document.querySelectorAll('.step-dot').forEach((d, i) => d.classList.toggle('active', i === n));
  currentStep = n;
}

function nextStep() {
  const steps = document.querySelectorAll('.onboarding-step');
  if (currentStep < steps.length - 1) showStep(currentStep + 1);
  else completeOnboarding();
}

function prevStep() {
  if (currentStep > 0) showStep(currentStep - 1);
}

function completeOnboarding() {
  fetch('/onboarding/complete', { method: 'POST' })
  .then(() => {
    const overlay = document.getElementById('onboardingOverlay');
    if (overlay) overlay.style.display = 'none';
    showToast('Welcome to Zodot Enterprise! 🚀', 'success', 4000);
  });
}

// ── KEYBOARD SHORTCUTS ───────────────────────────────────────────────────────
document.addEventListener('keydown', function(e) {
  if (e.target.matches('input, textarea, select')) return;
  const key = e.key.toLowerCase();

  if (e.metaKey || e.ctrlKey) {
    if (key === 'k') { e.preventDefault(); document.querySelector('.header-search input')?.focus(); }
    if (key === '/') { e.preventDefault(); toggleShortcutModal(); }
  }

  if (!e.metaKey && !e.ctrlKey && !e.altKey) {
    if (key === 'd') window.location.href = '/dashboard';
    if (key === 'p') window.location.href = '/projects';
    if (key === 'n' && document.getElementById('notifPanel')) toggleNotifPanel();
    if (key === 'escape') {
      document.getElementById('notifPanel')?.classList.remove('open');
      document.querySelectorAll('.modal-overlay').forEach(m => m.remove());
    }
  }
});

function toggleShortcutModal() {
  const existing = document.getElementById('shortcutModal');
  if (existing) { existing.remove(); return; }
  const modal = document.createElement('div');
  modal.id = 'shortcutModal';
  modal.className = 'modal-overlay';
  modal.innerHTML = `<div class="modal-box" style="max-width:560px">
    <div class="modal-header"><h5 style="font-weight:700">Keyboard Shortcuts</h5><button class="close-btn" onclick="document.getElementById('shortcutModal').remove()"><i class="bi bi-x"></i></button></div>
    <div class="modal-body">
      <div class="shortcut-table">
        <div class="shortcut-item"><span>Go to Dashboard</span><kbd>D</kbd></div>
        <div class="shortcut-item"><span>Go to Projects</span><kbd>P</kbd></div>
        <div class="shortcut-item"><span>Toggle Notifications</span><kbd>N</kbd></div>
        <div class="shortcut-item"><span>Focus Search</span><kbd>⌘K</kbd></div>
        <div class="shortcut-item"><span>Show Shortcuts</span><kbd>⌘/</kbd></div>
        <div class="shortcut-item"><span>Toggle Dark Mode</span><span style="font-size:13px;color:var(--text-muted)">Header button</span></div>
        <div class="shortcut-item"><span>Close modals</span><kbd>Esc</kbd></div>
        <div class="shortcut-item"><span>Export Data</span><span style="font-size:13px;color:var(--text-muted)">Profile menu</span></div>
      </div>
    </div>
  </div>`;
  modal.addEventListener('click', e => { if (e.target === modal) modal.remove(); });
  document.body.appendChild(modal);
}

// ── SEARCH ────────────────────────────────────────────────────────────────────
const searchInput = document.querySelector('.header-search input');
let searchTimeout;
if (searchInput) {
  searchInput.addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      const q = e.target.value.trim();
      if (q) window.location.href = `/search?q=${encodeURIComponent(q)}`;
    }
  });
}

// ── PROJECT FILTER ────────────────────────────────────────────────────────────
function filterProjects(value) {
  const cards = document.querySelectorAll('.project-card-wrapper');
  cards.forEach(card => {
    const title = card.querySelector('.project-title')?.textContent.toLowerCase() || '';
    const desc = card.querySelector('.project-description')?.textContent.toLowerCase() || '';
    card.style.display = (title.includes(value.toLowerCase()) || desc.includes(value.toLowerCase())) ? '' : 'none';
  });
}

// ── FORM SUBMIT GUARD ─────────────────────────────────────────────────────────
document.addEventListener('submit', function(e) {
  const btn = e.target.querySelector('button[type="submit"]');
  if (btn && !btn.classList.contains('no-guard')) {
    const orig = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Processing...';
    setTimeout(() => { btn.disabled = false; btn.innerHTML = orig; }, 8000);
  }
});

// ── DISMISS INSIGHT ──────────────────────────────────────────────────────────
function dismissInsight(id, el) {
  fetch(`/insights/${id}/dismiss`, { method: 'POST' })
  .then(r => r.json())
  .then(data => {
    if (data.success) { const card = el.closest('.insight-card'); if (card) { card.style.opacity = '0'; setTimeout(() => card.remove(), 300); } }
  });
}

// ── AUTO-REFRESH HEALTH SCORES ───────────────────────────────────────────────
function refreshHealthScores() {
  document.querySelectorAll('[data-health]').forEach(el => {
    const score = parseInt(el.dataset.health);
    let cls = 'health-excellent';
    if (score < 40) cls = 'health-critical';
    else if (score < 70) cls = 'health-warning';
    else if (score < 90) cls = 'health-good';
    el.className = `health-score ${cls}`;
    el.innerHTML = `<i class="bi bi-heart-pulse"></i> ${score}`;
  });
}

// ── SLA WARNINGS (COLOR-CODED DUE DATES) ─────────────────────────────────────
function applySLAWarnings() {
  document.querySelectorAll('[data-due-date]').forEach(el => {
    const due = new Date(el.dataset.dueDate);
    if (!due || isNaN(due)) return;
    const now = new Date();
    const diff = (due - now) / (1000 * 60 * 60 * 24);
    if (diff < 0) el.classList.add('sla-overdue');
    else if (diff <= 1) el.classList.add('sla-critical');
    else if (diff <= 3) el.classList.add('sla-warning');
    else el.classList.add('sla-ok');
  });
}

// ── TABBED NAVIGATION ─────────────────────────────────────────────────────────
function initTabs() {
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', function() {
      const group = this.dataset.tabGroup;
      const target = this.dataset.tab;
      document.querySelectorAll(`.tab-btn[data-tab-group="${group}"]`).forEach(b => b.classList.remove('active'));
      document.querySelectorAll(`.tab-content[data-tab-group="${group}"]`).forEach(c => c.classList.remove('active'));
      this.classList.add('active');
      const content = document.querySelector(`.tab-content[data-tab-group="${group}"][data-tab="${target}"]`);
      if (content) content.classList.add('active');
    });
  });
}

// ── BULK SELECT ───────────────────────────────────────────────────────────────
function initBulkSelect() {
  const selectAll = document.getElementById('selectAllTasks');
  if (selectAll) {
    selectAll.addEventListener('change', function() {
      document.querySelectorAll('.task-select').forEach(cb => cb.checked = this.checked);
      updateBulkBar();
    });
  }
  document.querySelectorAll('.task-select').forEach(cb => {
    cb.addEventListener('change', updateBulkBar);
  });
}

function updateBulkBar() {
  const selected = document.querySelectorAll('.task-select:checked');
  const bar = document.getElementById('bulkBar');
  if (bar) {
    bar.style.display = selected.length > 0 ? 'flex' : 'none';
    const count = bar.querySelector('.bulk-count');
    if (count) count.textContent = selected.length;
  }
}

function submitBulk(operation) {
  const selected = Array.from(document.querySelectorAll('.task-select:checked')).map(cb => cb.value);
  if (!selected.length) return;
  const form = document.getElementById('bulkForm');
  if (!form) return;
  form.querySelectorAll('input[name="task_ids"]').forEach(i => i.remove());
  selected.forEach(id => {
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'task_ids';
    input.value = id;
    form.appendChild(input);
  });
  form.querySelector('input[name="operation"]').value = operation;
  form.submit();
}

// ── INIT ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', function() {
  // Theme icon
  const icon = document.getElementById('themeIcon');
  if (icon) icon.className = savedTheme === 'dark' ? 'bi bi-sun' : 'bi bi-moon';

  // Socket
  if (typeof io !== 'undefined') initSocket();

  // Kanban
  if (document.querySelector('.kanban-board')) initKanban();

  // Tabs
  initTabs();

  // Bulk select
  initBulkSelect();

  // SLA warnings
  applySLAWarnings();

  // Health scores
  refreshHealthScores();

  // Checklist progress
  updateChecklistProgress();

  // Join project room
  const projectContainer = document.querySelector('[data-project-id]');
  if (projectContainer && socket) {
    const projectId = projectContainer.dataset.projectId;
    socket.emit('join_project', { project_id: projectId });
    window.addEventListener('beforeunload', () => socket.emit('leave_project', { project_id: projectId }));
  }

  // Sidebar mobile toggle
  const sidebarToggle = document.getElementById('sidebarToggle');
  const sidebar = document.querySelector('.sidebar');
  if (sidebarToggle && sidebar) {
    sidebarToggle.addEventListener('click', () => sidebar.classList.toggle('mobile-open'));
    document.addEventListener('click', e => {
      if (!sidebar.contains(e.target) && !sidebarToggle.contains(e.target)) sidebar.classList.remove('mobile-open');
    });
  }

  // Auto-dismiss flash messages as toasts
  document.querySelectorAll('.flash-message').forEach(el => {
    showToast(el.dataset.message, el.dataset.type || 'info');
  });

  // SLA CSS
  const slaStyle = document.createElement('style');
  slaStyle.textContent = `.sla-overdue{color:#ef4444!important;font-weight:600}.sla-critical{color:#f97316!important;font-weight:600}.sla-warning{color:#f59e0b!important}.sla-ok{color:var(--text-muted)}`;
  document.head.appendChild(slaStyle);
});
