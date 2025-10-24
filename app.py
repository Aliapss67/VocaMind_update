from flask import Flask, request, jsonify, render_template, redirect, url_for, session, flash, g
from flask_sqlalchemy import SQLAlchemy
import random
import os
from sqlalchemy import or_
import pandas as pd
import json
from datetime import datetime
from google import genai
from google.genai import types
# استيراد دوال محاكاة لـ Flask-Login
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

# استيراد Blueprints والـ Data Access
from auth import auth_bp, init_bp as auth_init_bp
from exercises import exercises_bp, init_bp as exercises_init_bp
from tools import tools_bp, init_bp as tools_init_bp
from manage import manage_bp, init_bp as manage_init_bp
from data_access import load_user, get_words_for_practice, seed_global_database, seed_sentences, seed_reading_passages_global, create_default_user
# استيراد دوال المساعدة من utils
from utils import get_current_user, login_required, init_app_utils

# 🚨 استيراد Blueprint الدروس الجديد
from lessons import lessons_bp, init_bp as lessons_init_bp 


# 🚨 هام جداً: قم بوضع مفتاح Gemini API الصالح والخاص بك هنا بين علامتي التنصيص. 
# لا تترك هذا المتغير فارغاً إذا كنت تريد استخدام أدوات التوليد.
# أدخل مفتاحك السري الفعلي هنا:
GEMINI_API_KEY = "AIzaSyCo8iMFWe6qF5wyGBTXf-UGDQo0bqdb7hk" 


# تهيئة عميل Gemini
gemini_client = None
# 🚨 تم التعديل: إزالة شرط التحقق الصارم واستبدال النص الوهمي بالتحقق من القيمة الفارغة.
if GEMINI_API_KEY:
    try:
        # يتم تمرير العميل إلى Blueprint الأدوات (Tools)
        gemini_client = genai.Client(api_key=GEMINI_API_KEY)
        print("✅ تم تهيئة عميل Gemini بنجاح.")
    except Exception as e:
        # طباعة تحذير في حال فشل التهيئة
        print(f"❌ Warning: Gemini client could not be initialized. The provided API key is likely invalid or expired. Error: {e}")
        gemini_client = None # تأكيد أن العميل غير مُهيأ
else:
    print("Warning: GEMINI_API_KEY is not set. Generator tools will be unavailable.")


# 1. إنشاء تطبيق Flask
app = Flask(__name__,
             static_folder='static',
             static_url_path='/static')

# --- 2. إعدادات قاعدة البيانات والتطبيق ---
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///app_data_public.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# استخدام مفتاح سري افتراضي لتطبيق Flask
app.config['SECRET_KEY'] = 'your_private_session_secret_key_very_complex'

db = SQLAlchemy(app)

app_name = "VocaMind"

# ----------------------------------------------------
# 🟢 إضافة دوال مساعدة لـ Jinja2 Filters
# ----------------------------------------------------

# دالة لتحويل JSON من نص إلى كائن Python
def json_load(value):
    """Jinja filter to parse a JSON string into a Python object."""
    if value:
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            # يمكن أن تعيد قائمة فارغة أو None في حالة الفشل
            return None
    return None

# تسجيل الفلتر في بيئة Jinja
app.jinja_env.filters['from_json'] = json_load # 🟢 تم تسجيل الفلتر هنا

# ----------------------------------------------------
# 3. تعريف النماذج (Models)
# ----------------------------------------------------

# نموذج المستخدم (User Model)
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    # حقل البريد الإلكتروني
    email = db.Column(db.String(120), unique=True, nullable=True)
    password_hash = db.Column(db.String(128), nullable=False)
    dictionaries = db.relationship('UserDictionary', backref='owner', lazy='dynamic')

    # محاكاة لخصائص Flask-Login
    @property
    def is_authenticated(self):
        return self.id is not None

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    # 🛑 تم إصلاح المشكلة هنا: استخدام self.password_hash بدلاً من self.password
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


# نموذج القاموس المخصص للمستخدم
class UserDictionary(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    # 🚨 تم التعديل: تغيير 'upload_date' إلى 'created_at' لحل مشكلة 'created_at' في tools.py
    created_at = db.Column(db.DateTime, default=datetime.utcnow) 
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    words = db.relationship('UserWord', backref='dictionary', lazy='dynamic', cascade="all, delete-orphan")

    __table_args__ = (db.UniqueConstraint('user_id', 'name', name='_user_dictionary_name_uc'),)


# نموذج الكلمات داخل القاموس المخصص
class UserWord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    dictionary_id = db.Column(db.Integer, db.ForeignKey('user_dictionary.id'), nullable=False)
    english_word = db.Column(db.String(80), nullable=False)
    translation = db.Column(db.String(120), nullable=False)

    __table_args__ = (db.UniqueConstraint('dictionary_id', 'english_word', name='_user_word_unique_in_dict'),)


# ----------------------------------------------------
# النماذج العالمية (Global Models)
# ----------------------------------------------------

class GlobalWord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    english_word = db.Column(db.String(80), nullable=False, unique=True)
    translation = db.Column(db.String(120), nullable=False)
    level = db.Column(db.String(5), default='A1', nullable=False)
    category = db.Column(db.String(50), default='عام')

    def to_dict(self):
        return {
            'id': self.id,
            'english_word': self.english_word,
            'translation': self.translation,
            'level': self.level
        }

class ReadingPassage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(5), nullable=False)
    title_ar = db.Column(db.String(100), nullable=False)
    title_en = db.Column(db.String(100), nullable=False)
    content_en = db.Column(db.Text, nullable=False)
    content_ar = db.Column(db.Text, nullable=False)
    target_words_json = db.Column(db.Text)

class Sentence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    english_sentence = db.Column(db.Text, nullable=False)
    level = db.Column(db.String(5), nullable=False)
    
# 🚨 النموذج الجديد لـ Phrasal Verbs
class PhrasalVerb(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    verb = db.Column(db.String(100), nullable=False, unique=True) # Phrasal Verb
    translation = db.Column(db.String(150), nullable=False)       # الترجمة
    example_en = db.Column(db.Text, nullable=False)               # Example Sentence
    example_ar = db.Column(db.Text, nullable=False)               # ترجمة الجملة


# ----------------------------------------------------
# دوال بذر البيانات (Seeding Functions)
# ----------------------------------------------------

def seed_phrasal_verbs(db, PhrasalVerb, app):
    """
    جلب بيانات الأفعال المركبة من ملف CSV وإضافتها إلى قاعدة البيانات
    إذا كانت قاعدة البيانات فارغة.
    """
    with app.app_context():
        # التحقق مما إذا كانت قاعدة البيانات تحتوي بالفعل على بيانات
        if PhrasalVerb.query.count() == 0:
            
            # 🚨 المسارات (كما تم تعديلها بناءً على ملاحظاتك)
            data_file_path_1 = os.path.join(app.root_path, 'data', 'phrasal_verbs.csv') # داخل مجلد data/
            data_file_path_2 = os.path.join(os.getcwd(), 'data', 'phrasal_verbs.csv')     # باستخدام مسار العمل الحالي كاحتياطي

            data_file_to_use = None
            
            # محاولة العثور على الملف
            if os.path.exists(data_file_path_1):
                data_file_to_use = data_file_path_1
            elif os.path.exists(data_file_path_2):
                data_file_to_use = data_file_path_2
            else:
                # فشل العثور على الملف
                print("❌ فشل بذر الأفعال المركبة: لم يتم العثور على ملف 'phrasal_verbs.csv'.")
                print(f"  حاولنا الوصول إلى: {data_file_path_1} و {data_file_path_2}")
                print("  يرجى التأكد من وجود الملف داخل مجلد 'data' في نفس مستوى 'app.py'.")
                return

            try:
                # 💡 استخدام المسار الذي تم العثور عليه
                # 🚨 التعديل الحاسم: إضافة encoding='utf-8-sig' لحل مشكلة علامة BOM
                df = pd.read_csv(data_file_to_use, encoding='utf-8-sig')
                
                # تطهير أسماء الأعمدة من المسافات الزائدة
                df.columns = df.columns.str.strip()
                
                # 🟢 الحل الجذري: إزالة التكرارات من عمود Phrasal Verb قبل الإضافة
                df.drop_duplicates(subset=['Phrasal Verb'], keep='first', inplace=True)
                
                # ربط أسماء الأعمدة في CSV بالنموذج
                column_mapping = {
                    'Phrasal Verb': 'verb',
                    'الترجمة': 'translation',
                    'Example Sentence': 'example_en',
                    'ترجمة الجملة': 'example_ar'
                }
                
                # التأكد من وجود جميع الأعمدة المطلوبة
                if not all(col in df.columns for col in column_mapping.keys()):
                    print("❌ فشل بذر الأفعال المركبة: ملف CSV لا يحتوي على جميع الأعمدة المطلوبة.")
                    return

                # عملية الإضافة
                for _, row in df.iterrows():
                    # 🚨 تم الإصلاح: استخدام اسم العمود الأصلي (المفتاح) للوصول إلى بيانات الصف بدلاً من اسم الخاصية في النموذج (القيمة)
                    new_verb = PhrasalVerb(
                        verb=row['Phrasal Verb'].strip(), 
                        translation=row['الترجمة'].strip(),
                        example_en=row['Example Sentence'].strip(),
                        example_ar=row['ترجمة الجملة'].strip()
                    )
                    db.session.add(new_verb)
                
                db.session.commit()
                print(f"✅ تم بذر {PhrasalVerb.query.count()} أفعال مركبة بنجاح من المسار: {data_file_to_use}")

            except Exception as e:
                db.session.rollback()
                print(f"❌ حدث خطأ أثناء قراءة وبذر الأفعال المركبة: {e}")
        else:
            print(f"✅ تم العثور على {PhrasalVerb.query.count()} أفعال مركبة، لم يتم بذر بيانات جديدة.")

# ----------------------------------------------------
# 4. دوال المساعدة العامة والتسجيل المسبق (Pre-request)
# ----------------------------------------------------

# تهيئة ملف utils بالمتغيرات الأساسية بعد تعريف db و User
init_app_utils(db, User)

@app.before_request
def set_current_user():
    # جعل g.current_user متاحًا في جميع القوالب
    g.current_user = get_current_user()

    # لتسهيل الوصول في القوالب
    if g.current_user and g.current_user.is_authenticated:
        app.jinja_env.globals['current_user'] = g.current_user
    else:
        # إذا لم يكن هناك مستخدم مسجل الدخول، نمرر كائن وهمي غير مسجل للدخول
        app.jinja_env.globals['current_user'] = type('DummyUser', (object,), {'is_authenticated': False, 'id': None})()

# تمرير الكائنات الأساسية إلى الـ Blueprints كـ globals في Flask
app.jinja_env.globals['app_name'] = app_name


# ----------------------------------------------------
# 5. تسجيل الـ Blueprints (المسارات الفرعية)
# ----------------------------------------------------

# استدعاء دالة التهيئة init_bp من auth.py قبل تسجيل الـ Blueprint
auth_init_bp(db, User)

# تهيئة Blueprint الإدارة
manage_init_bp(db, User, UserDictionary, UserWord, login_required)

# تهيئة Blueprints للتمارين والأدوات
exercises_init_bp(db, GlobalWord, User, UserDictionary, UserWord, Sentence, get_words_for_practice)
# 🚨 تمرير عميل Gemini المهيأ إلى Blueprint الأدوات
tools_init_bp(db, GlobalWord, ReadingPassage, gemini_client, login_required, User, UserDictionary, UserWord)

# 🚨 تهيئة Blueprint الدروس الجديدة
lessons_init_bp(db, PhrasalVerb, login_required)


app.register_blueprint(auth_bp, url_prefix='/auth')
app.register_blueprint(exercises_bp, url_prefix='/exercises')
app.register_blueprint(tools_bp, url_prefix='/tools')
# تسجيل Blueprint الإدارة
app.register_blueprint(manage_bp, url_prefix='/manage')
# 🚨 تسجيل Blueprint الدروس
app.register_blueprint(lessons_bp, url_prefix='/lessons')


# ----------------------------------------------------
# 6. مسارات التطبيق الرئيسية (Main Routes)
# ----------------------------------------------------

@app.route('/')
def home():
    # current_user محدد الآن بواسطة @app.before_request
    return render_template('home.html', app_name=app_name)

@app.route('/help')
def help_page():
    return render_template('help.html', app_name=app_name)

# 🚨 تعديل: الآن سيتم التوجيه إلى مركز الدروس في الـ Blueprint الجديد
@app.route('/my_lessons')
@login_required # يجب أن يكون مستخدم مسجل الدخول
def my_lessons():
    """توجيه المستخدم إلى مركز الدروس ضمن الـ Blueprint الجديد."""
    return redirect(url_for('lessons.lessons_hub'))


# ----------------------------------------------------
# 7. إنشاء الجداول عند بدء التشغيل وتهيئة المحتوى العالمي
# ----------------------------------------------------
with app.app_context():
    # تمرير النماذج إلى دوال التهيئة
    # ملاحظة: قد تحتاج لحذف ملف قاعدة البيانات القديم (app_data_public.db) ليتم إنشاء الجداول المحدثة
    db.create_all()
    seed_global_database(db, GlobalWord, app)
    seed_reading_passages_global(db, ReadingPassage)
    seed_sentences(db, Sentence, app)
    # 🚨 بذر الأفعال المركبة
    seed_phrasal_verbs(db, PhrasalVerb, app)
    create_default_user(db, User) # إنشاء مستخدم تجريبي


# 8. تشغيل الخادم
if __name__ == '__main__':
    # تم تعطيل Debug مؤقتاً لتقليل المشاكل، يمكن إعادة تفعيله حسب الحاجة
    app.run(debug=False)
