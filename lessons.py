from flask import Blueprint, render_template, request, g, redirect, url_for, flash
# استيرادات SQLAlchemy ستكون متاحة بعد إعداد النموذج
import math
from utils import login_required 

# سيتم تهيئة هذه المتغيرات في دالة init_bp
db = None
PhrasalVerb = None  # نموذج قاعدة البيانات المتوقع للأفعال المركبة
LESSONS_PER_PAGE = 8 

# إنشاء Blueprint
lessons_bp = Blueprint('lessons', __name__, template_folder='templates')

# وظيفة التهيئة لاستقبال الكائنات من app.py
def init_bp(db_instance, PhrasalVerb_model, login_required_func):
    """تهيئة الكائنات المطلوبة من قاعدة البيانات."""
    global db, PhrasalVerb, login_required
    db = db_instance
    PhrasalVerb = PhrasalVerb_model
    login_required = login_required_func


# ====================================================
# مسار مركز الدروس (Lessons Hub)
# ====================================================

@lessons_bp.route('/lessons_hub')
@login_required
def lessons_hub():
    """صفحة مركز الدروس الرئيسية التي تعرض قائمة الدروس المتاحة."""
    
    # قائمة الدروس المتاحة حالياً (يمكن توسيعها لاحقاً)
    available_lessons = [
        {
            'id': 'phrasal_verbs',
            'name': 'الأفعال المركبة (Phrasal Verbs)',
            'description': 'تعلم أهم الأفعال المركبة مع أمثلة وتراجم.',
            # إضافة بيانات افتراضية ليتوافق مع lessons_hub.html
            'level': 'متوسط', 
            'icon': 'fas fa-book-reader' 
        },
        # يمكن إضافة دروس أخرى هنا
    ]
    
    return render_template('lessons_hub.html', 
                            app_name="VocaMind",
                            lessons=available_lessons)

# ====================================================
# مسار عرض الدرس المحدد (مع ترقيم الصفحات)
# ====================================================

@lessons_bp.route('/lesson_view/<lesson_id>')
@login_required
def lesson_view(lesson_id):
    """عرض محتوى درس محدد مع ترقيم الصفحات."""
    
    page = request.args.get('page', 1, type=int)
    lesson_data = {}
    pagination = None
    items = [] # تهيئة قائمة العناصر
    
    # تعريف اسم القالب
    template_name = '' 
    
    # 1. معالجة درس الأفعال المركبة (Phrasal Verbs)
    if lesson_id == 'phrasal_verbs':
        if PhrasalVerb is None:
            flash('عذراً، نموذج الأفعال المركبة غير مهيأ.', 'error')
            return redirect(url_for('lessons.lessons_hub'))

        lesson_data = {
            'id': 'phrasal_verbs',
            'name': 'الأفعال المركبة',
            'model_name': 'PhrasalVerb' # اسم النموذج المستخدم
        }
        
        # استعلام الأفعال المركبة مع ترقيم الصفحات
        pagination = PhrasalVerb.query.order_by(PhrasalVerb.verb).paginate(
            page=page, per_page=LESSONS_PER_PAGE, error_out=False
        )
        
        # تحويل البيانات إلى تنسيق يسهل عرضه في القالب
        # يُفترض أن نموذج PhrasalVerb يحتوي على: verb, translation, example_en, example_ar
        items = [{
            'term': item.verb,
            'translation': item.translation,
            'example_en': item.example_en,
            'example_ar': item.example_ar,
        } for item in pagination.items]
        
        # **** التعديل: استخدام اسم القالب الجديد الذي يدل على الأفعال المركبة ****
        template_name = 'phrasal_verbs_lesson.html'
        
    else:
        # إذا كان معرف الدرس غير معروف
        flash('عذراً، هذا الدرس غير متاح حالياً.', 'error')
        return redirect(url_for('lessons.lessons_hub'))


    return render_template(template_name, 
                            app_name="VocaMind",
                            lesson=lesson_data,
                            items=items,
                            pagination=pagination,
                            lesson_id=lesson_id)
