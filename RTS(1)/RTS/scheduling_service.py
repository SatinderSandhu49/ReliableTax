import json
import logging
from datetime import datetime, date, time, timedelta
from models import Accountant, Appointment, ClientSession
from app import db

class SchedulingService:
    def __init__(self):
        self.slot_duration_minutes = 30
        self.business_start = time(9, 0)  # 9:00 AM
        self.business_end = time(17, 0)   # 5:00 PM
    
    def detect_booking_intent(self, message):
        """Detect very explicit booking intent only - for fallback detection"""
        # Only detect the most explicit booking phrases as fallback
        explicit_booking_phrases = [
            'book an appointment', 'schedule an appointment', 'make an appointment',
            'i want to book', 'i need to book', 'can i schedule', 'want to schedule'
        ]
        
        message_lower = message.lower().strip()
        
        # This is only a fallback - Claude should handle most cases
        return any(phrase in message_lower for phrase in explicit_booking_phrases)
    
    def get_available_accountants(self):
        """Get list of all available accountants"""
        try:
            accountants = Accountant.query.all()
            return [{"id": acc.id, "name": acc.name} for acc in accountants]
        except Exception as e:
            logging.error(f"Error getting accountants: {str(e)}")
            return []
    
    def find_accountant_by_name(self, name):
        """Find accountant by name (case-insensitive partial match)"""
        try:
            # Try exact match first
            accountant = Accountant.query.filter(
                Accountant.name.ilike(f"%{name}%")
            ).first()
            
            if accountant:
                return accountant
                
            # If no match, return None
            return None
            
        except Exception as e:
            logging.error(f"Error finding accountant by name: {str(e)}")
            return None
    
    def get_available_slots(self, accountant_id, target_date=None):
        """Get available time slots for an accountant on a specific date"""
        try:
            if target_date is None:
                target_date = date.today()
            elif isinstance(target_date, str):
                target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
            
            accountant = Accountant.query.get(accountant_id)
            if not accountant:
                return []
            
            # Generate all possible slots for the day
            all_slots = self._generate_time_slots(accountant.start_time, accountant.end_time)
            
            # Get existing appointments for this accountant on this date
            existing_appointments = Appointment.query.filter_by(
                accountant_id=accountant_id,
                appointment_date=target_date
            ).filter(
                Appointment.status.in_(['Pending', 'Confirmed'])
            ).all()
            
            # Remove booked slots
            booked_times = {app.appointment_time for app in existing_appointments}
            available_slots = [slot for slot in all_slots if slot not in booked_times]
            
            # Return time objects for consistency
            return available_slots
            
        except Exception as e:
            logging.error(f"Error getting available slots: {str(e)}")
            return []
    
    def _generate_time_slots(self, start_time, end_time):
        """Generate 30-minute time slots between start and end times"""
        slots = []
        current_time = datetime.combine(date.today(), start_time)
        end_datetime = datetime.combine(date.today(), end_time)
        
        while current_time < end_datetime:
            slots.append(current_time.time())
            current_time += timedelta(minutes=self.slot_duration_minutes)
        
        return slots
    
    def create_appointment(self, client_name, client_phone, accountant_id, appointment_date, appointment_time):
        """Create a new appointment"""
        try:
            # Check if slot is still available
            if isinstance(appointment_date, str):
                appointment_date = datetime.strptime(appointment_date, '%Y-%m-%d').date()
            if isinstance(appointment_time, str):
                appointment_time = datetime.strptime(appointment_time, '%H:%M').time()
            
            # Check for conflicts
            existing = Appointment.query.filter_by(
                accountant_id=accountant_id,
                appointment_date=appointment_date,
                appointment_time=appointment_time
            ).filter(
                Appointment.status.in_(['Pending', 'Confirmed'])
            ).first()
            
            if existing:
                return None, "Time slot is no longer available"
            
            # Create appointment
            appointment = Appointment(
                client_name=client_name,
                client_phone=client_phone,
                accountant_id=accountant_id,
                appointment_date=appointment_date,
                appointment_time=appointment_time,
                status='Pending'
            )
            
            db.session.add(appointment)
            db.session.commit()
            
            return appointment, None
            
        except Exception as e:
            logging.error(f"Error creating appointment: {str(e)}")
            db.session.rollback()
            return None, str(e)
    
    def confirm_appointment(self, appointment_id):
        """Confirm an appointment"""
        try:
            appointment = Appointment.query.get(appointment_id)
            if not appointment:
                return False, "Appointment not found"
            
            appointment.status = 'Confirmed'
            appointment.updated_at = datetime.utcnow()
            db.session.commit()
            
            return True, "Appointment confirmed"
            
        except Exception as e:
            logging.error(f"Error confirming appointment: {str(e)}")
            db.session.rollback()
            return False, str(e)
    
    def decline_appointment(self, appointment_id):
        """Decline an appointment"""
        try:
            appointment = Appointment.query.get(appointment_id)
            if not appointment:
                return False, "Appointment not found"
            
            appointment.status = 'Declined'
            appointment.updated_at = datetime.utcnow()
            db.session.commit()
            
            return True, "Appointment declined"
            
        except Exception as e:
            logging.error(f"Error declining appointment: {str(e)}")
            db.session.rollback()
            return False, str(e)
    
    def format_available_slots(self, slots, accountant_name, target_date):
        """Format available slots for SMS display"""
        if not slots:
            return f"No available slots for {accountant_name} on {target_date}. Please try another date or accountant."
        
        formatted_slots = []
        for i, slot in enumerate(slots[:5], 1):  # Limit to 5 slots
            formatted_time = slot.strftime('%I:%M %p')
            formatted_slots.append(f"{i}. {formatted_time}")
        
        slots_text = '\n'.join(formatted_slots)
        return f"Available times for {accountant_name} on {target_date}:\n{slots_text}\n\nPlease reply with the number of your preferred time."
    
    def parse_time_selection(self, message, available_slots):
        """Parse client's time selection from message"""
        try:
            # Try to parse as number (1, 2, 3, etc.)
            if message.strip().isdigit():
                selection = int(message.strip()) - 1
                if 0 <= selection < len(available_slots):
                    return available_slots[selection]
            
            # Try to parse as time format
            time_formats = ['%I:%M %p', '%H:%M', '%I %p', '%I:%M']
            for fmt in time_formats:
                try:
                    parsed_time = datetime.strptime(message.strip(), fmt).time()
                    # Check if parsed time is in available slots
                    for slot in available_slots:
                        if slot == parsed_time:
                            return slot
                except ValueError:
                    continue
            
            return None
            
        except Exception as e:
            logging.error(f"Error parsing time selection: {str(e)}")
            return None
    
    def get_client_session(self, client_phone):
        """Get or create client session"""
        try:
            session = ClientSession.query.filter_by(client_phone=client_phone).first()
            if not session:
                session = ClientSession(client_phone=client_phone)
                db.session.add(session)
                db.session.commit()
            return session
        except Exception as e:
            logging.error(f"Error getting client session: {str(e)}")
            return None
    
    def update_client_session(self, client_phone, **kwargs):
        """Update client session state"""
        try:
            session = self.get_client_session(client_phone)
            for key, value in kwargs.items():
                if hasattr(session, key):
                    setattr(session, key, value)
            
            session.last_updated = datetime.utcnow()
            db.session.commit()
            return session
        except Exception as e:
            logging.error(f"Error updating client session: {str(e)}")
            db.session.rollback()
            return None
    
    def clear_client_session(self, client_phone):
        """Clear client session (reset to idle)"""
        try:
            self.update_client_session(
                client_phone,
                state='idle',
                client_name=None,
                selected_accountant_id=None,
                available_slots=None,
                pending_appointment_id=None
            )
        except Exception as e:
            logging.error(f"Error clearing client session: {str(e)}")
