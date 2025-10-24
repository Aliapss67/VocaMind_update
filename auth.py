from flask import Blueprint, render_template, redirect, url_for, flash, request, session, g
from utils import login_required # يتم استيراد الديكوراتور من ملف utils
from sqlalchemy import or_ # 🆕 استيراد or_

db = None
User = None

# إنشاء Blueprint
auth_bp = Blueprint('auth', __name__, template_folder='templates')

# وظيفة التهيئة لاستقبال الكائنات من app.py
def init_bp(db_instance, User_model):
    global db, User
    db = db_instance
    User = User_model

# ----------------------------------------------------
# مسارات المصادقة (Authentication Routes)
# ----------------------------------------------------

@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    """مسار تسجيل مستخدم جديد."""
    if g.current_user and g.current_user.is_authenticated:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        password_confirm = request.form.get('password_confirm') # حقل التأكيد
        email = request.form.get('email') # حقل البريد الإلكتروني

        # 1. التحقق من الحقول الإلزامية
        if not username or not password or not password_confirm or not email: # 🚨 تم إضافة التحقق من الإيميل
            flash('الرجاء تعبئة جميع الحقول الإلزامية (اسم المستخدم والبريد الإلكتروني وكلمة السر وتأكيدها).', 'danger')
            return render_template('login.html') 

        # 2. التحقق من تطابق كلمات السر
        if password != password_confirm:
            flash('كلمتا السر المدخلتان غير متطابقتين.', 'danger')
            return render_template('login.html') 

        # 3. التحقق من وجود المستخدم أو البريد الإلكتروني
        if db is None or User is None:
            # إذا لم يتم تهيئة التبعيات (يجب أن لا يحدث هذا)
            print("ERROR: Database or User Model not initialized in auth Blueprint.")
            flash('خطأ في تهيئة النظام. يرجى إبلاغ الدعم.', 'danger')
            return render_template('login.html')
            
        # 🆕 منطق التحقق من التكرار باستخدام SQLAlchemy
        # نبحث عن مستخدم بنفس اسم المستخدم أو بنفس البريد الإلكتروني
        duplicate_user = User.query.filter(
            or_(
                User.username == username,
                User.email == email
            )
        ).first()

        if duplicate_user:
            if duplicate_user.username == username:
                flash('اسم المستخدم موجود بالفعل. الرجاء اختيار اسم آخر.', 'danger')
            elif duplicate_user.email == email:
                flash('البريد الإلكتروني مسجل بالفعل. الرجاء استخدام بريد إلكتروني آخر.', 'danger')
            return render_template('login.html') 
            
        try:
            # 4. إنشاء المستخدم وحفظه
            new_user = User(username=username, email=email)
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.commit()
            
            flash('تم تسجيل حسابك بنجاح! الرجاء تسجيل الدخول.', 'success')
            return redirect(url_for('auth.login'))
            
        except Exception as e:
            db.session.rollback()
            # 🚨 تحسين: طباعة نوع الخطأ والرسالة لسهولة التشخيص
            print("-" * 50)
            print(f"FATAL DATABASE ERROR DURING SIGNUP: {e.__class__.__name__}: {e}") 
            print("-" * 50)
            
            # رسالة خطأ عامة في حالة فشل غير متوقع بعد التحقق الأولي
            flash('حدث خطأ أثناء التسجيل. حاول مجدداً. (تحقق من رسالة الخطأ في الخادم).', 'danger')
            return render_template('login.html') 

    return render_template('login.html') 


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """مسار تسجيل دخول المستخدم."""
    if g.current_user and g.current_user.is_authenticated:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        next_url = request.args.get('next')

        # تأكيد تهيئة التبعيات قبل الاستخدام
        if db is None or User is None:
            print("ERROR: Database or User Model not initialized in auth Blueprint.")
            flash('خطأ في تهيئة النظام. يرجى إبلاغ الدعم.', 'danger')
            return render_template('login.html')
            
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            session['user_id'] = user.id
            flash(f'مرحباً بك مجدداً يا {user.username}!', 'success')
            return redirect(next_url or url_for('home'))
        else:
            flash('اسم المستخدم أو كلمة المرور غير صحيحة.', 'danger')

    return render_template('login.html') 


@auth_bp.route('/logout')
@login_required 
def logout():
    """مسار تسجيل الخروج."""
    session.pop('user_id', None)
    flash('تم تسجيل خروجك بنجاح.', 'success')
    return redirect(url_for('home'))
