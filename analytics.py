from flask import Blueprint, render_template, request, make_response
from flask_login import login_required, current_user
from models import Project, Task, User, TimeEntry, Sprint, SprintTask, Milestone
from app import db
from datetime import datetime, timedelta
import csv
import io
import json

analytics_bp = Blueprint('analytics', __name__, url_prefix='/reports')


@analytics_bp.route('/')
@login_required
def index():
    projects = Project.query.filter_by(user_id=current_user.id).all()
    all_tasks = Task.query.join(Project).filter(Project.user_id == current_user.id).all()
    completed = sum(1 for t in all_tasks if t.status == 'completed')
    in_progress = sum(1 for t in all_tasks if t.status == 'in_progress')
    pending = sum(1 for t in all_tasks if t.status == 'pending')
    overdue = sum(1 for t in all_tasks if t.is_overdue())
    total_hours = sum(e.hours for t in all_tasks for e in t.time_entries)
    active_projects = sum(1 for p in projects if p.status == 'active')
    avg_health = int(sum(p.health_score for p in projects) / len(projects)) if projects else 0

    status_data = {'completed': completed, 'in_progress': in_progress, 'pending': pending, 'overdue': overdue}
    priority_data = {
        'high': sum(1 for t in all_tasks if t.priority == 'high'),
        'medium': sum(1 for t in all_tasks if t.priority == 'medium'),
        'low': sum(1 for t in all_tasks if t.priority == 'low'),
    }

    now = datetime.utcnow()
    weekly_labels = []
    weekly_completed = []
    for i in range(7, 0, -1):
        day = now - timedelta(days=i)
        label = day.strftime('%a')
        weekly_labels.append(label)
        count = sum(1 for t in all_tasks if t.updated_at and
                    t.updated_at.date() == day.date() and t.status == 'completed')
        weekly_completed.append(count)

    return render_template('analytics/index.html',
        projects=projects, all_tasks=all_tasks,
        completed=completed, in_progress=in_progress,
        pending=pending, overdue=overdue,
        total_hours=round(total_hours, 1),
        active_projects=active_projects, avg_health=avg_health,
        status_data=json.dumps(status_data),
        priority_data=json.dumps(priority_data),
        weekly_labels=json.dumps(weekly_labels),
        weekly_completed=json.dumps(weekly_completed))


@analytics_bp.route('/project/<int:project_id>')
@login_required
def project_report(project_id):
    project = Project.query.get_or_404(project_id)
    tasks = project.tasks
    completed_tasks = [t for t in tasks if t.status == 'completed']
    overdue_tasks = [t for t in tasks if t.is_overdue()]
    total_hours = sum(t.total_logged_hours() for t in tasks)
    total_estimated = sum(t.estimated_hours or 0 for t in tasks)
    members_stats = {}
    for t in tasks:
        if t.assignee_id and t.assignee:
            name = t.assignee.username
            if name not in members_stats:
                members_stats[name] = {'total': 0, 'completed': 0, 'hours': 0}
            members_stats[name]['total'] += 1
            if t.status == 'completed':
                members_stats[name]['completed'] += 1
            members_stats[name]['hours'] += t.total_logged_hours()
    project.calculate_health_score()
    project.generate_insights()
    db.session.commit()
    return render_template('analytics/project_report.html',
        project=project, tasks=tasks,
        completed_tasks=completed_tasks, overdue_tasks=overdue_tasks,
        total_hours=round(total_hours, 1), total_estimated=round(total_estimated, 1),
        members_stats=members_stats)


@analytics_bp.route('/team')
@login_required
def team_report():
    users = User.query.all()
    team_stats = []
    for u in users:
        user_tasks = Task.query.filter_by(assignee_id=u.id).all()
        hours = sum(e.hours for t in user_tasks for e in t.time_entries)
        completed = sum(1 for t in user_tasks if t.status == 'completed')
        overdue = sum(1 for t in user_tasks if t.is_overdue())
        rate = int((completed / len(user_tasks) * 100)) if user_tasks else 0
        team_stats.append({
            'user': u,
            'total_tasks': len(user_tasks),
            'completed': completed,
            'overdue': overdue,
            'hours': round(hours, 1),
            'completion_rate': rate
        })
    team_stats.sort(key=lambda x: x['completion_rate'], reverse=True)
    return render_template('analytics/team_report.html', team_stats=team_stats)


@analytics_bp.route('/export/projects')
@login_required
def export_projects():
    projects = Project.query.filter_by(user_id=current_user.id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Title', 'Status', 'Priority', 'Completion%', 'Health Score',
                     'Budget', 'Budget Spent', 'Start Date', 'End Date', 'Tasks', 'Created At'])
    for p in projects:
        writer.writerow([p.id, p.title, p.status, p.priority, p.completion_percentage,
                         p.health_score, p.budget, p.budget_spent,
                         p.start_date.strftime('%Y-%m-%d') if p.start_date else '',
                         p.end_date.strftime('%Y-%m-%d') if p.end_date else '',
                         len(p.tasks), p.created_at.strftime('%Y-%m-%d')])
    response = make_response(output.getvalue())
    response.headers['Content-Disposition'] = 'attachment; filename=projects_export.csv'
    response.headers['Content-Type'] = 'text/csv'
    return response


@analytics_bp.route('/export/tasks')
@login_required
def export_tasks():
    tasks = Task.query.join(Project).filter(Project.user_id == current_user.id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Title', 'Project', 'Status', 'Priority', 'Category',
                     'Assignee', 'Due Date', 'Estimated Hours', 'Actual Hours',
                     'Completion%', 'Created At'])
    for t in tasks:
        writer.writerow([t.id, t.title, t.project.title, t.status, t.priority, t.category,
                         t.assignee.username if t.assignee else '',
                         t.due_date.strftime('%Y-%m-%d') if t.due_date else '',
                         t.estimated_hours or 0, round(t.total_logged_hours(), 1),
                         t.completion_percentage, t.created_at.strftime('%Y-%m-%d')])
    response = make_response(output.getvalue())
    response.headers['Content-Disposition'] = 'attachment; filename=tasks_export.csv'
    response.headers['Content-Type'] = 'text/csv'
    return response


@analytics_bp.route('/export/time-entries')
@login_required
def export_time_entries():
    entries = TimeEntry.query.filter_by(user_id=current_user.id).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Task', 'Project', 'Hours', 'Description', 'Date'])
    for e in entries:
        writer.writerow([e.id, e.task.title, e.task.project.title,
                         e.hours, e.description or '',
                         e.date.strftime('%Y-%m-%d')])
    response = make_response(output.getvalue())
    response.headers['Content-Disposition'] = 'attachment; filename=time_entries_export.csv'
    response.headers['Content-Type'] = 'text/csv'
    return response


@analytics_bp.route('/sprint/<int:sprint_id>')
@login_required
def sprint_burndown(sprint_id):
    sprint = Sprint.query.get_or_404(sprint_id)
    sprint_task_links = SprintTask.query.filter_by(sprint_id=sprint_id).all()
    total_points = sum(st.story_points for st in sprint_task_links)
    completed_points = sum(st.story_points for st in sprint_task_links
                          if st.sprint_task_ref and st.sprint_task_ref.status == 'completed')
    remaining = total_points - completed_points
    if sprint.start_date and sprint.end_date:
        total_days = (sprint.end_date - sprint.start_date).days or 1
        elapsed_days = (datetime.utcnow() - sprint.start_date).days
        ideal_remaining = max(0, total_points - (total_points / total_days * elapsed_days))
    else:
        total_days = 14
        ideal_remaining = total_points
    return render_template('analytics/sprint_burndown.html',
        sprint=sprint, total_points=total_points,
        completed_points=completed_points, remaining=remaining,
        ideal_remaining=round(ideal_remaining, 1),
        sprint_task_links=sprint_task_links)
