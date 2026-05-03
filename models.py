from datetime import datetime
import secrets
import string
from app import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_admin = db.Column(db.Boolean, default=False)
    is_active_user = db.Column(db.Boolean, default=True)
    last_login = db.Column(db.DateTime)
    onboarding_done = db.Column(db.Boolean, default=False)
    totp_secret = db.Column(db.String(64))
    totp_enabled = db.Column(db.Boolean, default=False)

    profile = db.relationship('UserProfile', backref='user', uselist=False, cascade='all, delete-orphan')
    projects = db.relationship('Project', backref='owner', lazy=True, foreign_keys='Project.user_id')
    assigned_tasks = db.relationship('Task', backref='assignee', lazy=True, foreign_keys='Task.assignee_id')
    notifications = db.relationship('Notification', backref='recipient', lazy=True, cascade='all, delete-orphan')
    audit_logs = db.relationship('AuditLog', backref='user', lazy=True)
    time_entries = db.relationship('TimeEntry', backref='user', lazy=True)
    api_keys = db.relationship('ApiKey', backref='user', lazy=True, cascade='all, delete-orphan')
    notification_pref = db.relationship('NotificationPreference', backref='user', uselist=False, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def unread_notification_count(self):
        return Notification.query.filter_by(user_id=self.id, is_read=False).count()


class UserProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    display_name = db.Column(db.String(100))
    bio = db.Column(db.Text)
    avatar_url = db.Column(db.String(255))
    timezone = db.Column(db.String(50), default='UTC')
    phone = db.Column(db.String(20))
    department = db.Column(db.String(100))
    job_title = db.Column(db.String(100))
    location = db.Column(db.String(100))
    github_url = db.Column(db.String(255))
    linkedin_url = db.Column(db.String(255))
    dark_mode = db.Column(db.Boolean, default=False)
    theme_color = db.Column(db.String(20), default='blue')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)


class NotificationPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    task_assigned = db.Column(db.Boolean, default=True)
    task_updated = db.Column(db.Boolean, default=True)
    task_commented = db.Column(db.Boolean, default=True)
    project_updates = db.Column(db.Boolean, default=True)
    mentions = db.Column(db.Boolean, default=True)
    milestone_reached = db.Column(db.Boolean, default=True)
    sprint_started = db.Column(db.Boolean, default=True)
    risk_added = db.Column(db.Boolean, default=True)
    weekly_digest = db.Column(db.Boolean, default=False)


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    action = db.Column(db.String(100), nullable=False)
    entity_type = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    entity_name = db.Column(db.String(200))
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text)
    notif_type = db.Column(db.String(30), default='info')
    is_read = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default='active')
    priority = db.Column(db.String(20), default='medium')
    start_date = db.Column(db.DateTime, default=datetime.utcnow)
    end_date = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    completion_percentage = db.Column(db.Integer, default=0)
    health_score = db.Column(db.Integer, default=100)
    budget = db.Column(db.Float, default=0.0)
    budget_spent = db.Column(db.Float, default=0.0)
    color = db.Column(db.String(20), default='#2563eb')
    category = db.Column(db.String(50))
    custom_statuses = db.Column(db.Text)
    is_template = db.Column(db.Boolean, default=False)

    tasks = db.relationship('Task', backref='project', lazy=True, cascade='all, delete-orphan', foreign_keys='Task.project_id')
    members = db.relationship('ProjectMember', backref='project', lazy=True, cascade='all, delete-orphan')
    milestones = db.relationship('Milestone', backref='project', lazy=True, cascade='all, delete-orphan')
    risks = db.relationship('Risk', backref='project', lazy=True, cascade='all, delete-orphan')
    sprints = db.relationship('Sprint', backref='project', lazy=True, cascade='all, delete-orphan')
    labels = db.relationship('Label', backref='project', lazy=True, cascade='all, delete-orphan')
    documents = db.relationship('Document', backref='project', lazy=True, cascade='all, delete-orphan', foreign_keys='Document.project_id')
    budget_entries = db.relationship('BudgetEntry', backref='project', lazy=True, cascade='all, delete-orphan')
    webhooks = db.relationship('Webhook', backref='project', lazy=True, cascade='all, delete-orphan')
    insights = db.relationship('ProjectInsight', backref='project', lazy=True, cascade='all, delete-orphan')

    def update_completion_percentage(self):
        if not self.tasks:
            self.completion_percentage = 0
        else:
            completed = sum(1 for t in self.tasks if t.status == 'completed')
            self.completion_percentage = int((completed / len(self.tasks)) * 100)

    def calculate_health_score(self):
        score = 100
        now = datetime.utcnow()
        overdue = sum(1 for t in self.tasks if t.due_date and t.due_date < now and t.status != 'completed')
        score -= min(overdue * 5, 30)
        high_risks = sum(1 for r in self.risks if r.severity in ('high', 'critical') and r.status == 'open')
        score -= min(high_risks * 10, 30)
        if self.budget > 0 and self.budget_spent > self.budget:
            score -= 20
        if self.end_date and self.end_date < now and self.status not in ('completed', 'archived'):
            score -= 20
        self.health_score = max(score, 0)
        return self.health_score

    def generate_insights(self):
        ProjectInsight.query.filter_by(project_id=self.id, is_dismissed=False).delete()
        now = datetime.utcnow()
        insights = []
        overdue = [t for t in self.tasks if t.due_date and t.due_date < now and t.status != 'completed']
        if overdue:
            insights.append(ProjectInsight(project_id=self.id, insight_type='warning',
                message=f'{len(overdue)} task(s) are overdue. Review and reschedule immediately.', severity='warning'))
        if self.budget > 0 and self.budget_spent > self.budget * 0.9:
            insights.append(ProjectInsight(project_id=self.id, insight_type='budget',
                message=f'Budget is at {int(self.budget_spent/self.budget*100)}% utilization.', severity='critical' if self.budget_spent > self.budget else 'warning'))
        unassigned = [t for t in self.tasks if not t.assignee_id and t.status != 'completed']
        if unassigned:
            insights.append(ProjectInsight(project_id=self.id, insight_type='tip',
                message=f'{len(unassigned)} task(s) are unassigned. Assign owners to track accountability.', severity='info'))
        high_risks = [r for r in self.risks if r.severity in ('high', 'critical') and r.status == 'open']
        if high_risks:
            insights.append(ProjectInsight(project_id=self.id, insight_type='risk',
                message=f'{len(high_risks)} high/critical risk(s) need mitigation plans.', severity='critical'))
        if self.completion_percentage == 100:
            insights.append(ProjectInsight(project_id=self.id, insight_type='achievement',
                message='All tasks completed! Consider archiving this project.', severity='info'))
        for ins in insights:
            db.session.add(ins)


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending')
    priority = db.Column(db.String(20), default='medium')
    category = db.Column(db.String(50), default='general')
    due_date = db.Column(db.DateTime)
    start_date = db.Column(db.DateTime, default=datetime.utcnow)
    completion_percentage = db.Column(db.Integer, default=0)
    estimated_hours = db.Column(db.Float)
    actual_hours = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    assignee_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    is_recurring = db.Column(db.Boolean, default=False)
    recurrence_interval = db.Column(db.String(20))
    is_archived = db.Column(db.Boolean, default=False)
    story_points = db.Column(db.Integer, default=1)

    comments = db.relationship('Comment', backref='task', lazy=True, cascade='all, delete-orphan')
    checklists = db.relationship('ChecklistItem', backref='task', lazy=True, cascade='all, delete-orphan', order_by='ChecklistItem.order')
    task_labels = db.relationship('TaskLabel', backref='task', lazy=True, cascade='all, delete-orphan')
    time_entries = db.relationship('TimeEntry', backref='task', lazy=True, cascade='all, delete-orphan')
    task_documents = db.relationship('Document', backref='task', lazy=True, foreign_keys='Document.task_id')
    status_history = db.relationship('StatusHistory', backref='task', lazy=True, cascade='all, delete-orphan')
    dependencies = db.relationship('TaskDependency', foreign_keys='TaskDependency.task_id', backref='task', lazy=True, cascade='all, delete-orphan')
    blocking = db.relationship('TaskDependency', foreign_keys='TaskDependency.depends_on_id', backref='depends_on', lazy=True)

    def total_logged_hours(self):
        return sum(e.hours for e in self.time_entries)

    def checklist_progress(self):
        if not self.checklists:
            return 0
        done = sum(1 for c in self.checklists if c.is_done)
        return int((done / len(self.checklists)) * 100)

    def is_overdue(self):
        return self.due_date and self.due_date < datetime.utcnow() and self.status != 'completed'

    def days_until_due(self):
        if not self.due_date:
            return None
        delta = (self.due_date - datetime.utcnow()).days
        return delta


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    author = db.relationship('User', backref='comments')


class Label(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    name = db.Column(db.String(50), nullable=False)
    color = db.Column(db.String(20), default='#6c757d')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class TaskLabel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    label_id = db.Column(db.Integer, db.ForeignKey('label.id'), nullable=False)
    label = db.relationship('Label', backref='task_labels')


class ChecklistItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    content = db.Column(db.String(300), nullable=False)
    is_done = db.Column(db.Boolean, default=False)
    order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    completed_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    completed_at = db.Column(db.DateTime)


class TimeEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    hours = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(300))
    date = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ProjectMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    role = db.Column(db.String(20), default='member')
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    member = db.relationship('User', backref='project_memberships')


class Milestone(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    due_date = db.Column(db.DateTime)
    is_completed = db.Column(db.Boolean, default=False)
    completed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Risk(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    severity = db.Column(db.String(20), default='medium')
    probability = db.Column(db.String(20), default='medium')
    status = db.Column(db.String(20), default='open')
    mitigation = db.Column(db.Text)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    owner = db.relationship('User', backref='owned_risks')


class Sprint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    goal = db.Column(db.Text)
    start_date = db.Column(db.DateTime)
    end_date = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='planned')
    velocity = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sprint_tasks = db.relationship('SprintTask', backref='sprint', lazy=True, cascade='all, delete-orphan')


class SprintTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprint.id'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    story_points = db.Column(db.Integer, default=1)
    added_at = db.Column(db.DateTime, default=datetime.utcnow)
    sprint_task_ref = db.relationship('Task', backref='sprint_task_links')


class TaskDependency(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    depends_on_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class StatusHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=False)
    old_status = db.Column(db.String(30))
    new_status = db.Column(db.String(30), nullable=False)
    changed_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    changed_at = db.Column(db.DateTime, default=datetime.utcnow)
    changed_by = db.relationship('User', backref='status_changes')


class Document(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=True)
    task_id = db.Column(db.Integer, db.ForeignKey('task.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    url = db.Column(db.String(500))
    doc_type = db.Column(db.String(50), default='link')
    content = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    uploader = db.relationship('User', backref='documents')


class BudgetEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    entry_type = db.Column(db.String(20), default='expense')
    description = db.Column(db.String(300))
    date = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))


class ProjectTemplate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    config_json = db.Column(db.Text)
    is_public = db.Column(db.Boolean, default=False)
    uses_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    creator = db.relationship('User', backref='templates')


class Webhook(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    url = db.Column(db.String(500), nullable=False)
    events = db.Column(db.Text)
    secret = db.Column(db.String(64))
    is_active = db.Column(db.Boolean, default=True)
    last_triggered = db.Column(db.DateTime)
    trigger_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    owner = db.relationship('User', backref='webhooks')


class ApiKey(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    key_prefix = db.Column(db.String(10), nullable=False)
    key_hash = db.Column(db.String(256), nullable=False)
    last_used = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime)

    @staticmethod
    def generate_key():
        chars = string.ascii_letters + string.digits
        return 'zdt_' + ''.join(secrets.choice(chars) for _ in range(40))


class ProjectInsight(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    insight_type = db.Column(db.String(50))
    message = db.Column(db.Text, nullable=False)
    severity = db.Column(db.String(20), default='info')
    is_dismissed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def create_default_profile(user):
    if not user.profile:
        profile = UserProfile(user_id=user.id, display_name=user.username)
        db.session.add(profile)
    if not user.notification_pref:
        pref = NotificationPreference(user_id=user.id)
        db.session.add(pref)


def add_notification(user_id, title, message='', notif_type='info', link=None):
    notif = Notification(user_id=user_id, title=title, message=message,
                         notif_type=notif_type, link=link)
    db.session.add(notif)


def log_audit(user_id, action, entity_type=None, entity_id=None, entity_name=None, details=None, ip=None):
    log = AuditLog(user_id=user_id, action=action, entity_type=entity_type,
                   entity_id=entity_id, entity_name=entity_name, details=details, ip_address=ip)
    db.session.add(log)
