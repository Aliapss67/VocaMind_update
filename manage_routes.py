from flask import Blueprint, request, render_template, redirect, url_for, flash, jsonify
from flask import current_app 
from sqlalchemy import or_
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import OperationalError

import csv
from io import StringIO
import os 
import glob 

# 🛑 استيراد النماذج من ملف models.py والدوال المساعدة من app.py
from app import db, get_current_user, login_required
# يجب التأكد من وجود GlobalWord في models.py ليعمل العرض بشكل سليم
from models import UserDictionary, UserWord, GlobalWord 


# إنشاء Blueprint
manage_bp = Blueprint('manage', __name__, url_prefix='/manage')


# ----------------------------------------------------
# الدالة المساعدة لتحميل الكلمات المحددة مسبقاً (تم تعزيزها)
# ----------------------------------------------------

def load_predefined_words(app_root):
    """
    يحمل الكلمات المدمجة مسبقاً من مجلد 'data' أو من جذر التطبيق لضمان العثور عليها.
    """
    predefined_words = {}
    
    # 1. تحديد أماكن البحث (جذر التطبيق، ومجلد data)
    search_paths = [app_root]
    data_dir = os.path.join(app_root, 'data')
    if os.path.isdir(data_dir):
        search_paths.append(data_dir)

    for base_path in search_paths:
        # البحث عن ملفات CSV
        # النمط يشمل أسماء مثل A1.csv أو oxford_3000_A1.csv
        search_pattern = os.path.join(base_path, '*[A-Za-z][0-9].csv')
        
        for file_path in glob.glob(search_pattern):
            filename = os.path.basename(file_path)
            
            try:
                # استخراج اسم المستوى (مثل A1) من آخر جزء في الاسم
                parts = filename.split('.')[0].split('_')
                # نأخذ آخر جزء ونحوله إلى أحرف كبيرة للتأكد
                level = parts[-1].upper()
                
                if len(level) == 2 and level[0].isalpha() and level[1].isdigit():
                    if level not in predefined_words:
                        predefined_words[level] = []
                        
                    # قراءة الملف (نستخدم 'latin-1' كخيار احتياطي إذا فشل 'utf-8' عند القراءة)
                    with open(file_path, mode='r', encoding='utf-8') as file:
                        csv_reader = csv.DictReader(file)
                        for row in csv_reader:
                            # نعتمد على الأعمدة 'Word' و 'كلمة'
                            if 'Word' in row and 'كلمة' in row:
                                predefined_words[level].append({
                                    'english_word': row['Word'].strip(),
                                    'translation': row['كلمة'].strip(),
                                    'level': level,
                                    'source': filename 
                                })
            except Exception as e:
                # يمكن استخدام print هنا للمساعدة في التصحيح
                # print(f"Failed processing {filename}: {e}") 
                continue
            
    return predefined_words


# ----------------------------------------------------
# مسارات عرض القاموس (Dictionary Viewing - المسارات المضافة)
# ----------------------------------------------------

@manage_bp.route('/dictionary/levels', methods=['GET'])
@login_required
def dictionary_levels():
    """
    يعرض صفحة اختيار مستويات القواميس المتاحة (manage.dictionary_levels).
    """
    available_levels = set()
    
    # 1. جلب المستويات من ملفات البيانات المحددة مسبقاً
    predefined_data = load_predefined_words(current_app.root_path)
    available_levels.update(predefined_data.keys())
    
    # 2. جلب المستويات من قاعدة بيانات GlobalWord
    try:
        global_levels = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
        for level_tuple in global_levels:
            available_levels.add(level_tuple[0])
    except OperationalError:
        pass 

    # 3. جلب القواميس المفعلة للمستخدم
    current_user = get_current_user()
    user_dictionaries = UserDictionary.query.filter_by(
        user_id=current_user.id, 
        is_active=True
    ).all()
    
    for d in user_dictionaries:
        available_levels.add(d.name) 
    
    sorted_levels = sorted(list(available_levels))

    # إذا كانت القائمة فارغة، قم بإرسال رسالة تنبيه
    if not sorted_levels:
        flash('عذراً، لا توجد مستويات متاحة حالياً. يرجى التأكد من تعبئة قاعدة البيانات أو وجود ملفات البيانات في مجلد "data".', 'info')
        # يمكن توجيهه إلى صفحة الإدارة لرفع قاموس
        return redirect(url_for('manage.manage_dictionaries')) 


    return render_template('dictionary_levels.html', 
                            app_name=current_app.config.get('APP_NAME'),
                            available_levels=sorted_levels)


@manage_bp.route('/dictionary/<level>', methods=['GET'])
@login_required
def dictionary_view(level):
    """
    يعرض الكلمات لمستوى معين أو قاموس مخصص (manage.dictionary_view).
    """
    words_list = []
    current_user = get_current_user()

    # 1. جلب الكلمات من ملفات CSV المدمجة مسبقاً
    predefined_data = load_predefined_words(current_app.root_path)
    if level in predefined_data:
        words_list.extend(predefined_data[level])

    # 2. جلب الكلمات من GlobalWord
    try:
        if level in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']:
            global_words = GlobalWord.query.filter_by(level=level).all()
            for word in global_words:
                words_list.append({
                    'english_word': word.english_word,
                    'translation': word.translation,
                    'level': level,
                    'source': 'Global Database'
                })
    except OperationalError:
        pass 

    # 3. جلب الكلمات من قواميس المستخدم المفعلة
    if current_user:
        user_dictionary = UserDictionary.query.filter_by(
            user_id=current_user.id,
            is_active=True,
            name=level
        ).options(joinedload(UserDictionary.words)).first()

        if user_dictionary:
            for word in user_dictionary.words:
                words_list.append({
                    'english_word': word.english_word,
                    'translation': word.translation,
                    'level': level,
                    'source': user_dictionary.name
                })
    
    if not words_list and level not in predefined_data:
        flash(f'لم يتم العثور على كلمات أو قاموس مفعل باسم "{level}".', 'warning')
        return redirect(url_for('manage.dictionary_levels'))

    return render_template('dictionary_view.html',
                            app_name=current_app.config.get('APP_NAME'),
                            current_level=level,
                            words=words_list)
                            

# ----------------------------------------------------
# مسارات إدارة القواميس المخصصة (Dictionary Management)
# ----------------------------------------------------

@manage_bp.route('/dictionaries', methods=['GET', 'POST'])
@login_required
def manage_dictionaries():
    """
    يعالج رفع ملفات القواميس الجديدة ويعرض قائمة القواميس المخصصة.
    الرابط المستخدم في القوالب: manage.manage_dictionaries
    """
    current_user = get_current_user()
    
    if request.method == 'POST':
        dict_name = request.form.get('dictionary_name')
        dict_file = request.files.get('dictionary_file')
        
        if not dict_file or dict_file.filename == '':
            flash('الرجاء اختيار ملف لرفعه.', 'danger')
            return redirect(url_for('manage.manage_dictionaries'))
            
        if not dict_name:
            flash('الرجاء إدخال اسم للقاموس.', 'danger')
            return redirect(url_for('manage.manage_dictionaries'))

        try:
            stream = StringIO(dict_file.read().decode("utf-8"))
            csv_reader = csv.DictReader(stream)
            
            # 1. إنشاء قاموس جديد
            new_dictionary = UserDictionary(user_id=current_user.id, name=dict_name, is_active=True)
            db.session.add(new_dictionary)
            db.session.commit() 

            words_to_add = []
            word_count = 0
            
            for row in csv_reader:
                if 'Word' in row and 'كلمة' in row:
                    words_to_add.append(UserWord(
                        dictionary_id=new_dictionary.id,
                        english_word=row['Word'].strip(),
                        translation=row['كلمة'].strip()
                    ))
                    word_count += 1
                
            if word_count == 0:
                db.session.delete(new_dictionary)
                db.session.commit()
                flash('لم يتم العثور على كلمات. تأكد من وجود عمودين باسم "Word" و "كلمة".', 'danger')
                return redirect(url_for('manage.manage_dictionaries'))

            # 2. إضافة الكلمات وحفظها بالجملة
            db.session.bulk_save_objects(words_to_add)
            db.session.commit()
            
            flash(f'تم رفع القاموس "{dict_name}" بنجاح ({word_count} كلمة)!', 'success')
            return redirect(url_for('manage.manage_dictionaries'))
            
        except Exception as e:
            flash(f'حدث خطأ أثناء معالجة الملف: {e}', 'danger')
            db.session.rollback() 
            return redirect(url_for('manage.manage_dictionaries'))

    # منطق عرض القائمة (GET)
    user_dictionaries = UserDictionary.query.filter_by(user_id=current_user.id).all()
        
    return render_template('manage_dictionaries.html', 
                            app_name=current_app.config.get('APP_NAME'), 
                            dictionaries=user_dictionaries)
    
@manage_bp.route('/toggle_dictionary/<int:dict_id>', methods=['POST'])
@login_required
def toggle_dictionary(dict_id):
    """
    تفعيل أو تعطيل قاموس معين.
    """
    current_user = get_current_user()
    dictionary = UserDictionary.query.filter_by(id=dict_id, user_id=current_user.id).first()
    
    if not dictionary:
        flash('القاموس غير موجود.', 'danger')
        return redirect(url_for('manage.manage_dictionaries'))
    
    dictionary.is_active = not dictionary.is_active
    db.session.commit()
    
    status = 'تم تفعيل' if dictionary.is_active else 'تم تعطيل'
    flash(f'{status} القاموس "{dictionary.name}" بنجاح.', 'success')
    return redirect(url_for('manage.manage_dictionaries'))
    
@manage_bp.route('/api/delete_dictionary/<int:dict_id>', methods=['POST'])
@login_required
def api_delete_dictionary(dict_id):
    """
    حذف قاموس معين.
    """
    current_user = get_current_user()
    dictionary = UserDictionary.query.filter_by(id=dict_id, user_id=current_user.id).first()
    
    if not dictionary:
        return jsonify({'success': False, 'message': 'القاموس غير موجود.'}), 404
    
    db.session.delete(dictionary)
    db.session.commit()
    
    return jsonify({'success': True, 'message': f'تم حذف القاموس "{dictionary.name}" بنجاح.'})
