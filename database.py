# ==========================================
# 👑 ملف قواعد البيانات (database.py) - النسخة الأسطورية v13.0
# تم الإضافة: دمج نظام الأزرار الديناميكية (اللامحدودة) ونظام القنوات
# تم الإزالة: قسم المرشحات والمراجعة كلياً
# ==========================================
import aiosqlite
import json

async def init_databases():
    # ==========================================
    # 🏛️ 1. قاعدة بيانات المستخدمين والكادر (users.db)
    # ==========================================
    async with aiosqlite.connect('users.db') as db:
        # 👤 جدول المستخدمين الشامل
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,         
                full_name TEXT,          
                username TEXT,           
                age INTEGER,             
                is_registered INTEGER DEFAULT 0, 
                total_points INTEGER DEFAULT 0,  
                join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # ⚡ تحديث ذكي لجدول المستخدمين 
        new_user_columns = [
            ("dob", "TEXT"),                                
            ("dream_college", "TEXT"),                      
            ("tough_mode", "INTEGER DEFAULT 0"),            
            ("show_in_leaderboard", "INTEGER DEFAULT 1"),   
            ("daily_alerts", "INTEGER DEFAULT 1"),          
            ("current_streak", "INTEGER DEFAULT 0"),        
            ("longest_streak", "INTEGER DEFAULT 0"),        
            ("last_active_date", "DATE"),                   
            ("study_buddy_id", "INTEGER")                   
        ]
        for col_name, col_type in new_user_columns:
            try:
                await db.execute(f'ALTER TABLE users ADD COLUMN {col_name} {col_type}')
            except:
                pass 

        # 📢 جدول قنوات الاشتراك الإجباري الديناميكي (تمت إضافته من البوت القديم)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS channels (
                channel_id TEXT PRIMARY KEY,
                url TEXT
            )
        ''')

        # 👥 المجموعات الدراسية
        await db.execute('''
            CREATE TABLE IF NOT EXISTS study_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_code TEXT UNIQUE, 
                name TEXT,              
                creator_id INTEGER,     
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 🔗 أعضاء المجموعات
        await db.execute('''
            CREATE TABLE IF NOT EXISTS group_members (
                group_id INTEGER,
                user_id INTEGER,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (group_id, user_id)
            )
        ''')

        # 👨‍🏫 الكادر والإدارة
        await db.execute('''
            CREATE TABLE IF NOT EXISTS staff (
                user_id INTEGER PRIMARY KEY,
                role TEXT, 
                added_by INTEGER,
                add_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 📝 سجل إجابات التحدي اليومي
        await db.execute('''
            CREATE TABLE IF NOT EXISTS daily_answers_log (
                user_id INTEGER,
                q_id INTEGER,
                is_correct INTEGER,
                PRIMARY KEY (user_id, q_id)
            )
        ''')

        # 📋 قائمة المهام
        await db.execute('''
            CREATE TABLE IF NOT EXISTS student_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                task_text TEXT,
                is_completed INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        try:
            await db.execute('ALTER TABLE student_tasks ADD COLUMN completed_at TIMESTAMP')
        except: pass

        # ⏱️ المؤقت الدراسي
        await db.execute('''
            CREATE TABLE IF NOT EXISTS study_timers (
                user_id INTEGER PRIMARY KEY,
                study_minutes INTEGER,
                rest_minutes INTEGER,
                current_mode TEXT DEFAULT 'stopped',
                end_time TIMESTAMP
            )
        ''')

        # 📊 سجل الدراسة
        await db.execute('''
            CREATE TABLE IF NOT EXISTS study_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                minutes_studied INTEGER,
                session_date DATE DEFAULT CURRENT_DATE
            )
        ''')

        # ✉️ كبسولة الزمن
        await db.execute('''
            CREATE TABLE IF NOT EXISTS time_capsules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                message_text TEXT,
                open_date DATE,
                is_opened INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 🏆 الإنجازات والأوسمة
        await db.execute('''
            CREATE TABLE IF NOT EXISTS user_achievements (
                user_id INTEGER,
                achievement_id TEXT, 
                unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, achievement_id)
            )
        ''')

        # 🎙️ محتوى الأدمن الديناميكي
        await db.execute('''
            CREATE TABLE IF NOT EXISTS admin_dynamic_content (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content_type TEXT, 
                content_data TEXT, 
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # ℹ️ جدول (عن البوت) الديناميكي
        await db.execute('''
            CREATE TABLE IF NOT EXISTS about_bot_buttons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                btn_title TEXT,    
                btn_content TEXT,  
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # הפهارس لتسريع البحث
        await db.execute('CREATE INDEX IF NOT EXISTS idx_users_registered ON users(is_registered)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_daily_answers_user ON daily_answers_log(user_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_student_tasks_user ON student_tasks(user_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_study_history_user ON study_history(user_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_admin_content_type ON admin_dynamic_content(content_type)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_study_groups_code ON study_groups(group_code)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_group_members_group ON group_members(group_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_group_members_user ON group_members(user_id)')

        await db.commit()

    # ==========================================
    # 📚 2. قاعدة بيانات الامتحانات والمحتوى الديناميكي (exams.db)
    # ==========================================
    async with aiosqlite.connect('exams.db') as db:
        # 🗑️ مسح النظام القديم للملفات (لضمان النظافة بناءً على طلبك)
        await db.execute('DROP TABLE IF EXISTS files')

        # الشجرة التعليمية (الامتحانات فقط)
        await db.execute('CREATE TABLE IF NOT EXISTS subjects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT)')
        await db.execute('CREATE TABLE IF NOT EXISTS chapters (id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER, name TEXT)')
        await db.execute('CREATE TABLE IF NOT EXISTS topics (id INTEGER PRIMARY KEY AUTOINCREMENT, chapter_id INTEGER, name TEXT)')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER, 
                chapter_id INTEGER, 
                topic_id INTEGER,   
                name TEXT           
            )
        ''')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER, 
                question_text TEXT,
                correct_answer TEXT,
                wrong1 TEXT,
                wrong2 TEXT,
                wrong3 TEXT
            )
        ''')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS scores_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                exam_type TEXT, 
                target_id INTEGER, 
                score INTEGER,
                total_questions INTEGER,
                attempt_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        await db.execute('''
            CREATE TABLE IF NOT EXISTS daily_challenge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                q_text TEXT,
                correct TEXT,
                w1 TEXT, 
                w2 TEXT, 
                w3 TEXT,
                points INTEGER DEFAULT 5, 
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # ==========================================
        # 🔥 إضافة نظام الأزرار الديناميكية والمحتوى
        # ==========================================
        await db.execute('''
            CREATE TABLE IF NOT EXISTS buttons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id INTEGER DEFAULT 0, 
                name TEXT,
                color TEXT, 
                action_type TEXT, 
                row_idx INTEGER, 
                col_idx INTEGER  
            )
        ''')

        await db.execute('''
            CREATE TABLE IF NOT EXISTS contents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                button_id INTEGER,
                msg_type TEXT, 
                file_id TEXT, 
                text_data TEXT, 
                seq_order INTEGER
            )
        ''')

        # الفهارس للامتحانات والأزرار
        await db.execute('CREATE INDEX IF NOT EXISTS idx_scores_user ON scores_history(user_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_questions_quiz ON questions(quiz_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_quizzes_subject ON quizzes(subject_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_chapters_subject ON chapters(subject_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_topics_chapter ON topics(chapter_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_buttons_parent ON buttons(parent_id)')
        await db.execute('CREATE INDEX IF NOT EXISTS idx_contents_button ON contents(button_id)')

        await db.commit()
    print("✅ تم تحديث وترميم قواعد البيانات بنجاح وبناء هيكل الأزرار الديناميكية والقنوات (v13.0)!")


# ==========================================
# 🛡️ وظائف التحقق من الصلاحيات والإدارة
# ==========================================
async def is_owner(user_id, founder_id):
    if user_id == founder_id:
        return True
    async with aiosqlite.connect('users.db') as db:
        async with db.execute('SELECT role FROM staff WHERE user_id = ? AND role = "owner"', (user_id,)) as cursor:
            res = await cursor.fetchone()
            return res is not None

async def is_admin(user_id, founder_id):
    if user_id == founder_id:
        return True
    async with aiosqlite.connect('users.db') as db:
        async with db.execute('SELECT role FROM staff WHERE user_id = ?', (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row and row[0] in ['admin', 'owner']:
                return True
    return False

# ==========================================
# 📢 دوال الاشتراك الإجباري (القنوات)
# ==========================================
async def get_channels():
    async with aiosqlite.connect('users.db') as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM channels') as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

async def add_channel(channel_id, url):
    async with aiosqlite.connect('users.db') as db:
        await db.execute("INSERT OR REPLACE INTO channels (channel_id, url) VALUES (?, ?)", (channel_id, url))
        await db.commit()

async def remove_channel(channel_id):
    async with aiosqlite.connect('users.db') as db:
        await db.execute("DELETE FROM channels WHERE channel_id = ?", (channel_id,))
        await db.commit()

# ==========================================
# 🔘 دوال الأزرار الديناميكية (Async)
# ==========================================
async def add_button(parent_id, name, color, action_type, row_idx, col_idx):
    async with aiosqlite.connect('exams.db') as db:
        cursor = await db.execute('''
            INSERT INTO buttons (parent_id, name, color, action_type, row_idx, col_idx)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (parent_id, name, color, action_type, row_idx, col_idx))
        btn_id = cursor.lastrowid
        await db.commit()
        return btn_id

async def get_buttons(parent_id=0):
    async with aiosqlite.connect('exams.db') as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM buttons WHERE parent_id = ? ORDER BY row_idx ASC, col_idx ASC', (parent_id,)) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

async def get_button_by_id(btn_id):
    async with aiosqlite.connect('exams.db') as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM buttons WHERE id = ?', (btn_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

async def _delete_recursive(db, btn_id):
    """حذف شجري (يحذف الزر وكل الأزرار اللي بداخله بشكل آلي)"""
    async with db.execute("SELECT id FROM buttons WHERE parent_id = ?", (btn_id,)) as cursor:
        children = await cursor.fetchall()
    for child in children:
        await _delete_recursive(db, child[0])
        
    await db.execute("DELETE FROM buttons WHERE id = ?", (btn_id,))
    await db.execute("DELETE FROM contents WHERE button_id = ?", (btn_id,))

async def delete_button(btn_id):
    async with aiosqlite.connect('exams.db') as db:
        await _delete_recursive(db, btn_id)
        await db.commit()

# ==========================================
# 📂 دوال المحتوى المرتبط بالأزرار
# ==========================================
async def add_content(button_id, msg_type, file_id, text_data, seq_order):
    async with aiosqlite.connect('exams.db') as db:
        await db.execute('''
            INSERT INTO contents (button_id, msg_type, file_id, text_data, seq_order)
            VALUES (?, ?, ?, ?, ?)
        ''', (button_id, msg_type, file_id, text_data, seq_order))
        await db.commit()

async def get_button_contents(button_id):
    async with aiosqlite.connect('exams.db') as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM contents WHERE button_id = ? ORDER BY seq_order ASC', (button_id,)) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

async def clear_button_contents(button_id):
    async with aiosqlite.connect('exams.db') as db:
        await db.execute("DELETE FROM contents WHERE button_id = ?", (button_id,))
        await db.commit()

# ==========================================
# 📤 دوال السحب والرفع الاحتياطي
# ==========================================
async def export_db_to_json():
    async with aiosqlite.connect('exams.db') as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM buttons") as c:
            buttons = [dict(b) for b in await c.fetchall()]
        async with db.execute("SELECT * FROM contents") as c:
            contents = [dict(c) for c in await c.fetchall()]
            
    data = {'buttons': buttons, 'contents': contents}
    return json.dumps(data, ensure_ascii=False, indent=2)

async def import_db_from_json(json_data):
    data = json.loads(json_data)
    async with aiosqlite.connect('exams.db') as db:
        await db.execute("DELETE FROM buttons") 
        await db.execute("DELETE FROM contents")
        
        for b in data.get('buttons', []):
            await db.execute('''
                INSERT INTO buttons (id, parent_id, name, color, action_type, row_idx, col_idx)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (b['id'], b['parent_id'], b['name'], b['color'], b['action_type'], b['row_idx'], b['col_idx']))
            
        for c in data.get('contents', []):
            await db.execute('''
                INSERT INTO contents (id, button_id, msg_type, file_id, text_data, seq_order)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (c['id'], c['button_id'], c['msg_type'], c['file_id'], c['text_data'], c['seq_order']))
            
        await db.commit()