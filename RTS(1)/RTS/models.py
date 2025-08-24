from datetime import datetime, time
from app import db
import logging
from werkzeug.security import generate_password_hash, check_password_hash

class Accountant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone_number = db.Column(db.String(20), nullable=False, unique=True)
    start_time = db.Column(db.Time, default=time(9, 0))  # 9:00 AM
    end_time = db.Column(db.Time, default=time(17, 0))   # 5:00 PM
    password_hash = db.Column(db.String(256))  # For team dashboard login
    blocked_times = db.Column(db.Text)  # JSON string of blocked dates/times
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relationship
    appointments = db.relationship('Appointment', backref='accountant_ref', lazy=True)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<Accountant {self.name}>'

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    client_name = db.Column(db.String(100), nullable=False)
    client_phone = db.Column(db.String(20), nullable=False)
    accountant_id = db.Column(db.Integer, db.ForeignKey('accountant.id'), nullable=False)
    appointment_date = db.Column(db.Date, nullable=False)
    appointment_time = db.Column(db.Time, nullable=False)
    status = db.Column(db.String(20), default='Pending')  # Pending, Confirmed, Declined, Cancelled, Expired
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<Appointment {self.client_name} with {self.accountant_ref.name}>'

class Conversation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    client_phone = db.Column(db.String(20), nullable=False)
    message_text = db.Column(db.Text, nullable=False)
    direction = db.Column(db.String(10), nullable=False)  # 'inbound' or 'outbound'
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    message_sid = db.Column(db.String(50))  # Twilio message SID
    
    def __repr__(self):
        return f'<Conversation {self.client_phone} - {self.direction}>'

class ClientSession(db.Model):
    """Track client conversation state for appointment booking"""
    id = db.Column(db.Integer, primary_key=True)
    client_phone = db.Column(db.String(20), nullable=False, unique=True)
    state = db.Column(db.String(50), default='idle')  # idle, awaiting_name, awaiting_accountant, awaiting_time_selection
    client_name = db.Column(db.String(100))
    selected_accountant_id = db.Column(db.Integer, db.ForeignKey('accountant.id'))
    available_slots = db.Column(db.Text)  # JSON string of available slots
    pending_appointment_id = db.Column(db.Integer, db.ForeignKey('appointment.id'))
    last_updated = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def __repr__(self):
        return f'<ClientSession {self.client_phone} - {self.state}>'

class AdminUser(db.Model):
    """Admin users for dashboard access"""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<AdminUser {self.username}>'

class ChatbotConfig(db.Model):
    """Configuration for Claude chatbot behavior"""
    id = db.Column(db.Integer, primary_key=True)
    tone = db.Column(db.String(20), default='Professional')  # Formal, Friendly, Professional
    custom_responses = db.Column(db.Text)  # JSON string of custom Q&A pairs
    knowledge_base_content = db.Column(db.Text)  # JSON string of knowledge base
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = db.Column(db.String(50))
    
    def __repr__(self):
        return f'<ChatbotConfig {self.tone}>'

def initialize_sample_data():
    """Initialize sample accountants and admin user if they don't exist"""
    try:
        # Create sample accountants if they don't exist
        if Accountant.query.count() == 0:
            accountant1 = Accountant(
                name="John Doe",
                phone_number="+1234567890"
            )
            accountant2 = Accountant(
                name="Jane Smith", 
                phone_number="+0987654321"
            )
            
            db.session.add(accountant1)
            db.session.add(accountant2)
            logging.info("Sample accountants created successfully")
        
        # Create default admin user if doesn't exist
        if AdminUser.query.count() == 0:
            admin = AdminUser(username="joey")
            admin.set_password("123123")
            db.session.add(admin)
            logging.info("Default admin user created")
        
        # Create default chatbot config if doesn't exist
        if ChatbotConfig.query.count() == 0:
            config = ChatbotConfig(
                tone="Professional",
                custom_responses="{}",
                knowledge_base_content="{}",
                updated_by="system"
            )
            db.session.add(config)
            logging.info("Default chatbot config created")
        
        db.session.commit()
        logging.info("Sample data initialization completed")
        
    except Exception as e:
        logging.error(f"Error initializing sample data: {str(e)}")
        db.session.rollback()
