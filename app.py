import os
import random
import shutil
import re
from datetime import datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, UserMixin, current_user, login_user, logout_user, login_required
from wtforms import StringField, PasswordField, SubmitField, validators
from flask_wtf import FlaskForm
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from sqlalchemy.exc import IntegrityError
from itsdangerous import URLSafeTimedSerializer
from dotenv import load_dotenv
import speech_recognition as sr
from markupsafe import escape
import click
from sqlalchemy import inspect, text
import secrets
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from werkzeug.utils import secure_filename
from flask_mail import Mail

# Load environment variables
load_dotenv()

# Initialize Flask app
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'default-secret-key')

# Configure SERVER_NAME for URL generation in emails
app.config['SERVER_NAME'] = '127.0.0.1:5000'

# Configurable base URL for password reset links
app.config['PASSWORD_RESET_BASE_URL'] = os.getenv('PASSWORD_RESET_BASE_URL', None)

# Database configuration
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///finance.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['GEMINI_API_KEY'] = os.getenv('GEMINI_API_KEY')

# Initialize extensions
db = SQLAlchemy(app)
migrate = Migrate(app, db)

# Initialize token serializer
ts = URLSafeTimedSerializer(app.secret_key)

# Initialize Flask-Login
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Configure upload folder
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'aiexamsystem@gmail.com'  # Your email
app.config['MAIL_PASSWORD'] = 'onipctakmcbwisln'       # Your app password
app.config['MAIL_DEFAULT_SENDER'] = 'aiexamsystem@gmail.com'

# Initialize Flask-Mail
mail = Mail(app)

# Models
class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password = db.Column(db.String(128), nullable=True)
    google_id = db.Column(db.String(128), unique=True, nullable=True)
    reset_token = db.Column(db.String(128), nullable=True)
    reset_token_expires = db.Column(db.DateTime, nullable=True)
    
    transactions = db.relationship('Transaction', backref='user', lazy=True, cascade="all, delete-orphan")
    bills = db.relationship('Bill', backref='user', lazy=True, cascade="all, delete-orphan")
    budgets_created = db.relationship('SharedBudget', foreign_keys='SharedBudget.creator_id', backref='creator', lazy=True)
    budget_memberships = db.relationship('BudgetMember', backref='user', lazy=True, cascade="all, delete-orphan")
    savings_goals = db.relationship('SavingsGoal', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        """Hash and set the user's password."""
        self.password = generate_password_hash(password)

    def check_password(self, password):
        """Check the user's password."""
        return check_password_hash(self.password, password)

class Transaction(db.Model):
    __tablename__ = 'transactions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    type = db.Column(db.String(20), nullable=False)
    is_bill = db.Column(db.Boolean, default=False)
    due_date = db.Column(db.Date)
    repeat_frequency = db.Column(db.String(20))  # 'monthly', 'quarterly', 'yearly', 'none'
    reminder_days_before = db.Column(db.Integer, default=3)

class TransactionHistory(db.Model):
    __tablename__ = 'transaction_history'
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=True)
    date = db.Column(db.DateTime, nullable=False)
    type = db.Column(db.String(20), nullable=False)
    action = db.Column(db.String(20), nullable=False)  # 'update' or 'delete'
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

class Bill(db.Model):
    __tablename__ = 'bills'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    name = db.Column(db.String(100))
    amount = db.Column(db.Float)
    due_date = db.Column(db.Date)
    is_paid = db.Column(db.Boolean, default=False)
    recurrence = db.Column(db.String(20))  # 'weekly', 'monthly', 'once'

class SharedBudget(db.Model):
    __tablename__ = 'shared_budgets'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    total_amount = db.Column(db.Float)
    creator_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    members = db.relationship('BudgetMember', backref='budget', lazy=True, cascade="all, delete-orphan")

class BudgetMember(db.Model):
    __tablename__ = 'budget_members'
    id = db.Column(db.Integer, primary_key=True)
    budget_id = db.Column(db.Integer, db.ForeignKey('shared_budgets.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    spending_limit = db.Column(db.Float)

class SavingsGoal(db.Model):
    __tablename__ = 'savings_goals'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    name = db.Column(db.String(100))
    target_amount = db.Column(db.Float)
    current_amount = db.Column(db.Float, default=0)
    target_date = db.Column(db.Date)
    is_emergency = db.Column(db.Boolean, default=False)

# Forms
class RegistrationForm(FlaskForm):
    username = StringField('Username', [
        validators.DataRequired(),
        validators.Length(min=4, max=25)
    ])
    email = StringField('Email', [
        validators.Optional(),
        validators.Email()
    ])
    password = PasswordField('Password', [
        validators.DataRequired(),
        validators.Length(min=6)
    ])
    confirm_password = PasswordField('Confirm Password', [
        validators.DataRequired(),
        validators.EqualTo('password', message='Passwords must match')
    ])
    submit = SubmitField('Register')

class LoginForm(FlaskForm):
    username = StringField('Username', [validators.DataRequired()])
    password = PasswordField('Password', [validators.DataRequired()])
    submit = SubmitField('Login')

class ResetPasswordForm(FlaskForm):
    password = PasswordField('New Password', [
        validators.DataRequired(),
        validators.Length(min=6)
    ])
    confirm_password = PasswordField('Confirm New Password', [
        validators.DataRequired(),
        validators.EqualTo('password', message='Passwords must match')
    ])
    submit = SubmitField('Reset Password')

# Enhanced expense categories mapping
EXPENSE_CATEGORIES = {
    'Food': ['food', 'restaurant', 'grocery', 'dinner', 'lunch', 'breakfast', 'cafe', 'meal', 'eat'],
    'Transport': ['taxi', 'uber', 'lyft', 'fuel', 'gas', 'transport', 'metro', 'bus', 'train', 'flight'],
    'Shopping': ['shopping', 'clothes', 'electronics', 'store', 'mall', 'amazon', 'flipkart'],
    'Bills': ['bill', 'electricity', 'water', 'internet', 'phone', 'rent', 'mortgage', 'utility'],
    'Entertainment': ['movie', 'concert', 'game', 'netflix', 'spotify', 'music', 'theater'],
    'Health': ['doctor', 'hospital', 'pharmacy', 'medicine', 'clinic'],
    'Education': ['school', 'college', 'course', 'book', 'tuition'],
    'Travel': ['hotel', 'vacation', 'trip', 'flight', 'travel'],
    'Other': []
}

def categorize_expense(description):
    """Categorize expenses using local pattern matching"""
    if not description:
        return 'Other'
    
    description_lower = description.lower()
    
    # Check for exact matches first
    for category, keywords in EXPENSE_CATEGORIES.items():
        if any(f' {kw} ' in f' {description_lower} ' for kw in keywords):
            return category.capitalize()
    
    # Check for partial matches
    for category, keywords in EXPENSE_CATEGORIES.items():
        if any(kw in description_lower for kw in keywords):
            return category.capitalize()
    
    return 'Other'


# User loader
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# Database Initialization Command
@app.cli.command("init-db")
def init_db_command():
    """Initialize the database."""
    with app.app_context():
        db.create_all()
        # Verify tables exist
        try:
            db.session.execute(text("SELECT 1 FROM users LIMIT 1")).fetchone()
            print("Database tables exist")
        except Exception as e:
            if "no such table" in str(e):
                print("Creating database tables...")
                db.drop_all()
                db.create_all()
                print("Database tables created successfully")
            else:
                print(f"Database verification failed: {e}")

def parse_expense_from_voice(text):
    """Parse expense details from voice input without API"""
    # Common patterns for amount detection
    amount_patterns = [
        r'(?:rs|inr|₹)\s*(\d+(?:\.\d{1,2})?)',  # ₹100 or rs100
        r'(\d+(?:\.\d{1,2})?\s*(?:rs|inr|rupees))',  # 100 rupees
        r'\b(\d+)\s*(?:rupees|rupee|inr)\b',  # 10 rupees
        r'₹(\d+(?:\.\d{1,2})?)'  # ₹10.50
    ]
    
    # Number words to numbers
    number_words = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
        'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50,
        'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90,
        'hundred': 100
    }
    
    income_keywords = ['income', 'salary', 'earned', 'received', 'bonus', 'pay', 'payment', 'deposit', 'credit']
    
    amount = None
    description = text
    category = 'Other'
    entry_type = 'expense'
    
    # Try to extract amount
    for pattern in amount_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            amount_str = match.group(1)
            try:
                amount = float(amount_str)
                # Remove amount from description
                description = description.replace(match.group(0), '').strip()
                break
            except ValueError:
                continue
    
    # If no amount found, check for number words
    if amount is None:
        for word, num in number_words.items():
            if word in text.lower():
                amount = num
                description = description.replace(word, '').strip()
                break
    
    # Determine if income or expense based on keywords
    text_lower = text.lower()
    # Check for income keywords first
    if any(keyword in text_lower.split() for keyword in income_keywords):
        entry_type = 'income'
    else:
        entry_type = 'expense'
    
    # Determine category
    category = categorize_expense(description)
    
    return {
        'amount': amount,
        'description': description.strip(),
        'category': category,
        'recognized_text': text,
        'type': entry_type
    }

def parse_financial_entry(text):
    """
    Parse both income and expenses from voice/text input
    Returns: dict with amount, description, type (expense/income), and category
    """
    # Enhanced patterns for amount detection
    amount_patterns = [
        r'(?:rs|inr|₹|€|£|¥)\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)',  # ₹1,000 or €50.00
        r'(\d+(?:,\d{3})*(?:\.\d{1,2})?\s*(?:rs|inr|rupees|rupee|inr|₹|euros|pounds))',
        r'\b(\d+)\s*(?:hundred|thousand|lakh|crore)\b',
        r'₹(?:(\d+(?:\.\d{1,2})?))'
    ]
    
    # Enhanced number words to numbers
    number_words = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
        'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50,
        'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90,
        'hundred': 100, 'thousand': 1000, 'lakh': 100000, 'crore': 10000000,
        'grand': 1000, 'k': 1000  # slang support
    }
    
    # Initialize defaults
    amount = None
    description = text.strip()
    entry_type = 'expense'  # Default to expense
    category = 'Other'
    
    # Detect entry type based on keywords (case insensitive)
    income_phrases = [
        'received', 'earned', 'salary', 'income', 'credited', 
        'payment', 'gift', 'bonus', 'refund', 'dividend'
    ]
    expense_phrases = [
        'spent', 'paid', 'purchase', 'bought', 'expense',
        'bill', 'fee', 'charge', 'cost', 'shopping'
    ]
    
    text_lower = text.lower()
    if any(phrase in text_lower for phrase in income_phrases):
        entry_type = 'income'
    elif any(phrase in text_lower for phrase in expense_phrases):
        entry_type = 'expense'
    
    # Try to extract amount from patterns
    for pattern in amount_patterns:
        matches = re.finditer(pattern, text, re.IGNORECASE)
        for match in matches:
            amount_str = match.group(1).replace(',', '')  # Remove thousands separators
            try:
                amount = float(amount_str)
                description = description.replace(match.group(0), '').strip()
                break
            except ValueError:
                continue
        if amount is not None:
            break
    
    # If no amount found, check for number words
    if amount is None:
        for word, num in number_words.items():
            if re.search(rf'\b{word}\b', text_lower):
                amount = num
                description = re.sub(rf'\b{word}\b', '', description, flags=re.IGNORECASE).strip()
                break
    
    # Special cases for common income types
    income_categories = {
        'salary': 'Salary',
        'interest': 'Interest',
        'gift': 'Gift',
        'bonus': 'Bonus',
        'dividend': 'Dividend',
        'refund': 'Refund'
    }
    
    if entry_type == 'income':
        category = 'Other Income'
        for keyword, cat in income_categories.items():
            if keyword in text_lower:
                category = cat
                break
    else:
        # Expense categorization
        category = categorize_expense(description)
    
    # Clean up description
    description = re.sub(r'\s+', ' ', description).strip()
    
    return {
        'amount': amount,
        'description': description,
        'type': entry_type,
        'category': category,
        'recognized_text': text
    }

def send_reset_email(user):
    """Send password reset email using SMTP directly for better error handling"""
    reset_url = url_for('reset_password', token=user.reset_token, _external=True)
    subject = "Password Reset Request"
    body = f"""To reset your password, visit the following link:
{reset_url}

This link will expire in 1 hour. If you didn't request a password reset, please ignore this email.
"""
    success = send_email(user.email, subject, body)
    if success:
        app.logger.info(f"Password reset email sent to {user.email}")
    else:
        app.logger.error(f"Failed to send password reset email to {user.email}")
    return success

def calculate_next_due_date(current_date, frequency):
    if frequency == 'weekly':
        return current_date + timedelta(days=7)
    elif frequency == 'monthly':
        return current_date + timedelta(days=30)
    elif frequency == 'yearly':
        return current_date + timedelta(days=365)
    return current_date

def initialize_database():
    with app.app_context():
        inspector = inspect(db.engine)
        if not inspector.has_table("users"):
            print("Initializing database...")
            db.create_all()

def validate_password(password):
    """Validate password strength according to common security requirements"""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"
    if not re.search(r'[A-Z]', password):
        return False, "Password must contain at least one uppercase letter"
    if not re.search(r'[a-z]', password):
        return False, "Password must contain at least one lowercase letter"
    if not re.search(r'[0-9]', password):
        return False, "Password must contain at least one number"
    if not re.search(r'[^A-Za-z0-9]', password):
        return False, "Password must contain at least one special character"
    return True, "Password is valid"

# Routes
@app.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        if user and check_password_hash(user.password, form.password.data):
            login_user(user)
            flash('Login successful!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(url_for('dashboard'))
        flash('Invalid username or password', 'error')
    
    return render_template('login.html', form=form)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = RegistrationForm()
    if form.validate_on_submit():
        try:
            hashed_pw = generate_password_hash(form.password.data)
            user = User(
                username=form.username.data,
                password=hashed_pw,
                email=form.email.data
            )
            db.session.add(user)
            db.session.commit()
            flash('Registration successful! Please login.', 'success')
            return redirect(url_for('login'))
        except IntegrityError:
            db.session.rollback()
            flash('Username or email already exists', 'error')
    
    return render_template('register.html', form=form)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('home'))

@app.route('/dashboard')
@login_required
def dashboard():
    # Get transactions for current user
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).limit(10).all()
    
    # Get bills
    bills = Bill.query.filter_by(user_id=current_user.id, is_paid=False).order_by(Bill.due_date).all()
    
    # Calculate totals
    income = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == current_user.id,
        Transaction.type == 'income'
    ).scalar() or 0
    
    expenses = db.session.query(db.func.sum(Transaction.amount)).filter(
        Transaction.user_id == current_user.id,
        Transaction.type == 'expense'
    ).scalar() or 0
    
    balance = income - expenses
    
    # Get savings goals
    savings_goals = SavingsGoal.query.filter_by(user_id=current_user.id).all()
    
    # Calculate expenses by category
    expense_categories_query = db.session.query(
        Transaction.category,
        db.func.sum(Transaction.amount).label('total')
    ).filter(
        Transaction.user_id == current_user.id,
        Transaction.type == 'expense'
    ).group_by(Transaction.category).all()
    
    expense_categories = [{'category': cat, 'total': total} for cat, total in expense_categories_query]
    
    # Generate spending insights (improved example)
    spending_insights = []
    if expenses > 1000:
        spending_insights.append(f"Your total expenses are ₹{expenses:.2f}. Consider reviewing your spending habits.")
    if income > 0 and expenses > income:
        spending_insights.append(f"Your expenses (₹{expenses:.2f}) exceed your income (₹{income:.2f}). Try to reduce spending.")
    if expenses <= 1000 and (income == 0 or expenses <= income):
        spending_insights.append(f"Your expenses (₹{expenses:.2f}) are within your income. Keep up the good work!")
    
    return render_template(
        'dashboard.html',
        transactions=transactions,
        bills=bills,
        income=income,
        expenses=expenses,
        balance=balance,
        savings_goals=savings_goals,
        expense_categories=expense_categories,
        spending_insights=spending_insights
    )

@app.route('/transactions')
@login_required
def view_transactions():
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all()
    return render_template('transactions.html', transactions=transactions)

@app.route('/add_transaction', methods=['GET', 'POST'])
@login_required
def add_transaction():
    if request.method == 'POST':
        try:
            category = request.form.get('category', '')
            if category == 'Other':
                custom_category = request.form.get('custom_category', '').strip()
                if custom_category:
                    category = custom_category
                else:
                    flash('Please specify a custom category when selecting Other.', 'error')
                    return redirect(url_for('add_transaction'))
            
            transaction = Transaction(
                user_id=current_user.id,
                amount=float(request.form['amount']),
                category=category,
                description=request.form.get('description', ''),
                type=request.form['type'],
                date=datetime.strptime(request.form['date'], '%Y-%m-%d'),
                is_bill='is_bill' in request.form,
                due_date=datetime.strptime(request.form['due_date'], '%Y-%m-%d') if 'is_bill' in request.form else None,
                repeat_frequency=request.form.get('repeat_frequency', 'none') if 'is_bill' in request.form else None
            )
            db.session.add(transaction)
            db.session.commit()
            flash('Transaction added successfully!', 'success')
            return redirect(url_for('dashboard'))
        except ValueError:
            flash('Invalid amount or date format', 'error')
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding transaction: {str(e)}', 'error')
    
    return render_template('add_transaction.html')

@app.route('/delete_transaction/<int:transaction_id>', methods=['POST'])
@login_required
def delete_transaction(transaction_id):
    transaction = Transaction.query.filter_by(id=transaction_id, user_id=current_user.id).first()
    if transaction:
        # Save to history before deletion
        history = TransactionHistory(
            transaction_id=transaction.id,
            user_id=transaction.user_id,
            amount=transaction.amount,
            category=transaction.category,
            description=transaction.description,
            date=transaction.date,
            type=transaction.type,
            action='delete',
            timestamp=datetime.utcnow()
        )
        db.session.add(history)
        db.session.delete(transaction)
        db.session.commit()
        flash('Transaction deleted successfully', 'success')
    else:
        flash('Transaction not found', 'error')
    return redirect(url_for('dashboard'))

@app.route('/transaction_history')
@login_required
def transaction_history():
    history = TransactionHistory.query.filter_by(user_id=current_user.id).order_by(TransactionHistory.timestamp.desc()).all()
    return render_template('history.html', history=history)

@app.route('/add_bill', methods=['GET', 'POST'])
@login_required
def add_bill():
    if request.method == 'POST':
        try:
            bill = Bill(
                user_id=current_user.id,
                name=request.form['name'],
                amount=float(request.form['amount']),
                due_date=datetime.strptime(request.form['due_date'], '%Y-%m-%d').date(),
                recurrence=request.form['recurrence']
            )
            db.session.add(bill)
            db.session.commit()
            flash('Bill added successfully!', 'success')
            return redirect(url_for('dashboard'))
        except ValueError:
            flash('Invalid amount or date format', 'error')
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding bill: {str(e)}', 'error')
    
    return render_template('add_bill.html')

@app.route('/mark_bill_paid/<int:bill_id>', methods=['POST'])
@login_required
def mark_bill_paid(bill_id):
    bill = Bill.query.filter_by(id=bill_id, user_id=current_user.id).first()
    if bill:
        if bill.recurrence != 'once':
            # Create next bill for recurring payments
            new_due_date = calculate_next_due_date(bill.due_date, bill.recurrence)
            new_bill = Bill(
                user_id=current_user.id,
                name=bill.name,
                amount=bill.amount,
                due_date=new_due_date,
                recurrence=bill.recurrence
            )
            db.session.add(new_bill)
        
        # Create a transaction record
        transaction = Transaction(
            user_id=current_user.id,
            amount=bill.amount,
            category='Bills',
            description=f"Payment for {bill.name}",
            type='expense',
            date=datetime.utcnow().date()
        )
        db.session.add(transaction)
        
        db.session.delete(bill)
        db.session.commit()
        flash('Bill marked as paid', 'success')
    else:
        flash('Bill not found', 'error')
    return redirect(url_for('dashboard'))

@app.route('/savings', methods=['GET', 'POST'])
@login_required
def savings_goals():
    if request.method == 'POST':
        try:
            goal = SavingsGoal(
                user_id=current_user.id,
                name=request.form['name'],
                target_amount=float(request.form['target_amount']),
                target_date=datetime.strptime(request.form['target_date'], '%Y-%m-%d').date(),
                is_emergency='is_emergency' in request.form
            )
            db.session.add(goal)
            db.session.commit()
            flash('Savings goal created!', 'success')
            return redirect(url_for('savings_goals'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating goal: {str(e)}', 'error')
    
    goals = SavingsGoal.query.filter_by(user_id=current_user.id).all()
    return render_template('savings.html', goals=goals)

@app.route('/add_to_savings/<int:goal_id>', methods=['POST'])
@login_required
def add_to_savings(goal_id):
    try:
        amount = float(request.form.get('amount'))
        goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first()
        
        if not goal:
            return jsonify({'error': 'Goal not found'}), 404
        
        # Create a transaction for the savings
        transaction = Transaction(
            user_id=current_user.id,
            amount=amount,
            category='Savings',
            description=f"Deposit to {goal.name}",
            type='expense',
            date=datetime.utcnow().date()
        )
        db.session.add(transaction)
        
        # Update the goal
        goal.current_amount += amount
        db.session.commit()
        
        return jsonify({
            'success': True,
            'progress': (goal.current_amount / goal.target_amount) * 100,
            'current': goal.current_amount
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
    
def generate_token():
    """Generate a secure token for password reset"""
    return secrets.token_urlsafe(32)

from flask_mail import Message

from flask import request

def send_reset_email(user):
    """Send password reset email using Flask-Mail"""
    base_url = app.config.get('PASSWORD_RESET_BASE_URL')
    if base_url:
        base_url = base_url.rstrip('/')
        reset_url = base_url + url_for('reset_password', token=user.reset_token)
    else:
        reset_url = request.host_url.rstrip('/') + url_for('reset_password', token=user.reset_token)
    app.logger.info(f"Generated password reset URL: {reset_url}")
    subject = "Password Reset Request"
    body = f"""To reset your password, visit the following link:
{reset_url}

This link will expire in 1 hour. If you didn't request a password reset, please ignore this email.
"""
    msg = Message(subject=subject, recipients=[user.email], body=body)
    try:
        mail.send(msg)
        app.logger.info(f"Password reset email sent to {user.email}")
        return True
    except Exception as e:
        app.logger.error(f"Failed to send password reset email to {user.email}: {e}")
        return False

def send_email(to, subject, body):
    """Send email using Flask-Mail"""
    msg = Message(subject=subject, recipients=[to], body=body)
    try:
        mail.send(msg)
        app.logger.info(f"Email sent to {to}")
        return True
    except Exception as e:
        app.logger.error(f"Failed to send email to {to}: {e}")
        return False
    
@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        app.logger.debug(f"Forgot password requested for email: {email}")
        user = User.query.filter_by(email=email).first()
        
        if user:
            try:
                # Generate reset token and set expiration
                user.reset_token = generate_token()
                user.reset_token_expires = datetime.utcnow() + timedelta(hours=1)
                db.session.commit()
                app.logger.debug(f"Reset token generated for user {user.username}: {user.reset_token}")
                
                # Send reset email
                if send_reset_email(user):
                    flash('Password reset link sent to your email', 'success')
                    app.logger.info(f"Password reset email sent to {user.email}")
                else:
                    flash('Failed to send email. Please try again later.', 'danger')
                    app.logger.error(f"Failed to send password reset email to {user.email}")
                
                return redirect(url_for('login'))
            except Exception as e:
                db.session.rollback()
                app.logger.error(f"Password reset error: {e}")
                flash('Error processing your request. Please try again.', 'danger')
        
        # Always show the same message (security best practice)
        flash('If an account with that email exists, a reset link has been sent', 'info')
        return redirect(url_for('forgot_password'))
    
    return render_template('forgot_password.html')

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    app.logger.debug(f"Reset password called with token: {token}")
    user = User.query.filter_by(reset_token=token).first()
    app.logger.debug(f"User fetched for token: {user}")
    
    # Check if token exists and isn't expired
    if not user or user.reset_token_expires < datetime.utcnow():
        flash('Invalid or expired reset link.', 'danger')
        app.logger.warning(f"Invalid or expired reset link for token: {token}")
        return redirect(url_for('forgot_password'))
    
    if request.method == 'POST':
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        app.logger.debug(f"Password and confirm_password received: {password}, {confirm_password}")
        app.logger.debug(f"Form token received: {request.form.get('token')}")
        
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            app.logger.warning("Passwords do not match")
            return render_template('reset_password.html', token=token)
        
        is_valid, msg = validate_password(password)
        if not is_valid:
            flash(msg, 'danger')
            app.logger.warning(f"Password validation failed: {msg}")
            return render_template('reset_password.html', token=token)
        
        app.logger.debug(f"Password hash before update: {user.password}")
        # Update password and clear reset token
        user.set_password(password)
        app.logger.debug(f"Password hash after update: {user.password}")
        user.reset_token = None
        user.reset_token_expires = None
        try:
            db.session.commit()
            app.logger.info("Password updated and committed successfully")
        except Exception as e:
            db.session.rollback()
            app.logger.error(f"Error updating password: {e}")
            flash('An error occurred while updating your password. Please try again.', 'danger')
            return render_template('reset_password.html', token=token)
        
        flash('Your password has been updated! You can now log in.', 'success')
        return redirect(url_for('login'))
    
    return render_template('reset_password.html',token=token)

@app.route('/test_email')
def test_email():
    try:
        msg = Message(
            "Test Email from Flask",
            recipients=["recipient@example.com"],  # Change to your email
            body="This is a test email from your Flask application"
        )
        mail.send(msg)
        return "Email sent successfully!"
    except Exception as e:
        return f"Failed to send email: {str(e)}"
    
@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)

@app.route('/upload_voice', methods=['POST'])
@login_required
def upload_voice():
    if 'audio' not in request.files:
        return jsonify({'success': False, 'error': 'No audio file provided'}), 400
    
    audio_file = request.files['audio']
    if audio_file.filename == '':
        return jsonify({'success': False, 'error': 'No selected file'}), 400
    
    try:
        # Save temporary audio file
        filename = secure_filename(f"voice_{current_user.id}_{datetime.now().timestamp()}.wav")
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        audio_file.save(filepath)
        
        # Initialize speech recognizer
        r = sr.Recognizer()
        
        try:
            with sr.AudioFile(filepath) as source:
                r.adjust_for_ambient_noise(source, duration=0.5)
                audio_data = r.record(source)
                text = r.recognize_google(audio_data, language='en-US')
        except sr.UnknownValueError:
            return jsonify({'success': False, 'error': 'Could not understand audio'}), 400
        except sr.RequestError as e:
            return jsonify({
                'success': False, 
                'error': 'Speech recognition unavailable offline. Please type your expense.'
            }), 503
        
        # Process the recognized text locally
        result = parse_expense_from_voice(text)
        
        if result['amount'] is None:
            return jsonify({
                'success': False,
                'error': 'Could not detect amount. Please specify like "500 rupees for groceries"',
                'recognized_text': text
            }), 400
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if 'filepath' in locals() and os.path.exists(filepath):
            os.remove(filepath)


def parse_income_from_voice(text):
    """Specialized parser for income entries"""
    income_keywords = ['received', 'earned', 'salary', 'income', 'credited', 'payment', 'gift', 'bonus']
    
    # Default result for income
    result = {
        'amount': None,
        'description': '',
        'category': 'Other Income',
        'type': 'income',
        'recognized_text': text
    }
    
    # Amount patterns (focus on income patterns)
    amount_patterns = [
        r'(?:rs|inr|₹)\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)',
        r'(\d+(?:,\d{3})*(?:\.\d{1,2})?\s*(?:rs|inr|rupees))',
        r'\b(\d+)\s*(?:hundred|thousand|lakh|crore)\b'
    ]
    
    # Try to extract amount
    for pattern in amount_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                amount_str = match.group(1).replace(',', '')
                result['amount'] = float(amount_str)
                break
            except ValueError:
                continue
    
    # Extract description (remove amount and keywords)
    description = text
    for pattern in amount_patterns:
        description = re.sub(pattern, '', description, flags=re.IGNORECASE)
    
    for word in income_keywords:
        description = re.sub(rf'\b{word}\b', '', description, flags=re.IGNORECASE)
    
    result['description'] = re.sub(r'\s+', ' ', description).strip()
    
    # Detect specific income categories
    income_categories = {
        'salary': 'Salary',
        'freelance': 'Freelance',
        'bonus': 'Bonus',
        'gift': 'Gift',
        'investment': 'Investment'
    }
    
    for keyword, category in income_categories.items():
        if keyword in text.lower():
            result['category'] = category
            break
    
    return result           

@app.route('/save_voice_expense', methods=['POST'])
@login_required
def save_voice_expense():
    data = request.get_json()
    app.logger.info(f"save_voice_expense called with data: {data}")
    
    try:
        # Validate input
        if not data or 'amount' not in data or 'description' not in data:
            app.logger.error("Invalid data received in save_voice_expense")
            return jsonify({'success': False, 'error': 'Invalid data'}), 400
        
        # Determine type, default to expense
        entry_type = data.get('type', 'expense')
        if entry_type not in ['expense', 'income']:
            entry_type = 'expense'
        
        app.logger.info(f"Saving transaction with type: {entry_type}")
        
        # Normalize category to capitalize first letter
        category = data.get('category', categorize_expense(data['description']))
        if category:
            category = category.capitalize()
        else:
            category = 'Other'
        
        # Create transaction
        transaction = Transaction(
            user_id=current_user.id,
            amount=float(data['amount']),
            category=category,
            description=data['description'],
            type=entry_type,
            date=datetime.utcnow().date()
        )
        
        db.session.add(transaction)
        db.session.commit()
        
        app.logger.info(f"Transaction saved successfully: {transaction.id}")
        
        return jsonify({
            'success': True,
            'message': f'{entry_type.capitalize()} added successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error saving transaction: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500
    
@app.route('/process_financial_entry', methods=['POST'])
@login_required
def process_financial_entry():
    """Handle both voice and text input for expenses/income"""
    if 'audio' in request.files:  # Voice input
        audio_file = request.files['audio']
        filename = secure_filename(f"voice_{current_user.id}_{datetime.now().timestamp()}.wav")
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        audio_file.save(filepath)
        
        try:
            r = sr.Recognizer()
            with sr.AudioFile(filepath) as source:
                audio = r.record(source)
                text = r.recognize_google(audio)
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)
    else:  # Text input
        data = request.get_json()
        text = data.get('text', '')
    
    try:
        result = parse_financial_entry(text)
        
        if result['amount'] is None:
            return jsonify({
                'success': False,
                'error': 'Could not detect amount. Try: "2000 salary" or "500 for groceries"',
                'recognized_text': text
            }), 400
        
        return jsonify({
            'success': True,
            'data': result,
            'message': f"Recognized as {result['type']}"
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    
@app.route('/add_expense', methods=['GET', 'POST'])
@login_required
def add_expense():
    if request.method == 'POST':
        try:
            # Validate required fields
            if not all(field in request.form for field in ['amount', 'category', 'date']):
                flash('Please fill all required fields', 'error')
                return redirect(url_for('add_expense'))
            
            # Convert and validate amount
            try:
                amount = float(request.form['amount'])
                if amount <= 0:
                    raise ValueError("Amount must be positive")
            except ValueError:
                flash('Please enter a valid positive number for amount', 'error')
                return redirect(url_for('add_expense'))
            
            # Validate date
            try:
                expense_date = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
                if expense_date > datetime.utcnow().date():
                    flash("Expense date cannot be in the future", 'error')
                    return redirect(url_for('add_expense'))
            except ValueError:
                flash('Please enter a valid date (YYYY-MM-DD)', 'error')
                return redirect(url_for('add_expense'))
            
            # Normalize category to capitalize first letter
            category = request.form['category']
            if category:
                category = category.capitalize()
            else:
                category = 'Other'
            
            # Create transaction
            transaction = Transaction(
                user_id=current_user.id,
                amount=amount,
                category=category,
                description=request.form.get('description', ''),
                type='expense',
                date=expense_date
            )
            
            db.session.add(transaction)
            db.session.commit()
            flash('Expense added successfully!', 'success')
            return redirect(url_for('dashboard'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'An error occurred: {str(e)}', 'error')
            app.logger.error(f"Error adding expense: {str(e)}")
    
    # Get categories
    categories = sorted(['Food', 'Transport', 'Entertainment', 'Bills', 'Shopping', 'Other'])
    return render_template('add_expense.html', categories=categories)

@app.template_filter('inr')
def usd_to_inr(value):
    return value * 83.38  # Convert USD to INR

@app.before_request
def backup_database():
    if not os.path.exists('backups'):
        os.makedirs('backups')
    if random.random() < 0.1:  # 10% chance to backup
        shutil.copy2('finance.db', f'backups/finance_{datetime.now().strftime("%Y%m%d_%H%M%S")}.db')

@app.before_request
def check_db_schema():
    if not hasattr(check_db_schema, '_checked'):
        with app.app_context():
            inspector = inspect(db.engine)
            if not inspector.has_table('users'):
                db.create_all()
        check_db_schema._checked = True

@app.route('/process_text', methods=['POST'])
@login_required
def process_text():
    data = request.get_json()
    if not data or 'text' not in data:
        return jsonify({'success': False, 'error': 'No text provided'}), 400
    
    try:
        result = parse_expense_from_voice(data['text'])
        
        if result['amount'] is None:
            return jsonify({
                'success': False,
                'error': 'Could not detect amount. Please specify like "500 rupees for groceries"',
                'recognized_text': data['text']
            }), 400
        
        return jsonify({
            'success': True,
            'data': result
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/add_voice_entry', methods=['GET'])
@login_required
def add_voice_entry():
    return render_template('add_voice_entry.html')

@app.route('/add_income_voice', methods=['GET'])
@login_required
def add_income_voice():
    return render_template('add_voice_income.html')

@app.route('/save_entry', methods=['POST'])
@login_required
def save_entry():
    try:
        data = request.get_json()
        
        entry = Transaction(
            user_id=current_user.id,
            amount=data['amount'],
            description=data['description'],
            type=data['type'],
            category=data['category'],
            date=datetime.strptime(data['date'], '%Y-%m-%d').date()
        )
        
        db.session.add(entry)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Entry saved successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/test_update_password', methods=['POST'])
def test_update_password():
    data = request.get_json()
    username = data.get('username')
    new_password = data.get('new_password')
    if not username or not new_password:
        return jsonify({'success': False, 'error': 'Username and new_password are required'}), 400
    user = User.query.filter_by(username=username).first()
    if not user:
        return jsonify({'success': False, 'error': 'User not found'}), 404
    user.set_password(new_password)
    try:
        db.session.commit()
        return jsonify({'success': True, 'message': 'Password updated successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    initialize_database()
    # Bind to all interfaces to allow external access if needed
    app.run( debug=True)
