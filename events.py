from flask import Blueprint
from flask_login import current_user
from flask_socketio import emit, join_room, leave_room
from app import socketio
import logging

socket_bp = Blueprint('socket', __name__)
logger = logging.getLogger(__name__)

@socketio.on('connect')
def handle_connect():
    if current_user.is_authenticated:
        logger.info(f'User {current_user.username} connected')
        emit('user_connected', {'user': current_user.username}, broadcast=True)

@socketio.on('disconnect')
def handle_disconnect():
    if current_user.is_authenticated:
        logger.info(f'User {current_user.username} disconnected')
        emit('user_disconnected', {'user': current_user.username}, broadcast=True)

@socketio.on('join_project')
def handle_join_project(data):
    project_id = str(data.get('project_id'))
    if current_user.is_authenticated and project_id:
        join_room(project_id)
        logger.info(f'User {current_user.username} joined project {project_id}')
        emit('user_joined_project', {
            'user': current_user.username,
            'project_id': project_id
        }, room=project_id)

@socketio.on('leave_project')
def handle_leave_project(data):
    project_id = str(data.get('project_id'))
    if current_user.is_authenticated and project_id:
        leave_room(project_id)
        logger.info(f'User {current_user.username} left project {project_id}')
        emit('user_left_project', {
            'user': current_user.username,
            'project_id': project_id
        }, room=project_id)

@socketio.on('task_update')
def handle_task_update(data):
    project_id = str(data.get('project_id'))
    if current_user.is_authenticated and project_id:
        emit('task_updated', {
            'task_id': data.get('task_id'),
            'status': data.get('status'),
            'updated_by': current_user.username
        }, room=project_id)
