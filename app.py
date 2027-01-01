import os
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal
from io import BytesIO
from functools import wraps
from flask_wtf.csrf import generate_csrf
from flask import Flask, render_template, redirect, url_for, request, jsonify, flash, send_file, abort
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, SelectField, FloatField, DateField, TextAreaField, IntegerField
from wtforms.validators import DataRequired, Length, EqualTo, ValidationError, Optional
from werkzeug.utils import secure_filename
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT

app = Flask(__name__)
app.config.from_object('config.Config')


@app.context_processor
def inject_globals():
    def get_hotel_settings():
        return {
            'name': Settings.get('hotel_name', 'HOTEL SHRI GOVIND'),
            'address': Settings.get('hotel_address', ''),
            'phone': Settings.get('hotel_phone', ''),
            'email': Settings.get('hotel_email', ''),
            'gst': Settings.get('hotel_gst', ''),
            'owner': Settings.get('hotel_owner', ''),
            'gst_rate': Settings.get('gst_rate', '5'),
            'price_classic': Settings.get('price_classic', '1500'),
            'price_deluxe': Settings.get('price_deluxe', '2500'),
            'price_suite': Settings.get('price_suite', '4000'),
            'extra_person_charge': Settings.get('extra_person_charge', '300'),
        }
    return dict(datetime=datetime, hotel=get_hotel_settings())

@app.context_processor
def inject_csrf_token():
    return {
        'csrf_token': generate_csrf
    }
@app.template_filter('month_name')
def month_name_filter(month):
    return datetime(2000, month, 1).strftime('%B')


db = SQLAlchemy(app)
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'


# ==================== MODELS ====================

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Staff, int(user_id))


class Staff(db.Model, UserMixin):
    __tablename__ = 'staff'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='receptionist')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)

    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

    def is_admin(self):
        return self.role == 'admin'


class Settings(db.Model):
    __tablename__ = 'settings'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)
    value = db.Column(db.Text)

    @staticmethod
    def get(key, default=None):
        setting = Settings.query.filter_by(key=key).first()
        return setting.value if setting else default

    @staticmethod
    def set(key, value):
        setting = Settings.query.filter_by(key=key).first()
        if setting:
            setting.value = str(value)
        else:
            setting = Settings(key=key, value=str(value))
            db.session.add(setting)
        db.session.commit()


def init_settings():
    defaults = {
        'hotel_name': 'HOTEL SHRI GOVIND',
        'hotel_address': 'Jagmal Chowk, near Honda Showroom, Tikrapara, Bilaspur, Chhattisgarh 495001',
        'hotel_phone': '7891234560',
        'hotel_email': 'example@gmail.com',
        'hotel_gst': '22AATFH3393Q1ZL',
        'hotel_owner': 'Akshay Shukla',
        'gst_rate': '5',
        'price_classic': '1500',
        'price_deluxe': '2500',
        'price_suite': '4000',
        'extra_person_charge': '300',
    }
    for key, value in defaults.items():
        if not Settings.get(key):
            Settings.set(key, value)


class Room(db.Model):
    __tablename__ = 'rooms'
    id = db.Column(db.Integer, primary_key=True)
    room_number = db.Column(db.String(10), unique=True, nullable=False)
    room_type = db.Column(db.String(30), nullable=False)
    price_per_night = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(20), default='available')
    floor = db.Column(db.Integer, default=1)
    amenities = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', backref='room', lazy=True)

    def get_amenities_list(self):
        if self.amenities:
            import json
            return json.loads(self.amenities)
        return []


class Customer(db.Model):
    __tablename__ = 'customers'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100))
    phone = db.Column(db.String(20), nullable=False)
    age = db.Column(db.Integer)
    address = db.Column(db.Text)
    id_proof_type = db.Column(db.String(20))
    id_proof_number = db.Column(db.String(50))
    id_proof_file = db.Column(db.String(255))  # Aadhaar / ID proof front side
    id_proof_back_file = db.Column(db.String(255))  # Aadhaar / ID proof back side
    total_stays = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', backref='customer', lazy=True)
    accompanying_persons = db.relationship('AccompanyingPerson', backref='customer', lazy=True, cascade='all, delete-orphan')


class AccompanyingPerson(db.Model):
    __tablename__ = 'accompanying_persons'
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'))
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    age = db.Column(db.Integer)
    id_proof_type = db.Column(db.String(20))
    id_proof_number = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Booking(db.Model):
    __tablename__ = 'bookings'
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.String(20), unique=True, nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customers.id'), nullable=False)
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=True)
    booking_category = db.Column(db.String(20), default='normal')
    wedding_package = db.Column(db.String(50), nullable=True)
    custom_title = db.Column(db.String(150), nullable=True)
    custom_rate = db.Column(db.Numeric(10, 2), default=0)
    check_in = db.Column(db.DateTime, nullable=False)
    check_out = db.Column(db.DateTime, nullable=False)
    actual_check_in = db.Column(db.DateTime)
    actual_check_out = db.Column(db.DateTime)
    stay_duration = db.Column(db.Integer, nullable=False)
    number_of_persons = db.Column(db.Integer, default=1)
    gst_mode = db.Column(db.String(20), default='no_gst')
    room_charge = db.Column(db.Numeric(10, 3), default=0)
    extra_person_charges = db.Column(db.Numeric(10, 3), default=0)
    extra_charges = db.Column(db.Numeric(10, 3), default=0)
    discount = db.Column(db.Numeric(10, 3), default=0)
    subtotal = db.Column(db.Numeric(10, 3), default=0)
    gst_rate = db.Column(db.Numeric(5, 3), default=5)
    gst_amount = db.Column(db.Numeric(10, 3), default=0)
    total_amount = db.Column(db.Numeric(10, 3), default=0)
    advance_amount = db.Column(db.Numeric(10, 3), default=0)
    pending_amount = db.Column(db.Numeric(10, 3), default=0)
    status = db.Column(db.String(20), default='checked_in')
    checked_in_by = db.Column(db.Integer, db.ForeignKey('staff.id'))
    checked_out_by = db.Column(db.Integer, db.ForeignKey('staff.id'))
    billing_name = db.Column(db.String(200))
    company_gst = db.Column(db.String(20))
    company_address = db.Column(db.Text)
    bill_payer_type = db.Column(db.String(20), default='guest')
    payer_name = db.Column(db.String(200))
    payer_phone = db.Column(db.String(20))
    payer_address = db.Column(db.Text)
    notes = db.Column(db.Text)
    purpose_of_visit = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    checked_in_staff = db.relationship('Staff', foreign_keys=[checked_in_by])
    checked_out_staff = db.relationship('Staff', foreign_keys=[checked_out_by])
    extra_charges_list = db.relationship('ExtraCharge', backref='booking', lazy=True)
    payments = db.relationship('Payment', backref='booking', lazy=True)
    invoice = db.relationship('Invoice', backref='booking', uselist=False)
    accompanying_persons = db.relationship('AccompanyingPerson', backref='booking', lazy=True)
    custom_rooms = db.relationship(
        'BookingRoom',
        back_populates='booking',
        cascade='all, delete-orphan',
        lazy=True
    )

class BookingRoom(db.Model):
    __tablename__ = 'booking_rooms'

    id = db.Column(db.Integer, primary_key=True)

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey('bookings.id'),
        nullable=False
    )

    room_id = db.Column(
        db.Integer,
        db.ForeignKey('rooms.id'),
        nullable=False
    )

    booking = db.relationship(
        'Booking',
        back_populates='custom_rooms'
    )

    room = db.relationship('Room')

    __table_args__ = (
        db.UniqueConstraint(
            'booking_id',
            'room_id',
            name='uq_booking_room'
        ),
    )

class Payment(db.Model):
    __tablename__ = 'payments'
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False)
    amount = db.Column(db.Numeric(10, 3), nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)
    payment_status = db.Column(db.String(20), default='completed')
    transaction_id = db.Column(db.String(50))
    received_by = db.Column(db.Integer, db.ForeignKey('staff.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    received_by_staff = db.relationship('Staff', foreign_keys=[received_by])


class ExtraCharge(db.Model):
    __tablename__ = 'extra_charges'
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False)
    charge_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.String(200))
    quantity = db.Column(db.Integer, default=1)
    amount = db.Column(db.Numeric(10, 3), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.Integer, db.ForeignKey('staff.id'))


class Invoice(db.Model):
    __tablename__ = 'invoices'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(20), unique=True, nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False)
    generated_at = db.Column(db.DateTime, default=datetime.utcnow)
    pdf_path = db.Column(db.String(255))


class Expense(db.Model):
    __tablename__ = 'expenses'
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    expense_date = db.Column(db.Date, nullable=False)
    added_by = db.Column(db.Integer, db.ForeignKey('staff.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    added_by_staff = db.relationship('Staff', foreign_keys=[added_by])


class ActivityLog(db.Model):
    __tablename__ = 'activity_log'
    id = db.Column(db.Integer, primary_key=True)
    staff_id = db.Column(db.Integer, db.ForeignKey('staff.id'))
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    staff = db.relationship('Staff', backref='activities')



class PreWeddingBooking(db.Model):
    __tablename__ = 'pre_wedding_bookings'

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(20), nullable=False)

    possible_check_in = db.Column(db.DateTime, nullable=True)
    possible_check_out = db.Column(db.DateTime, nullable=True)

    advance_paid = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=0
    )

    remaining_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=0
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default='pending'
    )

    notes = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

# ==================== FORMS ====================

class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')


class StaffForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=50)])
    name = StringField('Full Name', validators=[DataRequired(), Length(max=100)])
    role = SelectField('Role', choices=[('receptionist', 'Receptionist'), ('admin', 'Admin')])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Add Staff')

    def validate_username(self, username):
        staff = Staff.query.filter_by(username=username.data).first()
        if staff:
            raise ValidationError('Username already exists')


class CustomerForm(FlaskForm):
    name = StringField('Full Name', validators=[DataRequired(), Length(max=100)])
    phone = StringField('Phone', validators=[DataRequired(), Length(max=20)])
    age = IntegerField('Age', validators=[Optional()])
    address = TextAreaField('Address')
    id_proof_type = SelectField('ID Proof Type',
        choices=[('', 'Select ID Proof'), ('aadhar', 'Aadhar Card'), ('voter_id', 'Voter ID'),
                 ('driving_license', 'Driving License'), ('passport', 'Passport')])
    id_proof_number = StringField('ID Proof Number', validators=[Length(max=50)])
    submit = SubmitField('Save Customer')


class BookingForm(FlaskForm):
    room_id = SelectField('Room', coerce=int, validators=[Optional()])
    check_in = StringField('Check-in Date', validators=[DataRequired()])
    check_out = StringField('Check-out Date')
    purpose_of_visit = StringField('Purpose of Visit', validators=[DataRequired()])
    billing_name = StringField('Billing Name (Company/Individual)', validators=[Length(max=200)])
    advance_amount = FloatField('Advance Amount', default=0, validators=[Optional()])
    notes = TextAreaField('Notes')
    submit = SubmitField('Check In')


class PaymentForm(FlaskForm):
    amount = FloatField('Amount', validators=[DataRequired()])
    payment_method = SelectField('Payment Method',
        choices=[('cash', 'Cash'), ('upi', 'UPI'), ('card', 'Card')])
    transaction_id = StringField('Transaction ID (for UPI/Card)')
    submit = SubmitField('Add Payment')


class ExtraChargeForm(FlaskForm):
    charge_type = SelectField('Charge Type',
        choices=[('food', 'Food'), ('laundry', 'Laundry'), ('late_checkout', 'Late Checkout'),
                 ('extra_person', 'Extra Person'), ('other', 'Other')])
    description = StringField('Description')
    amount = FloatField('Amount', validators=[DataRequired()])
    submit = SubmitField('Add Charge')


class ExpenseForm(FlaskForm):
    category = SelectField('Category',
        choices=[('salary', 'Salary'), ('utility', 'Utility'), ('maintenance', 'Maintenance'),
                 ('supplies', 'Supplies'), ('other', 'Other')])
    description = TextAreaField('Description', validators=[DataRequired()])
    amount = FloatField('Amount', validators=[DataRequired()])
    expense_date = DateField('Date', validators=[DataRequired()])
    submit = SubmitField('Add Expense')


class RoomForm(FlaskForm):
    room_type = SelectField(
        'Room Type',
        choices=[
            ('classic', 'Classic'),
            ('standard', 'Standard'),
            ('deluxe', 'Deluxe'),
            ('suite', 'Suite')
        ]
    )

    price_per_night = FloatField(
        'Price per Night',
        validators=[DataRequired()]
    )

    status = SelectField(
        'Status',
        choices=[
            ('available', 'Available'),
            ('occupied', 'Occupied')
        ]
    )

    submit = SubmitField('Update Room')


# ==================== HELPER FUNCTIONS ====================

def release_booking_rooms(booking):
    """
    Release all rooms assigned to a booking after checkout or cancellation.
    Supports both Normal Booking and multi-room Custom Booking.
    """
    room_ids = set()

    if booking.room_id:
        room_ids.add(booking.room_id)

    for booking_room in booking.custom_rooms:
        if booking_room.room_id:
            room_ids.add(booking_room.room_id)

    for room_id in room_ids:
        room = db.session.get(Room, room_id)

        if not room:
            continue

        # Check whether another active normal booking uses this room.
        other_normal_booking = Booking.query.filter(
            Booking.id != booking.id,
            Booking.room_id == room_id,
            Booking.status == 'checked_in'
        ).first()

        # Check whether another active custom booking uses this room.
        other_custom_booking = BookingRoom.query.join(
            Booking,
            BookingRoom.booking_id == Booking.id
        ).filter(
            BookingRoom.room_id == room_id,
            Booking.id != booking.id,
            Booking.status == 'checked_in'
        ).first()

        if not other_normal_booking and not other_custom_booking:
            room.status = 'available'

def get_active_room_booking(room_id):
    """Find an active booking using a room, including custom bookings."""

    normal_booking = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.status == 'checked_in'
    ).first()

    if normal_booking:
        return normal_booking

    custom_booking = Booking.query.join(
        BookingRoom,
        BookingRoom.booking_id == Booking.id
    ).filter(
        BookingRoom.room_id == room_id,
        Booking.status == 'checked_in'
    ).first()

    return custom_booking

def generate_booking_id():
    today = datetime.now().strftime('%Y%m%d')
    count = Booking.query.filter(Booking.booking_id.like(f'BK-{today}%')).count() + 1
    return f'BK-{today}-{count:04d}'


def generate_invoice_number():
    today = datetime.now().strftime('%Y%m%d')
    count = Invoice.query.filter(Invoice.invoice_number.like(f'INV-{today}%')).count() + 1
    return f'INV-{today}-{count:04d}'


def calculate_bill(booking):
    try:
        duration = max(1, int(booking.stay_duration or 1))
        if booking.booking_category == 'custom':
            package_rate = Decimal(str(booking.custom_rate or 0))
            base_room_charge = package_rate * duration
        elif booking.booking_category == 'wedding':
            wedding_rates = {'all_9_ac': Decimal('15000'), 'all_rooms': Decimal('17000')}
            package_rate = wedding_rates.get(booking.wedding_package, Decimal('15000'))
            base_room_charge = package_rate * duration
        else:
            room = db.session.get(Room, booking.room_id) if booking.room_id else None
            if not room:
                return {'error': 'Room not found'}
            base_room_charge = Decimal(str(room.price_per_night or 0)) * duration
    except Exception as e:
        return {'error': str(e)}

    try:
        extra_person_charges = Decimal(str(booking.extra_person_charges or 0))
        room_charge = base_room_charge + extra_person_charges

        extra_total = Decimal('0')
        try:
            extra_total = sum((Decimal(str(ec.amount)) for ec in booking.extra_charges_list if ec.amount), Decimal('0'))
        except Exception:
            extra_total = Decimal('0')

        discount = Decimal(str(booking.discount or 0))
        subtotal = max(Decimal('0'), room_charge + extra_total - discount)

        gst_mode = booking.gst_mode or 'no_gst'
        gst_rate = Decimal(str(booking.gst_rate if booking.gst_rate is not None else Settings.get('gst_rate', '5')))
        gst_amount = Decimal('0')
        base_price = subtotal
        total = subtotal

        if subtotal > 0:
            if gst_mode == 'no_gst':
                gst_amount = Decimal('0')
                base_price = subtotal
                total = subtotal
            elif gst_mode == 'exclude':
                gst_amount = (subtotal * gst_rate) / Decimal('100')
                base_price = subtotal
                total = subtotal + gst_amount
            else:
                gst_amount = (subtotal * gst_rate) / (Decimal('100') + gst_rate)
                base_price = subtotal - gst_amount
                total = subtotal

        advance = Decimal(str(booking.advance_amount or 0))
        pending = max(Decimal('0'), total - advance)

        return {
            'base_room_charge': base_room_charge,
            'extra_person_charges': extra_person_charges,
            'extra_charges': extra_total,
            'subtotal': subtotal,
            'base_price': base_price,
            'gst_amount': gst_amount,
            'gst_rate': Decimal('0') if gst_mode == 'no_gst' else gst_rate,
            'gst_mode': gst_mode,
            'total_amount': total,
            'pending_amount': pending,
            'stay_duration': duration
        }
    except Exception as e:
        return {
            'base_room_charge': Decimal('0'),
            'extra_person_charges': Decimal('0'),
            'extra_charges': Decimal('0'),
            'subtotal': Decimal('0'),
            'base_price': Decimal('0'),
            'gst_amount': Decimal('0'),
            'gst_rate': Decimal('0'),
            'gst_mode': 'no_gst',
            'total_amount': Decimal('0'),
            'pending_amount': Decimal('0'),
            'stay_duration': 1,
            'error': str(e)
        }


def calculate_extra_person_charge(room_type, total_persons, stay_duration):
    extra_persons = 0
    if room_type in ['classic', 'standard', 'deluxe']:
        if total_persons > 2:
            extra_persons = total_persons - 2
    elif room_type == 'suite':
        if total_persons > 3:
            extra_persons = total_persons - 3

    per_head_charge = Decimal(str(Settings.get('extra_person_charge', '300')))
    extra_charge = extra_persons * per_head_charge * stay_duration
    return float(extra_charge), extra_persons
def log_activity(action, details=None):
    try:
        log = ActivityLog(
            staff_id=current_user.id if current_user.is_authenticated else None,
            action=action,
            details=details,
            ip_address=request.remote_addr
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"Activity log skipped: {e}")


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def get_booking_payment_summary(booking):
    """Return payment totals derived from money actually recorded as received."""
    total = Decimal(str(booking.total_amount or 0))
    received = Decimal(str(booking.advance_amount or 0))
    # Include completed payment records as a safeguard for older bookings.
    recorded_payments = sum(
        (Decimal(str(payment.amount or 0)) for payment in booking.payments
         if payment.payment_status == 'completed'),
        Decimal('0')
    )
    received = max(received, recorded_payments)
    due = max(Decimal('0'), total - received)

    if total > 0 and due == 0:
        status = 'PAID'
    elif received > 0:
        status = 'PARTIALLY PAID'
    else:
        status = 'UNPAID'

    return {
        'total': total,
        'received': received,
        'due': due,
        'status': status
    }


def create_pdf_invoice(invoice, booking, customer, room):
    """Generate a properly aligned A4 hotel invoice PDF."""

    from xml.sax.saxutils import escape
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, KeepInFrame

    buffer = BytesIO()

    PAGE_WIDTH, PAGE_HEIGHT = A4
    LEFT_MARGIN = 15 * mm
    RIGHT_MARGIN = 15 * mm
    AVAILABLE_WIDTH = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=LEFT_MARGIN,
        rightMargin=RIGHT_MARGIN,
        topMargin=15 * mm,
        bottomMargin=15 * mm
    )

    elements = []
    styles = getSampleStyleSheet()

    is_no_gst = booking.gst_mode == 'no_gst'

    hotel_name = Settings.get('hotel_name', 'HOTEL SHRI GOVIND')
    hotel_address = Settings.get('hotel_address', '')
    hotel_phone = Settings.get('hotel_phone', '')
    hotel_gst = Settings.get('hotel_gst', '')
    hotel_owner = Settings.get('hotel_owner', 'Akshay Shukla')

    guest_name = customer.name if customer else 'Guest'
    guest_phone = customer.phone if customer else '-'

    def safe(value):
        return escape(str(value if value not in (None, '') else '-'))

    def money(value):
        return 'Rs. ' + format(float(value or 0), ',.2f')

    normal = ParagraphStyle(
        'PDFNormal',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13,
        textColor=colors.black,
        wordWrap='CJK'
    )

    small = ParagraphStyle(
        'PDFSmall',
        parent=normal,
        fontSize=9,
        leading=12
    )

    section = ParagraphStyle(
        'PDFSection',
        parent=normal,
        fontName='Helvetica-Bold',
        fontSize=10.5,
        leading=13,
        spaceAfter=5
    )

    hotel_style = ParagraphStyle(
        'PDFHotel',
        parent=normal,
        fontName='Helvetica-Bold',
        fontSize=17,
        leading=20
    )

    title_style = ParagraphStyle(
        'PDFTitle',
        parent=normal,
        fontName='Helvetica-Bold',
        fontSize=22,
        leading=25,
        alignment=TA_RIGHT
    )

    right_style = ParagraphStyle(
        'PDFRight',
        parent=small,
        alignment=TA_RIGHT
    )

    center_style = ParagraphStyle(
        'PDFCenter',
        parent=normal,
        alignment=TA_CENTER
    )

    # ------------------------------------------------
    # HEADER
    # ------------------------------------------------

    logo = ''

    for filename in ('logo.png', 'logo.jpeg'):
        path = os.path.join(
            os.path.dirname(__file__), 'static', filename
        )

        if os.path.exists(path):
            try:
                logo = Image(
                    path,
                    width=48,
                    height=48,
                    kind='proportional'
                )
                break
            except Exception:
                logo = ''

    hotel_details = [
        Paragraph(safe(hotel_name.upper()), hotel_style),
        Paragraph(safe(hotel_address), small),
        Paragraph('Phone: ' + safe(hotel_phone), small)
    ]

    if hotel_gst and not is_no_gst:
        hotel_details.append(
            Paragraph('GSTIN: ' + safe(hotel_gst), small)
        )

    invoice_details = [
        Paragraph('INVOICE', title_style),
        Paragraph(
            '<b>' + safe(invoice.invoice_number) + '</b>',
            right_style
        ),
        Paragraph(
            'Date: ' + invoice.generated_at.strftime('%d %b %Y'),
            right_style
        )
    ]

    qr = ''

    for filename in ('real_scanner.jpeg', 'hotel_qr.png'):
        path = os.path.join(
            os.path.dirname(__file__), 'static', filename
        )

        if os.path.exists(path):
            try:
                qr = Image(
                    path,
                    width=48,
                    height=48,
                    kind='proportional'
                )
                break
            except Exception:
                qr = ''

    # Keep hotel details wide, with invoice metadata and QR on the right.
    header_widths = [
        48,
        AVAILABLE_WIDTH - 48 - 105 - 44,
        105,
        44
    ]

    header = Table(
        [[logo, hotel_details, invoice_details, qr]],
        colWidths=header_widths
    )

    header.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (2, 0), (3, 0), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ('LINEBELOW', (0, 0), (-1, -1), 1.5, colors.black)
    ]))

    elements.append(header)
    elements.append(Spacer(1, 12))

    # ------------------------------------------------
    # CUSTOMER AND BOOKING DETAILS
    # ------------------------------------------------

    bill_name = booking.billing_name or guest_name
    bill_address = (
        booking.company_address
        or (customer.address if customer else '')
    )

    company_gst = str(booking.company_gst or '').strip()

    if company_gst.lower().startswith('gstin:'):
        company_gst = company_gst[6:].strip()
    elif company_gst.lower().startswith('gst:'):
        company_gst = company_gst[4:].strip()

    bill_lines = [
        Paragraph('BILL TO', section),
        Paragraph('<b>' + safe(bill_name) + '</b>', normal)
    ]

    if company_gst:
        bill_lines.append(
            Paragraph('GST: ' + safe(company_gst), small)
        )

    if bill_address:
        bill_lines.append(
            Paragraph(safe(bill_address), small)
        )

    guest_lines = [
        Paragraph('GUEST DETAILS', ParagraphStyle(
            'GuestSection', parent=section, alignment=TA_CENTER
        )),
        Paragraph('<b>' + safe(guest_name) + '</b>', center_style),
        Paragraph(safe(guest_phone), ParagraphStyle(
            'GuestPhone', parent=small, alignment=TA_CENTER
        ))
    ]

    if customer and customer.address:
        guest_lines.append(
            Paragraph(safe(customer.address), ParagraphStyle(
                'GuestAddress', parent=small, alignment=TA_CENTER
            ))
        )

    if booking.booking_category == 'custom':
        room_text = booking.custom_title or 'Custom Booking'

    elif booking.booking_category == 'wedding':
        room_text = (
            booking.wedding_package or 'Custom Package'
        ).replace('_', ' ').title()

    elif room:
        room_text = (
            f'Room: {room.room_number} '
            f'({room.room_type.title()})'
        )

    else:
        room_text = 'Custom / Event'

    check_in = booking.actual_check_in or booking.check_in
    check_out = booking.actual_check_out or booking.check_out

    booking_lines = [
        Paragraph('BOOKING DETAILS', ParagraphStyle(
            'BookingSection', parent=section, alignment=TA_RIGHT
        )),
        Paragraph(
            '<b>Booking ID:</b> ' + safe(booking.booking_id),
            right_style
        ),
        Paragraph(
            '<b>Purpose:</b> ' + safe(booking.purpose_of_visit),
            right_style
        ),
        Paragraph(
            '<b>' + safe(room_text) + '</b>',
            right_style
        ),
        Paragraph(
            '<b>Persons:</b> ' + safe(booking.number_of_persons or 1),
            right_style
        ),
        Paragraph(
            '<b>Check-in:</b> ' +
            check_in.strftime('%d %b %Y, %I:%M %p'),
            right_style
        ),
        Paragraph(
            '<b>Check-out:</b> ' +
            check_out.strftime('%d %b %Y, %I:%M %p'),
            right_style
        ),
        Paragraph(
            '<b>Nights:</b> ' + safe(booking.stay_duration),
            right_style
        )
    ]

    info = Table(
        [[bill_lines, guest_lines, booking_lines]],
        colWidths=[
            AVAILABLE_WIDTH * 0.31,
            AVAILABLE_WIDTH * 0.33,
            AVAILABLE_WIDTH * 0.36
        ]
    )

    info.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5)
    ]))

    elements.append(info)
    elements.append(Spacer(1, 20))

    # ------------------------------------------------
    # INVOICE ITEMS
    # ------------------------------------------------

    duration = max(1, int(booking.stay_duration or 1))

    if booking.booking_category == 'custom':
        item_desc = booking.custom_title or 'Custom Booking'
        item_amount = float(booking.custom_rate or 0) * duration

    elif booking.booking_category == 'wedding':
        item_desc = (
            booking.wedding_package or 'Custom Package'
        ).replace('_', ' ').title()

        package_rate = (
            15000
            if booking.wedding_package == 'all_9_ac'
            else 17000
        )

        item_amount = package_rate * duration

    elif room:
        item_desc = f'Room Charge ({room.room_number})'
        item_amount = float(room.price_per_night or 0) * duration

    else:
        item_desc = 'Booking Charge'
        item_amount = float(booking.room_charge or 0)

    rows = [[
        Paragraph('<b>S.NO</b>', small),
        Paragraph('<b>DESCRIPTION</b>', small),
        Paragraph('<b>NIGHTS/QTY</b>', small),
        Paragraph('<b>AMOUNT</b>', small),
        Paragraph('<b>DISCOUNT</b>', small),
        Paragraph('<b>TOTAL</b>', small)
    ]]

    def add_row(description, qty, amount, discount=0):
        gross = float(amount or 0)
        disc = float(discount or 0)

        rows.append([
            str(len(rows)),
            Paragraph(safe(description), small),
            str(qty),
            money(gross),
            money(disc) if disc else '-',
            money(gross - disc)
        ])

    add_row(
        item_desc,
        duration,
        item_amount,
        booking.discount or 0
    )

    if float(booking.extra_person_charges or 0) > 0:
        add_row(
            'Extra Person Charges',
            1,
            booking.extra_person_charges
        )

    for charge in booking.extra_charges_list:
        description = (
            charge.description
            or charge.charge_type.replace('_', ' ').title()
        )

        add_row(
            description,
            charge.quantity or 1,
            charge.amount or 0
        )

    # All columns together equal the printable page width.
    item_widths = [
        AVAILABLE_WIDTH * 0.07,
        AVAILABLE_WIDTH * 0.36,
        AVAILABLE_WIDTH * 0.13,
        AVAILABLE_WIDTH * 0.15,
        AVAILABLE_WIDTH * 0.14,
        AVAILABLE_WIDTH * 0.15
    ]

    item_table = Table(
        rows,
        colWidths=item_widths,
        repeatRows=1,
        hAlign='LEFT'
    )

    item_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, colors.black),
        ('LINEBELOW', (0, 1), (-1, -1), 0.5, colors.HexColor('#BBBBBB')),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (-1, -1), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8)
    ]))

    elements.append(item_table)
    elements.append(Spacer(1, 20))

    # ------------------------------------------------
    # PAYMENT SUMMARY
    # ------------------------------------------------

    payment = get_booking_payment_summary(booking)

    totals_rows = [
        [
            Paragraph('<b>Grand Total:</b>', normal),
            Paragraph('<b>' + money(payment['total']) + '</b>', normal)
        ],
        [
            Paragraph('Amount Received:', normal),
            Paragraph(money(payment['received']), normal)
        ],
        [
            Paragraph('<b>Balance Due:</b>', normal),
            Paragraph('<b>' + money(payment['due']) + '</b>', normal)
        ],
        [
            Paragraph('<b>Payment Status:</b>', normal),
            Paragraph('<b>' + safe(payment['status']) + '</b>', normal)
        ]
    ]

    totals_width = AVAILABLE_WIDTH * 0.44

    totals = Table(
        totals_rows,
        colWidths=[
            totals_width * 0.55,
            totals_width * 0.45
        ],
        hAlign='RIGHT'
    )

    totals.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEABOVE', (0, 0), (-1, 0), 1, colors.black),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5)
    ]))

    elements.append(totals)
    elements.append(Spacer(1, 20))

    # ------------------------------------------------
    # FOOTER
    # ------------------------------------------------

    footer = [
        Paragraph(
            '<b>Thank you for staying with us!</b>',
            ParagraphStyle(
                'Thanks',
                parent=normal,
                alignment=TA_CENTER,
                fontSize=10,
                leading=14
            )
        ),
        Spacer(1, 5),
        Paragraph(
            '<b>Terms:</b> Check-out time is 12:00 PM. '
            'Late checkout charges apply after that.',
            ParagraphStyle(
                'Terms',
                parent=normal,
                alignment=TA_CENTER,
                fontSize=8,
                leading=11
            )
        )
    ]

    # Keep the footer content together using a real ReportLab Table.
    # KeepTogether is a layout helper and cannot be drawn directly inside KeepInFrame.
    footer_block = Table(
        [[footer]],
        colWidths=[AVAILABLE_WIDTH],
        hAlign='LEFT'
    )
    footer_block.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0)
    ]))
    elements.append(footer_block)
    elements.append(Spacer(1, 38))

    signature = Table(
        [
            [
                Paragraph('Guest Signature', normal),
                Paragraph(
                    '<b>For ' + safe(hotel_name.upper()) + '</b>',
                    right_style
                )
            ],
            ['', ''],
            [
                Paragraph('____________________________', normal),
                Paragraph(
                    '____________________________',
                    right_style
                )
            ],
            [
                Paragraph(safe(guest_name), normal),
                Paragraph(
                    '<b>Authorised Signatory</b><br/>' +
                    safe(hotel_owner),
                    right_style
                )
            ]
        ],
        colWidths=[
            AVAILABLE_WIDTH / 2,
            AVAILABLE_WIDTH / 2
        ]
    )

    signature.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5)
    ]))

    elements.append(signature)

    # Force the complete invoice into one printable A4 page.
    # KeepInFrame shrinks the layout only when its natural height exceeds
    # the available page frame, preventing a trailing blank second page.
    printable_height = PAGE_HEIGHT - (15 * mm) - (15 * mm)
    one_page_invoice = KeepInFrame(
        AVAILABLE_WIDTH,
        printable_height,
        elements,
        mode='shrink',
        hAlign='LEFT',
        vAlign='TOP'
    )

    doc.build([one_page_invoice])

    # send_file must receive the PDF stream positioned at its first byte.
    # Without this, some deployments/browsers can return an empty or
    # incomplete download even though ReportLab generated the document.
    buffer.seek(0)
    return buffer

    buffer.seek(0)
    return buffer


# ==================== ROUTES ====================

@app.route('/')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    form = LoginForm()
    if form.validate_on_submit():
        staff = Staff.query.filter_by(username=form.username.data).first()
        if staff and staff.check_password(form.password.data) and staff.is_active:
            login_user(staff)
            staff.last_login = datetime.utcnow()
            db.session.commit()
            log_activity('Login', f'User {staff.username} logged in')
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'danger')
    return render_template('login.html', form=form)


@app.route('/logout')
@login_required
def logout():
    log_activity('Logout', f'User {current_user.username} logged out')
    logout_user()
    return redirect(url_for('login'))


@app.route('/dashboard')
@login_required
def dashboard():
    today = date.today()

    today_bookings = Booking.query.filter(
        db.extract('year', Booking.created_at) == today.year,
        db.extract('month', Booking.created_at) == today.month,
        db.extract('day', Booking.created_at) == today.day
    ).count()

    today_payments = db.session.query(db.func.sum(Payment.amount)).filter(
        db.extract('year', Payment.created_at) == today.year,
        db.extract('month', Payment.created_at) == today.month,
        db.extract('day', Payment.created_at) == today.day,
        Payment.payment_status == 'completed'
    ).scalar() or 0

    total_rooms = Room.query.count()

    occupied = 0

    for room in Room.query.all():
        if get_active_room_booking(room.id):
            occupied += 1
            if room.status != 'occupied':
                room.status = 'occupied'
        else:
            if room.status != 'available':
                room.status = 'available'

    db.session.commit()

    occupancy_rate = (
        (occupied / total_rooms) * 100
        if total_rooms else 0
    )

    pending_bookings = Booking.query.filter_by(status='checked_in').all()
    total_pending = sum(float(b.pending_amount or 0) for b in pending_bookings)

    today_checkouts = Booking.query.filter(
        db.extract('year', Booking.check_out) == today.year,
        db.extract('month', Booking.check_out) == today.month,
        db.extract('day', Booking.check_out) == today.day,
        Booking.status == 'checked_in'
    ).count()

    rooms = Room.query.order_by(Room.room_number).all()
    recent_bookings = Booking.query.order_by(Booking.created_at.desc()).limit(6).all()

    stats = {
        'today_bookings': today_bookings,
        'today_revenue': float(today_payments),
        'occupancy_rate': occupancy_rate,
        'pending_payments': total_pending,
        'today_checkouts': today_checkouts
    }

    return render_template('dashboard.html', stats=stats, rooms=rooms, recent_bookings=recent_bookings)


# ==================== ROOMS ====================

@app.route('/rooms')
@login_required
def rooms():
    rooms_list = Room.query.order_by(Room.room_number).all()
    return render_template('rooms.html', rooms=rooms_list)



@app.route('/rooms/<int:room_id>', methods=['GET', 'POST'])
@login_required
def room_detail(room_id):
    room = db.get_or_404(Room, room_id)

    # Find active booking, including multi-room custom bookings.
    current_booking = get_active_room_booking(room.id)

    # Keep occupied status synchronized without overriding
    # maintenance or cleaning status when there is no active booking.
    if current_booking and room.status != 'occupied':
        room.status = 'occupied'
        db.session.commit()

    form = RoomForm(obj=room)

    if form.validate_on_submit():
        # Recheck active booking before allowing a status change.
        current_booking = get_active_room_booking(room.id)

        room.room_type = form.room_type.data
        room.price_per_night = Decimal(
            str(form.price_per_night.data)
        )

        if current_booking:
            room.status = 'occupied'
        else:
            room.status = form.status.data

        db.session.commit()

        log_activity(
            'Update Room',
            f'Room {room.room_number} updated'
        )

        flash('Room updated successfully', 'success')

        return redirect(
            url_for('room_detail', room_id=room.id)
        )

    # Get normal booking history for this room.
    normal_history = Booking.query.filter_by(
        room_id=room.id
    ).all()

    # Get custom multi-room booking history.
    custom_history = Booking.query.join(
        BookingRoom,
        BookingRoom.booking_id == Booking.id
    ).filter(
        BookingRoom.room_id == room.id
    ).all()

    # Combine both histories without duplicates.
    room_booking_history = {
        booking.id: booking
        for booking in normal_history + custom_history
    }.values()

    # Latest booking first.
    room_booking_history = sorted(
        room_booking_history,
        key=lambda booking: booking.created_at or datetime.min,
        reverse=True
    )

    return render_template(
        'room_detail.html',
        room=room,
        form=form,
        current_booking=current_booking,
        room_booking_history=room_booking_history
    )


@app.route('/rooms/<int:room_id>/status', methods=['POST'])
@login_required
def update_room_status(room_id):
    room = db.get_or_404(Room, room_id)
    status = request.json.get('status')

    if status in ['available', 'maintenance', 'cleaning']:
        room.status = status
        db.session.commit()
        log_activity('Room Status', f'Room {room.room_number} marked as {status}')
        return jsonify({'success': True})

    return jsonify({'success': False, 'error': 'Invalid status'})


@app.route('/api/rooms', methods=['GET'])
@login_required
def api_get_rooms():
    rooms_list = Room.query.order_by(Room.room_number).all()
    return jsonify([{
        'id': r.id,
        'room_number': r.room_number,
        'room_type': r.room_type,
        'price_per_night': float(r.price_per_night),
        'status': r.status,
        'floor': r.floor,
        'amenities': r.get_amenities_list()
    } for r in rooms_list])


@app.route('/api/rooms', methods=['POST'])
@login_required
def api_create_room():
    if not current_user.is_admin():
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    data = request.get_json()
    if not data.get('room_number') or not data.get('room_type') or not data.get('price_per_night'):
        return jsonify({'success': False, 'error': 'Missing required fields'})

    existing = Room.query.filter_by(room_number=data['room_number']).first()
    if existing:
        return jsonify({'success': False, 'error': 'Room number already exists'})

    room = Room(
        room_number=data['room_number'],
        room_type=data['room_type'],
        price_per_night=Decimal(str(data['price_per_night'])),
        status=data.get('status', 'available'),
        floor=int(data.get('floor', 1)),
        amenities='["AC", "TV", "WiFi", "Hot Water"]' if data['room_type'] in ['deluxe', 'suite'] else '["TV", "WiFi", "Hot Water"]'
    )
    db.session.add(room)
    db.session.commit()
    log_activity('Add Room', f'Room {room.room_number} added')

    return jsonify({'success': True, 'room': {
        'id': room.id,
        'room_number': room.room_number,
        'room_type': room.room_type,
        'price_per_night': float(room.price_per_night),
        'status': room.status,
        'floor': room.floor
    }})


@app.route('/api/rooms/<int:room_id>', methods=['PUT'])
@login_required
def api_update_room(room_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    room = db.session.get(Room, room_id)
    if not room:
        return jsonify({'success': False, 'error': 'Room not found'}), 404

    data = request.get_json()
    if data.get('room_number'):
        existing = Room.query.filter(Room.room_number == data['room_number'], Room.id != room_id).first()
        if existing:
            return jsonify({'success': False, 'error': 'Room number already exists'})
        room.room_number = data['room_number']

    if data.get('room_type'):
        room.room_type = data['room_type']
    if data.get('price_per_night'):
        room.price_per_night = Decimal(str(data['price_per_night']))
    if data.get('floor') is not None:
        room.floor = int(data['floor'])
    if data.get('status') and room.status != 'occupied':
        room.status = data['status']

    db.session.commit()
    log_activity('Update Room', f'Room {room.room_number} updated')

    return jsonify({'success': True, 'room': {
        'id': room.id,
        'room_number': room.room_number,
        'room_type': room.room_type,
        'price_per_night': float(room.price_per_night),
        'status': room.status,
        'floor': room.floor
    }})


@app.route('/api/rooms/<int:room_id>', methods=['DELETE'])
@login_required
def api_delete_room(room_id):
    if not current_user.is_admin():
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    room = db.session.get(Room, room_id)
    if not room:
        return jsonify({'success': False, 'error': 'Room not found'}), 404

    if room.status == 'occupied':
        return jsonify({'success': False, 'error': 'Cannot delete occupied room'})

    room_number = room.room_number
    db.session.delete(room)
    db.session.commit()
    log_activity('Delete Room', f'Room {room_number} deleted')

    return jsonify({'success': True})


# ==================== CUSTOMERS ====================

@app.route('/customers')
@login_required
def customers():
    search = request.args.get('search', '')
    if search:
        customers_list = Customer.query.filter(
            db.or_(
                Customer.name.ilike(f'%{search}%'),
                Customer.phone.ilike(f'%{search}%'),
                Customer.email.ilike(f'%{search}%')
            )
        ).order_by(Customer.created_at.desc()).all()
    else:
        customers_list = Customer.query.order_by(Customer.created_at.desc()).limit(50).all()
    return render_template('customers.html', customers=customers_list, search=search)


@app.route('/customers/<int:customer_id>')
@login_required
def customer_detail(customer_id):
    customer = db.get_or_404(Customer, customer_id)
    bookings_list = Booking.query.filter_by(customer_id=customer_id).order_by(Booking.created_at.desc()).all()
    return render_template('customer_detail.html', customer=customer, bookings=bookings_list)

@app.route('/customers/<int:customer_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_customer(customer_id):
    customer = db.get_or_404(Customer, customer_id)

    existing_booking = Booking.query.filter_by(
        customer_id=customer_id
    ).first()

    if existing_booking:
        flash(
            'Cannot delete customer because booking history exists.',
            'warning'
        )
        return redirect(url_for('customers'))

    db.session.delete(customer)
    db.session.commit()

    flash('Customer deleted successfully.', 'success')
    return redirect(url_for('customers'))

@app.route('/customers/new', methods=['GET', 'POST'])
@login_required
def new_customer():
    form = CustomerForm()

    if form.validate_on_submit():
        customer = Customer(
            name=form.name.data,
            phone=form.phone.data,
            age=form.age.data,
            address=form.address.data,
            id_proof_type=form.id_proof_type.data,
            id_proof_number=form.id_proof_number.data
        )

        upload_folder = app.config['UPLOAD_FOLDER']
        os.makedirs(upload_folder, exist_ok=True)

        # Front side (also accept the legacy field name for backward compatibility).
        front_file = request.files.get('id_proof_front') or request.files.get('id_proof')
        if front_file and front_file.filename and allowed_file(front_file.filename):
            front_name = f'{uuid.uuid4()}_{secure_filename(front_file.filename)}'
            front_file.save(os.path.join(upload_folder, front_name))
            customer.id_proof_file = front_name

        # Back side is optional.
        back_file = request.files.get('id_proof_back')
        if back_file and back_file.filename and allowed_file(back_file.filename):
            back_name = f'{uuid.uuid4()}_{secure_filename(back_file.filename)}'
            back_file.save(os.path.join(upload_folder, back_name))
            customer.id_proof_back_file = back_name

        db.session.add(customer)
        db.session.commit()

        extra_persons_count = int(request.form.get('extra_persons_count', 0))
        for i in range(extra_persons_count):
            person_name = request.form.get(f'person_name_{i}')
            if person_name:
                person = AccompanyingPerson(
                    customer_id=customer.id,
                    name=person_name,
                    phone=request.form.get(f'person_phone_{i}'),
                    age=request.form.get(f'person_age_{i}') if request.form.get(f'person_age_{i}') else None,
                    id_proof_type=request.form.get(f'person_id_type_{i}'),
                    id_proof_number=request.form.get(f'person_id_number_{i}')
                )
                db.session.add(person)
        db.session.commit()

        log_activity('New Customer', f'Customer {customer.name} added')
        flash('Customer added successfully', 'success')
        return redirect(url_for('customers'))

    return render_template('new_customer.html', form=form)


@app.route('/customers/<int:customer_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_customer(customer_id):
    customer = db.get_or_404(Customer, customer_id)
    form = CustomerForm(obj=customer)

    if form.validate_on_submit():
        customer.name = form.name.data
        customer.phone = form.phone.data
        customer.age = form.age.data
        customer.address = form.address.data
        customer.id_proof_type = form.id_proof_type.data
        customer.id_proof_number = form.id_proof_number.data

        upload_folder = app.config['UPLOAD_FOLDER']
        os.makedirs(upload_folder, exist_ok=True)

        front_file = request.files.get('id_proof_front') or request.files.get('id_proof')
        if front_file and front_file.filename and allowed_file(front_file.filename):
            front_name = f'{uuid.uuid4()}_{secure_filename(front_file.filename)}'
            front_file.save(os.path.join(upload_folder, front_name))
            customer.id_proof_file = front_name

        back_file = request.files.get('id_proof_back')
        if back_file and back_file.filename and allowed_file(back_file.filename):
            back_name = f'{uuid.uuid4()}_{secure_filename(back_file.filename)}'
            back_file.save(os.path.join(upload_folder, back_name))
            customer.id_proof_back_file = back_name

        db.session.commit()
        log_activity('Update Customer', f'Customer {customer.name} updated')
        flash('Customer updated successfully', 'success')
        return redirect(url_for('customer_detail', customer_id=customer.id))

    return render_template('edit_customer.html', form=form, customer=customer)


@app.route('/api/customers/search')
@login_required
def search_customers():
    query = request.args.get('q', '')
    if len(query) < 2:
        return jsonify([])

    customers_list = Customer.query.filter(
        db.or_(
            Customer.name.ilike(f'%{query}%'),
            Customer.phone.ilike(f'%{query}%')
        )
    ).limit(10).all()

    return jsonify([{
        'id': c.id,
        'name': c.name,
        'phone': c.phone,
        'total_stays': c.total_stays
    } for c in customers_list])


@app.route('/api/customers/<int:customer_id>')
@login_required
def get_customer(customer_id):
    customer = db.get_or_404(Customer, customer_id)
    accompanying_persons = AccompanyingPerson.query.filter_by(customer_id=customer_id).all()

    return jsonify({
        'id': customer.id,
        'name': customer.name,
        'phone': customer.phone,
        'age': customer.age,
        'address': customer.address,
        'id_proof_type': customer.id_proof_type,
        'id_proof_number': customer.id_proof_number,
        'total_stays': customer.total_stays,
        'accompanying_persons': [{
            'id': ap.id,
            'name': ap.name,
            'phone': ap.phone,
            'age': ap.age,
            'id_proof_type': ap.id_proof_type,
            'id_proof_number': ap.id_proof_number
        } for ap in accompanying_persons]
    })


# ==================== BOOKINGS ====================

@app.route('/bookings')
@login_required
def bookings():
    status = request.args.get('status', 'all')

    query = Booking.query.order_by(Booking.created_at.desc())
    if status != 'all':
        query = query.filter_by(status=status)

    bookings_list = query.all()
    return render_template('bookings.html', bookings=bookings_list, status=status)


@app.route('/bookings/new', methods=['GET', 'POST'])
@login_required

def new_booking():
    form = BookingForm()

    customers_list = Customer.query.order_by(Customer.name).all()
    available_rooms = Room.query.filter(
        Room.status.in_(['available', 'cleaning'])
    ).order_by(Room.room_number).all()

    gst_rate = float(Settings.get('gst_rate', '5'))
    selected_category = request.args.get('category', 'normal')

    form.room_id.choices = [(0, '-- Select Available Room --')] + [
        (
            r.id,
            f'{r.room_number} - {r.room_type.title()} '
            f'(Rs. {float(r.price_per_night):.0f}/night)'
        )
        for r in available_rooms
    ]

    if request.method == 'GET':
        form.check_in.data = datetime.now().strftime('%Y-%m-%d')
        form.check_out.data = (
            datetime.now() + timedelta(days=1)
        ).strftime('%Y-%m-%d')

    if request.method == 'POST':
        form.check_out.data = (
            request.form.get('check_out') or form.check_out.data
        )

        booking_category = request.form.get(
            'booking_category', 'normal'
        )
        selected_category = booking_category

        if form.validate_on_submit():

            customer_id = request.form.get('customer_id')

            if not customer_id or customer_id in ('0', ''):
                flash('Please select a customer first', 'danger')
                return render_template(
                    'new_booking.html',
                    form=form,
                    customers=customers_list,
                    available_rooms=available_rooms,
                    selected_category=selected_category,
                    gst_rate=gst_rate
                )

            # -----------------------------------------
            # CUSTOM BOOKING VALIDATION
            # -----------------------------------------

            custom_title = (
                request.form.get('custom_title', '').strip()
                if booking_category == 'custom' else None
            )

            custom_rooms = []
            custom_rate_dec = Decimal('0')

            if booking_category == 'custom':

                # Custom booking uses multiple rooms.
                # Legacy single room_id remains NULL.
                room_id = None

                selected_room_ids = request.form.getlist(
                    'custom_room_ids'
                )

                if not custom_title:
                    flash(
                        'Please enter a Custom Booking Title',
                        'danger'
                    )
                    return render_template(
                        'new_booking.html',
                        form=form,
                        customers=customers_list,
                        available_rooms=available_rooms,
                        selected_category=selected_category,
                        gst_rate=gst_rate
                    )

                if not selected_room_ids:
                    flash(
                        'Please select at least one room',
                        'danger'
                    )
                    return render_template(
                        'new_booking.html',
                        form=form,
                        customers=customers_list,
                        available_rooms=available_rooms,
                        selected_category=selected_category,
                        gst_rate=gst_rate
                    )

                try:
                    selected_room_ids = list(
                        set(map(int, selected_room_ids))
                    )
                except (ValueError, TypeError):
                    flash('Invalid room selection', 'danger')
                    return redirect(
                        url_for('new_booking', category='custom')
                    )

                custom_rooms = Room.query.filter(
                    Room.id.in_(selected_room_ids),
                    Room.status.in_(['available', 'cleaning'])
                ).all()

                if len(custom_rooms) != len(selected_room_ids):
                    flash(
                        'One or more selected rooms are no longer available',
                        'danger'
                    )
                    return redirect(
                        url_for('new_booking', category='custom')
                    )

                # Automatically calculate combined nightly rate.
                custom_rate_dec = sum(
                    (
                        Decimal(str(r.price_per_night or 0))
                        for r in custom_rooms
                    ),
                    Decimal('0')
                )

            else:
                # Normal booking keeps its existing single-room flow.
                room_id = form.room_id.data

                if not room_id or room_id == 0:
                    flash('Please select a room', 'danger')
                    return render_template(
                        'new_booking.html',
                        form=form,
                        customers=customers_list,
                        available_rooms=available_rooms,
                        selected_category=selected_category,
                        gst_rate=gst_rate
                    )

            # -----------------------------------------
            # CHECK-IN / CHECK-OUT
            # -----------------------------------------

            check_in_date = datetime.strptime(
                form.check_in.data, '%Y-%m-%d'
            )

            if form.check_out.data:
                check_out_date = datetime.strptime(
                    form.check_out.data, '%Y-%m-%d'
                )
            else:
                check_out_date = (
                    check_in_date + timedelta(days=1)
                )

            check_in_time_str = request.form.get('check_in_time')
            check_out_time_str = request.form.get('check_out_time')

            now = datetime.now()

            try:
                parts = check_in_time_str.split(':')
                ci_h = int(parts[0])
                ci_m = int(parts[1]) if len(parts) > 1 else 0
            except Exception:
                ci_h, ci_m = now.hour, now.minute

            try:
                parts = check_out_time_str.split(':')
                co_h = int(parts[0])
                co_m = int(parts[1]) if len(parts) > 1 else 0
            except Exception:
                co_h, co_m = 12, 0

            check_in = datetime(
                check_in_date.year,
                check_in_date.month,
                check_in_date.day,
                ci_h,
                ci_m
            )

            check_out = datetime(
                check_out_date.year,
                check_out_date.month,
                check_out_date.day,
                co_h,
                co_m
            )

            actual_check_in = check_in

            if check_out <= check_in:
                flash(
                    'Check-out date and time must be after check-in date and time',
                    'danger'
                )
                return render_template(
                    'new_booking.html',
                    form=form,
                    customers=customers_list,
                    available_rooms=available_rooms,
                    selected_category=selected_category,
                    gst_rate=gst_rate
                )

            stay_duration = max(
                1,
                (check_out.date() - check_in.date()).days
            )

            room = None
            number_of_persons = int(
                request.form.get('number_of_persons', 1)
            )

            # -----------------------------------------
            # ROOM CHARGE CALCULATION
            # -----------------------------------------

            if booking_category == 'custom':

                # Combined rate of all selected rooms x duration.
                base_room_charge = (
                    custom_rate_dec * stay_duration
                )
                extra_person_charge = 0

            else:
                room = db.session.get(Room, room_id)

                if not room or room.status not in [
                    'available', 'cleaning'
                ]:
                    flash(
                        'Selected room is not available',
                        'danger'
                    )
                    return render_template(
                        'new_booking.html',
                        form=form,
                        customers=customers_list,
                        available_rooms=available_rooms,
                        selected_category=selected_category,
                        gst_rate=gst_rate
                    )

                extra_person_charge, _ = calculate_extra_person_charge(
                    room.room_type,
                    number_of_persons,
                    stay_duration
                )

                base_room_charge = (
                    Decimal(str(room.price_per_night or 0))
                    * stay_duration
                )

            # -----------------------------------------
            # CUSTOMER AND BILLING DETAILS
            # -----------------------------------------

            customer_obj = db.session.get(
                Customer, int(customer_id)
            )

            if not customer_obj:
                flash('Selected customer was not found', 'danger')
                return render_template(
                    'new_booking.html',
                    form=form,
                    customers=customers_list,
                    available_rooms=available_rooms,
                    selected_category=selected_category,
                    gst_rate=gst_rate
                )

            gst_mode = request.form.get('gst_mode', 'no_gst')
            company_billing = (
                request.form.get('company_billing') == 'on'
            )

            if company_billing:
                billing_name = (
                    form.billing_name.data.strip()
                    if form.billing_name.data else None
                )

                company_gst = request.form.get(
                    'company_gst', ''
                ).strip()

                company_address = request.form.get(
                    'company_address', ''
                ).strip()

                bill_payer_type = 'company'
                payer_name = billing_name
                payer_phone = None
                payer_address = company_address

            else:
                billing_name = customer_obj.name
                company_gst = None
                company_address = None
                bill_payer_type = 'guest'
                payer_name = customer_obj.name
                payer_phone = customer_obj.phone
                payer_address = customer_obj.address

            advance_dec = Decimal(
                str(form.advance_amount.data or 0)
            )

            # -----------------------------------------
            # CREATE BOOKING
            # -----------------------------------------

            booking = Booking(
                booking_id=generate_booking_id(),
                customer_id=int(customer_id),
                room_id=room_id,
                booking_category=booking_category,
                custom_title=custom_title,
                custom_rate=custom_rate_dec,
                check_in=check_in,
                check_out=check_out,
                actual_check_in=actual_check_in,
                stay_duration=stay_duration,
                number_of_persons=number_of_persons,
                purpose_of_visit=form.purpose_of_visit.data,
                gst_mode=gst_mode,
                room_charge=base_room_charge,
                extra_person_charges=Decimal(
                    str(extra_person_charge)
                ),
                gst_rate=(
                    Decimal('0')
                    if gst_mode == 'no_gst'
                    else Decimal(str(gst_rate))
                ),
                advance_amount=advance_dec,
                billing_name=billing_name,
                company_gst=company_gst,
                company_address=company_address,
                bill_payer_type=bill_payer_type,
                payer_name=payer_name,
                payer_phone=payer_phone,
                payer_address=payer_address,
                notes=form.notes.data,
                status='checked_in',
                checked_in_by=current_user.id
            )

            # -----------------------------------------
            # GST AND TOTAL CALCULATION
            # -----------------------------------------

            subtotal = (
                base_room_charge
                + Decimal(str(extra_person_charge))
            )

            booking.subtotal = subtotal
            gst_rate_decimal = Decimal(str(gst_rate))

            if gst_mode == 'no_gst':
                booking.gst_amount = Decimal('0')
                booking.total_amount = subtotal

            elif gst_mode == 'exclude':
                booking.gst_amount = (
                    subtotal * gst_rate_decimal
                ) / Decimal('100')

                booking.total_amount = (
                    subtotal + booking.gst_amount
                )

            else:
                booking.gst_amount = (
                    subtotal * gst_rate_decimal
                ) / (
                    Decimal('100') + gst_rate_decimal
                )

                booking.total_amount = subtotal

            booking.pending_amount = max(
                Decimal('0'),
                booking.total_amount - booking.advance_amount
            )

            # -----------------------------------------
            # SAVE BOOKING AND SELECTED ROOMS
            # -----------------------------------------

            customer_obj.total_stays += 1

            db.session.add(booking)
            db.session.flush()

            if booking_category == 'custom':

                for selected_room in custom_rooms:

                    db.session.add(
                        BookingRoom(
                            booking_id=booking.id,
                            room_id=selected_room.id
                        )
                    )

                    selected_room.status = 'occupied'

            elif room:
                room.status = 'occupied'

            # -----------------------------------------
            # ADVANCE PAYMENT
            # -----------------------------------------

            if advance_dec > 0:
                adv_method = request.form.get(
                    'advance_payment_method', 'cash'
                )

                db.session.add(
                    Payment(
                        booking_id=booking.id,
                        amount=advance_dec,
                        payment_method=adv_method,
                        payment_status='completed',
                        received_by=current_user.id
                    )
                )

            # -----------------------------------------
            # ACCOMPANYING PERSONS
            # -----------------------------------------

            accompanying_ids = request.form.getlist(
                'accompanying_person_ids'
            )

            for ap_id in accompanying_ids:
                if ap_id:
                    ap = db.session.get(
                        AccompanyingPerson, int(ap_id)
                    )

                    if ap:
                        ap.booking_id = booking.id

            # -----------------------------------------
            # COMMIT
            # -----------------------------------------

            db.session.commit()

            if booking_category == 'custom':
                selected_numbers = ', '.join(
                    r.room_number for r in custom_rooms
                )

                target_label = (
                    f'custom package "{custom_title}" '
                    f'(Rooms: {selected_numbers})'
                )

            else:
                target_label = f'room {room.room_number}'

            log_activity(
                'New Booking',
                f'Booking {booking.booking_id} created for {target_label}'
            )

            flash(
                f'Check-in successful! Booking ID: {booking.booking_id}',
                'success'
            )

            return redirect(url_for('bookings'))

    return render_template(
        'new_booking.html',
        form=form,
        customers=customers_list,
        available_rooms=available_rooms,
        selected_category=selected_category,
        gst_rate=gst_rate
    )

@app.route('/bookings/<int:booking_id>')
@login_required
def booking_detail(booking_id):
    booking = db.get_or_404(Booking, booking_id)
    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)

    if not customer:
        flash('Customer not found', 'danger')
        return redirect(url_for('bookings'))

    payment_summary = get_booking_payment_summary(booking)
    return render_template('booking_detail.html', booking=booking, room=room, customer=customer,
                           payment_summary=payment_summary)


@app.route('/bookings/<int:booking_id>/checkout', methods=['GET', 'POST'])
@login_required
def checkout(booking_id):
    booking = db.get_or_404(Booking, booking_id)

    if booking.status != 'checked_in':
        flash('This booking is already checked out or inactive', 'warning')
        return redirect(url_for('booking_detail', booking_id=booking_id))

    checkout_date = request.args.get('checkout_date')
    checkout_time = request.args.get('checkout_time')
    if checkout_date:
        try:
            if checkout_time:
                time_parts = checkout_time.split(':')
                hour = int(time_parts[0])
                minute = int(time_parts[1]) if len(time_parts) > 1 else 0
                new_checkout = datetime.strptime(checkout_date, '%Y-%m-%d').replace(hour=hour, minute=minute)
            else:
                new_checkout = datetime.strptime(checkout_date, '%Y-%m-%d')

            booking.actual_check_out = new_checkout
            booking.check_out = new_checkout

            if booking.actual_check_in:
                new_duration = (new_checkout.date() - booking.actual_check_in.date()).days
                booking.stay_duration = max(1, new_duration)
            else:
                booking.stay_duration = 1

            db.session.commit()
            flash(f'Checkout date updated to {new_checkout.strftime("%d %b %Y %I:%M %p")}', 'success')
        except Exception as e:
            flash(f'Error updating checkout date: {str(e)}', 'danger')

    discount = request.args.get('discount')
    if discount is not None:
        try:
            discount_val = Decimal(str(discount))
            if discount_val < 0:
                raise ValueError('Discount cannot be negative')
            booking.discount = discount_val
            db.session.commit()
            flash(f'Discount updated to Rs. {discount}', 'success')
        except Exception as e:
            flash(f'Error updating discount: {str(e)}', 'danger')

    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)
    extra_form = ExtraChargeForm()
    payment_form = PaymentForm()

    bill_data = calculate_bill(booking)
    if 'error' in bill_data:
        flash(f'Bill calculation note: {bill_data["error"]}', 'warning')

    booking.extra_charges = Decimal(str(bill_data.get('extra_charges', 0)))
    booking.subtotal = Decimal(str(bill_data.get('subtotal', 0)))
    booking.gst_amount = Decimal(str(bill_data.get('gst_amount', 0)))
    booking.total_amount = Decimal(str(bill_data.get('total_amount', 0)))
    booking.pending_amount = max(Decimal('0'), booking.total_amount - (booking.advance_amount or Decimal('0')))
    db.session.commit()

    if extra_form.validate_on_submit() and 'add_extra_charge' in request.form:
        quantity = int(request.form.get('quantity', 1))
        charge = ExtraCharge(
            booking_id=booking.id,
            charge_type=extra_form.charge_type.data,
            description=extra_form.description.data,
            quantity=quantity,
            amount=Decimal(str(extra_form.amount.data * quantity)),
            created_by=current_user.id
        )
        db.session.add(charge)
        db.session.commit()

        bill_data = calculate_bill(booking)
        booking.extra_charges = Decimal(str(bill_data.get('extra_charges', 0)))
        booking.subtotal = Decimal(str(bill_data.get('subtotal', 0)))
        booking.gst_amount = Decimal(str(bill_data.get('gst_amount', 0)))
        booking.total_amount = Decimal(str(bill_data.get('total_amount', 0)))
        booking.pending_amount = max(Decimal('0'), booking.total_amount - (booking.advance_amount or Decimal('0')))
        db.session.commit()

        log_activity('Extra Charge', f'Added {extra_form.charge_type.data} charge to {booking.booking_id}')
        flash('Extra charge added', 'success')
        return redirect(url_for('checkout', booking_id=booking_id))

    if payment_form.validate_on_submit() and 'add_payment' in request.form:
        amt = Decimal(str(payment_form.amount.data))
        payment = Payment(
            booking_id=booking.id,
            amount=amt,
            payment_method=payment_form.payment_method.data,
            payment_status='completed',
            transaction_id=payment_form.transaction_id.data,
            received_by=current_user.id
        )
        db.session.add(payment)

        booking.advance_amount = (booking.advance_amount or Decimal('0')) + amt
        booking.pending_amount = max(Decimal('0'), booking.total_amount - booking.advance_amount)
        db.session.commit()

        log_activity('Payment', f'Payment of Rs. {amt} received for {booking.booking_id}')
        flash('Payment recorded', 'success')
        return redirect(url_for('checkout', booking_id=booking_id))

    if request.method == 'POST' and 'process_checkout' in request.form:
        try:
            discount_raw = request.form.get('discount', '0')
            discount_val = Decimal(str(discount_raw if discount_raw != '' else '0'))
        except Exception:
            discount_val = Decimal('0')

        now = datetime.now()
        manual_date = request.form.get('checkout_date', '')
        manual_time = request.form.get('checkout_time', '')

        if manual_date and manual_time:
            try:
                date_parts = manual_date.split('-')
                time_parts = manual_time.split(':')
                new_checkout = datetime(
                    int(date_parts[0]), int(date_parts[1]), int(date_parts[2]),
                    int(time_parts[0]), int(time_parts[1])
                )
                booking.actual_check_out = new_checkout
                booking.check_out = new_checkout

                if booking.actual_check_in:
                    new_duration = (new_checkout.date() - booking.actual_check_in.date()).days
                    booking.stay_duration = max(1, new_duration)
            except Exception:
                booking.actual_check_out = now
        else:
            booking.actual_check_out = now

        booking.discount = discount_val
        booking.status = 'checked_out'
        booking.checked_out_by = current_user.id

        bill_data = calculate_bill(booking)
        booking.subtotal = Decimal(str(bill_data.get('subtotal', 0)))
        booking.gst_amount = Decimal(str(bill_data.get('gst_amount', 0)))
        booking.total_amount = Decimal(str(bill_data.get('total_amount', 0)))

        remaining_due = max(Decimal('0'), booking.total_amount - (booking.advance_amount or Decimal('0')))
        settle_balance = request.form.get('settle_balance') == 'on'

        if settle_balance and remaining_due > 0:
            final_method = request.form.get('final_payment_method', 'cash')
            db.session.add(Payment(
                booking_id=booking.id,
                amount=remaining_due,
                payment_method=final_method,
                payment_status='completed',
                received_by=current_user.id
            ))
            booking.advance_amount = booking.total_amount
            booking.pending_amount = Decimal('0')
        else:
            booking.pending_amount = remaining_due

        for payment in booking.payments:
            if payment.payment_status == 'pending':
                payment.payment_status = 'completed'

        release_booking_rooms(booking)

        if not booking.invoice:
            invoice = Invoice(
                invoice_number=generate_invoice_number(),
                booking_id=booking.id
            )
            db.session.add(invoice)
            db.session.flush()
            inv_num = invoice.invoice_number
        else:
            inv_num = booking.invoice.invoice_number

        db.session.commit()

        log_activity('Checkout', f'Booking {booking.booking_id} checked out (Invoice: {inv_num})')
        flash(f'Check-out successful! Invoice #{inv_num} generated.', 'success')
        return redirect(url_for('booking_detail', booking_id=booking_id))

    return render_template('checkout.html', booking=booking, room=room, customer=customer,
                           extra_form=extra_form, payment_form=payment_form, bill_data=bill_data)


@app.route('/bookings/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)

    if booking.status == 'checked_out':
        return jsonify({
            'success': False,
            'error': 'Cannot cancel checked-out booking'
        }), 400

    if booking.status == 'cancelled':
        return jsonify({
            'success': False,
            'error': 'Booking is already cancelled'
        }), 400

    release_booking_rooms(booking)

    booking.status = 'cancelled'

    db.session.commit()

    log_activity(
        'Cancel Booking',
        f'Booking {booking.booking_id} cancelled'
    )

    return jsonify({'success': True})

@app.route('/bookings/<int:booking_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)

    booking_number = booking.booking_id

    # Release all rooms if this booking is still active.
    if booking.status == 'checked_in':
        release_booking_rooms(booking)

    # Remove invoice record, if present.
    if booking.invoice:
        db.session.delete(booking.invoice)

    # Remove payment records.
    Payment.query.filter_by(
        booking_id=booking.id
    ).delete(synchronize_session=False)

    # Remove extra charges.
    ExtraCharge.query.filter_by(
        booking_id=booking.id
    ).delete(synchronize_session=False)

    # Detach accompanying persons without deleting customer records.
    AccompanyingPerson.query.filter_by(
        booking_id=booking.id
    ).update(
        {'booking_id': None},
        synchronize_session=False
    )

    # Remove custom room associations.
    for booking_room in list(booking.custom_rooms):
        db.session.delete(booking_room)

    customer = db.session.get(Customer, booking.customer_id)

    if customer and customer.total_stays and customer.total_stays > 0:
        customer.total_stays -= 1

    db.session.delete(booking)
    db.session.commit()

    log_activity(
        'Delete Booking',
        f'Booking {booking_number} permanently deleted'
    )

    flash(
        f'Booking {booking_number} deleted successfully.',
        'success'
    )

    return redirect(url_for('bookings'))

@app.route('/bookings/<int:booking_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_booking(booking_id):
    booking = db.get_or_404(Booking, booking_id)

    if booking.status != 'checked_in':
        flash('Only active bookings can be edited', 'warning')
        return redirect(url_for('booking_detail', booking_id=booking_id))

    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)

    if request.method == 'POST':
        new_check_in = request.form.get('check_in_date')
        new_check_out = request.form.get('check_out_date')
        new_persons = int(request.form.get('number_of_persons', 1))
        purpose_of_visit = request.form.get('purpose_of_visit', booking.purpose_of_visit)
        gst_mode = request.form.get('gst_mode', booking.gst_mode or 'no_gst')

        if new_check_in and new_check_out:
            check_in = datetime.strptime(new_check_in, '%Y-%m-%d')
            check_out = datetime.strptime(new_check_out, '%Y-%m-%d')
            stay_duration = (check_out.date() - check_in.date()).days

            if stay_duration < 1:
                flash('Check-out must be after check-in', 'danger')
                return redirect(url_for('edit_booking', booking_id=booking_id))

            booking.check_in = check_in
            booking.check_out = check_out
            booking.stay_duration = stay_duration
            booking.number_of_persons = new_persons
            booking.purpose_of_visit = purpose_of_visit
            booking.gst_mode = gst_mode

            if booking.booking_category == 'custom':
                booking.custom_title = request.form.get('custom_title', booking.custom_title).strip()
                booking.custom_rate = Decimal(str(request.form.get('custom_rate') or booking.custom_rate or 0))
                base_room_charge = booking.custom_rate * stay_duration
                extra_person_charge = 0
            elif room:
                base_room_charge = Decimal(str(room.price_per_night or 0)) * stay_duration
                extra_person_charge, _ = calculate_extra_person_charge(room.room_type, new_persons, stay_duration)
            else:
                base_room_charge = Decimal('0')
                extra_person_charge = 0

            booking.room_charge = base_room_charge
            booking.extra_person_charges = Decimal(str(extra_person_charge))

            gst_rate = Decimal(str(Settings.get('gst_rate', '5')))
            booking.gst_rate = Decimal('0') if gst_mode == 'no_gst' else gst_rate

            bill_data = calculate_bill(booking)
            booking.subtotal = Decimal(str(bill_data.get('subtotal', 0)))
            booking.gst_amount = Decimal(str(bill_data.get('gst_amount', 0)))
            booking.total_amount = Decimal(str(bill_data.get('total_amount', 0)))
            booking.pending_amount = max(Decimal('0'), booking.total_amount - (booking.advance_amount or Decimal('0')))

            db.session.commit()

            log_activity('Edit Booking', f'Booking {booking.booking_id} updated')
            flash('Booking updated successfully!', 'success')
            return redirect(url_for('booking_detail', booking_id=booking_id))

    return render_template('edit_booking.html', booking=booking, room=room, customer=customer)


@app.route('/api/charges/<int:charge_id>', methods=['DELETE'])
@login_required
def delete_charge(charge_id):
    charge = db.get_or_404(ExtraCharge, charge_id)
    booking = db.session.get(Booking, charge.booking_id)

    db.session.delete(charge)
    db.session.commit()

    bill_data = calculate_bill(booking)
    booking.extra_charges = Decimal(str(bill_data.get('extra_charges', 0)))
    booking.subtotal = Decimal(str(bill_data.get('subtotal', 0)))
    booking.gst_amount = Decimal(str(bill_data.get('gst_amount', 0)))
    booking.total_amount = Decimal(str(bill_data.get('total_amount', 0)))
    booking.pending_amount = max(Decimal('0'), booking.total_amount - (booking.advance_amount or Decimal('0')))
    db.session.commit()

    log_activity('Delete Charge', f'Deleted charge from {booking.booking_id}')
    return jsonify({'success': True})




# ==================== PRE-WEDDING BOOKINGS ====================

@app.route('/wedding-bookings')
@login_required
def pre_wedding_bookings():

    bookings = PreWeddingBooking.query.order_by(
        PreWeddingBooking.created_at.desc()
    ).all()

    return render_template(
        'pre_wedding_bookings.html',
        bookings=bookings
    )


@app.route('/wedding-bookings/new', methods=['GET', 'POST'])
@login_required
def new_pre_wedding_booking():

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()
        notes = request.form.get('notes', '').strip()

        try:
            advance = Decimal(
                request.form.get('advance_paid', '0') or '0'
            )
            remaining = Decimal(
                request.form.get('remaining_amount', '0') or '0'
            )

            check_in_value = request.form.get('possible_check_in', '')
            check_out_value = request.form.get('possible_check_out', '')

            check_in = (
                datetime.fromisoformat(check_in_value)
                if check_in_value else None
            )

            check_out = (
                datetime.fromisoformat(check_out_value)
                if check_out_value else None
            )

            if advance < 0 or remaining < 0:
                raise ValueError("Amounts cannot be negative")

            if check_in and check_out and check_out <= check_in:
                raise ValueError("Check-out must be after check-in")

        except (ValueError, ArithmeticError):
            flash('Please enter valid booking details.', 'danger')
            return render_template('pre_wedding_form.html', booking=None)

        if not name or not phone:
            flash('Name and phone are required.', 'danger')
            return render_template('pre_wedding_form.html', booking=None)

        booking = PreWeddingBooking(
            name=name,
            phone=phone,
            possible_check_in=check_in,
            possible_check_out=check_out,
            advance_paid=advance,
            remaining_amount=remaining,
            notes=notes,
            status='pending'
        )

        db.session.add(booking)
        db.session.commit()

        flash('Pre-wedding booking added successfully!', 'success')
        return redirect(url_for('pre_wedding_bookings'))

    return render_template('pre_wedding_form.html', booking=None)


@app.route('/wedding-bookings/<int:booking_id>/edit',
           methods=['GET', 'POST'])
@login_required
def edit_pre_wedding_booking(booking_id):

    booking = db.get_or_404(PreWeddingBooking, booking_id)

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        phone = request.form.get('phone', '').strip()

        try:
            advance = Decimal(
                request.form.get('advance_paid', '0') or '0'
            )
            remaining = Decimal(
                request.form.get('remaining_amount', '0') or '0'
            )

            check_in_value = request.form.get('possible_check_in', '')
            check_out_value = request.form.get('possible_check_out', '')

            check_in = (
                datetime.fromisoformat(check_in_value)
                if check_in_value else None
            )

            check_out = (
                datetime.fromisoformat(check_out_value)
                if check_out_value else None
            )

            if advance < 0 or remaining < 0:
                raise ValueError("Amounts cannot be negative")

            if check_in and check_out and check_out <= check_in:
                raise ValueError("Invalid dates")

        except (ValueError, ArithmeticError):
            flash('Please enter valid booking details.', 'danger')
            return render_template(
                'pre_wedding_form.html',
                booking=booking
            )

        if not name or not phone:
            flash('Name and phone are required.', 'danger')
            return render_template(
                'pre_wedding_form.html',
                booking=booking
            )

        booking.name = name
        booking.phone = phone
        booking.possible_check_in = check_in
        booking.possible_check_out = check_out
        booking.advance_paid = advance
        booking.remaining_amount = remaining
        booking.notes = request.form.get('notes', '').strip()
        booking.status = request.form.get('status', 'pending')

        if booking.status not in ('pending', 'confirmed', 'cancelled'):
            booking.status = 'pending'

        db.session.commit()

        flash('Pre-wedding booking updated successfully!', 'success')
        return redirect(url_for('pre_wedding_bookings'))

    return render_template(
        'pre_wedding_form.html',
        booking=booking
    )


@app.route('/wedding-bookings/<int:booking_id>/delete',
           methods=['POST'])
@login_required
def delete_pre_wedding_booking(booking_id):

    booking = db.get_or_404(PreWeddingBooking, booking_id)

    db.session.delete(booking)
    db.session.commit()

    flash('Pre-wedding booking deleted successfully!', 'success')

    return redirect(url_for('pre_wedding_bookings'))

# ==================== INVOICES ====================

@app.route('/invoices')
@login_required
def invoices():
    invoices_list = Invoice.query.order_by(Invoice.generated_at.desc()).all()
    return render_template('invoices.html', invoices=invoices_list)


@app.route('/invoices/<int:invoice_id>')
@login_required
def invoice_detail(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    booking = db.session.get(Booking, invoice.booking_id)
    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)

    payment_summary = get_booking_payment_summary(booking)
    return render_template('invoice.html', invoice=invoice, booking=booking, room=room,
                           customer=customer, payment_summary=payment_summary)


@app.route('/invoices/<int:invoice_id>/print')
@login_required
def print_invoice_page(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    booking = db.session.get(Booking, invoice.booking_id)

    if not booking:
        abort(404)

    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)

    payment_summary = get_booking_payment_summary(booking)

    return render_template(
        'print_invoice.html',
        invoice=invoice,
        booking=booking,
        room=room,
        customer=customer,
        payment_summary=payment_summary
    )
@app.route('/invoices/<int:invoice_id>/download')
@login_required
def download_invoice(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    booking = db.session.get(Booking, invoice.booking_id)
    room = db.session.get(Room, booking.room_id) if booking.room_id else None
    customer = db.session.get(Customer, booking.customer_id)

    pdf_buffer = create_pdf_invoice(invoice, booking, customer, room)

    return send_file(
        pdf_buffer,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'{invoice.invoice_number}.pdf'
    )


# ==================== PAYMENTS ====================

@app.route('/payments')
@login_required
def payments():
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')

    query = Payment.query.order_by(Payment.created_at.desc())

    if date_from:
        query = query.filter(Payment.created_at >= datetime.strptime(date_from, '%Y-%m-%d'))
    if date_to:
        query = query.filter(Payment.created_at <= datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1))

    payments_list = query.all()
    return render_template('payments.html', payments=payments_list)


# ==================== EXPENSES ====================

@app.route('/expenses', methods=['GET', 'POST'])
@login_required
def expenses():
    form = ExpenseForm()

    if form.validate_on_submit():
        expense = Expense(
            category=form.category.data,
            description=form.description.data,
            amount=Decimal(str(form.amount.data)),
            expense_date=form.expense_date.data,
            added_by=current_user.id
        )
        db.session.add(expense)
        db.session.commit()
        log_activity('Expense', f'Expense of Rs. {form.amount.data} added ({form.category})')
        flash('Expense added successfully', 'success')
        return redirect(url_for('expenses'))

    expenses_list = Expense.query.order_by(Expense.expense_date.desc()).limit(100).all()
    return render_template('expenses.html', form=form, expenses=expenses_list)


@app.route('/api/expenses/total')
@login_required
def api_expenses_total():
    month = int(request.args.get('month', datetime.now().month))
    year = int(request.args.get('year', datetime.now().year))

    total = db.session.query(db.func.sum(Expense.amount)).filter(
        db.extract('month', Expense.expense_date) == month,
        db.extract('year', Expense.expense_date) == year
    ).scalar() or 0

    return jsonify({'total': float(total)})


# ==================== REPORTS ====================

@app.route('/reports')
@login_required
def reports():
    month = datetime.now().month
    year = datetime.now().year
    start_date = datetime(year, month, 1)
    end_date = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)

    revenue = db.session.query(db.func.sum(Payment.amount)).filter(
        Payment.created_at >= start_date,
        Payment.created_at < end_date,
        Payment.payment_status == 'completed'
    ).scalar() or 0

    expenses_total = db.session.query(db.func.sum(Expense.amount)).filter(
        Expense.expense_date >= start_date.date(),
        Expense.expense_date < end_date.date()
    ).scalar() or 0

    bookings_count = Booking.query.filter(
        Booking.created_at >= start_date,
        Booking.created_at < end_date
    ).count()

    profit = float(revenue) - float(expenses_total)

    return render_template('reports.html',
        revenue=float(revenue),
        expenses_total=float(expenses_total),
        profit=profit,
        bookings_count=bookings_count
    )


@app.route('/reports/revenue')
@login_required
def revenue_report():
    month = int(request.args.get('month', datetime.now().month))
    year = int(request.args.get('year', datetime.now().year))

    start_date = datetime(year, month, 1)
    end_date = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)

    revenue = db.session.query(db.func.sum(Payment.amount)).filter(
        Payment.created_at >= start_date,
        Payment.created_at < end_date,
        Payment.payment_status == 'completed'
    ).scalar() or 0

    expenses_total = db.session.query(db.func.sum(Expense.amount)).filter(
        Expense.expense_date >= start_date.date(),
        Expense.expense_date < end_date.date()
    ).scalar() or 0

    bookings_count = Booking.query.filter(
        Booking.created_at >= start_date,
        Booking.created_at < end_date
    ).count()

    profit = float(revenue) - float(expenses_total)

    daily_data = []
    for day in range(1, 32):
        try:
            current_date = datetime(year, month, day)
        except ValueError:
            break

        day_revenue = db.session.query(db.func.sum(Payment.amount)).filter(
            db.extract('year', Payment.created_at) == year,
            db.extract('month', Payment.created_at) == month,
            db.extract('day', Payment.created_at) == day,
            Payment.payment_status == 'completed'
        ).scalar() or 0

        day_expense = db.session.query(db.func.sum(Expense.amount)).filter(
            db.extract('year', Expense.expense_date) == year,
            db.extract('month', Expense.expense_date) == month,
            db.extract('day', Expense.expense_date) == day
        ).scalar() or 0

        daily_data.append({
            'date': current_date.strftime('%d %b'),
            'revenue': float(day_revenue),
            'expense': float(day_expense),
            'profit': float(day_revenue) - float(day_expense)
        })

    return render_template('revenue_report.html',
        revenue=float(revenue),
        expenses=float(expenses_total),
        profit=profit,
        bookings_count=bookings_count,
        daily_data=daily_data,
        month=month,
        year=year
    )


@app.route('/reports/occupancy')
@login_required
def occupancy_report():
    month = int(request.args.get('month', datetime.now().month))
    year = int(request.args.get('year', datetime.now().year))

    days_in_month = ((datetime(year, month + 1, 1) if month < 12 else datetime(year + 1, 1, 1)) - timedelta(days=1)).day

    bookings_list = Booking.query.filter(
        db.or_(
            db.and_(
                db.extract('year', Booking.check_in) == year,
                db.extract('month', Booking.check_in) <= month
            ),
            db.and_(
                db.extract('year', Booking.check_out) >= year,
                db.extract('month', Booking.check_out) >= month
            )
        )
    ).all()

    all_rooms = Room.query.order_by(Room.room_number).all()
    total_rooms_count = len(all_rooms) or 12
    room_stats = []

    for room in all_rooms:
        room_bookings = [b for b in bookings_list if b.room_id == room.id and b.status == 'checked_out']
        occupied_days = sum(b.stay_duration for b in room_bookings)
        rate = (occupied_days / days_in_month) * 100 if days_in_month > 0 else 0
        room_stats.append({
            'room': room,
            'bookings': len(room_bookings),
            'occupied_days': occupied_days,
            'rate': rate
        })

    total_occupied = sum(r['occupied_days'] for r in room_stats)
    total_rate = (total_occupied / (days_in_month * total_rooms_count)) * 100 if days_in_month > 0 else 0

    type_averages = {}
    for rt in ['classic', 'standard', 'deluxe', 'suite']:
        type_rooms = [r for r in room_stats if r['room'].room_type == rt]
        type_averages[rt] = (sum(r['rate'] for r in type_rooms) / len(type_rooms)) if type_rooms else 0

    return render_template('occupancy_report.html',
        room_stats=room_stats,
        total_rate=total_rate,
        days_in_month=days_in_month,
        month=month,
        year=year,
        type_averages=type_averages
    )


@app.route('/api/reports/export')
@login_required
def export_report():
    report_type = request.args.get('type', 'revenue')
    try:
        month = int(request.args.get('month', datetime.now().month))
    except (ValueError, TypeError):
        month = datetime.now().month
    try:
        year = int(request.args.get('year', datetime.now().year))
    except (ValueError, TypeError):
        year = datetime.now().year

    if report_type == 'revenue':
        start_date = datetime(year, month, 1)
        end_date = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)

        payments_list = Payment.query.filter(
            Payment.created_at >= start_date,
            Payment.created_at < end_date,
            Payment.payment_status == 'completed'
        ).all()

        csv = 'Date,Amount,Method,Received By\n'
        for p in payments_list:
            csv += f'{p.created_at.strftime("%Y-%m-%d")},{p.amount},{p.payment_method},{p.received_by_staff.name if p.received_by_staff else "N/A"}\n'

        return csv, 200, {
            'Content-Type': 'text/csv',
            'Content-Disposition': f'attachment; filename=revenue_report_{month}_{year}.csv'
        }

    return '', 400


# ==================== STAFF ====================

@app.route('/staff')
@login_required
@admin_required
def staff():
    staff_list = Staff.query.order_by(Staff.created_at.desc()).all()
    return render_template('staff.html', staff_list=staff_list)


@app.route('/staff/new', methods=['GET', 'POST'])
@login_required
@admin_required
def new_staff():
    form = StaffForm()

    if form.validate_on_submit():
        staff_member = Staff(
            username=form.username.data,
            name=form.name.data,
            role=form.role.data
        )
        staff_member.set_password(form.password.data)
        db.session.add(staff_member)
        db.session.commit()
        log_activity('New Staff', f'Staff {staff_member.name} added by {current_user.name}')
        flash('Staff added successfully', 'success')
        return redirect(url_for('staff'))

    return render_template('new_staff.html', form=form)


@app.route('/staff/<int:staff_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_staff(staff_id):
    staff_member = db.get_or_404(Staff, staff_id)

    if staff_member.id == current_user.id:
        return jsonify({'success': False, 'error': 'Cannot deactivate yourself'})

    staff_member.is_active = not staff_member.is_active
    db.session.commit()

    status = 'activated' if staff_member.is_active else 'deactivated'
    log_activity('Staff Status', f'Staff {staff_member.name} {status}')

    return jsonify({'success': True, 'is_active': staff_member.is_active})


@app.route('/activity-log')
@login_required
@admin_required
def activity_log():
    logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(100).all()
    return render_template('activity_log.html', logs=logs)


# ==================== HISTORY ====================

@app.route('/history')
@login_required
def history():
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')
    history_type = request.args.get('type', 'all')

    if not date_to:
        date_to = date.today()
    if not date_from:
        date_from = date_to - timedelta(days=30)

    try:
        date_from = datetime.strptime(str(date_from), '%Y-%m-%d') if isinstance(date_from, str) else datetime.combine(date_from, datetime.min.time())
        date_to = datetime.strptime(str(date_to), '%Y-%m-%d') if isinstance(date_to, str) else datetime.combine(date_to, datetime.max.time())
    except ValueError:
        date_from = datetime.combine(date.today() - timedelta(days=30), datetime.min.time())
        date_to = datetime.combine(date.today(), datetime.max.time())

    if history_type in ['all', 'bookings']:
        bookings_list = Booking.query.filter(
            Booking.created_at >= date_from,
            Booking.created_at <= date_to
        ).order_by(Booking.created_at.desc()).all()
    else:
        bookings_list = []

    if history_type in ['all', 'payments']:
        payments_list = Payment.query.filter(
            Payment.created_at >= date_from,
            Payment.created_at <= date_to
        ).order_by(Payment.created_at.desc()).all()
    else:
        payments_list = []

    if history_type in ['all', 'expenses']:
        expenses_list = Expense.query.filter(
            Expense.expense_date >= date_from.date(),
            Expense.expense_date <= date_to.date()
        ).order_by(Expense.expense_date.desc()).all()
    else:
        expenses_list = []

    if history_type in ['all', 'activity']:
        activities = ActivityLog.query.filter(
            ActivityLog.created_at >= date_from,
            ActivityLog.created_at <= date_to
        ).order_by(ActivityLog.created_at.desc()).limit(200).all()
    else:
        activities = []

    total_revenue = sum(float(p.amount) for p in payments_list if p.payment_status == 'completed')
    total_expenses = sum(float(e.amount) for e in expenses_list)
    total_bookings = len(bookings_list)
    checked_out_count = len([b for b in bookings_list if b.status == 'checked_out'])

    return render_template('history.html',
        bookings=bookings_list,
        payments=payments_list,
        expenses=expenses_list,
        activities=activities,
        date_from=date_from.strftime('%Y-%m-%d'),
        date_to=date_to.strftime('%Y-%m-%d'),
        history_type=history_type,
        totals={
            'revenue': total_revenue,
            'expenses': total_expenses,
            'bookings': total_bookings,
            'checked_out': checked_out_count,
            'profit': total_revenue - total_expenses
        }
    )


# ==================== SETTINGS ====================

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        if 'change_password' in request.form:
            current_pass = request.form.get('current_password')
            new_pass = request.form.get('new_password')
            confirm_pass = request.form.get('confirm_password')

            if not current_user.check_password(current_pass):
                flash('Current password is incorrect', 'danger')
            elif new_pass != confirm_pass:
                flash('New passwords do not match', 'danger')
            elif len(new_pass) < 6:
                flash('Password must be at least 6 characters', 'danger')
            else:
                current_user.set_password(new_pass)
                db.session.commit()
                log_activity('Password Change', 'Password changed')
                flash('Password changed successfully', 'success')

        elif 'upload_logo' in request.files:
            file = request.files['upload_logo']
            if file and allowed_file(file.filename):
                filename = 'logo.png'
                file.save(os.path.join('static', filename))
                flash('Logo updated', 'success')

        elif 'update_hotel' in request.form:
            Settings.set('hotel_name', request.form.get('hotel_name', ''))
            Settings.set('hotel_address', request.form.get('hotel_address', ''))
            Settings.set('hotel_phone', request.form.get('hotel_phone', ''))
            Settings.set('hotel_email', request.form.get('hotel_email', ''))
            Settings.set('hotel_gst', request.form.get('hotel_gst', ''))
            Settings.set('hotel_owner', request.form.get('hotel_owner', ''))
            flash('Hotel information updated', 'success')

        elif 'update_prices' in request.form:
            Settings.set('price_classic', request.form.get('price_classic', '1500'))
            Settings.set('price_deluxe', request.form.get('price_deluxe', '2500'))
            Settings.set('price_suite', request.form.get('price_suite', '4000'))
            Settings.set('extra_person_charge', request.form.get('extra_person_charge', '300'))
            flash('Room prices updated', 'success')

        elif 'update_gst' in request.form:
            Settings.set('gst_rate', request.form.get('gst_rate', '5'))
            flash('GST rate updated', 'success')

    hotel_settings = {
        'hotel_name': Settings.get('hotel_name', 'HOTEL SHRI GOVIND'),
        'hotel_address': Settings.get('hotel_address', ''),
        'hotel_phone': Settings.get('hotel_phone', ''),
        'hotel_email': Settings.get('hotel_email', 'hotelshrigovind06@gmail.com'),
        'hotel_gst': Settings.get('hotel_gst', '22AATFH3393Q1ZL'),
        'hotel_owner': Settings.get('hotel_owner', 'Akshay Shukla'),
        'gst_rate': Settings.get('gst_rate', '5'),
        'price_classic': Settings.get('price_classic', '1500'),
        'price_deluxe': Settings.get('price_deluxe', '2500'),
        'price_suite': Settings.get('price_suite', '4000'),
        'extra_person_charge': Settings.get('extra_person_charge', '300'),
    }

    rooms_list = Room.query.order_by(Room.room_number).all()
    return render_template('settings.html', hotel_settings=hotel_settings, rooms=rooms_list)


@app.route('/settings/reset-data', methods=['POST'])
@login_required
def reset_all_data():
    if not current_user.is_admin():
        return jsonify({'success': False, 'error': 'Only admin can reset data'})

    try:
        db.session.query(Payment).delete()
        db.session.query(ExtraCharge).delete()
        db.session.query(Invoice).delete()
        db.session.query(Booking).delete()
        db.session.query(AccompanyingPerson).delete()
        db.session.query(Customer).delete()
        db.session.query(ActivityLog).delete()
        db.session.query(Expense).delete()

        for room in Room.query.all():
            room.status = 'available'

        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})


@app.route('/settings/setup-rooms', methods=['POST'])
@login_required
def setup_rooms():
    if not current_user.is_admin():
        flash('Only admin can setup rooms', 'danger')
        return redirect(url_for('settings'))

    Room.query.delete()

    classic_price = int(Settings.get('price_classic', '1500'))
    deluxe_price = int(Settings.get('price_deluxe', '2500'))
    suite_price = int(Settings.get('price_suite', '4000'))

    rooms_config = [
        ('101', 'classic', classic_price, 0),
        ('102', 'classic', classic_price, 0),
        ('103', 'classic', classic_price, 0),
        ('201', 'deluxe', deluxe_price, 1),
        ('202', 'deluxe', deluxe_price, 1),
        ('203', 'deluxe', deluxe_price, 1),
        ('301', 'deluxe', deluxe_price, 2),
        ('302', 'deluxe', deluxe_price, 2),
        ('303', 'deluxe', deluxe_price, 2),
        ('401', 'suite', suite_price, 3),
        ('402', 'suite', suite_price, 3),
        ('403', 'suite', suite_price, 3),
    ]

    for room_number, room_type, price, floor in rooms_config:
        amenities = '["AC", "TV", "WiFi", "Hot Water"]' if room_type in ['deluxe', 'suite'] else '["TV", "WiFi", "Hot Water"]'
        room = Room(
            room_number=room_number,
            room_type=room_type,
            price_per_night=price,
            status='available',
            floor=floor,
            amenities=amenities
        )
        db.session.add(room)

    db.session.commit()
    flash('Rooms setup completed! 12 rooms created.', 'success')
    return redirect(url_for('rooms'))


# ==================== API ENDPOINTS ====================

@app.route('/api/dashboard/stats')
@login_required
def api_dashboard_stats():
    today = date.today()

    today_revenue = db.session.query(db.func.sum(Payment.amount)).filter(
        db.extract('year', Payment.created_at) == today.year,
        db.extract('month', Payment.created_at) == today.month,
        db.extract('day', Payment.created_at) == today.day,
        Payment.payment_status == 'completed'
    ).scalar() or 0

    occupied = Room.query.filter_by(status='occupied').count()

    pending = db.session.query(db.func.sum(Booking.pending_amount)).filter(
        Booking.status == 'checked_in'
    ).scalar() or 0

    checkouts = Booking.query.filter(
        db.extract('year', Booking.check_out) == today.year,
        db.extract('month', Booking.check_out) == today.month,
        db.extract('day', Booking.check_out) == today.day,
        Booking.status == 'checked_in'
    ).count()

    return jsonify({
        'today_revenue': float(today_revenue),
        'occupancy': occupied,
        'pending': float(pending),
        'checkouts': checkouts
    })


@app.route('/api/rooms/available')
@login_required
def api_available_rooms():
    check_in = request.args.get('check_in')
    check_out = request.args.get('check_out')

    if not check_in or not check_out:
        rooms_list = Room.query.filter_by(status='available').all()
    else:
        check_in_date = datetime.strptime(check_in, '%Y-%m-%d')
        check_out_date = datetime.strptime(check_out, '%Y-%m-%d')

        booked_room_ids = [b.room_id for b in Booking.query.filter(
            Booking.status == 'checked_in',
            Booking.room_id.isnot(None),
            Booking.check_in < check_out_date,
            Booking.check_out > check_in_date
        ).all()]

        rooms_list = Room.query.filter(
            Room.status == 'available',
            ~Room.id.in_(booked_room_ids)
        ).all()

    gst_rate = float(Settings.get('gst_rate', '5'))
    return jsonify([{
        'id': r.id,
        'room_number': r.room_number,
        'room_type': r.room_type,
        'price': float(r.price_per_night) * (1 + gst_rate / 100)
    } for r in rooms_list])


# ==================== INITIALIZATION & MIGRATION ====================

def init_db():
    with app.app_context():
        db.create_all()
        init_settings()

        if not Staff.query.filter_by(username='admin').first():
            admin = Staff(
                username='admin',
                name='Administrator',
                role='admin'
            )
            admin.set_password('admin123')
            db.session.add(admin)

        if Room.query.count() == 0:
            classic_price = int(Settings.get('price_classic', '1500'))
            deluxe_price = int(Settings.get('price_deluxe', '2500'))
            suite_price = int(Settings.get('price_suite', '4000'))

            rooms_config = [
                ('101', 'classic', classic_price, 0),
                ('102', 'classic', classic_price, 0),
                ('103', 'classic', classic_price, 0),
                ('201', 'deluxe', deluxe_price, 1),
                ('202', 'deluxe', deluxe_price, 1),
                ('203', 'deluxe', deluxe_price, 1),
                ('301', 'deluxe', deluxe_price, 2),
                ('302', 'deluxe', deluxe_price, 2),
                ('303', 'deluxe', deluxe_price, 2),
                ('401', 'suite', suite_price, 3),
                ('402', 'suite', suite_price, 3),
                ('403', 'suite', suite_price, 3),
            ]

            for room_number, room_type, price, floor in rooms_config:
                amenities = '["AC", "TV", "WiFi", "Hot Water"]' if room_type in ['deluxe', 'suite'] else '["TV", "WiFi", "Hot Water"]'
                room = Room(
                    room_number=room_number,
                    room_type=room_type,
                    price_per_night=price,
                    status='available',
                    floor=floor,
                    amenities=amenities
                )
                db.session.add(room)

        db.session.commit()
        print("Database initialized!")


def migrate_postgres_schema():
    """Safely adds newer columns to existing PostgreSQL tables on Neon if missing."""
    from sqlalchemy import text
    alter_statements = [
        "ALTER TABLE bookings ALTER COLUMN room_id DROP NOT NULL;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS booking_category VARCHAR(20) DEFAULT 'normal';",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS wedding_package VARCHAR(50);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS custom_title VARCHAR(150);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS custom_rate NUMERIC(10, 2) DEFAULT 0;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS billing_name VARCHAR(200);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS company_gst VARCHAR(20);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS company_address TEXT;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS number_of_persons INTEGER DEFAULT 1;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS gst_mode VARCHAR(20) DEFAULT 'no_gst';",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS extra_person_charges NUMERIC(10, 3) DEFAULT 0;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS bill_payer_type VARCHAR(20) DEFAULT 'guest';",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payer_name VARCHAR(200);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payer_phone VARCHAR(20);",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS payer_address TEXT;",
        "ALTER TABLE bookings ADD COLUMN IF NOT EXISTS purpose_of_visit VARCHAR(50);",
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS age INTEGER;",
        "ALTER TABLE customers ADD COLUMN IF NOT EXISTS id_proof_back_file VARCHAR(255);",
        "ALTER TABLE extra_charges ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 1;",
        "ALTER TABLE accompanying_persons ADD COLUMN IF NOT EXISTS booking_id INTEGER;"
    ]
    for stmt in alter_statements:
        try:
            with db.engine.begin() as conn:
                conn.execute(text(stmt))
        except Exception as e:
            print(f"Postgres schema notice ({stmt}): {e}")


def migrate_database():
    from sqlalchemy import text
    try:
        conn = db.engine.connect()
        trans = conn.begin()

        result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='bookings'"))
        if not result.fetchone():
            trans.commit()
            print("No existing database, skipping migration...")
            return

        result = conn.execute(text("PRAGMA table_info(bookings)"))
        table_info = result.fetchall()
        columns = [row[1] for row in table_info]

        migration_columns = [
            ('booking_category', "ALTER TABLE bookings ADD COLUMN booking_category VARCHAR(20) DEFAULT 'normal'"),
            ('wedding_package', "ALTER TABLE bookings ADD COLUMN wedding_package VARCHAR(50)"),
            ('custom_title', "ALTER TABLE bookings ADD COLUMN custom_title VARCHAR(150)"),
            ('custom_rate', "ALTER TABLE bookings ADD COLUMN custom_rate DECIMAL(10,2) DEFAULT 0"),
            ('billing_name', "ALTER TABLE bookings ADD COLUMN billing_name VARCHAR(200)"),
            ('company_gst', "ALTER TABLE bookings ADD COLUMN company_gst VARCHAR(20)"),
            ('company_address', "ALTER TABLE bookings ADD COLUMN company_address TEXT"),
            ('number_of_persons', "ALTER TABLE bookings ADD COLUMN number_of_persons INTEGER DEFAULT 1"),
            ('gst_mode', "ALTER TABLE bookings ADD COLUMN gst_mode VARCHAR(20) DEFAULT 'no_gst'"),
            ('extra_person_charges', "ALTER TABLE bookings ADD COLUMN extra_person_charges DECIMAL(10,3) DEFAULT 0"),
            ('bill_payer_type', "ALTER TABLE bookings ADD COLUMN bill_payer_type VARCHAR(20) DEFAULT 'guest'"),
            ('payer_name', "ALTER TABLE bookings ADD COLUMN payer_name VARCHAR(200)"),
            ('payer_phone', "ALTER TABLE bookings ADD COLUMN payer_phone VARCHAR(20)"),
            ('payer_address', "ALTER TABLE bookings ADD COLUMN payer_address TEXT"),
            ('purpose_of_visit', "ALTER TABLE bookings ADD COLUMN purpose_of_visit VARCHAR(50)"),
        ]

        for col_name, ddl in migration_columns:
            if col_name not in columns:
                conn.execute(text(ddl))
                print(f"Added {col_name} column to bookings")

        # Refresh columns and check if room_id has NOT NULL (notnull flag is row[3] == 1)
        result = conn.execute(text("PRAGMA table_info(bookings)"))
        updated_info = result.fetchall()
        room_col = next((row for row in updated_info if row[1] == 'room_id'), None)
        if room_col and room_col[3] == 1:
            col_names = [row[1] for row in updated_info]
            cols_csv = ', '.join(col_names)
            conn.execute(text("PRAGMA foreign_keys=OFF"))
            conn.execute(text("ALTER TABLE bookings RENAME TO bookings_old"))
            conn.execute(text("""
                CREATE TABLE bookings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_id VARCHAR(20) UNIQUE NOT NULL,
                    customer_id INTEGER NOT NULL,
                    room_id INTEGER,
                    booking_category VARCHAR(20) DEFAULT 'normal',
                    wedding_package VARCHAR(50),
                    custom_title VARCHAR(150),
                    custom_rate DECIMAL(10,2) DEFAULT 0,
                    check_in DATETIME NOT NULL,
                    check_out DATETIME NOT NULL,
                    actual_check_in DATETIME,
                    actual_check_out DATETIME,
                    stay_duration INTEGER NOT NULL,
                    number_of_persons INTEGER DEFAULT 1,
                    gst_mode VARCHAR(20) DEFAULT 'no_gst',
                    room_charge DECIMAL(10,3) DEFAULT 0,
                    extra_person_charges DECIMAL(10,3) DEFAULT 0,
                    extra_charges DECIMAL(10,3) DEFAULT 0,
                    discount DECIMAL(10,3) DEFAULT 0,
                    subtotal DECIMAL(10,3) DEFAULT 0,
                    gst_rate DECIMAL(5,3) DEFAULT 5,
                    gst_amount DECIMAL(10,3) DEFAULT 0,
                    total_amount DECIMAL(10,3) DEFAULT 0,
                    advance_amount DECIMAL(10,3) DEFAULT 0,
                    pending_amount DECIMAL(10,3) DEFAULT 0,
                    status VARCHAR(20) DEFAULT 'checked_in',
                    checked_in_by INTEGER,
                    checked_out_by INTEGER,
                    billing_name VARCHAR(200),
                    company_gst VARCHAR(20),
                    company_address TEXT,
                    bill_payer_type VARCHAR(20) DEFAULT 'guest',
                    payer_name VARCHAR(200),
                    payer_phone VARCHAR(20),
                    payer_address TEXT,
                    notes TEXT,
                    purpose_of_visit VARCHAR(50),
                    created_at DATETIME,
                    FOREIGN KEY (customer_id) REFERENCES customers(id),
                    FOREIGN KEY (room_id) REFERENCES rooms(id),
                    FOREIGN KEY (checked_in_by) REFERENCES staff(id),
                    FOREIGN KEY (checked_out_by) REFERENCES staff(id)
                )
            """))
            conn.execute(text(f"INSERT INTO bookings ({cols_csv}) SELECT {cols_csv} FROM bookings_old"))
            conn.execute(text("DROP TABLE bookings_old"))
            conn.execute(text("PRAGMA foreign_keys=ON"))
            print("Migrated bookings.room_id to allow NULL for Custom Bookings")

        result = conn.execute(text("PRAGMA table_info(customers)"))
        cust_cols = [row[1] for row in result.fetchall()]
        if 'age' not in cust_cols:
            conn.execute(text("ALTER TABLE customers ADD COLUMN age INTEGER"))
            print("Added age column to customers")
        if 'id_proof_back_file' not in cust_cols:
            conn.execute(text("ALTER TABLE customers ADD COLUMN id_proof_back_file VARCHAR(255)"))
            print("Added ID proof back-side column to customers")

        result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='extra_charges'"))
        if result.fetchone():
            result = conn.execute(text("PRAGMA table_info(extra_charges)"))
            ec_cols = [row[1] for row in result.fetchall()]
            if 'quantity' not in ec_cols:
                conn.execute(text("ALTER TABLE extra_charges ADD COLUMN quantity INTEGER DEFAULT 1"))
                print("Added quantity column to extra_charges")

        result = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='accompanying_persons'"))
        if not result.fetchone():
            conn.execute(text("""
                CREATE TABLE accompanying_persons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER NOT NULL,
                    name VARCHAR(100) NOT NULL,
                    phone VARCHAR(20),
                    age INTEGER,
                    id_proof_type VARCHAR(20),
                    id_proof_number VARCHAR(50),
                    booking_id INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (customer_id) REFERENCES customers(id),
                    FOREIGN KEY (booking_id) REFERENCES bookings(id)
                )
            """))
            print("Created accompanying_persons table")
        else:
            result = conn.execute(text("PRAGMA table_info(accompanying_persons)"))
            ap_cols = [row[1] for row in result.fetchall()]
            if 'booking_id' not in ap_cols:
                conn.execute(text("ALTER TABLE accompanying_persons ADD COLUMN booking_id INTEGER"))
                print("Added booking_id column to accompanying_persons")

        trans.commit()
        print("Migration completed!")
    except Exception as e:
        try:
            trans.rollback()
        except Exception:
            pass
        print(f"Migration error: {e}")


with app.app_context():
    try:
        if 'sqlite' in str(db.engine.url):
            migrate_database()
            init_db()
        else:
            db.create_all()
            migrate_postgres_schema()
            init_db()
    except Exception as e:
        print(f"Startup DB init warning: {e}")


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)