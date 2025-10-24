from flask import Blueprint, render_template, request, jsonify, flash, g, redirect, url_for
from sqlalchemy import or_
from sqlalchemy.orm import aliased
import os
import pandas as pd
import json
import time
from datetime import datetime
from utils import login_required
from google.genai import types

# سيتم تهيئة هذه المتغيرات في دالة init_bp
db = None
GlobalWord = None
ReadingPassage = None
gemini_client = None
User = None
UserDictionary = None
UserWord = None

# ثوابت لترقيم الصفحات
WORDS_PER_PAGE = 50

# إنشاء Blueprint
tools_bp = Blueprint('tools', __name__, template_folder='templates')

# وظيفة التهيئة لاستقبال الكائنات من app.py
def init_bp(db_instance, GlobalWord_model, ReadingPassage_model, gemini_client_instance, login_required_func, User_model, UserDictionary_model, UserWord_model):
    """تهيئة الكائنات المطلوبة من قاعدة البيانات وعميل Gemini."""
    global db, GlobalWord, ReadingPassage, gemini_client, login_required, User, UserDictionary, UserWord
    db = db_instance
    GlobalWord = GlobalWord_model
    ReadingPassage = ReadingPassage_model
    gemini_client = gemini_client_instance
    login_required = login_required_func
    User = User_model
    UserDictionary = UserDictionary_model
    UserWord = UserWord_model

# ====================================================
# مسارات القاموس (Dictionary Hub)
# ====================================================

@tools_bp.route('/dictionary_hub')
def dictionary_hub():
    """صفحة مركز القواميس الرئيسية."""
    return render_template('dictionary_hub.html',
                            app_name="VocaMind")

# ----------------------------------------------------
# مسار رفع القواميس (Uploader)
# ----------------------------------------------------

@tools_bp.route('/upload_dictionary', methods=['GET', 'POST'])
@login_required
def upload_dictionary():
    """عرض نموذج الرفع ومعالجة الملف المرفوع."""

    # الجزء الخاص بعرض النموذج (GET)
    if request.method == 'GET':
        return render_template('upload_dictionary.html', app_name="VocaMind")

    # الجزء الخاص بمعالجة الرفع (POST)
    new_dict_name = request.form.get('dictionary_name')
    file = request.files.get('dictionary_file')
    temp_dir = 'temp_uploads'
    temp_path = None

    if not new_dict_name or not file:
        flash('الرجاء تعبئة اسم القاموس واختيار ملف.', 'error')
        return redirect(url_for('tools.upload_dictionary'))

    if UserDictionary.query.filter_by(user_id=g.current_user.id, name=new_dict_name).first():
        flash('اسم القاموس هذا موجود بالفعل لديك.', 'error')
        return redirect(url_for('tools.upload_dictionary'))

    # تحديد امتداد الملف
    filename = file.filename
    ext = os.path.splitext(filename)[1].lower()

    if ext not in ['.csv', '.txt']:
        flash('الرجاء رفع ملف بصيغة CSV أو TXT فقط.', 'error')
        return redirect(url_for('tools.upload_dictionary'))

    # حفظ الملف مؤقتاً
    if not os.path.exists(temp_dir):
        os.makedirs(temp_dir)

    temp_path = os.path.join(temp_dir, filename)

    try:
        # حفظ الملف في المسار المؤقت
        file.save(temp_path)
    except Exception as e:
        flash(f'حدث خطأ أثناء حفظ الملف: {e}', 'error')
        return redirect(request.url)

    try:
        # 1. محاولة القراءة باستخدام Pandas (للكشف التلقائي عن الفواصل)
        try:
            # استخدام sep=None و engine='python' للكشف التلقائي
            df = pd.read_csv(temp_path, encoding='utf-8', sep=None, engine='python', on_bad_lines='skip')
        except UnicodeDecodeError:
            # محاولة الترميز الشائع الآخر (latin-1)
            df = pd.read_csv(temp_path, encoding='latin-1', sep=None, engine='python', on_bad_lines='skip')
        except Exception as e:
            flash(f'فشل في قراءة الملف. تأكد من أنه CSV أو TXT صالح. الخطأ: {e}', 'error')
            if temp_path and os.path.exists(temp_path): os.remove(temp_path)
            return redirect(url_for('tools.upload_dictionary'))

        # 2. التأكد من وجود عمودين على الأقل
        if df.empty or df.shape[1] < 2:
            flash('الملف فارغ أو لم يتمكن النظام من تحديد عمودين على الأقل (كلمة, ترجمة).', 'error')
            if temp_path and os.path.exists(temp_path): os.remove(temp_path)
            return redirect(url_for('tools.upload_dictionary'))

        # 3. اختيار الأعمدة وتسميتها بناءً على عدد الأعمدة (التعديل هنا)
        num_cols = df.shape[1]

        if num_cols == 2:
            # حالة العمودين (كلمة، ترجمة)
            df.columns = ['english_word', 'translation']
            df = df[['english_word', 'translation']].copy()
        elif num_cols >= 3:
            # حالة ثلاثة أعمدة أو أكثر (نفترض: كلمة، مستوى/نوع، ترجمة)
            # نختار العمود الأول (word) والعمود الثالث (translation)
            # يجب إعادة تسمية الأعمدة أولاً لتسهيل اختيارها بالاسم لاحقاً
            new_cols_names = ['english_word', 'level_or_type', 'translation'] + list(df.columns[3:])
            df.columns = new_cols_names
            # نأخذ العمودين 1 و 3 بعد التسمية
            df = df[['english_word', 'translation']].copy()
        else:
            flash('فشل في معالجة الأعمدة. تأكد من أن الملف يحتوي على كلمتين وترجمتهما في عمودين أو ثلاثة أعمدة.', 'error')
            if temp_path and os.path.exists(temp_path): os.remove(temp_path)
            return redirect(url_for('tools.upload_dictionary'))

        # 4. تنظيف بسيط: تحويل إلى نص وإزالة الفراغات البيضاء (strip)
        df['english_word'] = df['english_word'].astype(str).str.strip()
        df['translation'] = df['translation'].astype(str).str.strip()

        # 5. إزالة الصفوف الفارغة بالكامل
        df.dropna(subset=['english_word', 'translation'], inplace=True)
        df = df[df['english_word'] != '']

        if df.empty:
            flash('لم يتم العثور على أزواج كلمات صالحة للحفظ في الملف بعد المعالجة.', 'error')
            if temp_path and os.path.exists(temp_path): os.remove(temp_path)
            return redirect(url_for('tools.upload_dictionary'))

        # 6. حفظ البيانات في قاعدة البيانات

        # إنشاء القاموس الجديد في قاعدة البيانات
        new_dict = UserDictionary(
            user_id=g.current_user.id,
            name=new_dict_name
        )

        # تعيين حقول اللغة يدوياً بعد إنشاء الكائن
        new_dict.source_language = 'الإنجليزية'
        new_dict.target_language = 'العربية'

        db.session.add(new_dict)
        db.session.commit()

        # حفظ الكلمات
        words_to_add = []
        for index, row in df.iterrows():
            words_to_add.append(UserWord(
                dictionary_id=new_dict.id,
                english_word=row['english_word'],
                translation=row['translation']
            ))

        db.session.bulk_save_objects(words_to_add)
        db.session.commit()

        flash(f'تم رفع وحفظ القاموس "{new_dict_name}" بنجاح! ({len(words_to_add)} كلمة)', 'success')

    except Exception as e:
        db.session.rollback()
        # عرض الخطأ الكامل (لتشخيص أي مشكلة أخرى غير متوقعة)
        flash(f'حدث خطأ غير متوقع أثناء معالجة الملف. يرجى مراجعة تنسيق الملف. الخطأ: {e}', 'error')
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

    return redirect(url_for('tools.browse_dictionaries'))

# ----------------------------------------------------
# مسار تصفح القواميس
# ----------------------------------------------------

@tools_bp.route('/browse_dictionaries')
@login_required
def browse_dictionaries():
    """عرض قائمة بجميع القواميس (الجاهزة والمرفوعة)."""

    # 1. القواميس الجاهزة (Global Levels)
    available_levels_query = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
    available_levels = [level[0] for level in available_levels_query]

    predefined_dictionaries = []
    for level in available_levels:
        word_count = GlobalWord.query.filter_by(level=level).count()
        predefined_dictionaries.append({
            'id': f'global_{level}',
            'name': f'المستوى {level}',
            'description': f'كلمات اللغة الإنجليزية الأساسية للمستوى {level} (CEFR)',
            'word_count': word_count
        })

    # 2. قواميس المستخدم المرفوعة
    user_dictionaries_db = g.current_user.dictionaries.filter_by(is_active=True).all()

    user_dictionaries = []
    for user_dict in user_dictionaries_db:
        word_count = user_dict.words.count()
        user_dictionaries.append({
            'id': user_dict.id,
            'name': user_dict.name,
            'upload_date': user_dict.created_at.strftime('%Y-%m-%d'),
            'word_count': word_count
        })

    return render_template('browse_dictionaries.html',
                            app_name="VocaMind",
                            predefined_dictionaries=predefined_dictionaries,
                            user_dictionaries=user_dictionaries)

# ----------------------------------------------------
# مسار عرض القاموس (مع ترقيم الصفحات)
# ----------------------------------------------------

@tools_bp.route('/dictionary_view/<dictionary_id>')
@login_required
def dictionary_view(dictionary_id):
    """عرض محتوى قاموس محدد (سواء كان Global أو User) مع ترقيم الصفحات."""

    page = request.args.get('page', 1, type=int)
    words = []
    dictionary_info = {}
    pagination = None

    # تحديد نوع القاموس (Global أو User)
    if isinstance(dictionary_id, str) and dictionary_id.startswith('global_'):
        # معالجة القواميس الجاهزة
        try:
            level = dictionary_id.split('_')[1]
        except IndexError:
            flash('معرف القاموس الجاهز غير صالح.', 'error')
            return redirect(url_for('tools.browse_dictionaries'))

        dictionary_info = {
            'id': dictionary_id,
            'name': f'المستوى {level}',
            'source_lang_name': 'إنجليزية',
            'target_lang_name': 'عربية'
        }

        # استعلام الكلمات مع ترقيم الصفحات
        pagination = GlobalWord.query.filter_by(level=level).order_by(GlobalWord.english_word).paginate(
            page=page, per_page=WORDS_PER_PAGE, error_out=False
        )

        # **التصحيح السابق:** تم تغيير w.arabic_word إلى w.translation
        words = [{'term': w.english_word, 'translation': w.translation} for w in pagination.items]

    else:
        # معالجة قواميس المستخدم المرفوعة
        try:
            dict_id = int(dictionary_id)
        except ValueError:
            flash('معرف القاموس غير صالح.', 'error')
            return redirect(url_for('tools.browse_dictionaries'))

        user_dict = UserDictionary.query.get_or_404(dict_id)

        if user_dict.user_id != g.current_user.id:
            flash('ليس لديك صلاحية الوصول لهذا القاموس.', 'error')
            return redirect(url_for('tools.browse_dictionaries'))

        # إعداد بيانات القاموس
        dictionary_info = {
            'id': user_dict.id,
            'name': user_dict.name,
            'source_lang_name': getattr(user_dict, 'source_language', 'الإنجليزية (افتراضي)'),
            'target_lang_name': getattr(user_dict, 'target_language', 'العربية (افتراضي)')
        }

        # استعلام الكلمات مع ترقيم الصفحات
        pagination = user_dict.words.order_by(UserWord.english_word).paginate(
            page=page, per_page=WORDS_PER_PAGE, error_out=False
        )

        # تحويل البيانات (باستخدام w.translation الذي يعمل لقواميس المستخدم)
        words = [{'term': w.english_word, 'translation': w.translation} for w in pagination.items]


    return render_template('dictionary_view.html',
                            app_name="VocaMind",
                            dictionary=dictionary_info,
                            words=words,
                            pagination=pagination)

# ====================================================
# مسارات مولد الجمل (Sentence Generator)
# ====================================================

@tools_bp.route('/generate_sentence', methods=['GET'])
def sentence_generator_page():
    """عرض صفحة مولّد الجمل."""
    return render_template('sentence_generator.html', app_name="VocaMind")

@tools_bp.route('/generate_sentence_api', methods=['POST'])
def generate_sentence_api():
    """نقطة نهاية (API) لتوليد الجمل باستخدام Gemini مع منطق إعادة المحاولة."""

    data = request.get_json()
    word = data.get('word')
    level = data.get('level', 'B1')
    count = data.get('count', 5)

    # التحقق من المدخلات
    if not word:
        return jsonify({'success': False, 'message': 'الرجاء إدخال كلمة.'}), 400

    if gemini_client is None:
        return jsonify({'success': False, 'message': 'خدمة المولد غير متاحة حالياً.'}), 503

    MAX_RETRIES = 3
    delay = 1 # تأخير أولي بالثواني

    for attempt in range(MAX_RETRIES):
        try:
            # إرشادات النظام لضمان استجابة JSON منظمة وخالية من الترجمة
            system_instruction_text = (
                "You are an expert language tutor. Your task is to generate a specified number of short, "
                "clear, educational English sentences using the provided word/topic. "
                "The sentences MUST be strictly appropriate for the given CEFR level and only in English. "
                "Respond ONLY with a JSON array of strings containing the generated sentences."
            )

            user_prompt = (
                f"Generate exactly {count} sentences in English. "
                f"The sentences must use or be about the word/topic: '{word}'. "
                f"Ensure the complexity is suitable for CEFR level: {level}. For example: [\"Sentence 1\", \"Sentence 2\"]"
            )

            generation_config = types.GenerateContentConfig(
                system_instruction=system_instruction_text,
                response_mime_type="application/json",
                response_schema=types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(type=types.Type.STRING)
                )
            )

            response = gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=user_prompt,
                config=generation_config
            )

            # تحليل استجابة JSON
            sentences_json_string = response.text.strip()
            sentences = json.loads(sentences_json_string)

            if not isinstance(sentences, list):
                raise ValueError("API did not return a list of sentences.")

            return jsonify({'success': True, 'sentences': sentences}), 200

        except Exception as e:
            error_message = str(e)
            print(f"Gemini API Error in sentence generation (Attempt {attempt + 1}/{MAX_RETRIES}): {error_message}")

            # تحديد الأخطاء القابلة لإعادة المحاولة (مثل 503 أو 429)
            is_retryable = "503" in error_message or "overloaded" in error_message or "429" in error_message

            if attempt < MAX_RETRIES - 1 and is_retryable:
                time.sleep(delay)
                delay *= 2 # تأخير أُسّي
                continue
            else:
                # إذا كانت المحاولة الأخيرة أو الخطأ غير قابل لإعادة المحاولة
                return jsonify({'success': False, 'message': f'حدث خطأ أثناء الاتصال بالنموذج أو معالجة البيانات بعد {MAX_RETRIES} محاولات. (الخطأ: {error_message})'}), 500

# ====================================================
# مسارات المترجم (Translator)
# ====================================================

@tools_bp.route('/translator')
def translator_page():
    """عرض صفحة المترجم."""
    return render_template('translator.html', app_name="VocaMind")

@tools_bp.route('/translate_api', methods=['POST'])
def translate_api():
    """نقطة نهاية (API) للترجمة باستخدام Gemini مع منطق إعادة المحاولة."""

    data = request.get_json()
    text = data.get('text')
    source_lang = data.get('source', 'auto')
    target_lang = data.get('target', 'ar')

    if not text:
        return jsonify({'success': False, 'message': 'الرجاء إدخال نص للترجمة.'}), 400

    if gemini_client is None:
        return jsonify({'success': False, 'message': 'خدمة المولد غير متاحة حالياً.'}), 503

    # بناء إرشادات النموذج
    system_instruction_text = (
        "You are an expert, fluent, and highly accurate translator. "
        "Your only task is to translate the provided text to the target language. "
        "Do not add any explanations, notes, or extra commentary. "
        "Respond ONLY with the translated text."
    )

    # تحويل رموز اللغة إلى أسماء لغات واضحة للنموذج
    lang_map = {'en': 'English', 'ar': 'Arabic', 'auto': 'Source Language'}

    source_name = lang_map.get(source_lang, 'Source Language')
    target_name = lang_map.get(target_lang, 'Target Language')

    user_prompt = f"Translate the following text from {source_name} to {target_name}: \n\n{text}"

    # إيقاف إخراج الـ JSON وإرجاع النص العادي
    generation_config = types.GenerateContentConfig(
        system_instruction=system_instruction_text,
    )

    MAX_RETRIES = 3
    delay = 1

    for attempt in range(MAX_RETRIES):
        try:
            response = gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=user_prompt,
                config=generation_config
            )

            # إرجاع النص المترجم مباشرة
            translated_text = response.text.strip()

            if not translated_text:
                raise Exception("API returned an empty translation.")

            return jsonify({'success': True, 'translation': translated_text}), 200

        except Exception as e:
            error_message = str(e)
            print(f"Gemini API Error in translation (Attempt {attempt + 1}/{MAX_RETRIES}): {error_message}")

            is_retryable = "503" in error_message or "overloaded" in error_message or "429" in error_message

            if attempt < MAX_RETRIES - 1 and is_retryable:
                time.sleep(delay)
                delay *= 2
                continue
            else:
                return jsonify({'success': False, 'message': f'حدث خطأ أثناء الاتصال بالنموذج أو معالجة البيانات بعد {MAX_RETRIES} محاولات. (الخطأ: {error_message})'}), 500

# ----------------------------------------------------
# مسار ترجمة الكلمات الفورية (يستخدم في صفحة القراءة)
# ----------------------------------------------------

@tools_bp.route('/translate-word', methods=['POST'])
@login_required
def translate_word_api():
    """
    نقطة نهاية (API) لترجمة كلمة إنجليزية:
    1. يبحث عنها في قاعدة البيانات GlobalWord أولاً.
    2. إذا لم يجدها، يستخدم Gemini للترجمة الشاملة مع منطق إعادة المحاولة.
    """
    data = request.get_json()
    word = data.get('word', '').strip().lower()

    if not word:
        return jsonify({'success': False, 'message': 'الرجاء إدخال كلمة للترجمة.'}), 400

    # 1. البحث في قاعدة البيانات (GlobalWord)
    global_word = GlobalWord.query.filter_by(english_word=word).first()

    if global_word:
        # إذا وُجدت، نُرجع الترجمة المحلية (نستخدم .translation هنا وهو الاسم الصحيح)
        return jsonify({
            'success': True,
            'source': 'local',
            'word': global_word.english_word,
            'translation': global_word.translation,
            'example': '', # لا يوجد مثال في الجدول العالمي الافتراضي
            'note': f'هذه الكلمة من المستوى {global_word.level}.'
        }), 200

    # 2. إذا لم تُوجد، نستخدم Gemini
    if gemini_client is None:
        return jsonify({'success': False, 'message': 'خدمة المولد غير متاحة حالياً.'}), 503

    MAX_RETRIES = 3
    delay = 1

    for attempt in range(MAX_RETRIES):
        try:
            # إرشادات النظام لضمان استجابة JSON منظمة
            system_instruction_text = (
                "You are an expert lexicographer and language tutor. Your task is to provide a comprehensive "
                "Arabic translation and detailed usage information for the given English word. "
                "Respond ONLY with a JSON object that includes: 'translation' (a core Arabic meaning, e.g., 'اسم: منزل'), "
                "'example' (one clear English example sentence using the word), and 'note' (a brief Arabic note "
                "on its common usage, part of speech, or a related tip)."
            )

            user_prompt = f"Provide a comprehensive Arabic translation for the English word: '{word}'"

            generation_config = types.GenerateContentConfig(
                system_instruction=system_instruction_text,
                response_mime_type="application/json",
                response_schema=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "translation": types.Schema(type=types.Type.STRING),
                        "example": types.Schema(type=types.Type.STRING),
                        "note": types.Schema(type=types.Type.STRING)
                    }
                )
            )

            response = gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=user_prompt,
                config=generation_config
            )

            gemini_data = json.loads(response.text.strip())

            return jsonify({
                'success': True,
                'source': 'gemini',
                'word': word,
                'translation': gemini_data.get('translation', 'لا توجد ترجمة دقيقة.'),
                'example': gemini_data.get('example', ''),
                'note': gemini_data.get('note', 'تم جلب المعلومات من نموذج اللغة.')
            }), 200

        except Exception as e:
            error_message = str(e)
            print(f"Gemini API Error in word translation (Attempt {attempt + 1}/{MAX_RETRIES}): {error_message}")

            is_retryable = "503" in error_message or "overloaded" in error_message or "429" in error_message

            if attempt < MAX_RETRIES - 1 and is_retryable:
                time.sleep(delay)
                delay *= 2
                continue
            else:
                return jsonify({'success': False, 'message': f'حدث خطأ أثناء الاتصال بالنموذج بعد {MAX_RETRIES} محاولات. (الخطأ: {error_message})'}), 500

# ====================================================
# مسارات القراءة (Reading)
# ====================================================

@tools_bp.route('/reading', methods=['GET', 'POST'])
def reading_tool_page():
    """صفحة قائمة نصوص القراءة ونموذج توليد القصص."""

    # جلب المستويات المتاحة
    available_levels_query = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
    available_levels = [level[0] for level in available_levels_query]

    # ------------------------------------
    # 1. معالجة طلب توليد القصة (POST)
    # ------------------------------------
    if request.method == 'POST':
        level = request.form.get('level')

        if not level:
            flash('الرجاء اختيار مستوى لتوليد القصة.', 'error')
        elif gemini_client is None:
            flash('خدمة المولد غير متاحة حالياً.', 'error')
        else:
            MAX_RETRIES = 3
            delay = 1

            for attempt in range(MAX_RETRIES):
                try:
                    # إرشادات لنموذج Gemini
                    prompt = (
                        f"Generate a short educational story (150-200 words) suitable for CEFR level: {level}. "
                        "The story should be engaging and contain vocabulary appropriate for that level. "
                        "Respond with a JSON object containing three fields: 'title_en' (English title), "
                        "'content_en' (English story content), and 'content_ar' (Full Arabic translation). "
                        "ALSO include an array field named 'target_words' which contains 5 to 10 key words "
                        "from the story, each with its Arabic meaning and its part of speech (e.g., Noun, Verb)."
                    )

                    # إعداد Schema لضمان إخراج JSON منظم
                    generation_config = types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "title_en": types.Schema(type=types.Type.STRING),
                                "content_en": types.Schema(type=types.Type.STRING),
                                "content_ar": types.Schema(type=types.Type.STRING),
                                "target_words": types.Schema(
                                    type=types.Type.ARRAY,
                                    items=types.Schema(
                                        type=types.Type.OBJECT,
                                        properties={
                                            "word": types.Schema(type=types.Type.STRING),
                                            "meaning": types.Schema(type=types.Type.STRING),
                                            "type": types.Schema(type=types.Type.STRING)
                                        }
                                    )
                                )
                            }
                        )
                    )

                    response = gemini_client.models.generate_content(
                        model='gemini-2.5-flash',
                        contents=prompt,
                        config=generation_config
                    )

                    generated_data = json.loads(response.text.strip())

                    title_en = generated_data.get('title_en', f'Generated Story ({level})')
                    content_en = generated_data.get('content_en', '')
                    content_ar = generated_data.get('content_ar', 'الترجمة غير متوفرة.')
                    target_words_list = generated_data.get('target_words', [])
                    target_words_json = json.dumps(target_words_list)

                    # حفظ القصة كـ ReadingPassage
                    if g.current_user and g.current_user.is_authenticated:
                        new_passage = ReadingPassage(
                            level=level,
                            title_ar=f'قصة مُولّدة: {title_en}',
                            title_en=title_en,
                            content_en=content_en,
                            content_ar=content_ar,
                            target_words_json=target_words_json
                        )
                        db.session.add(new_passage)
                        db.session.commit()
                        flash('تم توليد وحفظ القصة بنجاح! يمكنك مراجعتها أدناه.', 'success')
                        return redirect(url_for('tools.reading_tool_page'))
                    else:
                        flash('تم توليد القصة بنجاح، لكن يجب تسجيل الدخول لحفظها في قاعدة البيانات.', 'info')
                        return redirect(url_for('tools.reading_tool_page'))

                except Exception as e:
                    error_message = str(e)
                    db.session.rollback()
                    print(f"Gemini API Error in story generation (Attempt {attempt + 1}/{MAX_RETRIES}): {error_message}")

                    is_retryable = "503" in error_message or "overloaded" in error_message or "429" in error_message

                    if attempt < MAX_RETRIES - 1 and is_retryable:
                        time.sleep(delay)
                        delay *= 2
                        continue
                    else:
                        # الخطأ النهائي
                        flash(f'حدث خطأ أثناء التوليد بعد {MAX_RETRIES} محاولات: {error_message}', 'error')
                        break

    # ------------------------------------
    # 2. عرض الصفحة والقائمة (GET)
    # ------------------------------------

    # جلب قطع القراءة المتاحة
    passages = ReadingPassage.query.filter(
        ReadingPassage.level.in_(available_levels)
    ).order_by(ReadingPassage.level, ReadingPassage.id).all()

    passages_by_level = {}
    for level in available_levels:
        passages_by_level[level] = [p for p in passages if p.level == level]

    return render_template('passage_generator.html',
                            app_name="VocaMind",
                            passages_by_level=passages_by_level,
                            available_levels=available_levels)

@tools_bp.route('/reading/view/<int:passage_id>')
def reading_view(passage_id):
    """عرض نص قراءة محدد."""
    passage = ReadingPassage.query.get_or_404(passage_id)

    return render_template('reading_view.html',
                            app_name="VocaMind",
                            passage=passage)