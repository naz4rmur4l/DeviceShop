import random
from datetime import datetime
from flask import Flask, render_template, request, redirect, session, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, login_required, 
    logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

# ==========================================
#           КОНФІГУРАЦІЯ ЗАСТОСУНКУ
# ==========================================

app = Flask(__name__)
app.secret_key = 'secret_key_cursach'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///shop.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
manager = LoginManager(app)
manager.login_view = 'login'


# ==========================================
#           МОДЕЛІ БАЗИ ДАНИХ
# ==========================================

class User(UserMixin, db.Model):
    """Користувачі сайту (Адміни та Клієнти)"""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)  # 0 = Клієнт, 1 = Адмін

class Product(db.Model):
    """Товари магазину"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Integer, nullable=False)
    desc = db.Column(db.String(200), nullable=False)
    image = db.Column(db.String(300), nullable=False)  # Шляхи до фото через кому
    specs = db.Column(db.Text, nullable=True)          # Характеристики текстом
    category = db.Column(db.String(50), nullable=False, default='Інше')
    
    # Зв'язок з відгуками (каскадне видалення)
    reviews = db.relationship('Review', backref='product', lazy=True, cascade="all, delete-orphan")


class Review(db.Model):
    """Відгуки до товарів"""
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    date = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Зв'язки
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user = db.relationship('User', backref='reviews')


class Order(db.Model):
    """Замовлення"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(200), nullable=False)
    total_price = db.Column(db.Integer, nullable=False)
    items_list = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(50), default='Нове')
    date = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Хто замовив (може бути NULL, якщо замовив гість, але ми зберігаємо для авторизованих)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)


@manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ==========================================
#           АВТОРИЗАЦІЯ ТА ПРОФІЛЬ
# ==========================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Реєстрація нового користувача"""
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']

        if User.query.filter_by(email=email).first():
            flash('Така пошта вже зареєстрована!')
            return redirect('/register')
        
        # Перший користувач у базі стає Адміном
        is_admin = (User.query.count() == 0)

        new_user = User(
            username=username, 
            email=email, 
            password=generate_password_hash(password), 
            is_admin=is_admin
        )
        
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        return redirect('/')
    
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Вхід у систему"""
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        
        user = User.query.filter_by(email=email).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect('/')
        else:
            flash('Неправильна пошта або пароль')
            
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    """Вихід з системи"""
    logout_user()
    return redirect('/')


@app.route('/profile')
@login_required
def profile():
    # Знаходимо замовлення ТІЛЬКИ цього користувача
    # order_by(Order.date.desc()) - означає "спочатку нові"
    my_orders = Order.query.filter_by(user_id=current_user.id).order_by(Order.date.desc()).all()
    
    return render_template('profile.html', user=current_user, orders=my_orders)


# ==========================================
#           ПУБЛІЧНА ЧАСТИНА (МАГАЗИН)
# ==========================================

# --- ГОЛОВНА СТОРІНКА (ВИПРАВЛЕНИЙ ПОШУК ДЛЯ УКР МОВИ) ---
@app.route('/')
def home():
    q = request.args.get('q')
    sort_by = request.args.get('sort')
    cat = request.args.get('category')
    
    query = Product.query

    # 1. Фільтрація по категорії (це робимо в базі, бо там точний збіг)
    if cat:
        query = query.filter_by(category=cat)
    
    # 2. Сортування (теж у базі)
    if sort_by == 'cheap':
        query = query.order_by(Product.price.asc())
    elif sort_by == 'expensive':
        query = query.order_by(Product.price.desc())
    else:
        query = query.order_by(Product.id.desc())

    # 3. Отримуємо товари з бази
    products = query.all()

    # 4. ФІЛЬТРАЦІЯ ПОШУКУ ЧЕРЕЗ PYTHON (Тут працює українська мова)
    if q:
        search_term = q.lower() # Перетворюємо запит в малі літери (наприклад "МиШа" -> "миша")
        
        # Створюємо новий список товарів:
        # Залишаємо тільки ті, де пошуковий запит є в назві (теж перетвореній в малі літери)
        products = [p for p in products if search_term in p.name.lower()]

    return render_template('index.html', products=products)


@app.route('/product/<int:id>')
def product_detail(id):
    """Сторінка конкретного товару"""
    product = Product.query.get_or_404(id)
    
    # Пошук схожих товарів (випадкові 4, крім поточного)
    all_other = Product.query.filter(Product.id != id).all()
    
    if len(all_other) >= 4:
        related = random.sample(all_other, 4)
    else:
        related = all_other

    return render_template('product.html', product=product, related=related)


@app.route('/info/<page_name>')
def info(page_name):
    """Інформаційні сторінки (Про нас, Доставка, Контакти)"""
    return render_template('about.html', page=page_name)


# ==========================================
#           КОШИК ТА ЗАМОВЛЕННЯ
# ==========================================

@app.route('/add_to_cart/<int:id>')
def add_to_cart(id):
    """Додавання товару в кошик"""
    if 'cart' not in session:
        session['cart'] = []
        
    session['cart'].append(id)
    session.modified = True
    flash('Товар успішно додано в кошик! 🛒')
    return redirect(request.referrer)


@app.route('/cart')
def cart():
    """Сторінка кошика"""
    if 'cart' not in session or not session['cart']:
        return render_template('cart.html', products=[], total=0)
    
    cart_ids = session['cart']
    # Отримуємо товари з БД за їх ID
    products_in_db = Product.query.filter(Product.id.in_(cart_ids)).all()
    
    display_products = []
    total_price = 0
    
    # Зберігаємо порядок додавання і кількість (для дублікатів)
    for p_id in cart_ids:
        for p in products_in_db:
            if p.id == p_id:
                display_products.append(p)
                total_price += p.price
                break
                
    return render_template('cart.html', products=display_products, total=total_price)


@app.route('/remove_from_cart/<int:id>')
def remove_from_cart(id):
    """Видалення одного екземпляра товару з кошика"""
    if 'cart' in session and id in session['cart']:
        session['cart'].remove(id)
        session.modified = True
    return redirect('/cart')


@app.route('/clear_cart')
def clear_cart():
    """Повне очищення кошика"""
    session.pop('cart', None)
    return redirect('/cart')


@app.route('/checkout', methods=['POST'])
def checkout():
    """Оформлення замовлення (збереження в БД)"""
    if 'cart' not in session or not session['cart']:
        return redirect('/cart')
    
    name = request.form['name']
    phone = request.form['phone']
    address = request.form['address']
    
    # Підготовка даних для замовлення
    cart_ids = session['cart']
    products = Product.query.filter(Product.id.in_(cart_ids)).all()
    total_price = 0
    items_names = []
    
    for p_id in cart_ids:
        for p in products:
            if p.id == p_id:
                total_price += p.price
                items_names.append(p.name)
                break
    
    # Прив'язка до користувача (якщо авторизований)
    u_id = current_user.id if current_user.is_authenticated else None
    
    order = Order(
        name=name, 
        phone=phone, 
        address=address, 
        total_price=total_price, 
        items_list=", ".join(items_names), 
        user_id=u_id
    )
    
    db.session.add(order)
    db.session.commit()
    
    # Очищаємо кошик після покупки
    session.pop('cart', None)
    
    flash('✅ Замовлення оформлено! Чекайте дзвінка.')
    return redirect('/')


# ==========================================
#           ФУНКЦІОНАЛ КОРИСТУВАЧА
# ==========================================

# --- РЕДАГУВАННЯ ВІДГУКУ ---
@app.route('/edit_review/<int:review_id>', methods=['GET', 'POST'])
@login_required
def edit_review(review_id):
    review = Review.query.get_or_404(review_id)

    # Перевірка: редагувати може ТІЛЬКИ автор
    if current_user.id != review.user_id:
        flash('Ви не можете редагувати чужий відгук!')
        return redirect(f'/product/{review.product_id}')

    if request.method == 'POST':
        review.text = request.form['text']
        review.rating = int(request.form['rating'])
        review.date = datetime.utcnow() # Оновлюємо дату на поточну
        
        db.session.commit()
        flash('Ваш відгук оновлено!')
        return redirect(f'/product/{review.product_id}')

    return render_template('edit_review.html', review=review)

@app.route('/create_review/<int:product_id>', methods=['POST'])
@login_required
def create_review(product_id):
    """Створення відгуку до товару"""
    text = request.form['text']
    rating = int(request.form['rating'])
    
    review = Review(
        text=text, 
        rating=rating, 
        product_id=product_id, 
        user_id=current_user.id
    )
    
    db.session.add(review)
    db.session.commit()
    
    flash('Дякуємо за відгук!')
    return redirect(f'/product/{product_id}')


# ==========================================
#           ПАНЕЛЬ АДМІНІСТРАТОРА
# ==========================================

@app.route('/admin')
@login_required
def admin_panel():
    """Головна сторінка адмінки (список замовлень)"""
    if not current_user.is_admin:
        return redirect('/')
    
    orders = Order.query.order_by(Order.date.desc()).all()
    return render_template('admin.html', orders=orders)


@app.route('/update_order_status/<int:id>', methods=['POST'])
@login_required
def update_order_status(id):
    """Зміна статусу замовлення адміном"""
    if not current_user.is_admin:
        return redirect('/')
    
    order = Order.query.get_or_404(id)
    new_status = request.form['status']
    
    order.status = new_status
    db.session.commit()
    
    flash(f'Статус замовлення #{id} оновлено на "{new_status}"')
    return redirect('/admin')


@app.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    """Створення нового товару"""
    if not current_user.is_admin:
        return redirect('/')

    if request.method == 'POST':
        name = request.form['name']
        price = request.form['price']
        desc = request.form['desc']
        image_filename = request.form['image_name']
        specs = request.form['specs']
        category = request.form['category']
        
        # Обробка списку зображень
        images_list = image_filename.split(',')
        full_paths = ["/static/images/" + img.strip() for img in images_list if img.strip()]
        
        product = Product(
            name=name, 
            price=price, 
            desc=desc, 
            image=",".join(full_paths), 
            specs=specs, 
            category=category
        )
        
        db.session.add(product)
        db.session.commit()
        return redirect('/')
        
    return render_template('create.html')


@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    """Редагування товару"""
    if not current_user.is_admin:
        return redirect('/')
        
    product = Product.query.get_or_404(id)
    
    if request.method == 'POST':
        product.name = request.form['name']
        product.price = request.form['price']
        product.desc = request.form['desc']
        product.specs = request.form['specs']
        product.category = request.form['category']
        
        image_filename = request.form['image_name']
        images_list = image_filename.split(',')
        full_paths = []
        for img in images_list:
            clean_name = img.replace('/static/images/', '').strip()
            if clean_name:
                full_paths.append("/static/images/" + clean_name)
        product.image = ",".join(full_paths)
        
        db.session.commit()
        return redirect('/')
        
    return render_template('edit.html', product=product)


@app.route('/delete/<int:id>')
@login_required
def delete(id):
    """Видалення товару"""
    if not current_user.is_admin:
        return redirect('/')
        
    product = Product.query.get_or_404(id)
    db.session.delete(product)
    db.session.commit()
    return redirect('/')

@app.route('/delete_order/<int:id>')
@login_required
def delete_order(id):
    """Видалення замовлення адміном"""
    # 1. Перевірка прав (тільки адмін)
    if not current_user.is_admin:
        return redirect('/')
    
    # 2. Знаходимо замовлення
    order = Order.query.get_or_404(id)
    
    # 3. Видаляємо
    db.session.delete(order)
    db.session.commit()
    
    flash(f'Замовлення #{id} видалено!')
    return redirect('/admin')

@app.route('/delete_review/<int:review_id>')
@login_required
def delete_review(review_id):
    review = Review.query.get_or_404(review_id)
    
    # ПЕРЕВІРКА ПРАВ:
    # Видалити може або АВТОР відгуку, або АДМІН
    if current_user.id == review.user_id or current_user.is_admin:
        try:
            product_id = review.product_id # Запам'ятовуємо ID товару, щоб повернутися назад
            db.session.delete(review)
            db.session.commit()
            flash('Відгук видалено.')
            return redirect(f'/product/{product_id}')
        except:
            flash('Сталася помилка при видаленні.')
            return redirect('/')
    else:
        flash('У вас немає прав видаляти чужі відгуки!')
        return redirect(f'/product/{review.product_id}')


# ==========================================
#           ЗАПУСК ДОДАТКУ
# ==========================================

if __name__ == '__main__':
    with app.app_context():
        db.create_all()  # Створення таблиць БД, якщо їх немає
    app.run(debug=True)