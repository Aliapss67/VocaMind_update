from flask import Blueprint, request, render_template, redirect, url_for, flash, g
from werkzeug.utils import secure_filename
import os
import pandas as pd
from sqlalchemy.exc import IntegrityError
from datetime import datetime

# 🚨 سيتم تعريف هذه المتغيرات لاحقاً عبر دالة init_bp
db = None
User = None
UserDictionary = None
UserWord = None
login_required = None

manage_bp = Blueprint('manage', __name__)

# ----------------------------------------------------
# دالة مساعدة لمعالجة ملف القاموس
# ----------------------------------------------------
def process_user_file(file_path):
    """قراءة وتحويل ملف CSV/Excel إلى قائمة كلمات."""
    words_list = []
    
    # تحديد دالة القراءة بناءً على امتداد الملف
    if file_path.endswith('.csv'):
        # هنا قد تحتاج إلى تعديل encoding حسب ملفاتك، 'utf-8' هو الافتراضي
        df = pd.read_csv(file_path, encoding='utf-8')
    elif file_path.endswith('.xlsx') or file_path.endswith('.xls'):
        df = pd.read_excel(file_path)
    else:
        return None, "نوع الملف غير مدعوم. يرجى استخدام CSV أو Excel."

    # التأكد من وجود الأعمدة المطلوبة (Word و كلمة)
    if 'Word' not in df.columns or 'كلمة' not in df.columns:
        return None, "يجب أن يحتوي الملف على عمودين باسم 'Word' (الإنجليزية) و 'كلمة' (العربية)."

    # تصفية البيانات
    df = df.dropna(subset=['Word', 'كلمة'])
    
    unique_words = set()

    for index, row in df.iterrows():
        english_word = str(row['Word']).strip()
        translation = str(row['كلمة']).strip()
        
        if english_word and translation and english_word not in unique_words:
            words_list.append({
                'english_word': english_word,
                'translation': translation
            })
            unique_words.add(english_word)
            
    if not words_list:
        return None, "الملف فارغ أو لم يتم العثور على كلمات صالحة."
        
    return words_list, None


# ----------------------------------------------------
# 📜 دوال العرض الداخلية (بدون مسارات)
# ----------------------------------------------------

def _manage_dictionaries_view():
    """المنطق الأساسي لمسار رفع وإدارة القواميس."""
    user_id = g.current_user.id
    temp_dir = os.path.join(os.getcwd(), 'temp_uploads')

    if request.method == 'POST':
        dictionary_name = request.form.get('dictionary_name', '').strip()
        file = request.files.get('dictionary_file')

        if not dictionary_name or not file:
            flash("يجب إدخال اسم للقاموس واختيار ملف.", 'error')
            return redirect(url_for('manage.manage_dictionaries'))
        
        if UserDictionary.query.filter_by(user_id=user_id, name=dictionary_name).first():
            flash(f"القاموس '{dictionary_name}' موجود بالفعل. يرجى اختيار اسم آخر.", 'error')
            return redirect(url_for('manage.manage_dictionaries'))

        try:
            if not os.path.exists(temp_dir):
                os.makedirs(temp_dir)
                
            filename = secure_filename(file.filename)
            temp_filepath = os.path.join(temp_dir, filename)
            file.save(temp_filepath)

            words_to_add, error_msg = process_user_file(temp_filepath)

            if error_msg:
                flash(f"فشل معالجة الملف: {error_msg}", 'error')
                return redirect(url_for('manage.manage_dictionaries'))
            
            new_dictionary = UserDictionary(
                user_id=user_id,
                name=dictionary_name,
                # 🚨 تم التعديل: استخدام created_at بدلاً من upload_date
                created_at=datetime.utcnow() 
            )
            db.session.add(new_dictionary)
            db.session.flush()

            user_words = []
            for word_data in words_to_add:
                user_words.append(UserWord(
                    dictionary_id=new_dictionary.id,
                    english_word=word_data['english_word'],
                    translation=word_data['translation']
                ))

            db.session.bulk_save_objects(user_words)
            db.session.commit()
            flash(f"تم رفع القاموس '{dictionary_name}' بنجاح! تم إضافة {len(words_to_add)} كلمة فريدة.", 'success')

        except IntegrityError:
            db.session.rollback()
            flash(f"حدث خطأ في قاعدة البيانات. القاموس '{dictionary_name}' موجود بالفعل أو حدث تكرار في القيد.", 'error')
        except Exception as e:
            db.session.rollback()
            # طبع الخطأ للمطورين في بيئة التطوير
            print(f"Unexpected error: {e}")
            flash(f"حدث خطأ غير متوقع أثناء معالجة الملف.", 'error')
        finally:
            if os.path.exists(temp_filepath):
                os.remove(temp_filepath)
                
            return redirect(url_for('manage.manage_dictionaries'))
    
    # معالجة الـ GET: قراءة القواميس وعرض القالب
    # 🚨 تم التعديل: استخدام created_at بدلاً من upload_date للترتيب
    dictionaries = UserDictionary.query.filter_by(user_id=user_id).order_by(UserDictionary.created_at.desc()).all()
    
    # 🚨 تم التعديل هنا: استخدام dictionary.html وتمرير active_tab لتحديد واجهة الإدارة
    return render_template('dictionary.html', 
                           dictionaries=dictionaries, 
                           active_tab='manage')

def _toggle_dictionary_view(dict_id):
    """المنطق الأساسي لمسار تبديل حالة القاموس."""
    user_id = g.current_user.id
    
    dictionary = UserDictionary.query.filter_by(id=dict_id, user_id=user_id).first()
    
    if not dictionary:
        flash("القاموس غير موجود أو لا تملك صلاحية الوصول إليه.", 'error')
        return redirect(url_for('manage.manage_dictionaries'))
        
    dictionary.is_active = not dictionary.is_active
    db.session.commit()
    
    action = "تفعيل" if dictionary.is_active else "تعطيل"
    flash(f"تم {action} القاموس '{dictionary.name}' بنجاح.", 'success')
    
    return redirect(url_for('manage.manage_dictionaries'))

# ----------------------------------------------------
# دالة التهيئة (لتمرير النماذج وتطبيق المسارات بعد التهيئة)
# ----------------------------------------------------
def init_bp(db_instance, User_model, UserDictionary_model, UserWord_model, login_required_func):
    """تهيئة الـ Blueprint بنماذج قاعدة البيانات ودالة المصادقة وتسجيل المسارات."""
    global db, User, UserDictionary, UserWord, login_required
    db = db_instance
    User = User_model
    UserDictionary = UserDictionary_model
    UserWord = UserWord_model
    login_required = login_required_func
    
    # ---------------------------------------------------------
    # 🆕 الحل: تسجيل المسارات يدوياً بعد تطبيق login_required
    # ---------------------------------------------------------
    
    # 1. مسار إدارة القواميس (يستخدم الآن dictionary.html)
    decorated_manage = login_required(_manage_dictionaries_view)
    manage_bp.add_url_rule(
        '/dictionaries', 
        view_func=decorated_manage, 
        methods=['GET', 'POST'], 
        endpoint='manage_dictionaries'
    )
    
    # 2. مسار تبديل حالة القاموس (المسار الرسمي)
    decorated_toggle = login_required(_toggle_dictionary_view)
    manage_bp.add_url_rule(
        '/dictionary/toggle/<int:dict_id>', 
        view_func=decorated_toggle, 
        methods=['POST'], 
        endpoint='toggle_dictionary'
    )
    
    # ملاحظة: تم حذف المسار البديل (Alias) القديم حيث أصبح القالب الآن يستخدم المسار الرسمي 'manage.toggle_dictionary'