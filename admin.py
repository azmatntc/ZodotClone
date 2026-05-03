from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from functools import wraps
from models import User, Project, Task, AuditLog, Notification, UserProfile, NotificationPreference, add_notification, log_audit, create_default_profile
from app import db
from datetime import datetime
import logging

logger = logging.getLogger(__name__)
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('Admin access required.', 'danger')
            return redirect(url_for('main.dashboard'))
        return f(*args, **kwargs)
    return decorated


@admin_bp.route('/')
@login_required
@admin_required
def panel():
    total_users = User.query.count()
    total_projects = Project.query.count()
    total_tasks = Task.query.count()
    active_projects = Project.query.filter_by(status='active').count()
    completed_tasks = Task.query.filter_by(status='completed').count()
    recent_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(20).all()
    recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()
    return render_template('admin/panel.html',
        total_users=total_users, total_projects=total_projects,
        total_tasks=total_tasks, active_projects=active_projects,
        completed_tasks=completed_tasks, recent_logs=recent_logs,
        recent_users=recent_users)


@admin_bp.route('/users')
@login_required
@admin_required
def users():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    query = User.query
    if search:
        query = query.filter(
            (User.username.ilike(f'%{search}%')) | (User.email.ilike(f'%{search}%'))
        )
    users_list = query.order_by(User.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/users.html', users=users_list, search=search)


@admin_bp.route('/users/<int:user_id>/toggle-admin', methods=['POST'])
@login_required
@admin_required
def toggle_admin(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Cannot change your own admin status.', 'warning')
        return redirect(url_for('admin.users'))
    user.is_admin = not user.is_admin
    log_audit(current_user.id, 'toggle_admin', 'user', user.id, user.username,
              f'Admin: {user.is_admin}', request.remote_addr)
    db.session.commit()
    flash(f'Admin status updated for {user.username}.', 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/users/<int:user_id>/toggle-active', methods=['POST'])
@login_required
@admin_required
def toggle_active(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Cannot deactivate yourself.', 'warning')
        return redirect(url_for('admin.users'))
    user.is_active_user = not user.is_active_user
    log_audit(current_user.id, 'toggle_active', 'user', user.id, user.username,
              f'Active: {user.is_active_user}', request.remote_addr)
    db.session.commit()
    flash(f'User {user.username} {"activated" if user.is_active_user else "deactivated"}.', 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Cannot delete yourself.', 'danger')
        return redirect(url_for('admin.users'))
    username = user.username
    log_audit(current_user.id, 'delete_user', 'user', user.id, username,
              'User deleted by admin', request.remote_addr)
    db.session.delete(user)
    db.session.commit()
    flash(f'User {username} has been deleted.', 'success')
    return redirect(url_for('admin.users'))


@admin_bp.route('/audit-log')
@login_required
@admin_required
def audit_log():
    page = request.args.get('page', 1, type=int)
    action_filter = request.args.get('action', '')
    query = AuditLog.query
    if action_filter:
        query = query.filter(AuditLog.action.ilike(f'%{action_filter}%'))
    logs = query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=50, error_out=False)
    return render_template('admin/audit_log.html', logs=logs, action_filter=action_filter)


@admin_bp.route('/health')
@login_required
@admin_required
def health():
    from app import db
    import sqlalchemy as sa
    db_status = 'healthy'
    db_version = 'unknown'
    try:
        result = db.session.execute(sa.text('SELECT version()')).fetchone()
        db_version = result[0][:50] if result else 'unknown'
    except Exception as e:
        db_status = f'error: {str(e)}'

    stats = {
        'users': User.query.count(),
        'projects': Project.query.count(),
        'tasks': Task.query.count(),
        'notifications': Notification.query.count(),
        'audit_logs': AuditLog.query.count(),
    }
    return render_template('admin/health.html', db_status=db_status,
                           db_version=db_version, stats=stats)


@admin_bp.route('/broadcast-notification', methods=['POST'])
@login_required
@admin_required
def broadcast_notification():
    title = request.form.get('title', '')
    message = request.form.get('message', '')
    notif_type = request.form.get('notif_type', 'info')
    if title:
        users = User.query.all()
        for u in users:
            add_notification(u.id, title, message, notif_type)
        log_audit(current_user.id, 'broadcast_notification', details=f'Title: {title}',
                  ip=request.remote_addr)
        db.session.commit()
        flash(f'Notification broadcast to {len(users)} users.', 'success')
    return redirect(url_for('admin.panel'))


@admin_bp.route('/escalate-overdue')
@login_required
@admin_required
def escalate_overdue():
    now = datetime.utcnow()
    overdue_tasks = Task.query.filter(
        Task.due_date < now,
        Task.status != 'completed',
        Task.priority != 'high'
    ).all()
    count = 0
    for task in overdue_tasks:
        task.priority = 'high'
        count += 1
        if task.assignee_id:
            add_notification(task.assignee_id, 'Task Escalated',
                f'Task "{task.title}" has been escalated to HIGH priority due to overdue status.', 'warning',
                url_for('main.view_task', task_id=task.id))
    log_audit(current_user.id, 'escalate_overdue', details=f'Escalated {count} tasks', ip=request.remote_addr)
    db.session.commit()
    flash(f'{count} overdue task(s) escalated to HIGH priority.', 'success')
    return redirect(url_for('admin.panel'))
