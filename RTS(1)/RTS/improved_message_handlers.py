"""
Improved Message Handlers with Context Isolation
Separates accountant and client message handling with proper error recovery.
"""
import json
import logging
from datetime import datetime, date, timedelta
from typing import Optional, Dict, Any, Tuple
from conversation_state_machine import ConversationStateMachine, ConversationState
from models import Accountant, Appointment, ClientSession
from scheduling_service import SchedulingService
from claude_service import ClaudeService
from twilio_service import TwilioService
from app import db

class MessageHandlerContext:
    """Context object containing all required services"""
    def __init__(self):
        self.state_machine = ConversationStateMachine()
        self.scheduling_service = SchedulingService()
        self.claude_service = ClaudeService()
        self.twilio_service = TwilioService()
        self.logger = logging.getLogger(__name__)

class AccountantMessageHandler:
    """Handles messages from accountants with complete isolation from client booking flow"""
    
    def __init__(self, context: MessageHandlerContext):
        self.context = context
        self.logger = context.logger
    
    def handle_message(self, phone_number: str, message: str, accountant: Accountant) -> str:
        """Process message from verified accountant"""
        try:
            # Clear any stuck client sessions for this accountant
            # This prevents accountants from getting stuck in booking flows
            self._ensure_clean_accountant_session(phone_number)
            
            message_lower = message.strip().lower()
            
            # Handle appointment confirmations first
            confirmation_response = self._handle_confirmation(accountant, message_lower)
            if confirmation_response:
                return confirmation_response
            
            # Handle schedule queries
            schedule_response = self._handle_schedule_query(accountant, message_lower)
            if schedule_response:
                return schedule_response
            
            # Handle general conversation
            return self._handle_general_conversation(accountant, message)
            
        except Exception as e:
            self.logger.error(f"Error handling accountant message from {phone_number}: {str(e)}")
            return f"Hi {accountant.name}! I had trouble processing your message. Please try again or contact support."
    
    def _ensure_clean_accountant_session(self, phone_number: str) -> None:
        """Ensure accountant doesn't have a stuck client session"""
        try:
            session = ClientSession.query.filter_by(client_phone=phone_number).first()
            if session and session.state != ConversationState.IDLE.value:
                self.context.state_machine.clear_session(phone_number)
                self.logger.info(f"Cleared stuck session for accountant {phone_number}")
        except Exception as e:
            self.logger.error(f"Error clearing accountant session: {str(e)}")
    
    def _handle_confirmation(self, accountant: Accountant, message_lower: str) -> Optional[str]:
        """Handle appointment confirmation from accountant"""
        try:
            # Check for confirmation keywords
            confirmation_keywords = ['yes', 'confirm', 'approve', 'accept', 'ok']
            decline_keywords = ['no', 'decline', 'reject', 'deny', 'cancel']
            
            is_confirmation = any(keyword in message_lower for keyword in confirmation_keywords)
            is_decline = any(keyword in message_lower for keyword in decline_keywords)
            
            if not (is_confirmation or is_decline):
                return None
            
            # Find most recent pending appointment
            pending_appointment = Appointment.query.filter_by(
                accountant_id=accountant.id,
                status='Pending'
            ).order_by(Appointment.created_at.desc()).first()
            
            if not pending_appointment:
                return f"Hi {accountant.name}! You don't have any pending appointments to confirm."
            
            if is_confirmation:
                return self._confirm_appointment(accountant, pending_appointment)
            else:
                return self._decline_appointment(accountant, pending_appointment)
                
        except Exception as e:
            self.logger.error(f"Error handling confirmation: {str(e)}")
            return "There was an error processing your confirmation. Please try again."
    
    def _confirm_appointment(self, accountant: Accountant, appointment: Appointment) -> str:
        """Confirm appointment and notify client"""
        try:
            appointment.status = 'Confirmed'
            appointment.updated_at = datetime.utcnow()
            db.session.commit()
            
            # Notify client
            client_message = (
                f"Great news! Your appointment with {accountant.name} on "
                f"{appointment.appointment_date.strftime('%B %d, %Y')} at "
                f"{appointment.appointment_time.strftime('%I:%M %p')} has been confirmed. "
                f"See you then!"
            )
            
            try:
                self.context.twilio_service.send_sms(appointment.client_phone, client_message)
            except Exception as e:
                self.logger.error(f"Error sending client notification: {str(e)}")
            
            # Clear client session
            self.context.state_machine.clear_session(appointment.client_phone)
            
            return (
                f"Perfect! I've confirmed the appointment with {appointment.client_name} "
                f"for {appointment.appointment_date.strftime('%B %d, %Y')} at "
                f"{appointment.appointment_time.strftime('%I:%M %p')} and notified them."
            )
            
        except Exception as e:
            self.logger.error(f"Error confirming appointment: {str(e)}")
            db.session.rollback()
            return "There was an error confirming the appointment. Please try again."
    
    def _decline_appointment(self, accountant: Accountant, appointment: Appointment) -> str:
        """Decline appointment and notify client"""
        try:
            appointment.status = 'Declined'
            appointment.updated_at = datetime.utcnow()
            db.session.commit()
            
            # Notify client
            client_message = (
                f"Unfortunately, {accountant.name} is not available for your requested "
                f"appointment time on {appointment.appointment_date.strftime('%B %d, %Y')} at "
                f"{appointment.appointment_time.strftime('%I:%M %p')}. "
                f"Please feel free to request a different time by texting us again."
            )
            
            try:
                self.context.twilio_service.send_sms(appointment.client_phone, client_message)
            except Exception as e:
                self.logger.error(f"Error sending client notification: {str(e)}")
            
            # Clear client session to allow new booking
            self.context.state_machine.clear_session(appointment.client_phone)
            
            return (
                f"I've declined the appointment with {appointment.client_name} and "
                f"notified them that you're not available for that time slot."
            )
            
        except Exception as e:
            self.logger.error(f"Error declining appointment: {str(e)}")
            db.session.rollback()
            return "There was an error declining the appointment. Please try again."
    
    def _handle_schedule_query(self, accountant: Accountant, message_lower: str) -> Optional[str]:
        """Handle accountant schedule queries"""
        schedule_keywords = [
            'my appointments', 'my schedule', 'what appointments', 
            'appointments today', 'schedule today', 'show schedule'
        ]
        
        if not any(keyword in message_lower for keyword in schedule_keywords):
            return None
        
        try:
            today = date.today()
            next_week = today + timedelta(days=7)
            
            # Today's appointments
            today_appointments = Appointment.query.filter_by(
                accountant_id=accountant.id,
                appointment_date=today
            ).order_by(Appointment.appointment_time).all()
            
            # Upcoming appointments
            upcoming_appointments = Appointment.query.filter(
                Appointment.accountant_id == accountant.id,
                Appointment.appointment_date > today,
                Appointment.appointment_date <= next_week
            ).order_by(Appointment.appointment_date, Appointment.appointment_time).all()
            
            # Format response
            response = f"Hi {accountant.name}! Here's your schedule:\\n\\n"
            
            # Today's appointments
            if today_appointments:
                response += f"📅 TODAY ({today.strftime('%B %d, %Y')}): \\n"
                for apt in today_appointments:
                    status_emoji = {"Confirmed": "✅", "Pending": "⏳", "Declined": "❌"}.get(apt.status, "❓")
                    response += f"{status_emoji} {apt.appointment_time.strftime('%I:%M %p')} - {apt.client_name} ({apt.status})\\n"
            else:
                response += f"📅 TODAY: No appointments scheduled\\n"
            
            # Upcoming appointments
            if upcoming_appointments:
                response += f"\\n📆 UPCOMING:\\n"
                for apt in upcoming_appointments:
                    status_emoji = {"Confirmed": "✅", "Pending": "⏳", "Declined": "❌"}.get(apt.status, "❓")
                    response += f"{status_emoji} {apt.appointment_date.strftime('%m/%d')} at {apt.appointment_time.strftime('%I:%M %p')} - {apt.client_name} ({apt.status})\\n"
            else:
                response += f"\\n📆 UPCOMING: No appointments in the next 7 days\\n"
            
            return response.strip()
            
        except Exception as e:
            self.logger.error(f"Error handling schedule query: {str(e)}")
            return f"Hi {accountant.name}! Sorry, I had trouble retrieving your schedule. Please try again or check your team dashboard."
    
    def _handle_general_conversation(self, accountant: Accountant, message: str) -> str:
        """Handle general conversation from accountant"""
        return f"Hi {accountant.name}! How can I assist you today? You can ask about your schedule or confirm/decline appointment requests."

class ClientMessageHandler:
    """Handles messages from clients with robust state management"""
    
    def __init__(self, context: MessageHandlerContext):
        self.context = context
        self.logger = context.logger
    
    def handle_message(self, phone_number: str, message: str) -> str:
        """Process message from client with state machine"""
        try:
            # Validate session integrity first
            is_valid, validation_message = self.context.state_machine.validate_session_integrity(phone_number)
            if not is_valid:
                self.logger.warning(f"Session validation failed for {phone_number}: {validation_message}")
                return self.context.state_machine.handle_error_recovery(phone_number, 'context_lost')
            
            current_state = self.context.state_machine.get_current_state(phone_number)
            
            # Route to appropriate handler based on current state
            if current_state == ConversationState.IDLE:
                return self._handle_idle_state(phone_number, message)
            elif current_state == ConversationState.AWAITING_NAME:
                return self._handle_awaiting_name(phone_number, message)
            elif current_state == ConversationState.AWAITING_ACCOUNTANT:
                return self._handle_awaiting_accountant(phone_number, message)
            elif current_state == ConversationState.AWAITING_TIME_SELECTION:
                return self._handle_awaiting_time_selection(phone_number, message)
            elif current_state == ConversationState.AWAITING_CONFIRMATION:
                return self._handle_awaiting_confirmation(phone_number, message)
            else:
                return self.context.state_machine.handle_error_recovery(phone_number, 'invalid_state')
                
        except Exception as e:
            self.logger.error(f"Error handling client message from {phone_number}: {str(e)}")
            return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
    
    def _handle_idle_state(self, phone_number: str, message: str) -> str:
        """Handle message when client is in IDLE state"""
        try:
            # Process with Claude first for natural conversation
            claude_response = self.context.claude_service.process_message(message, phone_number, 'idle')
            
            # Check if booking intent detected
            if claude_response.get('intent') == 'booking':
                # Start booking flow
                success, _ = self.context.state_machine.transition_to(
                    phone_number, 
                    ConversationState.AWAITING_NAME
                )
                
                if success:
                    accountants = self.context.scheduling_service.get_available_accountants()
                    accountant_list = ', '.join([acc['name'] for acc in accountants])
                    return (
                        f"I'd be happy to help you schedule an appointment! "
                        f"Please provide your full name and let me know which accountant "
                        f"you'd like to book with. Available accountants: {accountant_list}"
                    )
                else:
                    return "I'm sorry, there was an error starting your booking. Please try again."
            else:
                # Return Claude's natural response
                return claude_response['response']
                
        except Exception as e:
            self.logger.error(f"Error in idle state handler: {str(e)}")
            return "I apologize, but I'm having trouble processing your request. Please try again."
    
    def _handle_awaiting_name(self, phone_number: str, message: str) -> str:
        """Handle name collection"""
        try:
            context = self.context.state_machine.get_session_context(phone_number)
            
            # Extract name from message
            extracted_name = self._extract_name_from_message(message)
            if not extracted_name:
                return "I didn't catch your name. Please tell me your full name so I can book your appointment."
            
            # Check if accountant also mentioned
            accountant = self._extract_accountant_from_message(message)
            
            if accountant:
                # Both name and accountant provided
                return self._proceed_to_time_selection(phone_number, extracted_name, accountant)
            else:
                # Only name provided, ask for accountant
                success, _ = self.context.state_machine.transition_to(
                    phone_number,
                    ConversationState.AWAITING_ACCOUNTANT,
                    {'client_name': extracted_name}
                )
                
                if success:
                    accountants = self.context.scheduling_service.get_available_accountants()
                    accountant_list = ', '.join([acc['name'] for acc in accountants])
                    return f"Thank you {extracted_name}! Which accountant would you like to book with? Available: {accountant_list}"
                else:
                    return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
                    
        except Exception as e:
            self.logger.error(f"Error in awaiting name handler: {str(e)}")
            return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
    
    def _handle_awaiting_accountant(self, phone_number: str, message: str) -> str:
        """Handle accountant selection"""
        try:
            context = self.context.state_machine.get_session_context(phone_number)
            client_name = context.get('client_name')
            
            if not client_name:
                # Name lost, restart
                return self.context.state_machine.handle_error_recovery(phone_number, 'context_lost')
            
            # Extract accountant from message
            accountant = self._extract_accountant_from_message(message)
            if not accountant:
                accountants = self.context.scheduling_service.get_available_accountants()
                accountant_list = ', '.join([acc['name'] for acc in accountants])
                return f"I didn't recognize that accountant name. Please choose from: {accountant_list}"
            
            # Check for self-booking (if client phone matches accountant phone)
            if self.context.state_machine.is_accountant_phone(phone_number):
                sender_accountant = Accountant.query.filter_by(phone_number=phone_number).first()
                if sender_accountant and sender_accountant.name == accountant.name:
                    accountants = self.context.scheduling_service.get_available_accountants()
                    other_accountants = [acc['name'] for acc in accountants if acc['name'] != sender_accountant.name]
                    return f"You can't book appointments with yourself. Please choose from: {', '.join(other_accountants)}"
            
            return self._proceed_to_time_selection(phone_number, client_name, accountant)
            
        except Exception as e:
            self.logger.error(f"Error in awaiting accountant handler: {str(e)}")
            return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
    
    def _proceed_to_time_selection(self, phone_number: str, client_name: str, accountant: Accountant) -> str:
        """Proceed to time selection phase"""
        try:
            # Get available slots for today
            today = date.today()
            available_slots = self.context.scheduling_service.get_available_slots(accountant.id, today)
            
            if not available_slots:
                return f"No available slots for {accountant.name} today. Please try another accountant or date."
            
            # Format slots for JSON storage
            slots_for_storage = [slot.strftime('%H:%M') for slot in available_slots]
            
            # Transition to time selection state
            success, _ = self.context.state_machine.transition_to(
                phone_number,
                ConversationState.AWAITING_TIME_SELECTION,
                {
                    'client_name': client_name,
                    'selected_accountant_id': accountant.id,
                    'available_slots': slots_for_storage
                }
            )
            
            if success:
                return self.context.scheduling_service.format_available_slots(available_slots, accountant.name, today)
            else:
                return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
                
        except Exception as e:
            self.logger.error(f"Error proceeding to time selection: {str(e)}")
            return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
    
    def _handle_awaiting_time_selection(self, phone_number: str, message: str) -> str:
        """Handle time selection"""
        try:
            context = self.context.state_machine.get_session_context(phone_number)
            
            client_name = context.get('client_name')
            accountant_id = context.get('selected_accountant_id')
            available_slots_data = context.get('available_slots', [])
            
            if not all([client_name, accountant_id, available_slots_data]):
                return self.context.state_machine.handle_error_recovery(phone_number, 'context_lost')
            
            # Convert slots back to time objects
            available_slots = [datetime.strptime(slot, '%H:%M').time() for slot in available_slots_data]
            
            # Parse time selection
            selected_time = self.context.scheduling_service.parse_time_selection(message, available_slots)
            if not selected_time:
                return "Please select a valid time by replying with the number (1, 2, 3, etc.) or the time format (e.g., '2:00 PM')."
            
            # Create appointment
            appointment, error = self.context.scheduling_service.create_appointment(
                client_name=client_name,
                client_phone=phone_number,
                accountant_id=accountant_id,
                appointment_date=date.today(),
                appointment_time=selected_time
            )
            
            if not appointment:
                return f"Sorry, there was an error booking your appointment: {error}. Please try again."
            
            # Transition to confirmation state
            success, _ = self.context.state_machine.transition_to(
                phone_number,
                ConversationState.AWAITING_CONFIRMATION,
                {'pending_appointment_id': appointment.id}
            )
            
            if success:
                # Send confirmation request to accountant
                accountant = Accountant.query.get(accountant_id)
                confirmation_message = (
                    f"New appointment request:\\n"
                    f"Client: {client_name}\\n"
                    f"Phone: {phone_number}\\n"
                    f"Date: {appointment.appointment_date.strftime('%B %d, %Y')}\\n"
                    f"Time: {selected_time.strftime('%I:%M %p')}\\n\\n"
                    f"Reply 'YES' to confirm or 'NO' to decline."
                )
                
                try:
                    self.context.twilio_service.send_sms(accountant.phone_number, confirmation_message)
                except Exception as e:
                    self.logger.error(f"Error sending SMS to accountant: {str(e)}")
                
                return f"Thank you! I've sent your appointment request to {accountant.name}. You'll receive a confirmation shortly."
            else:
                return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
                
        except Exception as e:
            self.logger.error(f"Error in time selection handler: {str(e)}")
            return self.context.state_machine.handle_error_recovery(phone_number, 'system_error')
    
    def _handle_awaiting_confirmation(self, phone_number: str, message: str) -> str:
        """Handle messages while waiting for confirmation"""
        # Check if the appointment was confirmed/declined in the meantime
        context = self.context.state_machine.get_session_context(phone_number)
        appointment_id = context.get('pending_appointment_id')
        
        if appointment_id:
            appointment = Appointment.query.get(appointment_id)
            if appointment and appointment.status != 'Pending':
                # Appointment was processed, clear session
                self.context.state_machine.clear_session(phone_number)
                if appointment.status == 'Confirmed':
                    return "Your appointment has been confirmed! You should have received a confirmation message."
                else:
                    return "Your appointment request was declined. Feel free to request a different time."
        
        return "Your appointment request is still pending confirmation from the accountant. Please wait for their response."
    
    def _extract_name_from_message(self, message: str) -> Optional[str]:
        """Extract client name from message"""
        import re
        
        # Pattern 1: "my name is X"
        name_match = re.search(r'my name is ([a-zA-Z\s]+)', message.lower())
        if name_match:
            return name_match.group(1).strip().title()
        
        # Pattern 2: "I'm X" or "I am X"  
        name_match = re.search(r"i'?m ([a-zA-Z\s]+)", message.lower())
        if name_match:
            return name_match.group(1).strip().title()
        
        # Pattern 3: Look for capitalized words that aren't common words
        words = message.split()
        name_words = []
        common_words = {'I', 'Want', 'To', 'Book', 'With', 'My', 'Name', 'Is', 'Too', 'Appointment', 'Schedule'}
        
        for word in words:
            if (word.isalpha() and word.istitle() and 
                word not in common_words and len(word) > 1):
                name_words.append(word)
        
        if name_words:
            return ' '.join(name_words[:2])  # Take first 2 potential name words
        
        return None
    
    def _extract_accountant_from_message(self, message: str) -> Optional[Accountant]:
        """Extract accountant from message"""
        try:
            all_accountants = self.context.scheduling_service.get_available_accountants()
            message_lower = message.lower()
            
            for accountant_info in all_accountants:
                accountant_name = accountant_info['name'].lower()
                
                # Check for full name match
                if accountant_name in message_lower:
                    return Accountant.query.get(accountant_info['id'])
                
                # Check for partial matches (first name only)
                first_name = accountant_name.split()[0]
                if first_name in message_lower and len(first_name) > 2:
                    return Accountant.query.get(accountant_info['id'])
            
            return None
            
        except Exception as e:
            self.logger.error(f"Error extracting accountant: {str(e)}")
            return None

class MessageRouter:
    """Routes messages to appropriate handlers with context isolation"""
    
    def __init__(self):
        self.context = MessageHandlerContext()
        self.accountant_handler = AccountantMessageHandler(self.context)
        self.client_handler = ClientMessageHandler(self.context)
        self.logger = logging.getLogger(__name__)
    
    def route_message(self, phone_number: str, message: str) -> str:
        """Route message to appropriate handler"""
        try:
            # Check if sender is an accountant
            accountant = Accountant.query.filter_by(phone_number=phone_number).first()
            
            if accountant:
                return self.accountant_handler.handle_message(phone_number, message, accountant)
            else:
                return self.client_handler.handle_message(phone_number, message)
                
        except Exception as e:
            self.logger.error(f"Error routing message from {phone_number}: {str(e)}")
            return "I'm sorry, there was an error processing your message. Please try again later."
    
    def cleanup_expired_sessions(self) -> int:
        """Clean up expired sessions"""
        return self.context.state_machine.cleanup_expired_sessions()