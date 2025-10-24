from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash
from sqlalchemy import or_
import pandas as pd
import os
import json
import random

# يجب أن يتم تمرير db والـ Models من app.py

# ----------------------------------------------------
# تعريف خرائط الملفات والمستويات (Mapping)
# ----------------------------------------------------

# الملفات التي تحتوي على كلمات وقواعد (لجدول GlobalWord)
WORD_FILES_MAPPING = [
    # (اسم الملف, مستوى CEFR الافتراضي, تصنيف إضافي)
    ('A1.xlsx', 'A1', 'Vocabulary'),
    ('A2.xlsx', 'A2', 'Vocabulary'),
    ('B1.xlsx', 'B1', 'Vocabulary'),
    ('B2.xlsx', 'B2', 'Vocabulary'),
    ('B2 (2).xlsx', 'B2', 'Vocabulary'), # يجب على المستخدم وضع هذا الملف بهذا الاسم
    ('C1.xlsx', 'C1', 'Vocabulary'),
    ('phrasal_verbs.csv', 'B1', 'Phrasal Verbs'), # تصنيف خاص للأفعال المركبة
]

# الملفات التي تحتوي على جمل (لجدول Sentence)
SENTENCE_FILES_MAPPING = [
    # (اسم الملف, مستوى CEFR الافتراضي)
    ('A1_sen.csv', 'A1'),
    ('A2_sen.csv', 'A2'),
    ('B1_sen.csv', 'B1'),
    ('B2_sen.csv', 'B2'),
    ('C1_sen.csv', 'C1'),
]

# ----------------------------------------------------
# دوال قراءة البيانات المساعدة
# ----------------------------------------------------

def _read_excel_data(file_path):
    """دالة مساعدة لقراءة ملفات Excel."""
    try:
        # قراءة كل محتويات الملف (نفترض أن الكلمات/الجمل في أول ورقة)
        df = pd.read_excel(file_path)
        # التأكد من عدم وجود قيم فارغة في العمود الإنجليزي للحماية من أخطاء البيانات
        df = df.dropna(subset=[df.columns[0]])
        return df
    except Exception as e:
        print(f"ERROR reading Excel file {file_path}: {e}")
        return pd.DataFrame() # إرجاع DataFrame فارغ عند الخطأ

def _read_csv_data(file_path):
    """دالة مساعدة لقراءة ملفات CSV."""
    try:
        # نفترض الترميز UTF-8 لدعم الحروف العربية
        # استخدام sep=None و engine='python' للكشف التلقائي عن الفواصل (لتحميل القواميس المرفوعة)
        df = pd.read_csv(file_path, encoding='utf-8')
        # التأكد من عدم وجود قيم فارغة في العمود الإنجليزي للحماية من أخطاء البيانات
        df = df.dropna(subset=[df.columns[0]])
        return df
    except Exception as e:
        print(f"ERROR reading CSV file {file_path}: {e}")
        return pd.DataFrame() # إرجاع DataFrame فارغ عند الخطأ


# ----------------------------------------------------
# وظائف المصادقة والـ Utility
# ----------------------------------------------------

# وظيفة تحميل المستخدم (محاكاة لـ Flask-Login load_user)
def load_user(user_id, db, User):
    if user_id is not None:
        return db.session.get(User, user_id)
    return None

# وظيفة إنشاء مستخدم تجريبي افتراضي
def create_default_user(db, User):
    # تم تحديث الاستعلام للتحقق من وجود المستخدم فقط
    if not db.session.query(User).filter_by(username='testuser').first():
        new_user = User(username='testuser', email='test@vocamind.com') # تم إضافة إيميل افتراضي فريد
        new_user.set_password('123456')
        db.session.add(new_user)
        db.session.commit()
        print("تم إنشاء مستخدم افتراضي: testuser/123456")

# ----------------------------------------------------
# وظيفة تهيئة قاعدة بيانات الكلمات العالمية (GlobalWord) - تم إضافة منطق التصفية
# ----------------------------------------------------
def seed_global_database(db, GlobalWord, app):
    # التحقق المسبق: لا يتم التحميل إذا كانت قاعدة البيانات تحتوي على كلمات بالفعل
    if db.session.query(GlobalWord).count() > 0:
        print("قاعدة بيانات الكلمات العالمية متهيئة مسبقاً. تم التخطي.")
        return

    all_words_to_add = []
    # تعقب الكلمات المضافة في الذاكرة لمنع تكرار الإدراج
    unique_words_set = set()
    total_processed = 0

    print("بدء تهيئة قاعدة بيانات الكلمات العالمية من الملفات المتعددة...")

    for filename, level, category in WORD_FILES_MAPPING:
        data_file_path = os.path.join('data', filename)

        if not os.path.exists(data_file_path):
            print(f"Warning: File not found at {data_file_path}. Skipping.")
            continue

        # تحديد دالة القراءة بناءً على الامتداد
        if filename.endswith('.xlsx') or filename.endswith('.xls'):
            df = _read_excel_data(data_file_path)
        elif filename.endswith('.csv'):
            # استخدام _read_csv_data ولكن مع قراءة الأعمدة بناءً على الملفات الثابتة
            df = _read_csv_data(data_file_path)
        else:
            print(f"Warning: Unsupported file type for {filename}. Skipping.")
            continue

        if df.empty:
            continue

        try:
            # التصحيح الأساسي هنا
            # نفترض أن ملفات Global (مثل Oxford) تحتوي على:
            # العمود 0: الكلمة الإنجليزية
            # العمود 1: المستوى (الذي يتم تعيينه فوق بواسطة "level" ولكن يجب الاحتفاظ به إذا كان موجوداً)
            # العمود 2: الترجمة العربية

            if len(df.columns) >= 3:
                # الملفات التي تحتوي على 3 أعمدة (كلمة، مستوى، ترجمة) - مثل ملفات Oxford
                # نأخذ العمود الأول (english_word) والعمود الثالث (translation)
                df = df[[df.columns[0], df.columns[2]]].copy()
                df.columns = ['english_word', 'translation']
            else:
                # الملفات التي تحتوي على عمودين فقط (كلمة، ترجمة) - مثل phrasal_verbs
                df = df[[df.columns[0], df.columns[1]]].copy()
                df.columns = ['english_word', 'translation']


            words_from_file = []
            words_added_from_file = 0

            for index, row in df.iterrows():
                # تأكد من أننا نستخدم الأعمدة التي قمنا بتسميتها للتو
                english_word = str(row['english_word']).strip()
                translation = str(row['translation']).strip()

                # التحقق من وجود الكلمة والترجمة
                if not english_word or not translation:
                    continue

                # التحقق من التفرد قبل الإنشاء:
                # إذا كانت الكلمة موجودة بالفعل في المجموعة الفريدة، يتم تخطيها
                if english_word in unique_words_set:
                    continue

                # إضافة الكلمة إلى مجموعة التتبع
                unique_words_set.add(english_word)

                word = GlobalWord(
                    english_word=english_word,
                    translation=translation,
                    level=level,
                    category=category
                )
                all_words_to_add.append(word)
                words_added_from_file += 1

            total_processed += words_added_from_file
            print(f"  -> Processed {len(df)} rows from {filename}, adding {words_added_from_file} unique words.")

        except Exception as e:
            # ملاحظة: لن يتم تنفيذ هذا الجزء في حال وجود أخطاء Integrity لأننا نؤجل الـ commit
            print(f"Error processing word file {filename} (non-commit related): {e}")

    try:
        if total_processed > 0:
            # يتم الآن إدراج جميع الكلمات الفريدة دفعة واحدة بعد التصفية
            db.session.bulk_save_objects(all_words_to_add)
            db.session.commit()
            print(f"تم إضافة مجموع {total_processed} كلمة عالمية فريدة بنجاح إلى قاعدة البيانات.")
        else:
            print("لم يتم العثور على أي بيانات كلمات للتحميل.")

    except Exception as e:
        db.session.rollback()
        print(f"FATAL COMMIT ERROR for Global Words (after processing): {e}")


# ----------------------------------------------------
# وظيفة تهيئة قاعدة بيانات الجمل العالمية (Sentence)
# ----------------------------------------------------
def seed_sentences(db, Sentence, app):
    # التحقق المسبق: لا يتم التحميل إذا كانت قاعدة البيانات تحتوي على جمل بالفعل
    if db.session.query(Sentence).count() > 0:
        print("قاعدة بيانات الجمل العالمية متهيئة مسبقاً. تم التخطي.")
        return

    total_added = 0
    print("بدء تهيئة قاعدة بيانات الجمل العالمية من الملفات المتعددة...")

    for filename, level in SENTENCE_FILES_MAPPING:
        data_file_path = os.path.join('data', filename)

        if not os.path.exists(data_file_path):
            print(f"Warning: File not found at {data_file_path}. Skipping.")
            continue

        df = _read_csv_data(data_file_path)

        # التحقق من وجود عمودين على الأقل (ID, Sentence)
        if df.empty or len(df.columns) < 2:
            if not df.empty:
                print(f"Warning: File {filename} has fewer than 2 columns. Skipping.")
            continue

        try:
            # التصحيح الأساسي هنا
            # ملفات الجمل (sen.csv) تنسيقها هو: [ID, Sentence Text]. 
            # العمود الذي يحمل نص الجملة هو العمود الثاني (الفهرس [1]).
            # سنقوم بتصفية الـ DataFrame ليحتوي على هذا العمود فقط وإعادة تسميته.
            df_sentences = df[[df.columns[1]]].copy()
            df_sentences.columns = ['english_sentence']
            
            sentences_from_file = []
            words_added_from_file = 0

            for index, row in df_sentences.iterrows():
                english_sentence_text = str(row['english_sentence']).strip()
                
                if not english_sentence_text: # تجاهل الصفوف الفارغة
                    continue

                sentence = Sentence(
                    english_sentence=english_sentence_text,
                    level=level
                )
                sentences_from_file.append(sentence)
                words_added_from_file += 1

            db.session.bulk_save_objects(sentences_from_file)
            total_added += words_added_from_file
            print(f"  -> Added {words_added_from_file} sentences from {filename} (Level: {level}).")

        except Exception as e:
            print(f"Error processing sentence file {filename}: {e}")
            db.session.rollback()

    try:
        if total_added > 0:
            db.session.commit()
            print(f"تم إضافة مجموع {total_added} جملة عالمية بنجاح.")
        else:
            print("لم يتم العثور على أي بيانات جمل للتحميل.")
    except Exception as e:
        db.session.rollback()
        print(f"FATAL COMMIT ERROR for Sentences: {e}")


# ----------------------------------------------------
# وظيفة تهيئة نصوص القراءة العالمية (لم يتم تعديلها، فقط تم نقلها)
# ----------------------------------------------------

def seed_reading_passages_global(db, ReadingPassage):
    data_file_path = os.path.join('data', 'global_reading_passages.json')

    if os.path.exists(data_file_path) and db.session.query(ReadingPassage).count() == 0:
        print("بدء تهيئة نصوص القراءة العالمية...")
        try:
            with open(data_file_path, 'r', encoding='utf-8') as f:
                passages_data = json.load(f)

            passages = []
            for p_data in passages_data:
                passage = ReadingPassage(
                    level=p_data['level'],
                    title_ar=p_data['title_ar'],
                    title_en=p_data['title_en'],
                    content_en=p_data['content_en'],
                    content_ar=p_data['content_ar'],
                    target_words_json=json.dumps(p_data.get('target_words', []))
                )
                passages.append(passage)

            db.session.bulk_save_objects(passages)
            db.session.commit()
            print(f"تم إضافة {len(passages)} نص قراءة بنجاح.")
        except Exception as e:
            print(f"خطأ في تهيئة نصوص القراءة العالمية: {e}")

# ----------------------------------------------------
# وظيفة جلب الكلمات للتمارين (لم يتم تعديلها، فقط تم نقلها)
# ----------------------------------------------------

def get_words_for_practice(db, GlobalWord, User, UserDictionary, level, user_id=None, num_words=10, from_user_dict=False, dictionary_name=None):
    if from_user_dict and user_id:
        user = db.session.get(User, user_id)
        if user and dictionary_name:
            # تم تحديث الكود لاستخدام دالة .first() بدلاً من .all() بعد .filter_by
            user_dict = UserDictionary.query.filter_by(user_id=user_id, name=dictionary_name).first()
            if user_dict:
                # تم تحديث الكود لاستخدام .words.all() للحصول على قائمة الكلمات
                words = list(user_dict.words.all())
                random.shuffle(words)
                return words[:num_words] # اختيار عشوائي للعدد المطلوب

    # جلب من قاعدة البيانات العالمية
    words_query = GlobalWord.query.filter_by(level=level).all()

    # وظيفة مساعدة لجلب المستوى الأدنى (مأخوذة من الكود الأصلي)
    def list_lower_level(current_level):
        levels = ['A1', 'A2', 'B1', 'B2', 'C1']
        try:
            current_index = levels.index(current_level)
            if current_index > 0:
                return levels[current_index - 1]
        except ValueError:
            pass
        return 'A1' # افتراضي

    if len(words_query) < num_words:
        # جلب الكلمات من مستوى أقل إذا لم تكن كافية
        lower_level = list_lower_level(level)
        if lower_level != level:
            words_query.extend(GlobalWord.query.filter_by(level=lower_level).limit(num_words - len(words_query)).all())

    # خلط الكلمات واختيار العدد المطلوب
    random.shuffle(words_query)
    return words_query[:num_words]