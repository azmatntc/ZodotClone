from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
import logging
import pyotp
import qrcode
import io
import base64
from models import User, UserProfile, NotificationPreference, AuditLog, add_notification, log_audit, create_default_profile
from app import db, login_manager

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

auth_bp = Blueprint('auth', __name__)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if not username or not email or not password:
            flash('All fields are required.', 'danger')
            return render_template('auth/register.html')

        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return render_template('auth/register.html')

        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('auth/register.html')

        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return render_template('auth/register.html')

        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'danger')
            return render_template('auth/register.html')

        is_first_user = User.query.count() == 0
        new_user = User(username=username, email=email, is_admin=is_first_user)
        new_user.set_password(password)

        try:
            db.session.add(new_user)
            db.session.flush()
            create_default_profile(new_user)
            log_audit(new_user.id, 'register', 'user', new_user.id, username,
                      ip=request.remote_addr)
            add_notification(new_user.id, 'Welcome to Zodot!',
                f'Hi {username}, your account is ready. Complete your profile to get started.',
                'success', url_for('main.edit_profile'))
            db.session.commit()
            logger.info(f"User registered: {email}")
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            logger.error(f"Registration error: {str(e)}")
            db.session.rollback()
            flash('An error occurred. Please try again.', 'danger')

    return render_template('auth/register.html')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = request.form.get('remember_me') == 'on'

        if not email or not password:
            flash('Email and password are required.', 'danger')
            return render_template('auth/login.html')

        try:
            user = User.query.filter_by(email=email).first()
            if user and user.check_password(password):
                if not user.is_active_user:
                    flash('Account is deactivated. Contact admin.', 'danger')
                    return render_template('auth/login.html')
                if user.totp_enabled:
                    session['pending_user_id'] = user.id
                    session['remember_me'] = remember
                    return redirect(url_for('auth.verify_2fa'))
                login_user(user, remember=remember)
                user.last_login = __import__('datetime').datetime.utcnow()
                log_audit(user.id, 'login', ip=request.remote_addr)
                db.session.commit()
                next_page = request.args.get('next')
                return redirect(next_page or url_for('main.dashboard'))
            else:
                log_audit(None, 'failed_login', details=email, ip=request.remote_addr)
                flash('Invalid email or password.', 'danger')
        except Exception as e:
            logger.error(f"Login error: {str(e)}")
            flash('An error occurred during login.', 'danger')

    return render_template('auth/login.html')


@auth_bp.route('/verify-2fa', methods=['GET', 'POST'])
def verify_2fa():
    user_id = session.get('pending_user_id')
    if not user_id:
        return redirect(url_for('auth.login'))
    user = User.query.get(user_id)
    if not user:
        return redirect(url_for('auth.login'))
    if request.method == 'POST':
        token = request.form.get('token', '').strip()
        totp = pyotp.TOTP(user.totp_secret)
        if totp.verify(token):
            session.pop('pending_user_id', None)
            remember = session.pop('remember_me', False)
            login_user(user, remember=remember)
            user.last_login = __import__('datetime').datetime.utcnow()
            log_audit(user.id, 'login_2fa', ip=request.remote_addr)
            db.session.commit()
            flash('Authenticated successfully.', 'success')
            return redirect(url_for('main.dashboard'))
        else:
            flash('Invalid 2FA token. Please try again.', 'danger')
    return render_template('auth/verify_2fa.html')


@auth_bp.route('/logout')
@login_required
def logout():
    log_audit(current_user.id, 'logout', ip=request.remote_addr)
    db.session.commit()
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.index'))


@auth_bp.route('/profile/password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_pw = request.form.get('current_password', '')
        new_pw = request.form.get('new_password', '')
        confirm_pw = request.form.get('confirm_password', '')

        if not current_user.check_password(current_pw):
            flash('Current password is incorrect.', 'danger')
            return render_template('auth/change_password.html')

        if len(new_pw) < 8:
            flash('New password must be at least 8 characters.', 'danger')
            return render_template('auth/change_password.html')

        if new_pw != confirm_pw:
            flash('Passwords do not match.', 'danger')
            return render_template('auth/change_password.html')

        current_user.set_password(new_pw)
        log_audit(current_user.id, 'change_password', ip=request.remote_addr)
        db.session.commit()
        flash('Password changed successfully!', 'success')
        return redirect(url_for('main.profile'))

    return render_template('auth/change_password.html')


@auth_bp.route('/profile/2fa/setup', methods=['GET', 'POST'])
@login_required
def setup_2fa():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'enable':
            secret = request.form.get('secret', '')
            token = request.form.get('token', '').strip()
            if not secret:
                flash('Invalid setup. Try again.', 'danger')
                return redirect(url_for('auth.setup_2fa'))
            totp = pyotp.TOTP(secret)
            if totp.verify(token):
                current_user.totp_secret = secret
                current_user.totp_enabled = True
                log_audit(current_user.id, 'enable_2fa', ip=request.remote_addr)
                db.session.commit()
                flash('Two-Factor Authentication enabled!', 'success')
                return redirect(url_for('main.profile'))
            else:
                flash('Invalid token. Please try again.', 'danger')
                return redirect(url_for('auth.setup_2fa'))
        elif action == 'disable':
            current_user.totp_enabled = False
            current_user.totp_secret = None
            log_audit(current_user.id, 'disable_2fa', ip=request.remote_addr)
            db.session.commit()
            flash('Two-Factor Authentication disabled.', 'info')
            return redirect(url_for('main.profile'))

    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    provisioning_uri = totp.provisioning_uri(name=current_user.email, issuer_name='Zodot Enterprise')
    qr = qrcode.QRCode(version=1, box_size=6, border=2)
    qr.add_data(provisioning_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    qr_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
    return render_template('auth/setup_2fa.html', secret=secret, qr_b64=qr_b64,
                           already_enabled=current_user.totp_enabled)
