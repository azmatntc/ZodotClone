// Toast notification system
function showToast(message, type = 'success') {
    const notifications = document.getElementById('notifications');
    const toast = document.createElement('div');
    toast.className = `toast show align-items-center text-white bg-${type} mb-2`;
    toast.setAttribute('role', 'alert');
    toast.innerHTML = `
        <div class="d-flex">
            <div class="toast-body">${message}</div>
            <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
        </div>
    `;
    notifications.appendChild(toast);
    setTimeout(() => {
        toast.remove();
    }, 5000);
}

// WebSocket connection
let socket = null;

function initializeWebSocket() {
    socket = io();

    socket.on('connect', () => {
        console.log('Connected to WebSocket');
        showToast('Connected to real-time updates', 'success');
        updateConnectionStatus(true);
    });

    socket.on('disconnect', () => {
        console.log('Disconnected from WebSocket');
        showToast('Disconnected from real-time updates', 'warning');
        updateConnectionStatus(false);
    });

    socket.on('user_connected', (data) => {
        showToast(`${data.user} is now online`, 'info');
    });

    socket.on('user_disconnected', (data) => {
        showToast(`${data.user} went offline`, 'info');
    });

    socket.on('user_joined_project', (data) => {
        showToast(`${data.user} joined the project`, 'info');
        updateActiveUsers();
    });

    socket.on('user_left_project', (data) => {
        showToast(`${data.user} left the project`, 'info');
        updateActiveUsers();
    });

    socket.on('task_updated', (data) => {
        updateTaskStatus(data.task_id, data.status, data.updated_by);
    });
    socket.on('task_priority_updated', (data) => {
        updateTaskPriority(data.task_id, data.priority, data.updated_by);
    });
}

function updateConnectionStatus(connected) {
    const statusElement = document.querySelector('#onlineStatus .badge');
    if (statusElement) {
        statusElement.className = `badge ${connected ? 'bg-success' : 'bg-secondary'}`;
        statusElement.textContent = connected ? 'Online' : 'Offline';
    }
}

function updateActiveUsers() {
    const activeUsersElement = document.getElementById('activeUsers');
    if (activeUsersElement) {
        // Refresh the active users list
        fetch('/api/active-users')
            .then(response => response.json())
            .then(users => {
                activeUsersElement.innerHTML = users
                    .map(user => `<span class="badge bg-success me-1">${user}</span>`)
                    .join('');
            });
    }
}

function updateTaskStatus(taskId, status, updatedBy) {
    const taskElement = document.querySelector(`[data-task-id="${taskId}"]`);
    if (taskElement) {
        // Add transition class before changing status
        taskElement.classList.add('transitioning');

        const statusBadge = taskElement.querySelector('.task-status');
        if (statusBadge) {
            statusBadge.textContent = status;
            statusBadge.className = `badge task-status bg-${status === 'completed' ? 'success' : 'primary'}`;
        }
        showToast(`Task updated by ${updatedBy}`, 'info');

        // Move task card to appropriate column with animation
        const targetColumn = document.querySelector(`.task-list[data-status="${status}"]`);
        if (targetColumn) {
            taskElement.style.opacity = '0';
            setTimeout(() => {
                targetColumn.appendChild(taskElement);
                requestAnimationFrame(() => {
                    taskElement.style.opacity = '1';
                });
            }, 300);
        }

        // Remove transition class after animation
        setTimeout(() => {
            taskElement.classList.remove('transitioning');
        }, 600);
    }
}

// Add new function for priority updates
function updateTaskPriority(taskId, priority, updatedBy) {
    const taskElement = document.querySelector(`[data-task-id="${taskId}"]`);
    if (taskElement) {
        const oldPriority = taskElement.dataset.priority;
        taskElement.dataset.priority = priority;

        const priorityBadge = taskElement.querySelector('.priority-badge');
        if (priorityBadge) {
            priorityBadge.className = `badge priority-badge bg-${
                priority === 'high' ? 'danger' :
                    priority === 'medium' ? 'warning' : 'info'
            }`;
            priorityBadge.textContent = `${priority} priority`;
        }

        // Trigger animation
        taskElement.classList.add('priority-change');
        setTimeout(() => {
            taskElement.classList.remove('priority-change');
        }, 300);
        showToast(`Task priority updated by ${updatedBy}`, 'info');
    }
}

// Initialize WebSocket when DOM is loaded
document.addEventListener('DOMContentLoaded', function () {
    initializeWebSocket();

    // Project-specific initialization
    const projectContainer = document.querySelector('[data-project-id]');
    if (projectContainer) {
        const projectId = projectContainer.dataset.projectId;
        socket.emit('join_project', {project_id: projectId});

        // Initialize task status updates
        document.querySelectorAll('.update-status').forEach(button => {
            button.addEventListener('click', function () {
                const taskCard = this.closest('.task-card');
                const taskId = taskCard.dataset.taskId;
                const newStatus = this.dataset.status;

                fetch(`/tasks/${taskId}/update`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/x-www-form-urlencoded',
                    },
                    body: `status=${newStatus}`
                })
                    .then(response => response.json())
                    .then(data => {
                        if (data.success) {
                            updateTaskStatus(taskId, newStatus, 'you');
                        }
                    });
            });
        });

        // Cleanup when leaving the page
        window.addEventListener('beforeunload', () => {
            socket.emit('leave_project', {project_id: projectId});
        });
    }

    // Form submission handling
    const forms = document.querySelectorAll('form');
    forms.forEach(form => {
        form.addEventListener('submit', function () {
            const submitBtn = form.querySelector('button[type="submit"]');
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Loading...';
            }
        });
    });
});

// Project search functionality
const searchInput = document.getElementById('projectSearch');
if (searchInput) {
    searchInput.addEventListener('input', function (e) {
        const searchTerm = e.target.value.toLowerCase();
        const projects = document.querySelectorAll('.project-card');

        projects.forEach(project => {
            const title = project.querySelector('.project-title').textContent.toLowerCase();
            const description = project.querySelector('.project-description').textContent.toLowerCase();

            if (title.includes(searchTerm) || description.includes(searchTerm)) {
                project.style.display = 'block';
            } else {
                project.style.display = 'none';
            }
        });
    });
}