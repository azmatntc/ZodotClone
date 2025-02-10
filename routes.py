from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from models import Project, Task, User
from app import db, socketio
from datetime import datetime

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    return render_template('index.html')

@main_bp.route('/dashboard')
@login_required
def dashboard():
    projects = Project.query.filter_by(user_id=current_user.id).all()
    tasks = Task.query.filter_by(assignee_id=current_user.id).all()
    return render_template('dashboard.html', projects=projects, tasks=tasks)

@main_bp.route('/projects')
@login_required
def projects():
    projects = Project.query.filter_by(user_id=current_user.id).all()
    return render_template('projects/list.html', projects=projects)

@main_bp.route('/projects/create', methods=['GET', 'POST'])
@login_required
def create_project():
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        priority = request.form.get('priority', 'medium')
        end_date = request.form.get('end_date')

        project = Project(
            title=title,
            description=description,
            priority=priority,
            user_id=current_user.id
        )

        if end_date:
            project.end_date = datetime.strptime(end_date, '%Y-%m-%d')

        db.session.add(project)
        db.session.commit()

        flash('Project created successfully!')
        return redirect(url_for('main.projects'))

    return render_template('projects/create.html')

@main_bp.route('/projects/<int:project_id>/tasks/create', methods=['GET', 'POST'])
@login_required
def create_task(project_id):
    project = Project.query.get_or_404(project_id)
    if request.method == 'POST':
        title = request.form.get('title')
        description = request.form.get('description')
        priority = request.form.get('priority', 'medium')
        category = request.form.get('category', 'general')
        due_date = request.form.get('due_date')
        assignee_id = request.form.get('assignee_id')
        estimated_hours = request.form.get('estimated_hours')

        task = Task(
            title=title,
            description=description,
            priority=priority,
            category=category,
            project_id=project_id
        )

        if due_date:
            task.due_date = datetime.strptime(due_date, '%Y-%m-%d')
        if assignee_id:
            task.assignee_id = assignee_id
        if estimated_hours:
            task.estimated_hours = float(estimated_hours)

        db.session.add(task)
        db.session.commit()

        project.update_completion_percentage()
        db.session.commit()

        socketio.emit('task_created', {
            'task_id': task.id,
            'project_id': project_id,
            'title': task.title,
            'assignee': User.query.get(assignee_id).username if assignee_id else None
        }, room=str(project_id))

        flash('Task created successfully!')
        return redirect(url_for('main.view_project', project_id=project_id))

    team_members = User.query.all()
    return render_template('tasks/create.html', project=project, team_members=team_members)

@main_bp.route('/tasks/<int:task_id>/update', methods=['POST'])
@login_required
def update_task(task_id):
    task = Task.query.get_or_404(task_id)

    if 'status' in request.form:
        task.status = request.form['status']
    if 'completion_percentage' in request.form:
        task.completion_percentage = int(request.form['completion_percentage'])

    db.session.commit()

    task.project.update_completion_percentage()
    db.session.commit()

    socketio.emit('task_updated', {
        'task_id': task.id,
        'status': task.status,
        'completion_percentage': task.completion_percentage,
        'project_id': task.project_id,
        'updated_by': current_user.username
    }, room=str(task.project_id))

    return jsonify({'success': True})

@main_bp.route('/projects/<int:project_id>')
@login_required
def view_project(project_id):
    project = Project.query.get_or_404(project_id)
    tasks = Task.query.filter_by(project_id=project_id).all()
    team_members = User.query.all()
    return render_template('projects/view.html', project=project, tasks=tasks, team_members=team_members)