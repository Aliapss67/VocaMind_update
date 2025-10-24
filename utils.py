from flask import session, g, redirect, url_for, flash, request
from functools import wraps 
# 🛑 يتم استيراد load_user من data_access لأنه يعتمد على db و User
from data_access import load_user 

# 🚨 متغيرات عامة لحفظ التبعيات (db و User model)
# سيتم تعيينها بواسطة دالة init_app_utils التي سيتم استدعاؤها في app.py
DB_INSTANCE = None
USER_MODEL = None

def init_app_utils(db_instance, user_model):
    """تهيئة وحدة الأدوات المساعدة بالتبعيات اللازمة (db و User)."""
    global DB_INSTANCE, USER_MODEL
    DB_INSTANCE = db_instance
    USER_MODEL = user_model

# 🚨 وظيفة مساعدة محاكاة لكائن current_user (تم نقلها من app.py)
def get_current_user():
    """جلب كائن المستخدم الحالي من الجلسة."""
    user_id = session.get('user_id')
    # استخدام المتغيرات المعرفة عالمياً هنا
    return load_user(user_id, DB_INSTANCE, USER_MODEL) 

# 🚨 وظيفة مساعدة لـ @login_required (تم نقلها من app.py)
def login_required(f):
    """ديكوراتور لفرض تسجيل الدخول على المسارات."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # استخدام get_current_user المستورد من utils
        if not get_current_user() or not get_current_user().is_authenticated:
            flash('الرجاء تسجيل الدخول للوصول إلى هذه الصفحة.', 'info')
            # الإشارة إلى مسار تسجيل الدخول في auth.py
            return redirect(url_for('auth.login', next=request.url)) 
        return f(*args, **kwargs)
    return decorated_function