"""
Conversation State Machine for SMS Booking Flow
Implements a robust state management system with proper error handling and recovery.
"""
import json
import logging
from datetime import datetime, date, timedelta
from enum import Enum
from typing import Optional, Dict, Any, Tuple
from models import ClientSession, Accountant, Appointment
from app import db

class ConversationState(Enum):
    """Enumeration of all possible conversation states"""
    IDLE = "idle"
    AWAITING_NAME = "awaiting_name"
    AWAITING_ACCOUNTANT = "awaiting_accountant"
    AWAITING_TIME_SELECTION = "awaiting_time_selection"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    BOOKING_COMPLETE = "booking_complete"
    ERROR_RECOVERY = "error_recovery"

class StateTransition:
    """Represents a state transition with validation"""
    def __init__(self, from_state: ConversationState, to_state: ConversationState, 
                 required_data: Optional[list] = None):
        self.from_state = from_state
        self.to_state = to_state
        self.required_data = required_data or []

class ConversationStateMachine:
    """
    Manages conversation state with proper isolation and error recovery.
    Implements timeout handling and context validation.
    """
    
    # Session timeout in minutes
    SESSION_TIMEOUT_MINUTES = 30
    
    # Valid state transitions
    VALID_TRANSITIONS = {
        ConversationState.IDLE: [ConversationState.AWAITING_NAME, ConversationState.AWAITING_ACCOUNTANT],
        ConversationState.AWAITING_NAME: [ConversationState.AWAITING_ACCOUNTANT, ConversationState.AWAITING_TIME_SELECTION, ConversationState.IDLE],
        ConversationState.AWAITING_ACCOUNTANT: [ConversationState.AWAITING_TIME_SELECTION, ConversationState.AWAITING_NAME, ConversationState.IDLE],
        ConversationState.AWAITING_TIME_SELECTION: [ConversationState.AWAITING_CONFIRMATION, ConversationState.AWAITING_ACCOUNTANT, ConversationState.IDLE],
        ConversationState.AWAITING_CONFIRMATION: [ConversationState.BOOKING_COMPLETE, ConversationState.IDLE, ConversationState.ERROR_RECOVERY],
        ConversationState.BOOKING_COMPLETE: [ConversationState.IDLE],
        ConversationState.ERROR_RECOVERY: [ConversationState.IDLE]
    }
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def get_session(self, phone_number: str) -> Optional[ClientSession]:
        """Get session with timeout validation and cleanup"""
        try:
            session = ClientSession.query.filter_by(client_phone=phone_number).first()
            
            if not session:
                # Create new session in IDLE state
                session = ClientSession(
                    client_phone=phone_number,
                    state=ConversationState.IDLE.value
                )
                db.session.add(session)
                db.session.commit()
                return session
            
            # Check for timeout
            if self._is_session_expired(session):
                self.logger.info(f"Session expired for {phone_number}, resetting to IDLE")
                self._reset_session(session)
            
            return session
            
        except Exception as e:
            self.logger.error(f"Error getting session for {phone_number}: {str(e)}")
            return None
    
    def _is_session_expired(self, session: ClientSession) -> bool:
        """Check if session has expired"""
        if not session.last_updated:
            return False
        
        timeout_threshold = datetime.utcnow() - timedelta(minutes=self.SESSION_TIMEOUT_MINUTES)
        return session.last_updated < timeout_threshold
    
    def _reset_session(self, session: ClientSession) -> None:
        """Reset session to IDLE state, preserving only phone number"""
        session.state = ConversationState.IDLE.value
        session.client_name = None
        session.selected_accountant_id = None
        session.available_slots = None
        session.pending_appointment_id = None
        session.last_updated = datetime.utcnow()
        db.session.commit()
    
    def transition_to(self, phone_number: str, new_state: ConversationState, 
                      context_data: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        """
        Transition to new state with validation and error handling
        Returns (success, message)
        """
        try:
            session = self.get_session(phone_number)
            if not session:
                return False, "Unable to get session"
            
            current_state = ConversationState(session.state)
            
            # Validate transition
            if not self._is_valid_transition(current_state, new_state):
                self.logger.warning(f"Invalid transition from {current_state} to {new_state} for {phone_number}")
                # Force reset to IDLE on invalid transition
                self._reset_session(session)
                return False, "Invalid state transition, session reset"
            
            # Update session state
            session.state = new_state.value
            session.last_updated = datetime.utcnow()
            
            # Update context data if provided
            if context_data:
                self._update_session_context(session, context_data)
            
            db.session.commit()
            
            self.logger.info(f"State transition: {current_state} -> {new_state} for {phone_number}")
            return True, "State updated successfully"
            
        except Exception as e:
            self.logger.error(f"Error transitioning state for {phone_number}: {str(e)}")
            db.session.rollback()
            return False, str(e)
    
    def _is_valid_transition(self, current_state: ConversationState, new_state: ConversationState) -> bool:
        """Check if state transition is valid"""
        valid_next_states = self.VALID_TRANSITIONS.get(current_state, [])
        return new_state in valid_next_states
    
    def _update_session_context(self, session: ClientSession, context_data: Dict[str, Any]) -> None:
        """Update session with context data"""
        if 'client_name' in context_data:
            session.client_name = context_data['client_name']
        if 'selected_accountant_id' in context_data:
            session.selected_accountant_id = context_data['selected_accountant_id']
        if 'available_slots' in context_data:
            session.available_slots = json.dumps(context_data['available_slots'])
        if 'pending_appointment_id' in context_data:
            session.pending_appointment_id = context_data['pending_appointment_id']
    
    def get_current_state(self, phone_number: str) -> ConversationState:
        """Get current conversation state"""
        session = self.get_session(phone_number)
        if not session:
            return ConversationState.IDLE
        return ConversationState(session.state)
    
    def get_session_context(self, phone_number: str) -> Dict[str, Any]:
        """Get session context data"""
        session = self.get_session(phone_number)
        if not session:
            return {}
        
        context = {
            'state': session.state,
            'client_name': session.client_name,
            'selected_accountant_id': session.selected_accountant_id,
            'pending_appointment_id': session.pending_appointment_id,
            'last_updated': session.last_updated
        }
        
        # Parse available slots if present
        if session.available_slots:
            try:
                context['available_slots'] = json.loads(session.available_slots)
            except json.JSONDecodeError:
                context['available_slots'] = []
        
        return context
    
    def clear_session(self, phone_number: str) -> bool:
        """Clear session and return to IDLE"""
        try:
            session = self.get_session(phone_number)
            if session:
                self._reset_session(session)
                self.logger.info(f"Session cleared for {phone_number}")
                return True
            return False
        except Exception as e:
            self.logger.error(f"Error clearing session for {phone_number}: {str(e)}")
            return False
    
    def handle_error_recovery(self, phone_number: str, error_context: str) -> str:
        """Handle error recovery with user-friendly message"""
        try:
            # Transition to error recovery state
            success, _ = self.transition_to(phone_number, ConversationState.ERROR_RECOVERY)
            
            if success:
                # Provide helpful recovery message based on context
                recovery_messages = {
                    'booking_timeout': "Your booking session has expired. Let's start fresh! Would you like to schedule an appointment?",
                    'invalid_input': "I didn't understand that. Let's start over - would you like to book an appointment?",
                    'system_error': "I apologize for the technical issue. Let's begin again - how can I help you today?",
                    'context_lost': "I seem to have lost track of our conversation. Let's start fresh - what can I help you with?"
                }
                
                message = recovery_messages.get(error_context, recovery_messages['system_error'])
                
                # Reset to IDLE after showing recovery message
                self.clear_session(phone_number)
                
                return message
            else:
                return "I'm having trouble processing your request. Please try again."
                
        except Exception as e:
            self.logger.error(f"Error in error recovery for {phone_number}: {str(e)}")
            self.clear_session(phone_number)
            return "I apologize for the issue. Please start over by telling me how I can help you."
    
    def is_accountant_phone(self, phone_number: str) -> bool:
        """Check if phone number belongs to an accountant"""
        try:
            return Accountant.query.filter_by(phone_number=phone_number).first() is not None
        except Exception as e:
            self.logger.error(f"Error checking if {phone_number} is accountant: {str(e)}")
            return False
    
    def validate_session_integrity(self, phone_number: str) -> Tuple[bool, str]:
        """Validate session integrity and consistency"""
        try:
            session = self.get_session(phone_number)
            if not session:
                return False, "No session found"
            
            current_state = ConversationState(session.state)
            
            # State-specific validation
            if current_state == ConversationState.AWAITING_TIME_SELECTION:
                if not session.selected_accountant_id or not session.client_name:
                    return False, "Missing required data for time selection"
            
            elif current_state == ConversationState.AWAITING_CONFIRMATION:
                if not session.pending_appointment_id:
                    return False, "Missing appointment for confirmation"
                
                # Verify appointment still exists and is pending
                appointment = Appointment.query.get(session.pending_appointment_id)
                if not appointment or appointment.status != 'Pending':
                    return False, "Appointment no longer valid"
            
            return True, "Session is valid"
            
        except Exception as e:
            self.logger.error(f"Error validating session for {phone_number}: {str(e)}")
            return False, str(e)
    
    def cleanup_expired_sessions(self) -> int:
        """Clean up expired sessions (call this periodically)"""
        try:
            timeout_threshold = datetime.utcnow() - timedelta(minutes=self.SESSION_TIMEOUT_MINUTES)
            
            expired_sessions = ClientSession.query.filter(
                ClientSession.last_updated < timeout_threshold,
                ClientSession.state != ConversationState.IDLE.value
            ).all()
            
            count = 0
            for session in expired_sessions:
                self._reset_session(session)
                count += 1
            
            if count > 0:
                self.logger.info(f"Cleaned up {count} expired sessions")
            
            return count
            
        except Exception as e:
            self.logger.error(f"Error cleaning up expired sessions: {str(e)}")
            return 0