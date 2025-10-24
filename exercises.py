from flask import Blueprint, render_template, request, jsonify, url_for, flash, g, redirect, session
import random
import json
import os

from utils import login_required

db = None
GlobalWord = None
User = None
UserDictionary = None
UserWord = None
Sentence = None # تمت الإضافة لنموذج الجمل
get_words_for_practice = None

exercises_bp = Blueprint('exercises', __name__, template_folder='templates')

def init_bp(db_instance, GlobalWord_model, User_model, UserDictionary_model, UserWord_model, Sentence_model, get_words_func):
    global db, GlobalWord, User, UserDictionary, UserWord, Sentence, get_words_for_practice
    db = db_instance
    GlobalWord = GlobalWord_model
    User = User_model
    UserDictionary = UserDictionary_model
    UserWord = UserWord_model
    Sentence = Sentence_model # يجب التأكد من تمرير نموذج الجمل هنا
    get_words_for_practice = get_words_func

# ----------------------------------------------------
# مسارات التمارين الرئيسية
# ----------------------------------------------------

@exercises_bp.route('/')
def exercises_list():
    """صفحة قائمة التمارين."""
    return render_template('exercises_list.html', app_name="VocaMind")


# ----------------------------------------------------
# دوال مساعدة
# ----------------------------------------------------

# دالة مساعدة لاسترجاع أسئلة اختبار المفردات بناءً على قائمة معرفات الكلمات
def _get_quiz_questions_by_ids(word_ids):
    """جلب الكلمات وتوليد أسئلة اختبار المفردات بناءً على قائمة ID محددة."""
    if not word_ids:
        return []

    # جلب الكلمات من قاعدة البيانات بناءً على الـ IDs
    words = GlobalWord.query.filter(GlobalWord.id.in_(word_ids)).all()
    
    # جلب جميع الترجمات لإنشاء خيارات خاطئة (تحسين: يمكن جلبها مرة واحدة)
    all_translations = [t[0] for t in db.session.query(GlobalWord.translation).distinct().all()]
    
    questions = []
    for word in words:
        correct_translation = word.translation
        wrong_translations = list(set([t for t in all_translations if t != correct_translation]))
        
        # اختيار 3 خيارات خاطئة عشوائياً
        options = random.sample(wrong_translations, min(3, len(wrong_translations)))
        options.append(correct_translation)
        random.shuffle(options)

        questions.append({
            'word_id': word.id,
            'english_word': word.english_word,
            'options': options,
            'correct_answer': correct_translation
        })
    
    # خلط الأسئلة قبل إعادتها
    random.shuffle(questions)
    return questions

# دالة مساعدة لاسترجاع بيانات المطابقة بناءً على قائمة معرفات الكلمات
def _get_matching_data_by_ids(word_ids):
    """جلب الكلمات وتجهيز قوائم المطابقة بناءً على قائمة ID محددة."""
    if not word_ids:
        return None, None # تم تصحيح الإرجاع

    # جلب الكلمات من قاعدة البيانات بناءً على الـ IDs
    words = GlobalWord.query.filter(GlobalWord.id.in_(word_ids)).all()
    
    # يجب أن نستخدم Word ID كـ match_id لكي يتمكن الـ JS من إرسال المطابقات بناءً على Word ID الفعلي
    english_list = [{'id': w.id, 'text': w.english_word} for w in words]
    arabic_list = [{'id': w.id, 'text': w.translation, 'match_id': w.id} for w in words]

    # تخزين الكلمات الأصلية ومعرفاتها في الجلسة للمقارنة لاحقاً في matching_check
    word_map = {w.id: {'english': w.english_word, 'arabic': w.translation} for w in words}
    session['matching_word_map'] = word_map

    random.shuffle(english_list)
    random.shuffle(arabic_list)

    return english_list, arabic_list


# دالة مساعدة لتوليد الأسئلة الأولية (تم تحديثها)
def _generate_exercise_words(level, num_words, from_user_dict, dictionary_name):
    """جلب الكلمات الأولية لتبدأ الجولة الأولى."""
    
    if from_user_dict and (not g.current_user or not g.current_user.is_authenticated):
        flash("الرجاء تسجيل الدخول لاستخدام قواميسك المخصصة.", "warning")
        return None, None
    
    user_id = g.current_user.id if g.current_user and g.current_user.is_authenticated else None

    words = get_words_for_practice(
        db, GlobalWord, User, UserDictionary, level,
        user_id=user_id,
        num_words=num_words,
        from_user_dict=from_user_dict,
        dictionary_name=dictionary_name
    )

    if not words:
        flash("عذراً، لم يتم العثور على كلمات كافية في هذا المستوى أو القاموس.", "error")
        return None, None

    word_ids = [w.id for w in words]
    
    return words, word_ids

# دوال مساعدة لتمرين تنظيم الكلمات (Sentence Ordering)
def _generate_exercise_sentences(level, num_sentences):
    """جلب الجمل الأولية لتبدأ جولة تمرين تنظيم الكلمات."""
    # ملاحظة: حاليًا لا ندعم قواميس المستخدم للجمل، لذا نركز على Global Sentence
    sentences = Sentence.query.filter_by(level=level).limit(num_sentences).all()
    
    if not sentences:
        flash("عذراً، لم يتم العثور على جمل كافية في هذا المستوى.", "error")
        return None, None
        
    sentence_ids = [s.id for s in sentences]
    random.shuffle(sentences) # خلط الجمل
    return sentences, sentence_ids

def _prepare_sentence_question(sentence):
    """تجهيز الجملة للعبة (تقسيم الكلمات وخلطها)."""
    # **تم التعديل والتصحيح (النهائي): استخدام english_sentence بناءً على كود التهيئة**
    clean_sentence = sentence.english_sentence.strip() 
    
    # تقسيم الجملة إلى كلمات (بناءً على المسافات)
    words = clean_sentence.split()
    
    # خلط الكلمات
    shuffled_words = words[:]
    random.shuffle(shuffled_words)
    
    return {
        'id': sentence.id,
        'original_sentence': clean_sentence,
        'shuffled_words': shuffled_words
    }

def _normalize_sentence(sentence):
    """لتنظيف الجملة قبل المقارنة: أحرف صغيرة وإزالة المسافات الزائدة."""
    sentence = sentence.lower()
    # إزالة علامات الترقيم الأساسية (يتم تبسيطها لغرض المقارنة في التمرين)
    # يمكن ترك النقطة والفاصلة إذا كانت جزء أساسي من الكلمات، ولكن هنا سنزيلها لتبسيط المقارنة
    normalized_sentence = sentence.replace('.', '').replace(',', '').replace('?', '').replace('!', '').replace('"', '').replace("'", "")
    # إزالة المسافات المتعددة
    return " ".join(normalized_sentence.split())

# ----------------------------------------------------
# التمرين الأول: اختبار المفردات (Multiple Choice)
# ----------------------------------------------------

@exercises_bp.route('/vocabulary_test', methods=['GET', 'POST'])
def vocabulary_test():
    """التمرين الأول: اختبار المفردات - تهيئة الجلسة وبدء الاختبار أو عرض صفحة الاختيار."""

    if request.method == 'POST':
        try:
            level = request.form.get('level')
            num_words = int(request.form.get('num_words', 10))
            from_user_dict = request.form.get('from_user_dict') == 'on'
            dictionary_name = request.form.get('dictionary_name')
        except Exception:
            flash('خطأ في معالجة بيانات الطلب.', 'error')
            return redirect(url_for('exercises.vocabulary_test'))

        # استدعاء الدالة المساعدة
        words, all_word_ids = _generate_exercise_words(level, num_words, from_user_dict, dictionary_name)
        if not words:
            return redirect(url_for('exercises.vocabulary_test'))
        
        questions = _get_quiz_questions_by_ids(all_word_ids)

        # ----------------------------------------------------
        # معالجة ناجحة للـ POST: تخزين حالة الجلسة وإعادة التوجيه
        # ----------------------------------------------------
        # نحفظ كل الكلمات الأصلية ومعرفات الكلمات التي تنتظر الإجابة
        session['quiz_state'] = {
            'exercise_type': 'quiz', # لتحديد نوع التمرين
            'all_word_ids': all_word_ids, # قائمة معرفات كل الكلمات في هذا الاختبار
            'remaining_word_ids': all_word_ids[:], # الكلمات التي لم تتم الإجابة عليها بعد في هذه الجولة
            'incorrect_word_ids': [] # الكلمات التي تمت الإجابة عليها خطأ في الجولة السابقة
        }
        session['quiz_questions'] = questions # أسئلة الجولة الحالية
        session['quiz_index'] = 0
        session['quiz_results'] = [] # لتجميع نتائج الجولة الحالية فقط

        session['quiz_dictionary_name'] = dictionary_name # حفظ اسم القاموس

        # الانتقال إلى صفحة عرض السؤال الأول
        return redirect(url_for('exercises.take_quiz'))


    # ----------------------------------------------------
    # منطق GET (عرض صفحة اختيار القاموس)
    # ----------------------------------------------------
    available_levels = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
    available_levels = [level[0] for level in available_levels]

    user_dictionaries = []
    original_dictionaries = []

    for level in available_levels:
        word_count = db.session.query(GlobalWord).filter_by(level=level).count()
        if word_count > 0:
            original_dictionaries.append({
                'level': level,
                'name': f'المستوى: {level}',
                'word_count': word_count
            })

    if g.current_user and g.current_user.is_authenticated:
        user_dictionaries = [
            {
                'id': d.id,
                'name': d.name,
                'word_count': UserWord.query.filter_by(dictionary_id=d.id).count()
            } for d in g.current_user.dictionaries.filter_by(is_active=True).all()
        ]

    # استخدام ملف الـ HTML الجديد: vocabulary_select.html
    return render_template('vocabulary_select.html',
                            app_name="VocaMind",
                            original_dictionaries=original_dictionaries,
                            user_dictionaries=user_dictionaries)

@exercises_bp.route('/take_quiz', methods=['GET', 'POST'])
def take_quiz():
    """عرض السؤال الحالي من اختبار المفردات (صفحة واحدة)."""
    questions = session.get('quiz_questions')
    quiz_index = session.get('quiz_index', 0)
    quiz_state = session.get('quiz_state')

    if not questions or not quiz_state:
        flash("لم يتم تهيئة اختبار. الرجاء البدء من جديد.", 'error')
        return redirect(url_for('exercises.vocabulary_test'))

    if request.method == 'POST':
        user_answer = request.form.get('user_answer')
        current_question = questions[quiz_index]
        is_correct = (user_answer == current_question['correct_answer'])
        word_id = current_question['word_id']

        # 1. تسجيل نتيجة السؤال الحالي
        results = session.get('quiz_results', [])
        results.append({
            'question': current_question,
            'user_answer': user_answer,
            'is_correct': is_correct
        })
        session['quiz_results'] = results

        # 2. تحديث حالة الاختبار (الكلمات المتبقية/الخاطئة)
        if is_correct:
            flash("✅ إجابة صحيحة!", 'success') # إضافة flash
            # إذا كانت الإجابة صحيحة
            if word_id in quiz_state['remaining_word_ids']:
                # يتم إزالتها من الكلمات التي لم تتم الإجابة عليها بعد
                quiz_state['remaining_word_ids'].remove(word_id)
            # وإذا كانت كلمة مراجعة، يتم إزالتها من قائمة الأخطاء لعدم تكرارها
            if word_id in quiz_state['incorrect_word_ids']:
                quiz_state['incorrect_word_ids'].remove(word_id)
        else:
            flash(f"❌ إجابة خاطئة! الصحيح هو: {current_question['correct_answer']}", 'error') # إضافة flash
            # إذا كانت الإجابة خاطئة، نضيفها إلى قائمة الأخطاء لتظهر في الجولة التالية
            if word_id not in quiz_state['incorrect_word_ids']:
                quiz_state['incorrect_word_ids'].append(word_id)
                
        session['quiz_state'] = quiz_state # حفظ الحالة المحدثة
        session['quiz_index'] = quiz_index + 1
        quiz_index += 1

        # 3. التحقق من نهاية الجولة الحالية (الأسئلة المعروضة في هذه الجولة)
        if quiz_index >= len(questions):
            # نهاية الجولة: يتم الانتقال لصفحة النتائج
            session['last_round_results'] = session.pop('quiz_results')

            session.pop('quiz_questions')
            session.pop('quiz_index')

            return redirect(url_for('exercises.quiz_results'))

        # إذا لم ينته الاختبار، أعد التوجيه إلى نفس المسار ليعرض السؤال التالي
        return redirect(url_for('exercises.take_quiz'))


    if quiz_index < len(questions):
        # منطق GET: عرض السؤال الحالي
        current_question = questions[quiz_index]
        
        progress = f"{quiz_index + 1} / {len(questions)}"
        
        return render_template('take_quiz.html',
                               app_name="VocaMind",
                               question=current_question,
                               progress=progress)

    # في حالة نادرة
    return redirect(url_for('exercises.quiz_results'))


@exercises_bp.route('/quiz_results')
def quiz_results():
    """عرض نتائج جولة اختبار المفردات (النتائج المؤقتة)."""
    last_round_results = session.pop('last_round_results', None)
    dictionary_name = session.get('quiz_dictionary_name', 'غير محدد')
    quiz_state = session.get('quiz_state')

    if last_round_results is None or not quiz_state or quiz_state.get('exercise_type') != 'quiz': # التحقق من نوع التمرين
        flash("لم يتم العثور على نتائج اختبار أو حالة الاختبار غير موجودة.", 'warning')
        return redirect(url_for('exercises.vocabulary_test'))

    # تحليل نتائج الجولة الأخيرة
    total_questions = len(last_round_results)
    correct_answers = sum(1 for r in last_round_results if r['is_correct'])
    score_percentage = (correct_answers / total_questions) * 100 if total_questions > 0 else 0
    
    # حساب الحالة النهائية
    is_quiz_finished = not (quiz_state['remaining_word_ids'] or quiz_state['incorrect_word_ids'])
    
    # مجموع الكلمات المتبقية للمراجعة في الجولة القادمة
    next_round_count = len(quiz_state['remaining_word_ids']) + len(quiz_state['incorrect_word_ids'])
    
    # حفظ الأخطاء التي حصلت في الجولة الأخيرة فقط للعرض في هذه الصفحة
    incorrect_in_round = [r for r in last_round_results if not r['is_correct']]

    return render_template('quiz_results.html',
                            app_name="VocaMind",
                            results=incorrect_in_round, # نعرض الأخطاء فقط
                            total=total_questions,
                            correct=correct_answers,
                            score=score_percentage,
                            dictionary_name=dictionary_name,
                            is_finished=is_quiz_finished,
                            next_round_count=next_round_count)


# مسار جديد: لمعالجة الضغط على زر "إعادة التمرين/متابعة"
@exercises_bp.route('/continue_quiz', methods=['POST'])
def continue_quiz():
    """تهيئة الجولة التالية من اختبار المفردات بالكلمات المتبقية والكلمات الخاطئة."""
    quiz_state = session.get('quiz_state')
    
    if not quiz_state or quiz_state.get('exercise_type') != 'quiz': # التحقق من نوع التمرين
        flash("انتهت جلسة الاختبار أو حدث خطأ.", 'error')
        return redirect(url_for('exercises.vocabulary_test'))

    # 1. تجميع الـ IDs للجولة القادمة: الكلمات المتبقية + الكلمات الخاطئة
    next_round_ids = quiz_state['remaining_word_ids'] + quiz_state['incorrect_word_ids']
    
    if not next_round_ids:
        # إذا لم تكن هناك كلمات متبقية أو خاطئة، يجب أن نكون قد انتهينا
        flash("تهانينا! لقد أكملت جميع الكلمات بنجاح.", 'success')
        session.pop('quiz_state')
        session.pop('quiz_dictionary_name')
        return redirect(url_for('exercises.vocabulary_test'))

    # 2. توليد أسئلة الجولة الجديدة
    new_questions = _get_quiz_questions_by_ids(next_round_ids)
    
    # 3. تحديث الجلسة
    session['quiz_questions'] = new_questions
    session['quiz_index'] = 0
    session['quiz_results'] = []
    
    # 4. إعادة التوجيه لبدء الجولة الجديدة
    flash(f"جولة مراجعة جديدة تبدأ بـ {len(new_questions)} كلمة.", 'info')
    return redirect(url_for('exercises.take_quiz'))

# ----------------------------------------------------
# التمرين الثاني: المطابقة (Matching)
# ----------------------------------------------------
@exercises_bp.route('/matching')
def matching_start():
    """عرض صفحة اختيار القاموس والمستوى لتمرين المطابقة."""
    available_levels = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
    available_levels = [level[0] for level in available_levels]

    user_dictionaries = []
    original_dictionaries = []
    NUM_WORDS = 6 # عدد الكلمات ثابت لهذا التمرين

    for level in available_levels:
        word_count = db.session.query(GlobalWord).filter_by(level=level).count()
        if word_count >= NUM_WORDS: # يجب أن يكون هناك ما يكفي من الكلمات
            original_dictionaries.append({
                'level': level,
                'name': f'المستوى: {level}',
                'word_count': word_count
            })

    if g.current_user and g.current_user.is_authenticated:
        user_dictionaries = [
            {
                'id': d.id,
                'name': d.name,
                'word_count': UserWord.query.filter_by(dictionary_id=d.id).count()
            } for d in g.current_user.dictionaries.filter_by(is_active=True).all()
        ]

    # استخدام ملف الـ HTML الجديد: matching_start.html
    return render_template('matching_start.html',
                            app_name="VocaMind",
                            original_dictionaries=original_dictionaries,
                            user_dictionaries=user_dictionaries)

@exercises_bp.route('/matching/generate', methods=['POST'])
def matching_generate():
    """توليد كلمات المطابقة (الجولة الأولى) وبدء التمرين."""
    try:
        level = request.form.get('level')
        num_words = int(request.form.get('num_words', 6))
        from_user_dict = request.form.get('from_user_dict') == 'on'
        dictionary_name = request.form.get('dictionary_name')
    except Exception:
        flash('خطأ في معالجة بيانات الطلب.', 'error')
        return redirect(url_for('exercises.matching_start'))
        
    words, all_word_ids = _generate_exercise_words(level, num_words, from_user_dict, dictionary_name)
    if not words:
        return redirect(url_for('exercises.matching_start'))

    # ----------------------------------------------------
    # معالجة ناجحة للـ POST: تخزين حالة الجلسة وإعادة التوجيه
    # ----------------------------------------------------
    session['matching_state'] = {
        'exercise_type': 'matching', # لتحديد نوع التمرين
        'all_word_ids': all_word_ids,
        'remaining_word_ids': all_word_ids[:], 
        'incorrect_word_ids': []
    }
    session['matching_dictionary_name'] = dictionary_name # حفظ اسم القاموس
    session['current_matching_round_count'] = len(all_word_ids) # عدد الكلمات في هذه الجولة

    # تجهيز بيانات المطابقة
    english_list, arabic_list = _get_matching_data_by_ids(all_word_ids)
    
    return render_template('matching_exercise.html',
                            app_name="VocaMind",
                            english_words=english_list,
                            arabic_words=arabic_list)


@exercises_bp.route('/matching/check', methods=['POST'])
def matching_check():
    """التحقق من نتائج تمرين المطابقة (الجولة الحالية)."""
    user_matches = request.json.get('matches') # [{english_id: 1, arabic_id: 1}]
    quiz_state = session.get('matching_state')
    word_map = session.pop('matching_word_map', None) # الكلمات التي تم عرضها في الجولة الحالية

    if not user_matches or not quiz_state or not word_map:
        return jsonify({'success': False, 'message': 'انتهت جلسة الاختبار أو لا توجد بيانات مطابقة.'})

    results = []
    incorrect_word_ids_in_round = []
    correct_count = 0
    
    # 1. التحقق من مطابقة المستخدم
    for match in user_matches:
        english_id = int(match['english_id'])
        arabic_id = int(match['arabic_id'])
        
        # المطابقة الصحيحة هي عندما يتطابق الـ ID للكلمة الإنجليزية مع الـ ID للترجمة العربية (استخدمنا ID الكلمة بدلاً من Match_ID)
        is_correct = (english_id == arabic_id)
        
        # 2. تحديث حالة الاختبار
        if is_correct:
            correct_count += 1
            # إذا كانت الإجابة صحيحة
            if english_id in quiz_state['remaining_word_ids']:
                quiz_state['remaining_word_ids'].remove(english_id)
            if english_id in quiz_state['incorrect_word_ids']:
                quiz_state['incorrect_word_ids'].remove(english_id)
        else:
            # إذا كانت الإجابة خاطئة، نضيفها لقائمة الأخطاء
            if english_id not in quiz_state['incorrect_word_ids']:
                incorrect_word_ids_in_round.append(english_id)
        
        # تجميع نتائج الجولة لعرضها في صفحة النتائج
        results.append({
            'english_word': word_map.get(english_id, {}).get('english', 'N/A'),
            'correct_translation': word_map.get(english_id, {}).get('arabic', 'N/A'),
            'is_correct': is_correct
        })

    # 3. دمج الأخطاء الجديدة مع الأخطاء التي تنتظر المراجعة
    quiz_state['incorrect_word_ids'].extend(incorrect_word_ids_in_round)
    quiz_state['incorrect_word_ids'] = list(set(quiz_state['incorrect_word_ids'])) # إزالة التكرار
    
    session['matching_state'] = quiz_state # حفظ الحالة المحدثة
    session['last_matching_results'] = {
        'results': results,
        'correct_count': correct_count,
        'total_count': session.pop('current_matching_round_count'), # عدد الأسئلة في الجولة المنتهية
        'incorrect_ids_in_round': incorrect_word_ids_in_round # التعديل الجديد
    }

    return jsonify({'success': True, 'redirect': url_for('exercises.matching_results')})


@exercises_bp.route('/matching/results')
def matching_results():
    """عرض نتائج جولة تمرين المطابقة (النتائج المؤقتة)."""
    last_round_data = session.pop('last_matching_results', None)
    dictionary_name = session.get('matching_dictionary_name', 'غير محدد')
    quiz_state = session.get('matching_state')

    if not last_round_data or not quiz_state or quiz_state.get('exercise_type') != 'matching': # التحقق من نوع التمرين
        flash("لم يتم العثور على نتائج اختبار أو حالة الاختبار غير موجودة.", 'warning')
        return redirect(url_for('exercises.matching_start'))

    # تحليل نتائج الجولة الأخيرة
    correct_count = last_round_data['correct_count']
    total_count = last_round_data['total_count']
    
    # قائمة بمعرفات الكلمات الخاطئة في هذه الجولة فقط
    incorrect_ids_in_round = last_round_data.get('incorrect_ids_in_round', [])
    
    # استرجاع الكلمات الخاطئة بالـ ID مباشرة من قاعدة البيانات 
    incorrect_words_from_db = []
    if incorrect_ids_in_round:
        words = GlobalWord.query.filter(GlobalWord.id.in_(incorrect_ids_in_round)).all()
        incorrect_words_from_db = [
            {
                'english_word': w.english_word,
                'correct_translation': w.translation,
                'is_correct': False 
            } for w in words
        ]

    # حساب الحالة النهائية
    is_quiz_finished = not (quiz_state['remaining_word_ids'] or quiz_state['incorrect_word_ids'])
    
    # مجموع الكلمات المتبقية للمراجعة في الجولة القادمة
    next_round_count = len(quiz_state['remaining_word_ids']) + len(quiz_state['incorrect_word_ids'])
    
    return render_template('matching_results.html',
                            app_name="VocaMind",
                            # استخدام البيانات المسترجعة من قاعدة البيانات بدلاً من results['results']
                            incorrect_results=incorrect_words_from_db,
                            total_count=total_count,
                            correct_count=correct_count,
                            dictionary_name=dictionary_name,
                            is_finished=is_quiz_finished,
                            next_round_count=next_round_count)

# مسار جديد: لمعالجة الضغط على زر "إعادة تمرين المطابقة/متابعة"
@exercises_bp.route('/continue_matching', methods=['POST'])
def continue_matching():
    """تهيئة الجولة التالية من تمرين المطابقة بالكلمات المتبقية والكلمات الخاطئة."""
    quiz_state = session.get('matching_state')
    
    if not quiz_state or quiz_state.get('exercise_type') != 'matching': # التحقق من نوع التمرين
        flash("انتهت جلسة الاختبار أو حدث خطأ.", 'error')
        return redirect(url_for('exercises.matching_start'))

    # 1. تجميع الـ IDs للجولة القادمة: الكلمات المتبقية + الكلمات الخاطئة
    next_round_ids = quiz_state['remaining_word_ids'] + quiz_state['incorrect_word_ids']
    
    if not next_round_ids:
        flash("تهانينا! لقد أكملت جميع كلمات المطابقة بنجاح.", 'success')
        session.pop('matching_state')
        session.pop('matching_dictionary_name')
        return redirect(url_for('exercises.matching_start'))

    # 2. توليد بيانات الجولة الجديدة
    english_list, arabic_list = _get_matching_data_by_ids(next_round_ids)
    
    # 3. تحديث الجلسة
    session['current_matching_round_count'] = len(next_round_ids)
    
    # 4. إعادة التوجيه لبدء الجولة الجديدة
    flash(f"جولة مراجعة جديدة تبدأ بـ {len(next_round_ids)} كلمة.", 'info')
    
    return render_template('matching_exercise.html',
                            app_name="VocaMind",
                            english_words=english_list,
                            arabic_words=arabic_list)

# ----------------------------------------------------
# التمرين الثالث: الإملاء (Spelling)
# ----------------------------------------------------
@exercises_bp.route('/spelling', methods=['GET', 'POST'])
def spelling_start():
    """عرض صفحة اختيار القاموس والمستوى لتمرين الإملاء والبدء."""
    available_levels = db.session.query(GlobalWord.level).distinct().order_by(GlobalWord.level).all()
    available_levels = [level[0] for level in available_levels]
    
    user_dictionaries = []
    original_dictionaries = []
    NUM_WORDS = 10 # الافتراضي للإملاء

    # منطق جلب القواميس لصفحة الاختيار
    for level in available_levels:
        word_count = db.session.query(GlobalWord).filter_by(level=level).count()
        if word_count >= NUM_WORDS: 
            original_dictionaries.append({
                'level': level,
                'name': f'المستوى: {level}',
                'word_count': word_count
            })

    if g.current_user and g.current_user.is_authenticated:
        user_dictionaries = [
            {
                'id': d.id,
                'name': d.name,
                'word_count': UserWord.query.filter_by(dictionary_id=d.id).count()
            } for d in g.current_user.dictionaries.filter_by(is_active=True).all()
        ]

    if request.method == 'POST':
        # منطق بدء التمرين (POST)
        try:
            level = request.form.get('level')
            num_words = int(request.form.get('num_words', NUM_WORDS))
            from_user_dict = request.form.get('from_user_dict') == 'on'
            dictionary_name = request.form.get('dictionary_name')
        except Exception:
            flash('خطأ في معالجة بيانات الطلب.', 'error')
            return redirect(url_for('exercises.spelling_start'))
            
        words, all_word_ids = _generate_exercise_words(level, num_words, from_user_dict, dictionary_name)
        if not words:
            return redirect(url_for('exercises.spelling_start'))

        # تجهيز أسئلة الإملاء
        spelling_questions = []
        for word in words:
            spelling_questions.append({
                'word_id': word.id,
                'arabic_translation': word.translation,
                'correct_answer': word.english_word.lower() # تخزين الإجابة الصحيحة بأحرف صغيرة للتحقق
            })
        
        random.shuffle(spelling_questions)
        
        # تخزين حالة الجلسة
        session['spelling_state'] = {
            'exercise_type': 'spelling',
            'all_word_ids': all_word_ids,
            'remaining_word_ids': all_word_ids[:], 
            'incorrect_word_ids': []
        }
        session['spelling_dictionary_name'] = dictionary_name
        session['spelling_questions'] = spelling_questions
        session['spelling_index'] = 0
        session['spelling_results'] = []
        
        return redirect(url_for('exercises.take_spelling'))


    # منطق عرض صفحة الاختيار (GET)
    return render_template('spelling_start.html',
                            app_name="VocaMind",
                            original_dictionaries=original_dictionaries,
                            user_dictionaries=user_dictionaries)

@exercises_bp.route('/spelling/take', methods=['GET', 'POST'])
def take_spelling():
    """عرض السؤال الحالي لتمرين الإملاء والتحقق منه."""
    questions = session.get('spelling_questions')
    spelling_index = session.get('spelling_index', 0)
    quiz_state = session.get('spelling_state')

    if not questions or not quiz_state or quiz_state.get('exercise_type') != 'spelling':
        flash("لم يتم تهيئة اختبار الإملاء. الرجاء البدء من جديد.", 'error')
        return redirect(url_for('exercises.spelling_start'))

    if request.method == 'POST':
        # 1. معالجة الإجابة
        user_answer = request.form.get('user_answer', '').strip().lower()
        current_question = questions[spelling_index]
        correct_answer = current_question['correct_answer']
        is_correct = (user_answer == correct_answer)
        word_id = current_question['word_id']

        # 2. تسجيل النتيجة
        results = session.get('spelling_results', [])
        results.append({
            'question': current_question,
            'user_answer': request.form.get('user_answer', '').strip(), # الحفاظ على حالة الأحرف الأصلية للعرض
            'is_correct': is_correct
        })
        session['spelling_results'] = results
        
        # 3. تحديث حالة الجلسة
        if is_correct:
            flash("✅ أحسنت! إملاء صحيح.", 'success')
            if word_id in quiz_state['remaining_word_ids']:
                quiz_state['remaining_word_ids'].remove(word_id)
            if word_id in quiz_state['incorrect_word_ids']:
                quiz_state['incorrect_word_ids'].remove(word_id)
        else:
            flash(f"❌ خطأ إملائي. الإجابة الصحيحة هي: {current_question['correct_answer'].capitalize()}", 'error')
            if word_id not in quiz_state['incorrect_word_ids']:
                quiz_state['incorrect_word_ids'].append(word_id)
                
        session['spelling_state'] = quiz_state
        session['spelling_index'] = spelling_index + 1
        spelling_index += 1

        # 4. التحقق من نهاية الجولة
        if spelling_index >= len(questions):
            session['last_round_spelling_results'] = session.pop('spelling_results')
            session.pop('spelling_questions')
            session.pop('spelling_index')
            return redirect(url_for('exercises.spelling_results'))

        return redirect(url_for('exercises.take_spelling'))

    # منطق عرض السؤال الحالي (GET)
    if spelling_index < len(questions):
        current_question = questions[spelling_index]
        progress = f"{spelling_index + 1} / {len(questions)}"
        
        # **تم التعديل:** استخدام spelling_exercise.html بدلاً من take_spelling.html
        return render_template('spelling_exercise.html',
                               app_name="VocaMind",
                               question=current_question,
                               progress=progress)

    return redirect(url_for('exercises.spelling_results'))

@exercises_bp.route('/spelling/results')
def spelling_results():
    """عرض نتائج جولة الإملاء."""
    last_round_results = session.pop('last_round_spelling_results', None)
    dictionary_name = session.get('spelling_dictionary_name', 'غير محدد')
    quiz_state = session.get('spelling_state')

    if last_round_results is None or not quiz_state or quiz_state.get('exercise_type') != 'spelling':
        flash("لم يتم العثور على نتائج اختبار أو حالة الاختبار غير موجودة.", 'warning')
        return redirect(url_for('exercises.spelling_start'))

    total_questions = len(last_round_results)
    correct_answers = sum(1 for r in last_round_results if r['is_correct'])
    score_percentage = (correct_answers / total_questions) * 100 if total_questions > 0 else 0
    
    is_quiz_finished = not (quiz_state['remaining_word_ids'] or quiz_state['incorrect_word_ids'])
    next_round_count = len(quiz_state['remaining_word_ids']) + len(quiz_state['incorrect_word_ids'])
    
    incorrect_in_round = [r for r in last_round_results if not r['is_correct']]

    return render_template('spelling_results.html',
                            app_name="VocaMind",
                            results=incorrect_in_round,
                            total=total_questions,
                            correct=correct_answers,
                            score=score_percentage,
                            dictionary_name=dictionary_name,
                            is_finished=is_quiz_finished,
                            next_round_count=next_round_count)

@exercises_bp.route('/continue_spelling', methods=['POST'])
def continue_spelling():
    """تهيئة الجولة التالية من تمرين الإملاء بالكلمات المتبقية والكلمات الخاطئة."""
    quiz_state = session.get('spelling_state')
    
    if not quiz_state or quiz_state.get('exercise_type') != 'spelling':
        flash("انتهت جلسة الاختبار أو حدث خطأ.", 'error')
        return redirect(url_for('exercises.spelling_start'))

    # 1. تجميع الـ IDs للجولة القادمة: الكلمات المتبقية + الكلمات الخاطئة
    next_round_ids = quiz_state['remaining_word_ids'] + quiz_state['incorrect_word_ids']
    
    if not next_round_ids:
        flash("تهانينا! لقد أكملت جميع كلمات الإملاء بنجاح.", 'success')
        session.pop('spelling_state')
        session.pop('spelling_dictionary_name')
        return redirect(url_for('exercises.spelling_start'))

    # 2. توليد أسئلة الجولة الجديدة 
    words = GlobalWord.query.filter(GlobalWord.id.in_(next_round_ids)).all()
    
    new_questions = []
    for word in words:
        new_questions.append({
            'word_id': word.id,
            'arabic_translation': word.translation,
            'correct_answer': word.english_word.lower() 
        })
    
    random.shuffle(new_questions)

    # 3. تحديث الجلسة
    session['spelling_questions'] = new_questions
    session['spelling_index'] = 0
    session['spelling_results'] = []
    
    # 4. إعادة التوجيه لبدء الجولة الجديدة
    flash(f"جولة مراجعة جديدة تبدأ بـ {len(new_questions)} كلمة إملاء.", 'info')
    return redirect(url_for('exercises.take_spelling'))

# ----------------------------------------------------
# التمرين الرابع: تنظيم الكلمات (Sentence Ordering) - مسارات جديدة
# ----------------------------------------------------
@exercises_bp.route('/sentence_order', methods=['GET'])
def sentence_order_start():
    """عرض صفحة اختيار المستوى لتمارين تنظيم الكلمات."""
    # جلب المستويات المتاحة من جدول الجمل
    available_levels = db.session.query(Sentence.level).distinct().order_by(Sentence.level).all()
    available_levels = [level[0] for level in available_levels]
    
    original_dictionaries = []
    NUM_SENTENCES = 10 # الافتراضي

    # منطق جلب القواميس لصفحة الاختيار
    for level in available_levels:
        sentence_count = db.session.query(Sentence).filter_by(level=level).count()
        if sentence_count >= 5: # حد أدنى 5 جمل للبدء
            original_dictionaries.append({
                'level': level,
                'name': f'المستوى: {level}',
                'word_count': sentence_count # في هذه الحالة هو عدد الجمل
            })
            
    # لا حاجة لقواميس المستخدم هنا حالياً، يمكن ترك قائمة فارغة أو عدم تمريرها
    
    return render_template('sentence_order_start.html',
                            app_name="VocaMind",
                            original_dictionaries=original_dictionaries,
                            user_dictionaries=[])

@exercises_bp.route('/sentence_order/generate', methods=['POST'])
def sentence_order_generate():
    """توليد جمل تمرين تنظيم الكلمات وبدء التمرين."""
    NUM_SENTENCES = 10 
    try:
        level = request.form.get('level')
        # استخدمنا 'num_words' في الـ HTML، سنقبله هنا ونستخدمه كـ 'num_sentences'
        num_sentences = int(request.form.get('num_words', NUM_SENTENCES)) 
        num_sentences = max(5, min(30, num_sentences)) # تقييد العدد
        
    except Exception:
        flash('خطأ في معالجة بيانات الطلب.', 'error')
        return redirect(url_for('exercises.sentence_order_start'))
        
    sentences, all_sentence_ids = _generate_exercise_sentences(level, num_sentences)
    if not sentences:
        return redirect(url_for('exercises.sentence_order_start'))

    # تجهيز جميع الأسئلة وحفظها
    all_questions = [_prepare_sentence_question(s) for s in sentences]

    # ----------------------------------------------------
    # تخزين حالة الجلسة
    # ----------------------------------------------------
    session['sentence_order_state'] = {
        'exercise_type': 'sentence_order',
        'level': level,
        'all_sentence_ids': all_sentence_ids, 
        'remaining_sentence_ids': all_sentence_ids[:], 
        'incorrect_sentence_ids': [] 
    }
    session['sentence_order_dictionary_name'] = level # حفظ اسم المستوى
    session['sentence_order_questions'] = all_questions
    session['sentence_order_index'] = 0
    session['sentence_order_results'] = [] 

    # الانتقال لعرض السؤال الأول
    return redirect(url_for('exercises.take_sentence_order'))


@exercises_bp.route('/sentence_order/take', methods=['GET', 'POST'])
def take_sentence_order():
    """عرض السؤال الحالي لتمرين تنظيم الكلمات والتحقق منه."""
    questions = session.get('sentence_order_questions')
    order_index = session.get('sentence_order_index', 0)
    order_state = session.get('sentence_order_state')

    if not questions or not order_state or order_state.get('exercise_type') != 'sentence_order':
        flash("لم يتم تهيئة تمرين تنظيم الكلمات. الرجاء البدء من جديد.", 'error')
        return redirect(url_for('exercises.sentence_order_start'))

    if request.method == 'POST':
        # 1. معالجة الإجابة
        user_sentence = request.form.get('user_sentence', '').strip()
        original_sentence = request.form.get('original_sentence', '').strip()
        current_question = questions[order_index]
        sentence_id = current_question['id']

        # المقارنة النهائية بعد التنظيف
        is_correct = (_normalize_sentence(user_sentence) == _normalize_sentence(original_sentence))

        # 2. تسجيل النتيجة
        results = session.get('sentence_order_results', [])
        results.append({
            'sentence_id': sentence_id,
            'correct_sentence': original_sentence, 
            'user_sentence': user_sentence, 
            'is_correct': is_correct
        })
        session['sentence_order_results'] = results
        
        # 3. تحديث حالة الجلسة
        if is_correct:
            flash("✅ أحسنت! ترتيب صحيح للجملة.", 'success')
            if sentence_id in order_state['remaining_sentence_ids']:
                order_state['remaining_sentence_ids'].remove(sentence_id)
            if sentence_id in order_state['incorrect_sentence_ids']:
                order_state['incorrect_sentence_ids'].remove(sentence_id)
        else:
            flash(f"❌ ترتيب خاطئ. الجملة الصحيحة هي: {original_sentence}", 'error')
            if sentence_id not in order_state['incorrect_sentence_ids']:
                order_state['incorrect_sentence_ids'].append(sentence_id)
                
        session['sentence_order_state'] = order_state
        session['sentence_order_index'] = order_index + 1
        order_index += 1

        # 4. التحقق من نهاية الجولة
        if order_index >= len(questions):
            session['last_round_sentence_order_results'] = session.pop('sentence_order_results')
            session.pop('sentence_order_questions')
            session.pop('sentence_order_index')
            return redirect(url_for('exercises.sentence_order_results'))

        return redirect(url_for('exercises.take_sentence_order'))

    # منطق عرض السؤال الحالي (GET)
    if order_index < len(questions):
        current_question = questions[order_index]
        total_questions = len(questions)
        progress = f"{order_index + 1} / {total_questions}"
        progress_percent = int((order_index / total_questions) * 100)

        return render_template('sentence_order_exercise.html',
                               app_name="VocaMind",
                               current_question=current_question,
                               shuffled_words=current_question['shuffled_words'],
                               progress=progress,
                               progress_percent=progress_percent)

    return redirect(url_for('exercises.sentence_order_results'))


@exercises_bp.route('/sentence_order/results')
def sentence_order_results():
    """عرض نتائج جولة تنظيم الكلمات."""
    last_round_results = session.pop('last_round_sentence_order_results', None)
    level_name = session.get('sentence_order_dictionary_name', 'غير محدد')
    order_state = session.get('sentence_order_state')

    if last_round_results is None or not order_state or order_state.get('exercise_type') != 'sentence_order':
        flash("لم يتم العثور على نتائج اختبار أو حالة الاختبار غير موجودة.", 'warning')
        return redirect(url_for('exercises.sentence_order_start'))

    total_questions = len(last_round_results)
    correct_answers = sum(1 for r in last_round_results if r['is_correct'])
    score_percentage = (correct_answers / total_questions) * 100 if total_questions > 0 else 0
    
    is_finished = not (order_state['remaining_sentence_ids'] or order_state['incorrect_sentence_ids'])
    next_round_count = len(order_state['remaining_sentence_ids']) + len(order_state['incorrect_sentence_ids'])
    
    incorrect_in_round = [r for r in last_round_results if not r['is_correct']]

    return render_template('sentence_order_results.html',
                            app_name="VocaMind",
                            incorrect_in_round=incorrect_in_round,
                            total=total_questions,
                            correct=correct_answers,
                            score=score_percentage,
                            level_name=level_name,
                            is_finished=is_finished,
                            next_round_count=next_round_count)

@exercises_bp.route('/continue_sentence_order', methods=['POST'])
def continue_sentence_order():
    """تهيئة الجولة التالية من تمرين تنظيم الكلمات بالجمل المتبقية والخاطئة."""
    order_state = session.get('sentence_order_state')
    
    if not order_state or order_state.get('exercise_type') != 'sentence_order':
        flash("انتهت جلسة التمرين أو حدث خطأ.", 'error')
        return redirect(url_for('exercises.sentence_order_start'))

    # 1. تجميع الـ IDs للجولة القادمة
    next_round_ids = order_state['remaining_sentence_ids'] + order_state['incorrect_sentence_ids']
    
    if not next_round_ids:
        flash("تهانينا! لقد أكملت جميع الجمل بنجاح.", 'success')
        session.pop('sentence_order_state')
        session.pop('sentence_order_dictionary_name')
        return redirect(url_for('exercises.sentence_order_start'))

    # 2. توليد أسئلة الجولة الجديدة 
    sentences = Sentence.query.filter(Sentence.id.in_(next_round_ids)).all()
    
    new_questions = [_prepare_sentence_question(s) for s in sentences]
    random.shuffle(new_questions)

    # 3. تحديث الجلسة
    session['sentence_order_questions'] = new_questions
    session['sentence_order_index'] = 0
    session['sentence_order_results'] = []
    
    # 4. إعادة التوجيه لبدء الجولة الجديدة
    flash(f"جولة مراجعة جديدة تبدأ بـ {len(new_questions)} جملة.", 'info')
    return redirect(url_for('exercises.take_sentence_order'))