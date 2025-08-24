#!/usr/bin/env python3
"""
Architecture Test Script
Tests the improved SMS flow and state machine to ensure proper functionality.
"""
import os
import sys
import logging
from datetime import datetime

# Add current directory to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_state_machine():
    """Test the conversation state machine"""
    try:
        from conversation_state_machine import ConversationStateMachine, ConversationState
        
        logger.info("Testing ConversationStateMachine...")
        
        # Initialize state machine
        state_machine = ConversationStateMachine()
        
        test_phone = "+1234567890"
        
        # Test 1: Initial session creation
        logger.info("Test 1: Initial session creation")
        session = state_machine.get_session(test_phone)
        assert session is not None, "Session should be created"
        assert state_machine.get_current_state(test_phone) == ConversationState.IDLE
        logger.info("✓ Session created in IDLE state")
        
        # Test 2: Valid state transitions
        logger.info("Test 2: Valid state transitions")
        success, msg = state_machine.transition_to(test_phone, ConversationState.AWAITING_NAME)
        assert success, f"Should allow IDLE -> AWAITING_NAME: {msg}"
        logger.info("✓ Valid transition succeeded")
        
        # Test 3: Invalid state transitions
        logger.info("Test 3: Invalid state transitions")
        success, msg = state_machine.transition_to(test_phone, ConversationState.AWAITING_CONFIRMATION)
        assert not success, "Should not allow AWAITING_NAME -> AWAITING_CONFIRMATION"
        logger.info("✓ Invalid transition properly blocked")
        
        # Test 4: Context data storage
        logger.info("Test 4: Context data storage")
        context_data = {'client_name': 'Test User', 'selected_accountant_id': 1}
        success, msg = state_machine.transition_to(test_phone, ConversationState.AWAITING_ACCOUNTANT, context_data)
        assert success, f"Should store context data: {msg}"
        
        context = state_machine.get_session_context(test_phone)
        assert context['client_name'] == 'Test User', "Should store client name"
        logger.info("✓ Context data stored correctly")
        
        # Test 5: Session cleanup
        logger.info("Test 5: Session cleanup")
        state_machine.clear_session(test_phone)
        assert state_machine.get_current_state(test_phone) == ConversationState.IDLE
        context = state_machine.get_session_context(test_phone)
        assert context['client_name'] is None, "Should clear context data"
        logger.info("✓ Session cleanup works correctly")
        
        logger.info("ConversationStateMachine tests passed! ✓")
        return True
        
    except Exception as e:
        logger.error(f"ConversationStateMachine test failed: {str(e)}")
        return False

def test_message_handlers():
    """Test the message handlers"""
    try:
        from improved_message_handlers import MessageRouter, MessageHandlerContext
        
        logger.info("Testing MessageHandlers...")
        
        # Initialize router
        router = MessageRouter()
        
        test_phone = "+1234567890"
        
        # Test 1: General conversation (no booking intent)
        logger.info("Test 1: General conversation handling")
        response = router.route_message(test_phone, "Hello, how are you?")
        assert response is not None, "Should return a response"
        assert "book" not in response.lower() or "appointment" not in response.lower(), "Should not trigger booking for greeting"
        logger.info("✓ General conversation handled correctly")
        
        # Test 2: Booking intent detection
        logger.info("Test 2: Booking intent detection")
        response = router.route_message(test_phone, "I want to book an appointment")
        assert response is not None, "Should return a response"
        assert ("name" in response.lower() and "accountant" in response.lower()), "Should ask for name and accountant"
        logger.info("✓ Booking intent detected and handled")
        
        # Test 3: Session cleanup
        logger.info("Test 3: Session cleanup")
        cleaned_count = router.cleanup_expired_sessions()
        assert cleaned_count >= 0, "Should return non-negative cleanup count"
        logger.info(f"✓ Session cleanup completed (cleaned {cleaned_count} sessions)")
        
        logger.info("MessageHandlers tests passed! ✓")
        return True
        
    except Exception as e:
        logger.error(f"MessageHandlers test failed: {str(e)}")
        return False

def test_session_cleanup():
    """Test the session cleanup service"""
    try:
        from session_cleanup_service import SessionCleanupService
        
        logger.info("Testing SessionCleanupService...")
        
        cleanup_service = SessionCleanupService()
        
        # Test 1: Get statistics
        logger.info("Test 1: Get session statistics")
        stats = cleanup_service.get_session_statistics()
        assert isinstance(stats, dict), "Should return statistics dictionary"
        logger.info("✓ Statistics retrieved successfully")
        
        # Test 2: Cleanup expired sessions
        logger.info("Test 2: Cleanup expired sessions")
        cleanup_stats = cleanup_service.cleanup_expired_sessions()
        assert isinstance(cleanup_stats, dict), "Should return cleanup statistics"
        logger.info("✓ Cleanup completed successfully")
        
        # Test 3: Full maintenance
        logger.info("Test 3: Full maintenance")
        maintenance_results = cleanup_service.run_full_maintenance()
        assert isinstance(maintenance_results, dict), "Should return maintenance results"
        assert 'timestamp' in maintenance_results, "Should include timestamp"
        logger.info("✓ Full maintenance completed successfully")
        
        logger.info("SessionCleanupService tests passed! ✓")
        return True
        
    except Exception as e:
        logger.error(f"SessionCleanupService test failed: {str(e)}")
        return False

def test_integration():
    """Test end-to-end integration"""
    try:
        logger.info("Testing End-to-End Integration...")
        
        # Test the full booking flow simulation
        from improved_message_handlers import MessageRouter
        
        router = MessageRouter()
        test_phone = "+1555000001"
        
        # Simulate booking flow
        logger.info("Simulating complete booking flow...")
        
        # Step 1: Greeting
        response1 = router.route_message(test_phone, "Hi there!")
        logger.info(f"Greeting response: {response1[:50]}...")
        
        # Step 2: Booking request
        response2 = router.route_message(test_phone, "I want to book an appointment")
        logger.info(f"Booking response: {response2[:50]}...")
        
        # Step 3: Provide name and accountant (this will depend on available accountants)
        response3 = router.route_message(test_phone, "My name is John Smith, I want to book with John Doe")
        logger.info(f"Name/Accountant response: {response3[:50]}...")
        
        # Clean up test session
        router.cleanup_expired_sessions()
        
        logger.info("End-to-End Integration test completed! ✓")
        return True
        
    except Exception as e:
        logger.error(f"Integration test failed: {str(e)}")
        return False

def run_all_tests():
    """Run all architecture tests"""
    logger.info("=" * 60)
    logger.info("Starting ReliableTax Architecture Tests")
    logger.info("=" * 60)
    
    tests = [
        ("State Machine", test_state_machine),
        ("Message Handlers", test_message_handlers), 
        ("Session Cleanup", test_session_cleanup),
        ("Integration", test_integration)
    ]
    
    passed = 0
    failed = 0
    
    for test_name, test_func in tests:
        logger.info(f"\n--- Running {test_name} Tests ---")
        try:
            if test_func():
                passed += 1
                logger.info(f"✓ {test_name} tests PASSED")
            else:
                failed += 1
                logger.error(f"✗ {test_name} tests FAILED")
        except Exception as e:
            failed += 1
            logger.error(f"✗ {test_name} tests FAILED with exception: {str(e)}")
    
    logger.info("\n" + "=" * 60)
    logger.info(f"TEST RESULTS: {passed} PASSED, {failed} FAILED")
    logger.info("=" * 60)
    
    if failed == 0:
        logger.info("🎉 All tests passed! Architecture improvements are working correctly.")
        return True
    else:
        logger.error(f"❌ {failed} test(s) failed. Please check the implementation.")
        return False

if __name__ == "__main__":
    # Set up test environment
    os.environ['FLASK_ENV'] = 'testing'
    
    # Run tests
    success = run_all_tests()
    
    # Exit with appropriate code
    sys.exit(0 if success else 1)