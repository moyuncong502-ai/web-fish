import os
from datetime import date, datetime
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, abort
from flask_login import LoginManager, login_user, login_required, logout_user, current_user
from werkzeug.utils import secure_filename
from models import db, User, Post, Comment, DailyActive

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///community.db'
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB限制

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# 确保上传目录存在
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- 辅助函数：记录活跃度 ---
@app.before_request
def record_activity():
    if current_user.is_authenticated:
        today = date.today()
        exists = DailyActive.query.filter_by(user_id=current_user.id, date=today).first()
        if not exists:
            db.session.add(DailyActive(user_id=current_user.id, date=today))
            db.session.commit()

# --- 认证路由 ---
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if User.query.filter_by(username=username).first():
            flash('用户名已存在')
            return redirect(url_for('register'))
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('注册成功，请登录')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form.get('username')).first()
        if user and user.check_password(request.form.get('password')):
            login_user(user)
            return redirect(url_for('index'))
        flash('用户名或密码错误')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# --- 社区核心路由 ---
@app.route('/')
def index():
    query = request.args.get('q')
    if query:
        posts = Post.query.filter(Post.title.contains(query) | Post.content.contains(query)).order_by(Post.timestamp.desc()).all()
    else:
        posts = Post.query.order_by(Post.timestamp.desc()).all()
    return render_template('index.html', posts=posts)

@app.route('/post/<int:post_id>')
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    return render_template('post_detail.html', post=post)

@app.route('/create_post', methods=['POST'])
@login_required
def create_post():
    title = request.form.get('title')
    content = request.form.get('content')
    image = request.files.get('image')
    file = request.files.get('file')
    
    image_path = None
    file_path = None

    if image and image.filename:
        filename = secure_filename(image.filename)
        image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        image_path = filename

    if file and file.filename:
        filename = secure_filename(file.filename)
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        file_path = filename

    post = Post(title=title, content=content, image_path=image_path, file_path=file_path, user_id=current_user.id)
    db.session.add(post)
    db.session.commit()
    flash('发布成功')
    return redirect(url_for('index'))

@app.route('/comment/<int:post_id>', methods=['POST'])
@login_required
def add_comment(post_id):
    text = request.form.get('text')
    if text:
        comment = Comment(text=text, user_id=current_user.id, post_id=post_id)
        db.session.add(comment)
        db.session.commit()
    return redirect(url_for('post_detail', post_id=post_id))

# --- 个人资料与修改 ---
@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        # 修改密码
        new_password = request.form.get('new_password')
        if new_password:
            current_user.set_password(new_password)
            flash('密码已更新')
        
        # 修改头像
        avatar = request.files.get('avatar')
        if avatar and avatar.filename:
            filename = secure_filename(avatar.filename)
            avatar.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            current_user.avatar = filename
        
        db.session.commit()
        return redirect(url_for('profile'))
    return render_template('profile.html')

# --- 一键分享 (API 形式返回分享链接) ---
@app.route('/share/<int:post_id>')
def share_post(post_id):
    post = Post.query.get_or_404(post_id)
    share_url = url_for('post_detail', post_id=post.id, _external=True)
    # 实际项目中这里可以生成包含标题的文本或跳转到第三方分享页
    return jsonify({
        'title': post.title,
        'url': share_url,
        'text': f"分享帖子：{post.title} - {share_url}"
    })

# --- 后台管理 ---
@app.route('/admin')
@login_required
def admin():
    # 简易权限控制：假设 ID 为 1 的是管理员，或者你可以添加 is_admin 字段
    if current_user.id != 1:
        abort(403)
    
    total_users = User.query.count()
    total_posts = Post.query.count()
    
    # 今日活跃 (去重)
    today = date.today()
    dau = db.session.query(DailyActive.user_id).filter_by(date=today).distinct().count()
    
    # 本月活跃 (简单聚合)
    month_start = today.replace(day=1)
    mau = db.session.query(DailyActive.user_id).filter(DailyActive.date >= month_start).distinct().count()
    
    # 近7天趋势 (简单展示)
    from sqlalchemy import func
    trend = db.session.query(DailyActive.date, func.count(DailyActive.user_id)).filter(
        DailyActive.date >= (today.replace(day=today.day-6) if today.day > 6 else month_start)
    ).group_by(DailyActive.date).all()
    
    return render_template('admin.html', 
                           total_users=total_users, 
                           total_posts=total_posts, 
                           dau=dau, 
                           mau=mau, 
                           trend=trend)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        app.run(host='0.0.0.0', port=5001, debug=True)