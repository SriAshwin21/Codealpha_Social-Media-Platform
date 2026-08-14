import os
import sqlite3
import json
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, g, send_from_directory, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import base64
import uuid

app = Flask(__name__, static_folder=None)

# Configuration
DATABASE = 'social.db'
UPLOAD_FOLDER = 'uploads'
SECRET_KEY = 'super_secret_key_for_demo'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['SECRET_KEY'] = SECRET_KEY

# Ensure uploads directory exists
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    get_db().commit()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id

# Database Initialization
def init_db():
    with app.app_context():
        db = get_db()
        # User Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                bio TEXT,
                profile_picture TEXT,
                website TEXT,
                location TEXT,
                birthday DATE,
                is_verified INTEGER DEFAULT 0,
                is_private INTEGER DEFAULT 0,
                profile_visibility TEXT DEFAULT 'public',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Post Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                image TEXT NOT NULL,
                caption TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        # Comment Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                parent_id INTEGER,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        # Like Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(post_id, user_id)
            )
        ''')
        # Follow Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS follows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                follower_id INTEGER NOT NULL,
                following_id INTEGER NOT NULL,
                status TEXT DEFAULT 'accepted',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (follower_id) REFERENCES users (id),
                FOREIGN KEY (following_id) REFERENCES users (id),
                UNIQUE(follower_id, following_id)
            )
        ''')
        # Notification Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                type TEXT NOT NULL, -- 'like', 'comment', 'follow'
                post_id INTEGER,
                is_read INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (recipient_id) REFERENCES users (id),
                FOREIGN KEY (sender_id) REFERENCES users (id)
            )
        ''')
        # Saved Posts Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS saved_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                post_id INTEGER NOT NULL,
                collection_id INTEGER,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (post_id) REFERENCES posts (id),
                UNIQUE(user_id, post_id)
            )
        ''')
        # Messages Table
        db.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                is_read INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (sender_id) REFERENCES users (id),
                FOREIGN KEY (receiver_id) REFERENCES users (id)
            )
        ''')
        db.commit()

def generate_demo_data():
    with app.app_context():
        # Check if users already exist
        if query_db('SELECT id FROM users LIMIT 1', one=True):
            return

        users = [
            ('demo_user', 'demo@vibra.local', 'Demo User', 'Welcome to Vibra! ✨'),
            ('travel_user', 'travel@vibra.local', 'Travel Explorer', 'Exploring the world one pixel at a time 🌍'),
            ('photographer', 'photo@vibra.local', 'Pro Photographer', 'Capturing light and shadow 📸'),
            ('creator', 'creator@vibra.local', 'Creative Soul', 'Art | Design | Life 🎨')
        ]

        for username, email, fullname, bio in users:
            password = generate_password_hash('password123')
            execute_db('INSERT INTO users (username, email, password_hash, full_name, bio) VALUES (?, ?, ?, ?, ?)',
                       (username, email, password, fullname, bio))

        user_ids = {u['username']: u['id'] for u in query_db('SELECT id, username FROM users')}
        
        # We need a sample image file to exist in uploads directory for posts to work without breaking
        # In a real app we'd upload actual images, for this demo we'll just skip image file creation here 
        # and rely on the frontend to provide generic placeholders if the file is missing, or we can use external placeholder URLs.
        # But requirement says "supported image formats", so let's allow external URLs or just use 'demo.jpg' which might be missing but we can handle it in the frontend.

        posts = [
            (user_ids['travel_user'], 'demo1.jpg', 'Missing the mountains! 🏔️ #nature #travel'),
            (user_ids['photographer'], 'demo2.jpg', 'Street photography in neon lights. 🌆'),
            (user_ids['creator'], 'demo3.jpg', 'My latest setup for drawing. What do you think? ✍️'),
            (user_ids['demo_user'], 'demo4.jpg', 'Hello world! My first post on Vibra. 🎉')
        ]

        for user_id, img, cap in posts:
            execute_db('INSERT INTO posts (user_id, image, caption) VALUES (?, ?, ?)', (user_id, img, cap))

        # Add some followers
        execute_db('INSERT INTO follows (follower_id, following_id) VALUES (?, ?)', (user_ids['demo_user'], user_ids['travel_user']))
        execute_db('INSERT INTO follows (follower_id, following_id) VALUES (?, ?)', (user_ids['demo_user'], user_ids['creator']))
        execute_db('INSERT INTO follows (follower_id, following_id) VALUES (?, ?)', (user_ids['photographer'], user_ids['demo_user']))

init_db()
generate_demo_data()

# --- Auth Decorator ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header.split(' ')[1]
        
        if not token:
            return jsonify({'message': 'Token is missing!'}), 401
        
        try:
            # For simplicity, our token is just a base64 encoded string containing the user ID
            # In a real app, use JWT
            user_id = int(base64.b64decode(token).decode('utf-8'))
            current_user = query_db('SELECT id, username, email, full_name, bio, profile_picture, website, location, birthday, is_verified, is_private, profile_visibility FROM users WHERE id = ?', (user_id,), one=True)
            if not current_user:
                raise Exception()
        except:
            return jsonify({'message': 'Token is invalid!'}), 401
            
        return f(dict(current_user), *args, **kwargs)
    return decorated

# --- Routes ---

@app.route('/')
def serve_index():
    return send_from_directory('.', 'index.html')

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# --- Authentication APIs ---

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    if not data or not data.get('username') or not data.get('email') or not data.get('password') or not data.get('full_name'):
        return jsonify({'message': 'Missing data'}), 400
        
    username = data['username'].lower()
    email = data['email'].lower()
    
    if query_db('SELECT id FROM users WHERE username = ? OR email = ?', (username, email), one=True):
        return jsonify({'message': 'Username or email already exists'}), 409
        
    hashed_password = generate_password_hash(data['password'])
    
    user_id = execute_db('INSERT INTO users (username, email, password_hash, full_name) VALUES (?, ?, ?, ?)',
                         (username, email, hashed_password, data['full_name']))
    
    # Generate token
    token = base64.b64encode(str(user_id).encode('utf-8')).decode('utf-8')
    return jsonify({'token': token, 'user_id': user_id, 'username': username}), 201

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    if not data or not data.get('identifier') or not data.get('password'):
        return jsonify({'message': 'Missing data'}), 400
        
    identifier = data['identifier'].lower()
    user = query_db('SELECT * FROM users WHERE username = ? OR email = ?', (identifier, identifier), one=True)
    
    if not user or not check_password_hash(user['password_hash'], data['password']):
        return jsonify({'message': 'Invalid credentials'}), 401
        
    token = base64.b64encode(str(user['id']).encode('utf-8')).decode('utf-8')
    return jsonify({'token': token, 'user_id': user['id'], 'username': user['username']}), 200

@app.route('/api/me', methods=['GET'])
@token_required
def get_me(current_user):
    return jsonify(current_user)

import re

def format_post(post, current_user_id):
    post_dict = dict(post)
    post_dict['likes_count'] = query_db('SELECT COUNT(*) as count FROM likes WHERE post_id = ?', (post['id'],), one=True)['count']
    post_dict['comments_count'] = query_db('SELECT COUNT(*) as count FROM comments WHERE post_id = ?', (post['id'],), one=True)['count']
    
    # Fetch additional media if exists
    media = query_db('SELECT media_url, media_type, sort_order FROM post_media WHERE post_id = ? ORDER BY sort_order', (post['id'],))
    post_dict['media'] = [dict(m) for m in media]
    
    if current_user_id:
        post_dict['is_liked'] = query_db('SELECT id FROM likes WHERE post_id = ? AND user_id = ?', (post['id'], current_user_id), one=True) is not None
        post_dict['is_saved'] = query_db('SELECT id FROM saved_posts WHERE post_id = ? AND user_id = ?', (post['id'], current_user_id), one=True) is not None
        post_dict['is_following'] = query_db('SELECT id FROM follows WHERE follower_id = ? AND following_id = ? AND status = "accepted"', (current_user_id, post['user_id']), one=True) is not None
    else:
        post_dict['is_liked'] = False
        post_dict['is_saved'] = False
        post_dict['is_following'] = False
    return post_dict

def extract_tags_and_mentions(text, post_id=None, comment_id=None):
    if not text:
        return
    # Extract hashtags
    hashtags = set(re.findall(r'#(\w+)', text))
    for tag in hashtags:
        try:
            hashtag_id = execute_db('INSERT INTO hashtags (name) VALUES (?)', (tag.lower(),))
        except sqlite3.IntegrityError:
            hashtag_id = query_db('SELECT id FROM hashtags WHERE name = ?', (tag.lower(),), one=True)['id']
        if post_id:
            try:
                execute_db('INSERT INTO post_hashtags (post_id, hashtag_id) VALUES (?, ?)', (post_id, hashtag_id))
            except sqlite3.IntegrityError:
                pass
                
    # Extract mentions
    mentions = set(re.findall(r'@(\w+)', text))
    for username in mentions:
        user = query_db('SELECT id FROM users WHERE username = ?', (username,), one=True)
        if user:
            execute_db('INSERT INTO mentions (post_id, comment_id, user_id) VALUES (?, ?, ?)', (post_id, comment_id, user['id']))
            if post_id:
                create_notification(user['id'], current_user['id'], 'mention', post_id) # Need to pass current_user here, will handle below

@app.route('/api/posts', methods=['GET'])
@token_required
def get_posts(current_user):
    # Fetch posts from public users, followed private users, or self
    posts = query_db('''
        SELECT p.*, u.username, u.profile_picture 
        FROM posts p
        JOIN users u ON p.user_id = u.id
        LEFT JOIN follows f ON f.following_id = u.id AND f.follower_id = ? AND f.status = 'accepted'
        WHERE u.is_private = 0 
           OR u.id = ? 
           OR f.id IS NOT NULL
        ORDER BY p.created_at DESC
        LIMIT 50
    ''', (current_user['id'], current_user['id']))
    result = [format_post(p, current_user['id']) for p in posts]
    return jsonify(result)

@app.route('/api/posts', methods=['POST'])
@token_required
def create_post(current_user):
    # Support multiple files (images/videos)
    files = request.files.getlist('media')
    if not files and 'image' not in request.files:
        return jsonify({'message': 'No media provided'}), 400
        
    caption = request.form.get('caption', '')
    
    # We still keep 'image' column for the first image for backward compatibility
    # but we'll also insert everything into post_media
    first_image = ""
    saved_files = []
    
    # Fallback to single image logic if 'image' is passed instead of 'media'
    if 'image' in request.files and not files:
        files = [request.files['image']]
        
    for idx, file in enumerate(files):
        if file and file.filename != '':
            ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
            # Allow common video formats too
            if ext in ALLOWED_EXTENSIONS or ext in ['mp4', 'webm', 'mov']:
                media_type = 'video' if ext in ['mp4', 'webm', 'mov'] else 'image'
                filename = secure_filename(f"post_{current_user['id']}_{uuid.uuid4().hex}.{ext}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                saved_files.append((filename, media_type, idx))
                if idx == 0:
                    first_image = filename
                    
    if not saved_files:
        return jsonify({'message': 'Invalid file type'}), 400

    post_id = execute_db('INSERT INTO posts (user_id, image, caption) VALUES (?, ?, ?)', (current_user['id'], first_image, caption))
    
    for filename, media_type, sort_order in saved_files:
        execute_db('INSERT INTO post_media (post_id, media_url, media_type, sort_order) VALUES (?, ?, ?, ?)', 
                  (post_id, filename, media_type, sort_order))
                  
    # Handle hashtags and mentions
    # Need inline logic since we don't have current_user inside extract_tags
    if caption:
        hashtags = set(re.findall(r'#(\w+)', caption))
        for tag in hashtags:
            try:
                hashtag_id = execute_db('INSERT INTO hashtags (name) VALUES (?)', (tag.lower(),))
            except sqlite3.IntegrityError:
                hashtag_record = query_db('SELECT id FROM hashtags WHERE name = ?', (tag.lower(),), one=True)
                if hashtag_record: hashtag_id = hashtag_record['id']
                else: continue
            try: execute_db('INSERT INTO post_hashtags (post_id, hashtag_id) VALUES (?, ?)', (post_id, hashtag_id))
            except sqlite3.IntegrityError: pass
            
        mentions = set(re.findall(r'@(\w+)', caption))
        for username in mentions:
            user = query_db('SELECT id FROM users WHERE username = ?', (username,), one=True)
            if user:
                execute_db('INSERT INTO mentions (post_id, user_id) VALUES (?, ?)', (post_id, user['id']))
                create_notification(user['id'], current_user['id'], 'mention', post_id)
                
    post = query_db('''
        SELECT p.*, u.username, u.profile_picture 
        FROM posts p JOIN users u ON p.user_id = u.id WHERE p.id = ?
    ''', (post_id,), one=True)
    return jsonify(format_post(post, current_user['id'])), 201

@app.route('/api/posts/<int:post_id>', methods=['GET'])
@token_required
def get_post(current_user, post_id):
    post = query_db('''
        SELECT p.*, u.username, u.profile_picture 
        FROM posts p JOIN users u ON p.user_id = u.id WHERE p.id = ?
    ''', (post_id,), one=True)
    if not post:
        return jsonify({'message': 'Post not found'}), 404
    return jsonify(format_post(post, current_user['id']))

@app.route('/api/posts/<int:post_id>', methods=['DELETE'])
@token_required
def delete_post(current_user, post_id):
    post = query_db('SELECT user_id, image FROM posts WHERE id = ?', (post_id,), one=True)
    if not post:
        return jsonify({'message': 'Post not found'}), 404
    if post['user_id'] != current_user['id']:
        return jsonify({'message': 'Unauthorized'}), 403
        
    execute_db('DELETE FROM posts WHERE id = ?', (post_id,))
    execute_db('DELETE FROM likes WHERE post_id = ?', (post_id,))
    execute_db('DELETE FROM comments WHERE post_id = ?', (post_id,))
    execute_db('DELETE FROM saved_posts WHERE post_id = ?', (post_id,))
    
    # Try to delete file
    try:
        os.remove(os.path.join(app.config['UPLOAD_FOLDER'], post['image']))
    except:
        pass
        
    return jsonify({'message': 'Post deleted'})

# --- Interactions ---

def create_notification(recipient_id, sender_id, notif_type, post_id=None):
    if recipient_id != sender_id:
        execute_db('INSERT INTO notifications (recipient_id, sender_id, type, post_id) VALUES (?, ?, ?, ?)',
                   (recipient_id, sender_id, notif_type, post_id))

@app.route('/api/posts/<int:post_id>/like', methods=['POST'])
@token_required
def like_post(current_user, post_id):
    post = query_db('SELECT user_id FROM posts WHERE id = ?', (post_id,), one=True)
    if not post:
        return jsonify({'message': 'Post not found'}), 404
        
    try:
        execute_db('INSERT INTO likes (post_id, user_id) VALUES (?, ?)', (post_id, current_user['id']))
        create_notification(post['user_id'], current_user['id'], 'like', post_id)
        return jsonify({'message': 'Liked'})
    except sqlite3.IntegrityError:
        return jsonify({'message': 'Already liked'}), 400

@app.route('/api/posts/<int:post_id>/like', methods=['DELETE'])
@token_required
def unlike_post(current_user, post_id):
    execute_db('DELETE FROM likes WHERE post_id = ? AND user_id = ?', (post_id, current_user['id']))
    return jsonify({'message': 'Unliked'})

@app.route('/api/posts/<int:post_id>/comments', methods=['GET'])
@token_required
def get_comments(current_user, post_id):
    comments = query_db('''
        SELECT c.*, u.username, u.profile_picture 
        FROM comments c JOIN users u ON c.user_id = u.id 
        WHERE c.post_id = ? ORDER BY c.created_at ASC
    ''', (post_id,))
    
    result = []
    for c in comments:
        cdict = dict(c)
        cdict['likes_count'] = query_db('SELECT COUNT(*) as count FROM comment_likes WHERE comment_id = ?', (c['id'],), one=True)['count']
        if current_user:
            cdict['is_liked'] = query_db('SELECT id FROM comment_likes WHERE comment_id = ? AND user_id = ?', (c['id'], current_user['id']), one=True) is not None
        else:
            cdict['is_liked'] = False
        result.append(cdict)
        
    return jsonify(result)

@app.route('/api/posts/<int:post_id>/comments', methods=['POST'])
@token_required
def add_comment(current_user, post_id):
    data = request.json
    if not data or not data.get('text'):
        return jsonify({'message': 'Text is required'}), 400
        
    post = query_db('SELECT user_id FROM posts WHERE id = ?', (post_id,), one=True)
    if not post:
        return jsonify({'message': 'Post not found'}), 404
        
    parent_id = data.get('parent_id')
        
    comment_id = execute_db('INSERT INTO comments (post_id, user_id, text, parent_id) VALUES (?, ?, ?, ?)',
                            (post_id, current_user['id'], data['text'], parent_id))
    
    # Handle tags and mentions in comment
    # Extract tags inline or call function. We have extract_tags_and_mentions but it lacks current_user reference.
    # Let's do mentions here.
    mentions = set(re.findall(r'@(\w+)', data['text']))
    for username in mentions:
        user = query_db('SELECT id FROM users WHERE username = ?', (username,), one=True)
        if user:
            execute_db('INSERT INTO mentions (comment_id, user_id) VALUES (?, ?)', (comment_id, user['id']))
            create_notification(user['id'], current_user['id'], 'mention', post_id)
            
    if parent_id:
        parent_comment = query_db('SELECT user_id FROM comments WHERE id = ?', (parent_id,), one=True)
        if parent_comment and parent_comment['user_id'] != current_user['id']:
            create_notification(parent_comment['user_id'], current_user['id'], 'comment', post_id)
    elif post['user_id'] != current_user['id']:
        create_notification(post['user_id'], current_user['id'], 'comment', post_id)
    
    new_comment = query_db('''
        SELECT c.*, u.username, u.profile_picture 
        FROM comments c JOIN users u ON c.user_id = u.id 
        WHERE c.id = ?
    ''', (comment_id,), one=True)
    
    cdict = dict(new_comment)
    cdict['likes_count'] = 0
    cdict['is_liked'] = False
    
    return jsonify(cdict), 201

@app.route('/api/comments/<int:comment_id>/like', methods=['POST'])
@token_required
def like_comment(current_user, comment_id):
    comment = query_db('SELECT user_id, post_id FROM comments WHERE id = ?', (comment_id,), one=True)
    if not comment:
        return jsonify({'message': 'Comment not found'}), 404
        
    try:
        execute_db('INSERT INTO comment_likes (comment_id, user_id) VALUES (?, ?)', (comment_id, current_user['id']))
        create_notification(comment['user_id'], current_user['id'], 'like', comment['post_id'])
        return jsonify({'message': 'Liked'})
    except sqlite3.IntegrityError:
        return jsonify({'message': 'Already liked'}), 400

@app.route('/api/comments/<int:comment_id>/like', methods=['DELETE'])
@token_required
def unlike_comment(current_user, comment_id):
    execute_db('DELETE FROM comment_likes WHERE comment_id = ? AND user_id = ?', (comment_id, current_user['id']))
    return jsonify({'message': 'Unliked'})

@app.route('/api/comments/<int:comment_id>', methods=['DELETE'])
@token_required
def delete_comment(current_user, comment_id):
    comment = query_db('SELECT user_id FROM comments WHERE id = ?', (comment_id,), one=True)
    if not comment:
        return jsonify({'message': 'Comment not found'}), 404
    if comment['user_id'] != current_user['id']:
        return jsonify({'message': 'Unauthorized'}), 403
        
    execute_db('DELETE FROM comments WHERE id = ?', (comment_id,))
    return jsonify({'message': 'Comment deleted'})

# --- Follow APIs ---

@app.route('/api/users/<int:user_id>/follow', methods=['POST'])
@token_required
def follow_user(current_user, user_id):
    if current_user['id'] == user_id:
        return jsonify({'message': 'Cannot follow yourself'}), 400
        
    user = query_db('SELECT id, is_private FROM users WHERE id = ?', (user_id,), one=True)
    if not user:
        return jsonify({'message': 'User not found'}), 404
        
    status = 'pending' if user['is_private'] else 'accepted'
        
    try:
        execute_db('INSERT INTO follows (follower_id, following_id, status) VALUES (?, ?, ?)', (current_user['id'], user_id, status))
        if status == 'accepted':
            create_notification(user_id, current_user['id'], 'follow')
        else:
            create_notification(user_id, current_user['id'], 'follow_request')
        return jsonify({'message': f'Follow status: {status}', 'status': status})
    except sqlite3.IntegrityError:
        return jsonify({'message': 'Already following or requested'}), 400

@app.route('/api/users/<int:user_id>/follow', methods=['DELETE'])
@token_required
def unfollow_user(current_user, user_id):
    execute_db('DELETE FROM follows WHERE follower_id = ? AND following_id = ?', (current_user['id'], user_id))
    return jsonify({'message': 'Unfollowed/Request Cancelled'})

@app.route('/api/users/follow_requests', methods=['GET'])
@token_required
def get_follow_requests(current_user):
    requests = query_db('''
        SELECT u.id, u.username, u.full_name, u.profile_picture 
        FROM users u 
        JOIN follows f ON f.follower_id = u.id 
        WHERE f.following_id = ? AND f.status = 'pending'
    ''', (current_user['id'],))
    return jsonify([dict(r) for r in requests])

@app.route('/api/users/<int:user_id>/follow/accept', methods=['POST'])
@token_required
def accept_follow_request(current_user, user_id):
    execute_db("UPDATE follows SET status = 'accepted' WHERE follower_id = ? AND following_id = ?", (user_id, current_user['id']))
    create_notification(user_id, current_user['id'], 'follow_accepted')
    return jsonify({'message': 'Follow request accepted'})

@app.route('/api/users/<int:user_id>/follow/reject', methods=['POST'])
@token_required
def reject_follow_request(current_user, user_id):
    execute_db("DELETE FROM follows WHERE follower_id = ? AND following_id = ? AND status = 'pending'", (user_id, current_user['id']))
    return jsonify({'message': 'Follow request rejected'})

# --- Profile & Users APIs ---

@app.route('/api/users/<username>', methods=['GET'])
@token_required
def get_user_profile(current_user, username):
    user = query_db('SELECT id, username, full_name, bio, profile_picture, website, location, birthday, is_verified, is_private FROM users WHERE username = ?', (username,), one=True)
    if not user:
        return jsonify({'message': 'User not found'}), 404
        
    user_dict = dict(user)
    
    # Followers and Following count (only accepted)
    user_dict['followers_count'] = query_db("SELECT COUNT(*) as count FROM follows WHERE following_id = ? AND status = 'accepted'", (user['id'],), one=True)['count']
    user_dict['following_count'] = query_db("SELECT COUNT(*) as count FROM follows WHERE follower_id = ? AND status = 'accepted'", (user['id'],), one=True)['count']
    user_dict['posts_count'] = query_db('SELECT COUNT(*) as count FROM posts WHERE user_id = ?', (user['id'],), one=True)['count']
    
    is_following = False
    follow_status = None
    if current_user['id'] != user['id']:
        follow_record = query_db('SELECT status FROM follows WHERE follower_id = ? AND following_id = ?', (current_user['id'], user['id']), one=True)
        if follow_record:
            follow_status = follow_record['status']
            is_following = (follow_status == 'accepted')
    
    user_dict['is_following'] = is_following
    user_dict['follow_status'] = follow_status
        
    # Privacy check
    if user['is_private'] and current_user['id'] != user['id'] and not is_following:
        user_dict['is_private_hidden'] = True
        user_dict['posts'] = []
    else:
        user_dict['is_private_hidden'] = False
        # Get user's posts
        posts = query_db('SELECT * FROM posts WHERE user_id = ? ORDER BY created_at DESC', (user['id'],))
        user_dict['posts'] = [format_post(p, current_user['id']) for p in posts]
    
    return jsonify(user_dict)

@app.route('/api/users/<username>/followers', methods=['GET'])
@token_required
def get_user_followers(current_user, username):
    user = query_db('SELECT id FROM users WHERE username = ?', (username,), one=True)
    if not user:
        return jsonify({'message': 'User not found'}), 404
        
    followers = query_db('''
        SELECT u.id, u.username, u.full_name, u.profile_picture 
        FROM users u 
        JOIN follows f ON f.follower_id = u.id 
        WHERE f.following_id = ? AND f.status = 'accepted'
    ''', (user['id'],))
    
    return jsonify([dict(f) for f in followers])

@app.route('/api/users/<username>/following', methods=['GET'])
@token_required
def get_user_following(current_user, username):
    user = query_db('SELECT id FROM users WHERE username = ?', (username,), one=True)
    if not user:
        return jsonify({'message': 'User not found'}), 404
        
    following = query_db('''
        SELECT u.id, u.username, u.full_name, u.profile_picture 
        FROM users u 
        JOIN follows f ON f.following_id = u.id 
        WHERE f.follower_id = ? AND f.status = 'accepted'
    ''', (user['id'],))
    
    return jsonify([dict(f) for f in following])

@app.route('/api/profile', methods=['PUT'])
@token_required
def update_profile(current_user):
    full_name = request.form.get('full_name')
    bio = request.form.get('bio')
    website = request.form.get('website')
    location = request.form.get('location')
    birthday = request.form.get('birthday')
    is_private = request.form.get('is_private')
    
    update_fields = []
    params = []
    
    if full_name is not None:
        update_fields.append('full_name = ?')
        params.append(full_name)
    if bio is not None:
        update_fields.append('bio = ?')
        params.append(bio)
    if website is not None:
        update_fields.append('website = ?')
        params.append(website)
    if location is not None:
        update_fields.append('location = ?')
        params.append(location)
    if birthday is not None:
        update_fields.append('birthday = ?')
        params.append(birthday)
    if is_private is not None:
        update_fields.append('is_private = ?')
        # Checkbox often sends 'on' or 'true'
        params.append(1 if str(is_private).lower() in ['true', 'on', '1'] else 0)
        
    if 'profile_picture' in request.files:
        file = request.files['profile_picture']
        if file and file.filename != '':
            ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
            if ext in ALLOWED_EXTENSIONS:
                filename = secure_filename(f"profile_{current_user['id']}_{uuid.uuid4().hex}.{ext}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                update_fields.append('profile_picture = ?')
                params.append(filename)
                
    if update_fields:
        query = f"UPDATE users SET {', '.join(update_fields)} WHERE id = ?"
        params.append(current_user['id'])
        execute_db(query, tuple(params))
        
    updated_user = query_db('SELECT id, username, email, full_name, bio, profile_picture, website, location, birthday, is_verified, is_private FROM users WHERE id = ?', (current_user['id'],), one=True)
    return jsonify(dict(updated_user))

# --- Search API ---

@app.route('/api/search', methods=['GET'])
@token_required
def search(current_user):
    q = request.args.get('q', '').lower()
    if not q:
        return jsonify([])
        
    users = query_db('''
        SELECT id, username, full_name, profile_picture 
        FROM users 
        WHERE LOWER(username) LIKE ? OR LOWER(full_name) LIKE ?
        LIMIT 20
    ''', (f'%{q}%', f'%{q}%'))
    
    # Check follow status for each
    results = []
    for u in users:
        u_dict = dict(u)
        if current_user['id'] != u['id']:
            u_dict['is_following'] = query_db('SELECT id FROM follows WHERE follower_id = ? AND following_id = ?', (current_user['id'], u['id']), one=True) is not None
        results.append(u_dict)
        
    return jsonify(results)

# --- Notifications API ---

@app.route('/api/notifications', methods=['GET'])
@token_required
def get_notifications(current_user):
    notifs = query_db('''
        SELECT n.*, u.username as sender_username, u.profile_picture as sender_profile_picture
        FROM notifications n
        JOIN users u ON n.sender_id = u.id
        WHERE n.recipient_id = ?
        ORDER BY n.created_at DESC LIMIT 30
    ''', (current_user['id'],))
    
    return jsonify([dict(n) for n in notifs])

@app.route('/api/notifications/read', methods=['POST'])
@token_required
def mark_notifications_read(current_user):
    execute_db('UPDATE notifications SET is_read = 1 WHERE recipient_id = ?', (current_user['id'],))
    return jsonify({'message': 'Marked as read'})

# --- Saved Posts & Collections API ---

@app.route('/api/collections', methods=['GET'])
@token_required
def get_collections(current_user):
    collections = query_db('SELECT * FROM saved_collections WHERE user_id = ? ORDER BY created_at DESC', (current_user['id'],))
    return jsonify([dict(c) for c in collections])

@app.route('/api/collections', methods=['POST'])
@token_required
def create_collection(current_user):
    name = request.json.get('name')
    if not name:
        return jsonify({'message': 'Name is required'}), 400
    collection_id = execute_db('INSERT INTO saved_collections (user_id, name) VALUES (?, ?)', (current_user['id'], name))
    return jsonify({'id': collection_id, 'name': name}), 201

@app.route('/api/posts/<int:post_id>/save', methods=['POST'])
@token_required
def save_post(current_user, post_id):
    collection_id = request.json.get('collection_id') if request.json else None
    try:
        execute_db('INSERT INTO saved_posts (user_id, post_id, collection_id) VALUES (?, ?, ?)', (current_user['id'], post_id, collection_id))
        return jsonify({'message': 'Saved'})
    except sqlite3.IntegrityError:
        # If already saved, maybe update collection_id
        execute_db('UPDATE saved_posts SET collection_id = ? WHERE user_id = ? AND post_id = ?', (collection_id, current_user['id'], post_id))
        return jsonify({'message': 'Saved collection updated'})

@app.route('/api/posts/<int:post_id>/save', methods=['DELETE'])
@token_required
def unsave_post(current_user, post_id):
    execute_db('DELETE FROM saved_posts WHERE user_id = ? AND post_id = ?', (current_user['id'], post_id))
    return jsonify({'message': 'Unsaved'})

@app.route('/api/saved_posts', methods=['GET'])
@token_required
def get_saved_posts(current_user):
    collection_id = request.args.get('collection_id')
    query = '''
        SELECT p.*, u.username, u.profile_picture 
        FROM posts p
        JOIN saved_posts sp ON p.id = sp.post_id
        JOIN users u ON p.user_id = u.id
        WHERE sp.user_id = ?
    '''
    params = [current_user['id']]
    
    if collection_id:
        query += " AND sp.collection_id = ?"
        params.append(collection_id)
        
    query += " ORDER BY sp.created_at DESC"
    
    posts = query_db(query, tuple(params))
    result = [format_post(p, current_user['id']) for p in posts]
    return jsonify(result)

# --- Messages API ---

@app.route('/api/messages/inbox', methods=['GET'])
@token_required
def get_inbox(current_user):
    query = '''
        SELECT m.*, 
               u.id as other_user_id,
               u.username as other_username,
               u.profile_picture as other_profile_picture,
               u.full_name as other_full_name
        FROM messages m
        JOIN users u ON u.id = CASE WHEN m.sender_id = ? THEN m.receiver_id ELSE m.sender_id END
        WHERE m.id IN (
            SELECT MAX(id)
            FROM messages
            WHERE sender_id = ? OR receiver_id = ?
            GROUP BY CASE WHEN sender_id = ? THEN receiver_id ELSE sender_id END
        )
        ORDER BY m.created_at DESC
    '''
    uid = current_user['id']
    messages = query_db(query, (uid, uid, uid, uid))
    return jsonify([dict(m) for m in messages])

@app.route('/api/messages/<int:user_id>', methods=['GET'])
@token_required
def get_messages(current_user, user_id):
    execute_db('UPDATE messages SET is_read = 1 WHERE sender_id = ? AND receiver_id = ?', (user_id, current_user['id']))
    
    query = '''
        SELECT m.*
        FROM messages m
        WHERE (m.sender_id = ? AND m.receiver_id = ?)
           OR (m.sender_id = ? AND m.receiver_id = ?)
        ORDER BY m.created_at ASC
    '''
    uid = current_user['id']
    messages = query_db(query, (uid, user_id, user_id, uid))
    return jsonify([dict(m) for m in messages])

@app.route('/api/messages/<int:user_id>', methods=['POST'])
@token_required
def send_message(current_user, user_id):
    text = ''
    image = None
    
    if request.is_json:
        text = request.json.get('text', '')
    else:
        text = request.form.get('text', '')
        if 'image' in request.files:
            file = request.files['image']
            if file.filename:
                ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
                name = f"msg_{uuid.uuid4().hex}.{ext}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], name)
                file.save(filepath)
                image = name
                
    if not text and not image:
        return jsonify({'message': 'Text or image is required'}), 400
        
    msg_id = execute_db('INSERT INTO messages (sender_id, receiver_id, text, image) VALUES (?, ?, ?, ?)', 
                        (current_user['id'], user_id, text, image))
                        
    msg = query_db('SELECT * FROM messages WHERE id = ?', (msg_id,), one=True)
    return jsonify(dict(msg)), 201

@app.route('/api/messages/theme/<int:user_id>', methods=['GET'])
@token_required
def get_chat_theme(current_user, user_id):
    u1, u2 = sorted([current_user['id'], user_id])
    theme = query_db('SELECT theme FROM chat_themes WHERE user1_id = ? AND user2_id = ?', (u1, u2), one=True)
    return jsonify({'theme': theme['theme'] if theme else 'vibra'})

@app.route('/api/messages/theme/<int:user_id>', methods=['POST'])
@token_required
def set_chat_theme(current_user, user_id):
    theme_name = request.json.get('theme', 'vibra')
    u1, u2 = sorted([current_user['id'], user_id])
    
    execute_db('''
        INSERT INTO chat_themes (user1_id, user2_id, theme) 
        VALUES (?, ?, ?) 
        ON CONFLICT(user1_id, user2_id) DO UPDATE SET theme = ?
    ''', (u1, u2, theme_name, theme_name))
    
    return jsonify({'theme': theme_name})

def run_migrations():
    with app.app_context():
        db = get_db()
        cur = db.cursor()
        
        # Safely add columns to users
        try: cur.execute("ALTER TABLE users ADD COLUMN website TEXT")
        except sqlite3.OperationalError: pass
        try: cur.execute("ALTER TABLE users ADD COLUMN location TEXT")
        except sqlite3.OperationalError: pass
        try: cur.execute("ALTER TABLE users ADD COLUMN birthday DATE")
        except sqlite3.OperationalError: pass
        try: cur.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER DEFAULT 0")
        except sqlite3.OperationalError: pass
        try: cur.execute("ALTER TABLE users ADD COLUMN is_private INTEGER DEFAULT 0")
        except sqlite3.OperationalError: pass
        try: cur.execute("ALTER TABLE users ADD COLUMN profile_visibility TEXT DEFAULT 'public'")
        except sqlite3.OperationalError: pass
        
        # Safely add columns to comments
        try: cur.execute("ALTER TABLE comments ADD COLUMN parent_id INTEGER")
        except sqlite3.OperationalError: pass

        # Safely add columns to follows
        try: cur.execute("ALTER TABLE follows ADD COLUMN status TEXT DEFAULT 'accepted'")
        except sqlite3.OperationalError: pass

        # Safely add columns to saved_posts
        try: cur.execute("ALTER TABLE saved_posts ADD COLUMN collection_id INTEGER")
        except sqlite3.OperationalError: pass
        
        # Safely add columns to messages
        try: cur.execute("ALTER TABLE messages ADD COLUMN image TEXT")
        except sqlite3.OperationalError: pass

        # Create new tables
        cur.execute('''
            CREATE TABLE IF NOT EXISTS chat_themes (
                user1_id INTEGER NOT NULL,
                user2_id INTEGER NOT NULL,
                theme TEXT NOT NULL DEFAULT 'vibra',
                PRIMARY KEY (user1_id, user2_id),
                FOREIGN KEY (user1_id) REFERENCES users (id),
                FOREIGN KEY (user2_id) REFERENCES users (id)
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS post_media (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                media_url TEXT NOT NULL,
                media_type TEXT NOT NULL,
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (post_id) REFERENCES posts (id)
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS comment_likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                comment_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (comment_id) REFERENCES comments (id),
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(comment_id, user_id)
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS saved_collections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS hashtags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS post_hashtags (
                post_id INTEGER NOT NULL,
                hashtag_id INTEGER NOT NULL,
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (hashtag_id) REFERENCES hashtags (id),
                PRIMARY KEY (post_id, hashtag_id)
            )
        ''')

        cur.execute('''
            CREATE TABLE IF NOT EXISTS mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER,
                comment_id INTEGER,
                user_id INTEGER NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (post_id) REFERENCES posts (id),
                FOREIGN KEY (comment_id) REFERENCES comments (id),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        db.commit()

# Run migrations immediately when imported/run
run_migrations()

if __name__ == '__main__':
    app.run(debug=True, port=5000)
