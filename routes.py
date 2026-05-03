from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, make_response
from flask_login import login_required, current_user
from models import (Project, Task, User, Notification, AuditLog, Comment, Label, TaskLabel,
                    ChecklistItem, TimeEntry, ProjectMember, Milestone, Risk, Sprint, SprintTask,
                    TaskDependency, StatusHistory, Document, BudgetEntry, ProjectTemplate,
                    Webhook, ApiKey, ProjectInsight, NotificationPreference,
                    add_notification, log_audit, create_default_profile)
from app import db, socketio
from datetime import datetime, timedelta
import json
import secrets
import io
import csv

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    return render_template('index.html')


@main_bp.route('/dashboard')
@login_required
def dashboard():
    create_default_profile(current_user)
    db.session.commit()
    projects = Project.query.filter_by(user_id=current_user.id).order_by(Project.updated_at.desc()).all()
    my_tasks = Task.query.filter_by(assignee_id=current_user.id).filter(
        Task.status != 'completed').order_by(Task.due_date.asc().nullslast()).limit(10).all()
    total_tasks = Task.query.filter_by(assignee_id=current_user.id).count()
    completed_tasks = Task.query.filter_by(assignee_id=current_user.id, status='completed').count()
    now = datetime.utcnow()
    overdue_tasks = Task.query.filter_by(assignee_id=current_user.id).filter(
        Task.due_date < now, Task.status != 'completed').count()
    upcoming_milestones = Milestone.query.join(Project).filter(
        Project.user_id == current_user.id,
        Milestone.is_completed == False,
        Milestone.due_date != None,
        Milestone.due_date > now
    ).order_by(Milestone.due_date).limit(5).all()
    recent_activity = AuditLog.query.filter_by(user_id=current_user.id).order_by(
        AuditLog.created_at.desc()).limit(8).all()
    notifications = Notification.query.filter_by(user_id=current_user.id, is_read=False).order_by(
        Notification.created_at.desc()).limit(5).all()
    for p in projects:
        p.calculate_health_score()
    db.session.commit()
    return render_template('dashboard.html', projects=projects, my_tasks=my_tasks,
        total_tasks=total_tasks, completed_tasks=completed_tasks,
        overdue_tasks=overdue_tasks, upcoming_milestones=upcoming_milestones,
        recent_activity=recent_activity, notifications=notifications)


# ── GLOBAL SEARCH ──────────────────────────────────────────────────────────────
@main_bp.route('/search')
@login_required
def search():
    q = request.args.get('q', '').strip()
    projects, tasks, users_found = [], [], []
    if q:
        projects = Project.query.filter_by(user_id=current_user.id).filter(
            (Project.title.ilike(f'%{q}%')) | (Project.description.ilike(f'%{q}%'))).limit(10).all()
        tasks = Task.query.join(Project).filter(Project.user_id == current_user.id).filter(
            (Task.title.ilike(f'%{q}%')) | (Task.description.ilike(f'%{q}%'))).limit(15).all()
        if current_user.is_admin:
            users_found = User.query.filter(
                (User.username.ilike(f'%{q}%')) | (User.email.ilike(f'%{q}%'))).limit(10).all()
    return render_template('search/results.html', q=q, projects=projects, tasks=tasks, users_found=users_found)


# ── NOTIFICATIONS ──────────────────────────────────────────────────────────────
@main_bp.route('/notifications')
@login_required
def notifications():
    notifs = Notification.query.filter_by(user_id=current_user.id).order_by(
        Notification.created_at.desc()).limit(50).all()
    return render_template('notifications/list.html', notifications=notifs)


@main_bp.route('/notifications/<int:notif_id>/read', methods=['POST'])
@login_required
def mark_notification_read(notif_id):
    n = Notification.query.filter_by(id=notif_id, user_id=current_user.id).first_or_404()
    n.is_read = True
    db.session.commit()
    return jsonify({'success': True})


@main_bp.route('/notifications/read-all', methods=['POST'])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    flash('All notifications marked as read.', 'success')
    return redirect(url_for('main.notifications'))


# ── PROJECTS ───────────────────────────────────────────────────────────────────
@main_bp.route('/projects')
@login_required
def projects():
    status_filter = request.args.get('status', 'all')
    priority_filter = request.args.get('priority', 'all')
    sort = request.args.get('sort', 'updated_at')
    query = Project.query.filter_by(user_id=current_user.id)
    if status_filter != 'all':
        query = query.filter_by(status=status_filter)
    if priority_filter != 'all':
        query = query.filter_by(priority=priority_filter)
    if sort == 'title':
        query = query.order_by(Project.title)
    elif sort == 'health':
        query = query.order_by(Project.health_score)
    elif sort == 'created_at':
        query = query.order_by(Project.created_at.desc())
    else:
        query = query.order_by(Project.updated_at.desc())
    projects_list = query.all()
    for p in projects_list:
        p.calculate_health_score()
    db.session.commit()
    return render_template('projects/list.html', projects=projects_list,
        status_filter=status_filter, priority_filter=priority_filter, sort=sort)


@main_bp.route('/projects/create', methods=['GET', 'POST'])
@login_required
def create_project():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        if not title:
            flash('Title is required.', 'danger')
            return redirect(url_for('main.create_project'))
        project = Project(
            title=title,
            description=request.form.get('description', ''),
            priority=request.form.get('priority', 'medium'),
            category=request.form.get('category', ''),
            color=request.form.get('color', '#2563eb'),
            budget=float(request.form.get('budget') or 0),
            user_id=current_user.id)
        end_date = request.form.get('end_date')
        if end_date:
            project.end_date = datetime.strptime(end_date, '%Y-%m-%d')
        db.session.add(project)
        db.session.flush()
        db.session.add(ProjectMember(project_id=project.id, user_id=current_user.id, role='admin'))
        template_id = request.form.get('template_id')
        if template_id:
            tpl = ProjectTemplate.query.get(int(template_id))
            if tpl and tpl.config_json:
                config = json.loads(tpl.config_json)
                for td in config.get('tasks', []):
                    t = Task(title=td['title'], description=td.get('description', ''),
                             priority=td.get('priority', 'medium'), project_id=project.id)
                    db.session.add(t)
                tpl.uses_count += 1
        log_audit(current_user.id, 'create_project', 'project', project.id, title, ip=request.remote_addr)
        db.session.commit()
        flash(f'Project "{title}" created successfully!', 'success')
        return redirect(url_for('main.view_project', project_id=project.id))
    templates = ProjectTemplate.query.filter(
        (ProjectTemplate.user_id == current_user.id) | (ProjectTemplate.is_public == True)).all()
    return render_template('projects/create.html', templates=templates)


@main_bp.route('/projects/<int:project_id>')
@login_required
def view_project(project_id):
    project = Project.query.get_or_404(project_id)
    status_filter = request.args.get('status', 'all')
    priority_filter = request.args.get('priority', 'all')
    tasks_query = Task.query.filter_by(project_id=project_id, is_archived=False)
    if status_filter != 'all':
        tasks_query = tasks_query.filter_by(status=status_filter)
    if priority_filter != 'all':
        tasks_query = tasks_query.filter_by(priority=priority_filter)
    tasks = tasks_query.all()
    all_tasks = Task.query.filter_by(project_id=project_id).all()
    team_members = User.query.all()
    labels = Label.query.filter_by(project_id=project_id).all()
    milestones = Milestone.query.filter_by(project_id=project_id).order_by(Milestone.due_date).all()
    risks = Risk.query.filter_by(project_id=project_id).order_by(Risk.severity.desc()).all()
    sprints = Sprint.query.filter_by(project_id=project_id).order_by(Sprint.created_at.desc()).all()
    documents = Document.query.filter_by(project_id=project_id, task_id=None).all()
    budget_entries = BudgetEntry.query.filter_by(project_id=project_id).order_by(BudgetEntry.date.desc()).all()
    insights = ProjectInsight.query.filter_by(project_id=project_id, is_dismissed=False).all()
    project.update_completion_percentage()
    project.calculate_health_score()
    db.session.commit()
    return render_template('projects/view.html', project=project, tasks=tasks,
        all_tasks=all_tasks, team_members=team_members, labels=labels,
        milestones=milestones, risks=risks, sprints=sprints, documents=documents,
        budget_entries=budget_entries, insights=insights,
        status_filter=status_filter, priority_filter=priority_filter)


@main_bp.route('/projects/<int:project_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_project(project_id):
    project = Project.query.get_or_404(project_id)
    if request.method == 'POST':
        project.title = request.form.get('title', project.title)
        project.description = request.form.get('description', project.description)
        project.priority = request.form.get('priority', project.priority)
        project.status = request.form.get('status', project.status)
        project.category = request.form.get('category', project.category)
        project.color = request.form.get('color', project.color)
        project.budget = float(request.form.get('budget') or 0)
        end_date = request.form.get('end_date')
        if end_date:
            project.end_date = datetime.strptime(end_date, '%Y-%m-%d')
        project.updated_at = datetime.utcnow()
        log_audit(current_user.id, 'edit_project', 'project', project.id, project.title, ip=request.remote_addr)
        db.session.commit()
        flash('Project updated successfully!', 'success')
        return redirect(url_for('main.view_project', project_id=project_id))
    return render_template('projects/edit.html', project=project)


@main_bp.route('/projects/<int:project_id>/archive', methods=['POST'])
@login_required
def archive_project(project_id):
    project = Project.query.get_or_404(project_id)
    project.status = 'archived'
    project.updated_at = datetime.utcnow()
    log_audit(current_user.id, 'archive_project', 'project', project.id, project.title, ip=request.remote_addr)
    db.session.commit()
    flash(f'Project "{project.title}" archived.', 'success')
    return redirect(url_for('main.projects'))


@main_bp.route('/projects/<int:project_id>/restore', methods=['POST'])
@login_required
def restore_project(project_id):
    project = Project.query.get_or_404(project_id)
    project.status = 'active'
    project.updated_at = datetime.utcnow()
    log_audit(current_user.id, 'restore_project', 'project', project.id, project.title, ip=request.remote_addr)
    db.session.commit()
    flash(f'Project "{project.title}" restored to active.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/projects/<int:project_id>/delete', methods=['POST'])
@login_required
def delete_project(project_id):
    project = Project.query.get_or_404(project_id)
    title = project.title
    log_audit(current_user.id, 'delete_project', 'project', project.id, title, ip=request.remote_addr)
    db.session.delete(project)
    db.session.commit()
    flash(f'Project "{title}" deleted.', 'success')
    return redirect(url_for('main.projects'))


@main_bp.route('/projects/<int:project_id>/save-template', methods=['POST'])
@login_required
def save_as_template(project_id):
    project = Project.query.get_or_404(project_id)
    tasks_config = [{'title': t.title, 'description': t.description,
                     'priority': t.priority, 'category': t.category}
                    for t in project.tasks]
    tpl = ProjectTemplate(
        user_id=current_user.id,
        title=request.form.get('template_title', project.title + ' Template'),
        description=request.form.get('template_desc', project.description),
        config_json=json.dumps({'tasks': tasks_config}),
        is_public=request.form.get('is_public') == 'on')
    db.session.add(tpl)
    log_audit(current_user.id, 'save_template', 'project', project.id, project.title, ip=request.remote_addr)
    db.session.commit()
    flash('Project saved as template!', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


# ── KANBAN ─────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/kanban')
@login_required
def kanban(project_id):
    project = Project.query.get_or_404(project_id)
    tasks = Task.query.filter_by(project_id=project_id, is_archived=False).all()
    team_members = User.query.all()
    labels = Label.query.filter_by(project_id=project_id).all()
    statuses = ['pending', 'in_progress', 'review', 'completed']
    return render_template('projects/kanban.html', project=project, tasks=tasks,
        team_members=team_members, labels=labels, statuses=statuses)


# ── TASKS ──────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/tasks/create', methods=['GET', 'POST'])
@login_required
def create_task(project_id):
    project = Project.query.get_or_404(project_id)
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        if not title:
            flash('Task title is required.', 'danger')
            return redirect(url_for('main.create_task', project_id=project_id))
        task = Task(
            title=title,
            description=request.form.get('description', ''),
            priority=request.form.get('priority', 'medium'),
            category=request.form.get('category', 'general'),
            project_id=project_id,
            story_points=int(request.form.get('story_points') or 1),
            is_recurring=request.form.get('is_recurring') == 'on',
            recurrence_interval=request.form.get('recurrence_interval', ''))
        due_date = request.form.get('due_date')
        if due_date:
            task.due_date = datetime.strptime(due_date, '%Y-%m-%d')
        assignee_id = request.form.get('assignee_id')
        if assignee_id:
            task.assignee_id = int(assignee_id)
        estimated_hours = request.form.get('estimated_hours')
        if estimated_hours:
            task.estimated_hours = float(estimated_hours)
        db.session.add(task)
        db.session.flush()
        checklist_items = request.form.get('checklist_items', '')
        for i, item in enumerate(checklist_items.split('\n')):
            item = item.strip()
            if item:
                db.session.add(ChecklistItem(task_id=task.id, content=item, order=i))
        label_ids = request.form.getlist('label_ids')
        for lid in label_ids:
            db.session.add(TaskLabel(task_id=task.id, label_id=int(lid)))
        project.update_completion_percentage()
        log_audit(current_user.id, 'create_task', 'task', task.id, title, ip=request.remote_addr)
        if task.assignee_id and task.assignee_id != current_user.id:
            add_notification(task.assignee_id, 'New Task Assigned',
                f'You have been assigned task "{title}" in project "{project.title}".',
                'info', url_for('main.view_task', task_id=task.id))
        socketio.emit('task_created', {'task_id': task.id, 'project_id': project_id,
            'title': task.title}, room=str(project_id))
        db.session.commit()
        flash('Task created successfully!', 'success')
        return redirect(url_for('main.view_project', project_id=project_id))
    team_members = User.query.all()
    labels = Label.query.filter_by(project_id=project_id).all()
    sprints = Sprint.query.filter_by(project_id=project_id, status='active').all()
    other_tasks = Task.query.filter_by(project_id=project_id).all()
    return render_template('tasks/create.html', project=project, team_members=team_members,
        labels=labels, sprints=sprints, other_tasks=other_tasks)


@main_bp.route('/tasks/<int:task_id>')
@login_required
def view_task(task_id):
    task = Task.query.get_or_404(task_id)
    comments = Comment.query.filter_by(task_id=task_id).order_by(Comment.created_at).all()
    team_members = User.query.all()
    labels = Label.query.filter_by(project_id=task.project_id).all()
    all_project_tasks = Task.query.filter_by(project_id=task.project_id).filter(Task.id != task_id).all()
    return render_template('tasks/view.html', task=task, comments=comments,
        team_members=team_members, labels=labels, all_project_tasks=all_project_tasks)


@main_bp.route('/tasks/<int:task_id>/update', methods=['POST'])
@login_required
def update_task(task_id):
    task = Task.query.get_or_404(task_id)
    old_status = task.status
    if 'status' in request.form:
        new_status = request.form['status']
        if new_status != old_status:
            db.session.add(StatusHistory(task_id=task.id, old_status=old_status,
                new_status=new_status, changed_by_id=current_user.id))
            task.status = new_status
            if new_status == 'completed':
                task.completion_percentage = 100
                if task.assignee_id and task.assignee_id != current_user.id:
                    add_notification(task.assignee_id, 'Task Completed',
                        f'Task "{task.title}" has been marked complete.', 'success',
                        url_for('main.view_task', task_id=task.id))
    if 'completion_percentage' in request.form:
        task.completion_percentage = int(request.form['completion_percentage'])
    if 'priority' in request.form:
        task.priority = request.form['priority']
    if 'assignee_id' in request.form:
        new_assignee = request.form['assignee_id']
        if new_assignee:
            task.assignee_id = int(new_assignee)
            if task.assignee_id != current_user.id:
                add_notification(task.assignee_id, 'Task Assigned',
                    f'Task "{task.title}" has been assigned to you.', 'info',
                    url_for('main.view_task', task_id=task.id))
    task.updated_at = datetime.utcnow()
    task.project.update_completion_percentage()
    log_audit(current_user.id, 'update_task', 'task', task.id, task.title, ip=request.remote_addr)
    socketio.emit('task_updated', {'task_id': task.id, 'status': task.status,
        'completion_percentage': task.completion_percentage,
        'project_id': task.project_id, 'updated_by': current_user.username},
        room=str(task.project_id))
    db.session.commit()
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'success': True})
    return redirect(request.referrer or url_for('main.view_project', project_id=task.project_id))


@main_bp.route('/tasks/<int:task_id>/edit', methods=['POST'])
@login_required
def edit_task(task_id):
    task = Task.query.get_or_404(task_id)
    task.title = request.form.get('title', task.title)
    task.description = request.form.get('description', task.description)
    task.priority = request.form.get('priority', task.priority)
    task.category = request.form.get('category', task.category)
    task.story_points = int(request.form.get('story_points') or task.story_points)
    task.estimated_hours = float(request.form.get('estimated_hours') or 0) or task.estimated_hours
    task.is_recurring = request.form.get('is_recurring') == 'on'
    task.recurrence_interval = request.form.get('recurrence_interval', '')
    due_date = request.form.get('due_date')
    if due_date:
        task.due_date = datetime.strptime(due_date, '%Y-%m-%d')
    task.updated_at = datetime.utcnow()
    log_audit(current_user.id, 'edit_task', 'task', task.id, task.title, ip=request.remote_addr)
    db.session.commit()
    flash('Task updated.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


@main_bp.route('/tasks/<int:task_id>/clone', methods=['POST'])
@login_required
def clone_task(task_id):
    original = Task.query.get_or_404(task_id)
    clone = Task(
        title='[Copy] ' + original.title,
        description=original.description,
        priority=original.priority,
        category=original.category,
        project_id=original.project_id,
        estimated_hours=original.estimated_hours,
        story_points=original.story_points)
    db.session.add(clone)
    db.session.flush()
    for item in original.checklists:
        db.session.add(ChecklistItem(task_id=clone.id, content=item.content, order=item.order))
    log_audit(current_user.id, 'clone_task', 'task', clone.id, clone.title, ip=request.remote_addr)
    original.project.update_completion_percentage()
    db.session.commit()
    flash(f'Task cloned successfully!', 'success')
    return redirect(url_for('main.view_project', project_id=original.project_id))


@main_bp.route('/tasks/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    task = Task.query.get_or_404(task_id)
    project_id = task.project_id
    log_audit(current_user.id, 'delete_task', 'task', task.id, task.title, ip=request.remote_addr)
    db.session.delete(task)
    db.session.flush()
    task.project.update_completion_percentage()
    db.session.commit()
    flash('Task deleted.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/tasks/bulk', methods=['POST'])
@login_required
def bulk_task_operation():
    task_ids = request.form.getlist('task_ids')
    operation = request.form.get('operation')
    if not task_ids or not operation:
        flash('No tasks selected.', 'warning')
        return redirect(request.referrer)
    tasks = Task.query.filter(Task.id.in_([int(i) for i in task_ids])).all()
    count = len(tasks)
    if operation == 'complete':
        for t in tasks:
            if t.status != 'completed':
                db.session.add(StatusHistory(task_id=t.id, old_status=t.status, new_status='completed', changed_by_id=current_user.id))
            t.status = 'completed'
            t.completion_percentage = 100
    elif operation == 'delete':
        for t in tasks:
            db.session.delete(t)
    elif operation.startswith('priority_'):
        priority = operation.split('_', 1)[1]
        for t in tasks:
            t.priority = priority
    elif operation.startswith('assign_'):
        assignee_id = int(operation.split('_', 1)[1])
        for t in tasks:
            t.assignee_id = assignee_id
    log_audit(current_user.id, 'bulk_operation', details=f'{operation} on {count} tasks', ip=request.remote_addr)
    db.session.commit()
    flash(f'Bulk operation "{operation}" applied to {count} task(s).', 'success')
    return redirect(request.referrer)


# ── COMMENTS ───────────────────────────────────────────────────────────────────
@main_bp.route('/tasks/<int:task_id>/comments', methods=['POST'])
@login_required
def add_comment(task_id):
    task = Task.query.get_or_404(task_id)
    content = request.form.get('content', '').strip()
    if not content:
        flash('Comment cannot be empty.', 'warning')
        return redirect(url_for('main.view_task', task_id=task_id))
    comment = Comment(task_id=task_id, user_id=current_user.id, content=content)
    db.session.add(comment)
    if task.assignee_id and task.assignee_id != current_user.id:
        add_notification(task.assignee_id, 'New Comment',
            f'{current_user.username} commented on task "{task.title}".', 'info',
            url_for('main.view_task', task_id=task_id))
    socketio.emit('new_comment', {'task_id': task_id, 'user': current_user.username,
        'content': content[:100]}, room=str(task.project_id))
    log_audit(current_user.id, 'add_comment', 'task', task_id, task.title, ip=request.remote_addr)
    db.session.commit()
    flash('Comment added.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


@main_bp.route('/comments/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    task_id = comment.task_id
    if comment.user_id != current_user.id and not current_user.is_admin:
        flash('Not authorized.', 'danger')
        return redirect(url_for('main.view_task', task_id=task_id))
    db.session.delete(comment)
    db.session.commit()
    flash('Comment deleted.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


# ── CHECKLISTS ─────────────────────────────────────────────────────────────────
@main_bp.route('/tasks/<int:task_id>/checklists', methods=['POST'])
@login_required
def add_checklist_item(task_id):
    task = Task.query.get_or_404(task_id)
    content = request.form.get('content', '').strip()
    if content:
        order = len(task.checklists)
        db.session.add(ChecklistItem(task_id=task_id, content=content, order=order))
        db.session.commit()
    return redirect(url_for('main.view_task', task_id=task_id))


@main_bp.route('/checklists/<int:item_id>/toggle', methods=['POST'])
@login_required
def toggle_checklist(item_id):
    item = ChecklistItem.query.get_or_404(item_id)
    item.is_done = not item.is_done
    if item.is_done:
        item.completed_by_id = current_user.id
        item.completed_at = datetime.utcnow()
    else:
        item.completed_by_id = None
        item.completed_at = None
    db.session.commit()
    return jsonify({'success': True, 'is_done': item.is_done})


@main_bp.route('/checklists/<int:item_id>/delete', methods=['POST'])
@login_required
def delete_checklist_item(item_id):
    item = ChecklistItem.query.get_or_404(item_id)
    task_id = item.task_id
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for('main.view_task', task_id=task_id))


# ── TIME TRACKING ──────────────────────────────────────────────────────────────
@main_bp.route('/tasks/<int:task_id>/time', methods=['POST'])
@login_required
def log_time(task_id):
    task = Task.query.get_or_404(task_id)
    hours = float(request.form.get('hours', 0))
    if hours <= 0:
        flash('Hours must be positive.', 'warning')
        return redirect(url_for('main.view_task', task_id=task_id))
    entry = TimeEntry(task_id=task_id, user_id=current_user.id,
        hours=hours, description=request.form.get('description', ''))
    date_str = request.form.get('date')
    if date_str:
        entry.date = datetime.strptime(date_str, '%Y-%m-%d')
    db.session.add(entry)
    task.actual_hours = (task.actual_hours or 0) + hours
    task.project.budget_spent += hours * 50
    log_audit(current_user.id, 'log_time', 'task', task_id, task.title,
              f'{hours}h logged', request.remote_addr)
    db.session.commit()
    flash(f'{hours}h logged successfully!', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


@main_bp.route('/time/<int:entry_id>/delete', methods=['POST'])
@login_required
def delete_time_entry(entry_id):
    entry = TimeEntry.query.get_or_404(entry_id)
    task_id = entry.task_id
    entry.task.actual_hours = max(0, (entry.task.actual_hours or 0) - entry.hours)
    db.session.delete(entry)
    db.session.commit()
    flash('Time entry deleted.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


# ── LABELS ─────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/labels', methods=['POST'])
@login_required
def create_label(project_id):
    name = request.form.get('name', '').strip()
    color = request.form.get('color', '#6c757d')
    if name:
        db.session.add(Label(project_id=project_id, name=name, color=color))
        db.session.commit()
        flash('Label created.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/labels/<int:label_id>/delete', methods=['POST'])
@login_required
def delete_label(label_id):
    label = Label.query.get_or_404(label_id)
    project_id = label.project_id
    db.session.delete(label)
    db.session.commit()
    flash('Label deleted.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/tasks/<int:task_id>/labels/<int:label_id>/toggle', methods=['POST'])
@login_required
def toggle_task_label(task_id, label_id):
    existing = TaskLabel.query.filter_by(task_id=task_id, label_id=label_id).first()
    if existing:
        db.session.delete(existing)
    else:
        db.session.add(TaskLabel(task_id=task_id, label_id=label_id))
    db.session.commit()
    return jsonify({'success': True})


# ── MILESTONES ─────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/milestones/create', methods=['POST'])
@login_required
def create_milestone(project_id):
    title = request.form.get('title', '').strip()
    if not title:
        flash('Title required.', 'danger')
        return redirect(url_for('main.view_project', project_id=project_id))
    m = Milestone(project_id=project_id, title=title,
                  description=request.form.get('description', ''))
    due = request.form.get('due_date')
    if due:
        m.due_date = datetime.strptime(due, '%Y-%m-%d')
    db.session.add(m)
    log_audit(current_user.id, 'create_milestone', 'milestone', None, title, ip=request.remote_addr)
    db.session.commit()
    flash('Milestone created!', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/milestones/<int:milestone_id>/complete', methods=['POST'])
@login_required
def complete_milestone(milestone_id):
    m = Milestone.query.get_or_404(milestone_id)
    m.is_completed = not m.is_completed
    if m.is_completed:
        m.completed_at = datetime.utcnow()
        add_notification(current_user.id, 'Milestone Reached!',
            f'Milestone "{m.title}" in project "{m.project.title}" completed!', 'success',
            url_for('main.view_project', project_id=m.project_id))
    else:
        m.completed_at = None
    db.session.commit()
    return redirect(url_for('main.view_project', project_id=m.project_id))


@main_bp.route('/milestones/<int:milestone_id>/delete', methods=['POST'])
@login_required
def delete_milestone(milestone_id):
    m = Milestone.query.get_or_404(milestone_id)
    project_id = m.project_id
    db.session.delete(m)
    db.session.commit()
    flash('Milestone deleted.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


# ── RISKS ──────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/risks/create', methods=['POST'])
@login_required
def create_risk(project_id):
    title = request.form.get('title', '').strip()
    if not title:
        flash('Risk title required.', 'danger')
        return redirect(url_for('main.view_project', project_id=project_id))
    r = Risk(project_id=project_id, title=title,
             description=request.form.get('description', ''),
             severity=request.form.get('severity', 'medium'),
             probability=request.form.get('probability', 'medium'),
             mitigation=request.form.get('mitigation', ''))
    owner_id = request.form.get('owner_id')
    if owner_id:
        r.owner_id = int(owner_id)
    db.session.add(r)
    log_audit(current_user.id, 'create_risk', 'risk', None, title, ip=request.remote_addr)
    db.session.commit()
    flash('Risk added to register.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/risks/<int:risk_id>/update', methods=['POST'])
@login_required
def update_risk(risk_id):
    risk = Risk.query.get_or_404(risk_id)
    risk.status = request.form.get('status', risk.status)
    risk.mitigation = request.form.get('mitigation', risk.mitigation)
    risk.severity = request.form.get('severity', risk.severity)
    db.session.commit()
    flash('Risk updated.', 'success')
    return redirect(url_for('main.view_project', project_id=risk.project_id))


@main_bp.route('/risks/<int:risk_id>/delete', methods=['POST'])
@login_required
def delete_risk(risk_id):
    risk = Risk.query.get_or_404(risk_id)
    project_id = risk.project_id
    db.session.delete(risk)
    db.session.commit()
    flash('Risk removed.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


# ── SPRINTS ────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/sprints/create', methods=['POST'])
@login_required
def create_sprint(project_id):
    name = request.form.get('name', '').strip()
    if not name:
        flash('Sprint name required.', 'danger')
        return redirect(url_for('main.view_project', project_id=project_id))
    s = Sprint(project_id=project_id, name=name, goal=request.form.get('goal', ''))
    start = request.form.get('start_date')
    end = request.form.get('end_date')
    if start:
        s.start_date = datetime.strptime(start, '%Y-%m-%d')
    if end:
        s.end_date = datetime.strptime(end, '%Y-%m-%d')
    db.session.add(s)
    log_audit(current_user.id, 'create_sprint', 'sprint', None, name, ip=request.remote_addr)
    db.session.commit()
    flash(f'Sprint "{name}" created!', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/sprints/<int:sprint_id>/start', methods=['POST'])
@login_required
def start_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    Sprint.query.filter_by(project_id=sprint.project_id, status='active').update({'status': 'completed'})
    sprint.status = 'active'
    if not sprint.start_date:
        sprint.start_date = datetime.utcnow()
    add_notification(current_user.id, 'Sprint Started',
        f'Sprint "{sprint.name}" is now active!', 'success',
        url_for('main.view_project', project_id=sprint.project_id))
    db.session.commit()
    flash(f'Sprint "{sprint.name}" started!', 'success')
    return redirect(url_for('main.view_project', project_id=sprint.project_id))


@main_bp.route('/sprints/<int:sprint_id>/complete', methods=['POST'])
@login_required
def complete_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    sprint.status = 'completed'
    completed_pts = sum(st.story_points for st in sprint.sprint_tasks
                        if st.sprint_task_ref and st.sprint_task_ref.status == 'completed')
    sprint.velocity = completed_pts
    db.session.commit()
    flash(f'Sprint completed with velocity {completed_pts} points!', 'success')
    return redirect(url_for('main.view_project', project_id=sprint.project_id))


@main_bp.route('/sprints/<int:sprint_id>/add-task', methods=['POST'])
@login_required
def add_task_to_sprint(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    task_id = request.form.get('task_id')
    story_points = int(request.form.get('story_points', 1))
    if task_id:
        existing = SprintTask.query.filter_by(sprint_id=sprint_id, task_id=int(task_id)).first()
        if not existing:
            db.session.add(SprintTask(sprint_id=sprint_id, task_id=int(task_id), story_points=story_points))
            db.session.commit()
            flash('Task added to sprint.', 'success')
    return redirect(url_for('main.view_project', project_id=sprint.project_id))


# ── DEPENDENCIES ───────────────────────────────────────────────────────────────
@main_bp.route('/tasks/<int:task_id>/dependencies/add', methods=['POST'])
@login_required
def add_dependency(task_id):
    depends_on_id = request.form.get('depends_on_id')
    if depends_on_id and int(depends_on_id) != task_id:
        existing = TaskDependency.query.filter_by(task_id=task_id, depends_on_id=int(depends_on_id)).first()
        if not existing:
            db.session.add(TaskDependency(task_id=task_id, depends_on_id=int(depends_on_id)))
            db.session.commit()
            flash('Dependency added.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


@main_bp.route('/dependencies/<int:dep_id>/delete', methods=['POST'])
@login_required
def delete_dependency(dep_id):
    dep = TaskDependency.query.get_or_404(dep_id)
    task_id = dep.task_id
    db.session.delete(dep)
    db.session.commit()
    flash('Dependency removed.', 'success')
    return redirect(url_for('main.view_task', task_id=task_id))


# ── DOCUMENTS ──────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/documents', methods=['POST'])
@login_required
def add_document(project_id):
    title = request.form.get('title', '').strip()
    if not title:
        flash('Document title required.', 'danger')
        return redirect(url_for('main.view_project', project_id=project_id))
    doc = Document(project_id=project_id, user_id=current_user.id, title=title,
                   url=request.form.get('url', ''), doc_type=request.form.get('doc_type', 'link'),
                   content=request.form.get('content', ''))
    task_id = request.form.get('task_id')
    if task_id:
        doc.task_id = int(task_id)
    db.session.add(doc)
    db.session.commit()
    flash('Document added.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/documents/<int:doc_id>/delete', methods=['POST'])
@login_required
def delete_document(doc_id):
    doc = Document.query.get_or_404(doc_id)
    project_id = doc.project_id
    db.session.delete(doc)
    db.session.commit()
    flash('Document removed.', 'success')
    if project_id:
        return redirect(url_for('main.view_project', project_id=project_id))
    return redirect(request.referrer)


# ── BUDGET ─────────────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/budget/add', methods=['POST'])
@login_required
def add_budget_entry(project_id):
    project = Project.query.get_or_404(project_id)
    amount = float(request.form.get('amount', 0))
    entry_type = request.form.get('entry_type', 'expense')
    category = request.form.get('category', 'General')
    entry = BudgetEntry(project_id=project_id, category=category, amount=amount,
                        entry_type=entry_type, description=request.form.get('description', ''),
                        created_by=current_user.id)
    db.session.add(entry)
    if entry_type == 'expense':
        project.budget_spent = (project.budget_spent or 0) + amount
    log_audit(current_user.id, 'add_budget_entry', 'project', project_id, project.title,
              f'{entry_type}: ${amount}', request.remote_addr)
    db.session.commit()
    flash(f'Budget entry added: ${amount:.2f}.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/budget/<int:entry_id>/delete', methods=['POST'])
@login_required
def delete_budget_entry(entry_id):
    entry = BudgetEntry.query.get_or_404(entry_id)
    project_id = entry.project_id
    if entry.entry_type == 'expense':
        entry.project.budget_spent = max(0, (entry.project.budget_spent or 0) - entry.amount)
    db.session.delete(entry)
    db.session.commit()
    flash('Budget entry deleted.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


# ── PROJECT MEMBERS ────────────────────────────────────────────────────────────
@main_bp.route('/projects/<int:project_id>/members/add', methods=['POST'])
@login_required
def add_project_member(project_id):
    user_id = request.form.get('user_id')
    role = request.form.get('role', 'member')
    if user_id:
        existing = ProjectMember.query.filter_by(project_id=project_id, user_id=int(user_id)).first()
        if not existing:
            db.session.add(ProjectMember(project_id=project_id, user_id=int(user_id), role=role))
            user = User.query.get(int(user_id))
            project = Project.query.get(project_id)
            if user:
                add_notification(int(user_id), 'Added to Project',
                    f'You have been added to project "{project.title}" as {role}.', 'info',
                    url_for('main.view_project', project_id=project_id))
            db.session.commit()
            flash('Member added.', 'success')
        else:
            flash('User is already a member.', 'warning')
    return redirect(url_for('main.view_project', project_id=project_id))


@main_bp.route('/projects/<int:project_id>/members/<int:user_id>/remove', methods=['POST'])
@login_required
def remove_project_member(project_id, user_id):
    member = ProjectMember.query.filter_by(project_id=project_id, user_id=user_id).first_or_404()
    db.session.delete(member)
    db.session.commit()
    flash('Member removed.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))


# ── INSIGHTS ───────────────────────────────────────────────────────────────────
@main_bp.route('/insights/<int:insight_id>/dismiss', methods=['POST'])
@login_required
def dismiss_insight(insight_id):
    insight = ProjectInsight.query.get_or_404(insight_id)
    insight.is_dismissed = True
    db.session.commit()
    return jsonify({'success': True})


# ── TEAM ───────────────────────────────────────────────────────────────────────
@main_bp.route('/team/workload')
@login_required
def team_workload():
    users = User.query.all()
    workload = []
    for u in users:
        pending = Task.query.filter_by(assignee_id=u.id, status='pending').count()
        in_progress = Task.query.filter_by(assignee_id=u.id, status='in_progress').count()
        completed = Task.query.filter_by(assignee_id=u.id, status='completed').count()
        overdue = Task.query.filter_by(assignee_id=u.id).filter(
            Task.due_date < datetime.utcnow(), Task.status != 'completed').count()
        hours = sum(e.hours for e in TimeEntry.query.filter_by(user_id=u.id).all())
        workload.append({'user': u, 'pending': pending, 'in_progress': in_progress,
                         'completed': completed, 'overdue': overdue, 'hours': round(hours, 1),
                         'total': pending + in_progress})
    workload.sort(key=lambda x: x['total'], reverse=True)
    return render_template('team/workload.html', workload=workload)


# ── TEMPLATES ──────────────────────────────────────────────────────────────────
@main_bp.route('/templates')
@login_required
def project_templates():
    mine = ProjectTemplate.query.filter_by(user_id=current_user.id).all()
    public = ProjectTemplate.query.filter_by(is_public=True).filter(
        ProjectTemplate.user_id != current_user.id).all()
    return render_template('projects/templates.html', mine=mine, public=public)


@main_bp.route('/templates/<int:template_id>/delete', methods=['POST'])
@login_required
def delete_template(template_id):
    tpl = ProjectTemplate.query.get_or_404(template_id)
    if tpl.user_id != current_user.id and not current_user.is_admin:
        flash('Not authorized.', 'danger')
        return redirect(url_for('main.project_templates'))
    db.session.delete(tpl)
    db.session.commit()
    flash('Template deleted.', 'success')
    return redirect(url_for('main.project_templates'))


# ── PROFILE ────────────────────────────────────────────────────────────────────
@main_bp.route('/profile')
@login_required
def profile():
    create_default_profile(current_user)
    db.session.commit()
    task_stats = {
        'total': Task.query.filter_by(assignee_id=current_user.id).count(),
        'completed': Task.query.filter_by(assignee_id=current_user.id, status='completed').count(),
        'in_progress': Task.query.filter_by(assignee_id=current_user.id, status='in_progress').count(),
    }
    return render_template('profile/view.html', task_stats=task_stats)


@main_bp.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    create_default_profile(current_user)
    if request.method == 'POST':
        p = current_user.profile
        p.display_name = request.form.get('display_name', '')
        p.bio = request.form.get('bio', '')
        p.avatar_url = request.form.get('avatar_url', '')
        p.timezone = request.form.get('timezone', 'UTC')
        p.phone = request.form.get('phone', '')
        p.department = request.form.get('department', '')
        p.job_title = request.form.get('job_title', '')
        p.location = request.form.get('location', '')
        p.github_url = request.form.get('github_url', '')
        p.linkedin_url = request.form.get('linkedin_url', '')
        p.dark_mode = request.form.get('dark_mode') == 'on'
        p.theme_color = request.form.get('theme_color', 'blue')
        p.updated_at = datetime.utcnow()
        log_audit(current_user.id, 'edit_profile', ip=request.remote_addr)
        db.session.commit()
        flash('Profile updated!', 'success')
        return redirect(url_for('main.profile'))
    return render_template('profile/edit.html')


@main_bp.route('/profile/notifications', methods=['GET', 'POST'])
@login_required
def notification_preferences():
    create_default_profile(current_user)
    if not current_user.notification_pref:
        from models import NotificationPreference
        db.session.add(NotificationPreference(user_id=current_user.id))
        db.session.commit()
    if request.method == 'POST':
        pref = current_user.notification_pref
        pref.task_assigned = request.form.get('task_assigned') == 'on'
        pref.task_updated = request.form.get('task_updated') == 'on'
        pref.task_commented = request.form.get('task_commented') == 'on'
        pref.project_updates = request.form.get('project_updates') == 'on'
        pref.mentions = request.form.get('mentions') == 'on'
        pref.milestone_reached = request.form.get('milestone_reached') == 'on'
        pref.sprint_started = request.form.get('sprint_started') == 'on'
        pref.risk_added = request.form.get('risk_added') == 'on'
        pref.weekly_digest = request.form.get('weekly_digest') == 'on'
        db.session.commit()
        flash('Notification preferences saved.', 'success')
        return redirect(url_for('main.notification_preferences'))
    return render_template('profile/notifications.html')


@main_bp.route('/profile/api-keys', methods=['GET', 'POST'])
@login_required
def api_keys():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if name:
            raw_key = ApiKey.generate_key()
            from werkzeug.security import generate_password_hash
            key_obj = ApiKey(user_id=current_user.id, name=name,
                             key_prefix=raw_key[:8],
                             key_hash=generate_password_hash(raw_key))
            expires = request.form.get('expires_at')
            if expires:
                key_obj.expires_at = datetime.strptime(expires, '%Y-%m-%d')
            db.session.add(key_obj)
            log_audit(current_user.id, 'create_api_key', details=name, ip=request.remote_addr)
            db.session.commit()
            flash(f'API key created. Your key (save it now, it won\'t be shown again): {raw_key}', 'warning')
            return redirect(url_for('main.api_keys'))
    keys = ApiKey.query.filter_by(user_id=current_user.id).order_by(ApiKey.created_at.desc()).all()
    return render_template('profile/api_keys.html', keys=keys)


@main_bp.route('/profile/api-keys/<int:key_id>/revoke', methods=['POST'])
@login_required
def revoke_api_key(key_id):
    key = ApiKey.query.filter_by(id=key_id, user_id=current_user.id).first_or_404()
    key.is_active = False
    log_audit(current_user.id, 'revoke_api_key', details=key.name, ip=request.remote_addr)
    db.session.commit()
    flash('API key revoked.', 'success')
    return redirect(url_for('main.api_keys'))


@main_bp.route('/profile/webhooks', methods=['GET', 'POST'])
@login_required
def webhooks():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        url = request.form.get('url', '').strip()
        if name and url:
            events = request.form.getlist('events')
            w = Webhook(user_id=current_user.id, name=name, url=url,
                        events=json.dumps(events), secret=secrets.token_hex(32))
            project_id = request.form.get('project_id')
            if project_id:
                w.project_id = int(project_id)
            db.session.add(w)
            db.session.commit()
            flash('Webhook created.', 'success')
    user_webhooks = Webhook.query.filter_by(user_id=current_user.id).all()
    user_projects = Project.query.filter_by(user_id=current_user.id).all()
    return render_template('profile/webhooks.html', webhooks=user_webhooks, projects=user_projects)


@main_bp.route('/webhooks/<int:webhook_id>/delete', methods=['POST'])
@login_required
def delete_webhook(webhook_id):
    w = Webhook.query.filter_by(id=webhook_id, user_id=current_user.id).first_or_404()
    db.session.delete(w)
    db.session.commit()
    flash('Webhook deleted.', 'success')
    return redirect(url_for('main.webhooks'))


@main_bp.route('/profile/export')
@login_required
def export_my_data():
    import io as _io
    output = _io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['=== USER DATA EXPORT ===', datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')])
    writer.writerow([])
    writer.writerow(['PROJECTS'])
    writer.writerow(['ID', 'Title', 'Status', 'Priority', 'Completion%', 'Created'])
    for p in Project.query.filter_by(user_id=current_user.id).all():
        writer.writerow([p.id, p.title, p.status, p.priority, p.completion_percentage,
                         p.created_at.strftime('%Y-%m-%d')])
    writer.writerow([])
    writer.writerow(['TASKS ASSIGNED TO ME'])
    writer.writerow(['ID', 'Title', 'Project', 'Status', 'Priority', 'Due Date'])
    for t in Task.query.filter_by(assignee_id=current_user.id).all():
        writer.writerow([t.id, t.title, t.project.title, t.status, t.priority,
                         t.due_date.strftime('%Y-%m-%d') if t.due_date else ''])
    response = make_response(output.getvalue())
    response.headers['Content-Disposition'] = f'attachment; filename=zodot_export_{current_user.username}.csv'
    response.headers['Content-Type'] = 'text/csv'
    log_audit(current_user.id, 'export_data', ip=request.remote_addr)
    return response


@main_bp.route('/onboarding/complete', methods=['POST'])
@login_required
def complete_onboarding():
    current_user.onboarding_done = True
    db.session.commit()
    return jsonify({'success': True})


@main_bp.route('/insights/<int:project_id>/refresh', methods=['POST'])
@login_required
def refresh_insights(project_id):
    project = Project.query.get_or_404(project_id)
    project.generate_insights()
    project.calculate_health_score()
    db.session.commit()
    flash('Project insights refreshed.', 'success')
    return redirect(url_for('main.view_project', project_id=project_id))
