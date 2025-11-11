import os
import joblib
import pandas as pd
import plotly
import plotly.graph_objects as go
import json
# 'session' is needed to manually log in applicants
from flask import Flask, render_template, request, redirect, url_for, flash, session 
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

# --- 1. APP & DB SETUP ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config['SECRET_KEY'] = 'a_very_secret_key_change_this' 
# --- MAKE SURE THIS PASSWORD IS CORRECT ---
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:root@localhost/credit_app_db'

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
# This now points to the OFFICER's login page
login_manager.login_view = 'admin_login' 


# --- 2. LOAD THE ML MODEL ---
MODEL_PATH = os.path.join(BASE_DIR, 'model', 'credit_model.pkl')
try:
    model = joblib.load(MODEL_PATH)
    print("Model loaded successfully.")
except FileNotFoundError:
    print(f"Error: Model file not found at {MODEL_PATH}")
    model = None
except Exception as e:
    print(f"Error loading model: {e}")
    model = None
    
MODEL_FEATURES = [
    'bills_paid_on_time_12m',
    'mobile_age_years',
    'avg_daily_sales',
    'avg_monthly_recharge',
    'avg_bill_amount',
    'is_bill_overdue_30d',
    'days_with_no_sales'
]

# --- 3. DATABASE MODELS (Tables) ---
class Officer(UserMixin, db.Model):
    """User table for loan officers"""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Applicant(UserMixin, db.Model):
    """Applicant table for MSME users"""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    applications = db.relationship('Application', backref='applicant', lazy=True)
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Application(db.Model):
    """Application log table to store all predictions"""
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, server_default=db.func.now())
    applicant_id = db.Column(db.Integer, db.ForeignKey('applicant.id'), nullable=False)
    bills_paid_on_time_12m = db.Column(db.Integer)
    avg_bill_amount = db.Column(db.Float)
    is_bill_overdue_30d = db.Column(db.Integer)
    mobile_age_years = db.Column(db.Integer)
    avg_monthly_recharge = db.Column(db.Float)
    avg_daily_sales = db.Column(db.Float)
    days_with_no_sales = db.Column(db.Integer)
    credit_score = db.Column(db.Integer)
    risk_status = db.Column(db.String(100))
    recommendation = db.Column(db.String(500))

# --- 4. OFFICER LOGIN MANAGEMENT ---
@login_manager.user_loader
def load_user(user_id):
    """Required by Flask-Login to get an OFFICER from session"""
    return Officer.query.get(int(user_id))

# --- 5. ROUTES (Web Pages) ---

# --- NEW: Public Landing Page Route ---
@app.route('/')
def home():
    """Renders the new public landing page."""
    return render_template('landing_page.html')

# --- Applicant Routes ---
@app.route('/register', methods=['GET', 'POST'])
def register():
    """Registration page for new applicants (MSMEs)"""
    if 'applicant_id' in session: # if already logged in, go to form
        return redirect(url_for('apply'))
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        applicant = Applicant.query.filter_by(email=email).first()
        if applicant:
            flash('Email address already registered.', 'danger')
            return redirect(url_for('register'))
        new_applicant = Applicant(name=name, email=email)
        new_applicant.set_password(password)
        db.session.add(new_applicant)
        db.session.commit()
        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Login page for APPLICANTS (MSMEs)"""
    if 'applicant_id' in session:
        return redirect(url_for('apply')) # Send to application form
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        applicant = Applicant.query.filter_by(email=email).first()
        if applicant and applicant.check_password(password):
            session['applicant_id'] = applicant.id
            session['applicant_name'] = applicant.name
            flash('Logged in successfully.', 'success')
            return redirect(url_for('apply')) # Send to application form
        else:
            flash('Invalid email or password.', 'danger')
    return render_template('login.html')

@app.route('/applicant_logout')
def applicant_logout():
    """Logs the current applicant out"""
    session.pop('applicant_id', None)
    session.pop('applicant_name', None)
    flash('You have been logged out.', 'success')
    return redirect(url_for('home')) # Send to public homepage

# --- Officer Routes ---
@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    """Login page for OFFICERS"""
    if current_user.is_authenticated:
        return redirect(url_for('admin_dashboard'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = Officer.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in successfully.', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid username or password.', 'danger')
    return render_template('admin_login.html')

@app.route('/logout')
@login_required 
def logout():
    """Logs the current OFFICER out"""
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('home')) # Send to public homepage

# --- MAIN APPLICATION ROUTES ---
@app.route('/apply') # Renamed from '/index'
def apply():
    """Main page with the input form (for Applicants)"""
    if 'applicant_id' not in session:
        flash('You must be logged in to access this page.', 'warning')
        return redirect(url_for('login'))
    return render_template('index.html')

@app.route('/predict', methods=['POST'])
def predict():
    """Handles the form submission and returns the score"""
    if 'applicant_id' not in session:
        flash('Your session expired. Please log in again.', 'warning')
        return redirect(url_for('login'))
    if model is None:
        flash("Model is not loaded. Cannot make predictions.", "danger")
        return redirect(url_for('apply'))
    try:
        form_data = {
            'bills_paid_on_time_12m': request.form.get('bills_paid_on_time_12m', type=int),
            'avg_bill_amount': request.form.get('avg_bill_amount', type=float),
            'is_bill_overdue_30d': request.form.get('is_bill_overdue_30d', type=int),
            'mobile_age_years': request.form.get('mobile_age_years', type=int),
            'avg_monthly_recharge': request.form.get('avg_monthly_recharge', type=float),
            'avg_daily_sales': request.form.get('avg_daily_sales', type=float),
            'days_with_no_sales': request.form.get('days_with_no_sales', type=int)
        }
        input_df = pd.DataFrame([form_data], columns=MODEL_FEATURES)
        probabilities = model.predict_proba(input_df)
        prob_no_default = probabilities[0][0]
        score = int(prob_no_default * 1000)
        
        if score > 700:
            risk_status = "Low Risk"
            recommendation = "Recommend approval. Loan Amount: High. Interest Rate: Low (14-16%)."
        elif score > 450:
            risk_status = "Medium Risk"
            recommendation = "Recommend manual review. Loan Amount: Medium. Interest Rate: Medium (19-22%)."
        else:
            risk_status = "High Risk"
            recommendation = "Recommend rejection. Loan Amount: Low/None. Interest Rate: High (25%+)."

        new_application = Application(
            applicant_id=session['applicant_id'], 
            credit_score=score,
            risk_status=risk_status,
            recommendation=recommendation,
            **form_data
        )
        db.session.add(new_application)
        db.session.commit()
        flash('Your application has been submitted successfully and is under review.', 'success')
        return redirect(url_for('application_submitted'))
    except Exception as e:
        print(f"Error during prediction: {e}")
        flash(f"An error occurred: {e}", "danger")
        return redirect(url_for('apply'))

@app.route('/application_submitted')
def application_submitted():
    """'Thank You' page after an applicant submits their form."""
    if 'applicant_id' not in session:
        return redirect(url_for('login'))
    return render_template('application_submitted.html')

@app.route('/admin_dashboard')
@login_required 
def admin_dashboard():
    """Shows all applications to the logged-in officer."""
    try:
        all_applications = Application.query.order_by(Application.timestamp.desc()).all()
    except Exception as e:
        print(f"Error querying applications: {e}")
        flash("Could not load applications.", "danger")
        all_applications = []
    return render_template('admin_dashboard.html', applications=all_applications)

@app.route('/view/<int:app_id>')
@login_required
def view_application(app_id):
    """
    Displays a detailed dashboard for a single application.
    """
    try:
        application = Application.query.get_or_404(app_id)
        
        # --- Create Plotly Gauge Chart JSON ---
        fig = go.Figure(go.Indicator(
            mode = "gauge+number",
            value = application.credit_score,
            title = {'text': f"Score: {application.risk_status}", 'font': {'size': 20, 'family': 'Inter'}},
            domain = {'x': [0, 1], 'y': [0, 1]},
            gauge = {
                'axis': {'range': [0, 1000], 'tickwidth': 1, 'tickcolor': "darkblue"},
                'bar': {'color': "rgba(0,0,0,0)"}, # invisible bar
                'steps': [
                    {'range': [0, 450], 'color': '#fecaca'},    # Red-200
                    {'range': [450, 700], 'color': '#fef08a'},  # Yellow-200
                    {'range': [700, 1000], 'color': '#bbf7d0'} # Green-200
                ],
                'threshold': {
                    'line': {'color': "#4b5563", 'width': 4}, # Gray-700 needle
                    'thickness': 0.9,
                    'value': application.credit_score
                }
            }
        ))
        fig.update_layout(
            paper_bgcolor = "rgba(0,0,0,0)", # Transparent background
            plot_bgcolor = 'rgba(0,0,0,0)',
            font = {'family': "Inter, sans-serif", 'color': "#111827"}, # Gray-900
            height=260,
            margin=dict(l=20, r=20, t=40, b=20)
        )
        # Convert the chart to a JSON string to pass to the template
        chart_json = json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)
        
        return render_template('view_application.html', app=application, chart_json=chart_json)

    except Exception as e:
        print(f"Error fetching application {app_id}: {e}")
        flash(f"Could not load the requested application: {e}", "danger")
        return redirect(url_for('admin_dashboard'))


# --- 6. SCRIPT EXECUTION ---
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        if not Officer.query.filter_by(username='admin').first():
            print("Creating default admin user...")
            default_user = Officer(username='admin')
            default_user.set_password('admin123')
            db.session.add(default_user)
            db.session.commit()
            print("User 'admin' with password 'admin123' created.")

    app.run(debug=True)