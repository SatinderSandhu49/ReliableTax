"""
Session Cleanup Service
Handles periodic cleanup of expired sessions and maintenance tasks.
"""
import logging
from datetime import datetime, timedelta
from models import ClientSession, Appointment
from conversation_state_machine import ConversationState
from app import db

class SessionCleanupService:
    """Service for cleaning up expired sessions and handling maintenance"""
    
    def __init__(self, timeout_minutes=30):
        self.timeout_minutes = timeout_minutes
        self.logger = logging.getLogger(__name__)
    
    def cleanup_expired_sessions(self) -> dict:
        """
        Clean up expired sessions and return statistics
        Returns dict with cleanup statistics
        """
        try:
            timeout_threshold = datetime.utcnow() - timedelta(minutes=self.timeout_minutes)
            
            # Find expired sessions that are not in IDLE state
            expired_sessions = ClientSession.query.filter(
                ClientSession.last_updated < timeout_threshold,
                ClientSession.state != ConversationState.IDLE.value
            ).all()
            
            stats = {
                'total_expired': len(expired_sessions),
                'states_cleared': {},
                'appointments_affected': 0,
                'errors': []
            }
            
            for session in expired_sessions:
                try:
                    old_state = session.state
                    
                    # Track statistics
                    if old_state not in stats['states_cleared']:
                        stats['states_cleared'][old_state] = 0
                    stats['states_cleared'][old_state] += 1
                    
                    # Handle pending appointments
                    if session.pending_appointment_id:
                        appointment = Appointment.query.get(session.pending_appointment_id)
                        if appointment and appointment.status == 'Pending':
                            # Mark appointment as expired/cancelled after timeout
                            appointment.status = 'Expired'
                            appointment.updated_at = datetime.utcnow()
                            stats['appointments_affected'] += 1
                            
                            self.logger.info(f"Marked appointment {appointment.id} as expired due to session timeout")
                    
                    # Reset session to IDLE
                    self._reset_session(session)
                    
                    self.logger.debug(f"Cleaned up expired session for {session.client_phone} (state: {old_state})")
                    
                except Exception as session_error:
                    error_msg = f"Error cleaning session {session.id}: {str(session_error)}"
                    self.logger.error(error_msg)
                    stats['errors'].append(error_msg)
            
            # Commit all changes
            if stats['total_expired'] > 0:
                db.session.commit()
                self.logger.info(f"Cleaned up {stats['total_expired']} expired sessions")
            
            return stats
            
        except Exception as e:
            self.logger.error(f"Error during session cleanup: {str(e)}")
            db.session.rollback()
            return {'error': str(e)}
    
    def _reset_session(self, session: ClientSession) -> None:
        """Reset session to IDLE state"""
        session.state = ConversationState.IDLE.value
        session.client_name = None
        session.selected_accountant_id = None
        session.available_slots = None
        session.pending_appointment_id = None
        session.last_updated = datetime.utcnow()
    
    def cleanup_orphaned_sessions(self) -> int:
        """
        Clean up sessions that reference non-existent appointments
        Returns number of cleaned sessions
        """
        try:
            # Find sessions with pending appointment IDs that don't exist
            orphaned_sessions = db.session.query(ClientSession).filter(
                ClientSession.pending_appointment_id.isnot(None)
            ).all()
            
            cleaned_count = 0
            
            for session in orphaned_sessions:
                # Check if appointment still exists
                appointment = Appointment.query.get(session.pending_appointment_id)
                if not appointment or appointment.status not in ['Pending', 'Confirmed']:
                    # Appointment doesn't exist or is no longer pending
                    self._reset_session(session)
                    cleaned_count += 1
                    self.logger.debug(f"Cleaned orphaned session for {session.client_phone}")
            
            if cleaned_count > 0:
                db.session.commit()
                self.logger.info(f"Cleaned up {cleaned_count} orphaned sessions")
            
            return cleaned_count
            
        except Exception as e:
            self.logger.error(f"Error cleaning orphaned sessions: {str(e)}")
            db.session.rollback()
            return 0
    
    def get_session_statistics(self) -> dict:
        """Get current session statistics"""
        try:
            stats = {}
            
            # Count sessions by state
            for state in ConversationState:
                count = ClientSession.query.filter_by(state=state.value).count()
                stats[f"sessions_{state.value}"] = count
            
            # Count expired sessions
            timeout_threshold = datetime.utcnow() - timedelta(minutes=self.timeout_minutes)
            expired_count = ClientSession.query.filter(
                ClientSession.last_updated < timeout_threshold,
                ClientSession.state != ConversationState.IDLE.value
            ).count()
            stats['expired_sessions'] = expired_count
            
            # Count orphaned sessions
            orphaned_count = db.session.query(ClientSession).filter(
                ClientSession.pending_appointment_id.isnot(None)
            ).join(
                Appointment, ClientSession.pending_appointment_id == Appointment.id, isouter=True
            ).filter(
                Appointment.id.is_(None)
            ).count()
            stats['orphaned_sessions'] = orphaned_count
            
            return stats
            
        except Exception as e:
            self.logger.error(f"Error getting session statistics: {str(e)}")
            return {'error': str(e)}
    
    def force_reset_session(self, phone_number: str) -> bool:
        """Force reset a specific session (for admin use)"""
        try:
            session = ClientSession.query.filter_by(client_phone=phone_number).first()
            if session:
                old_state = session.state
                self._reset_session(session)
                db.session.commit()
                
                self.logger.info(f"Force reset session for {phone_number} from {old_state} to IDLE")
                return True
            else:
                self.logger.warning(f"No session found for {phone_number}")
                return False
                
        except Exception as e:
            self.logger.error(f"Error force resetting session for {phone_number}: {str(e)}")
            db.session.rollback()
            return False
    
    def run_full_maintenance(self) -> dict:
        """Run all maintenance tasks and return combined statistics"""
        try:
            self.logger.info("Starting full session maintenance")
            
            # Run all cleanup tasks
            expired_stats = self.cleanup_expired_sessions()
            orphaned_count = self.cleanup_orphaned_sessions()
            current_stats = self.get_session_statistics()
            
            maintenance_stats = {
                'timestamp': datetime.utcnow().isoformat(),
                'expired_cleanup': expired_stats,
                'orphaned_cleaned': orphaned_count,
                'current_statistics': current_stats
            }
            
            self.logger.info("Completed full session maintenance")
            return maintenance_stats
            
        except Exception as e:
            self.logger.error(f"Error during full maintenance: {str(e)}")
            return {'error': str(e), 'timestamp': datetime.utcnow().isoformat()}

# Global cleanup service instance
cleanup_service = SessionCleanupService()