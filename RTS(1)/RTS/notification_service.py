from datetime import datetime, date
from app import db
from models import Accountant, Appointment
from twilio_service import TwilioService
import logging

class NotificationService:
    def __init__(self):
        self.twilio_service = TwilioService()
    
    def send_daily_notifications(self):
        """Send daily SMS notifications to all accountants about their appointments"""
        try:
            today = date.today()
            accountants = Accountant.query.all()
            
            for accountant in accountants:
                # Get today's appointments for this accountant
                appointments = Appointment.query.filter_by(
                    accountant_id=accountant.id,
                    appointment_date=today
                ).order_by(Appointment.appointment_time).all()
                
                # Compose message
                if appointments:
                    appointment_list = []
                    for apt in appointments:
                        time_str = apt.appointment_time.strftime('%H:%M')
                        appointment_list.append(f"{time_str} - {apt.client_name} ({apt.status})")
                    
                    appointments_text = "\n".join(appointment_list)
                    message = f"Good morning, {accountant.name}. Your appointments today ({today.strftime('%Y-%m-%d')}):\n\n{appointments_text}"
                else:
                    message = f"Good morning, {accountant.name}. No appointments scheduled for today ({today.strftime('%Y-%m-%d')})."
                
                # Send SMS
                if accountant.phone_number:
                    try:
                        self.twilio_service.send_sms(accountant.phone_number, message)
                        logging.info(f"Daily notification sent to {accountant.name} at {accountant.phone_number}")
                    except Exception as e:
                        logging.error(f"Failed to send daily notification to {accountant.name}: {str(e)}")
                else:
                    logging.warning(f"No phone number for accountant {accountant.name}")
            
            return f"Daily notifications sent to {len(accountants)} accountants"
            
        except Exception as e:
            logging.error(f"Error sending daily notifications: {str(e)}")
            raise e
    
    def get_daily_summary(self):
        """Get summary of today's appointments for all accountants"""
        try:
            today = date.today()
            accountants = Accountant.query.all()
            summary = []
            
            for accountant in accountants:
                appointments = Appointment.query.filter_by(
                    accountant_id=accountant.id,
                    appointment_date=today
                ).count()
                
                summary.append({
                    'accountant_name': accountant.name,
                    'phone_number': accountant.phone_number,
                    'appointments_count': appointments
                })
            
            return summary
            
        except Exception as e:
            logging.error(f"Error getting daily summary: {str(e)}")
            return []