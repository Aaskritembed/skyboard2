#!/usr/bin/env python3
"""
Test Script for Catiline IoT Device Management System
===================================================

This script tests the functionality of the Catiline IoT Device by sending MQTT
commands and verifying responses. It simulates backend interactions with the device.

Requirements:
- Python 3.8+
- paho-mqtt
- requests

Installation:
pip install paho-mqtt requests

Author: Catiline IoT Team
Version: 1.0.0
"""

import json
import time
import logging
import threading
import paho.mqtt.client as mqtt
from datetime import datetime, timedelta
from typing import Dict, Any

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('test_catiline_device.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CatilineDeviceTester:
    """
    Tester class for interacting with Catiline IoT Device.
    """
    
    def __init__(self, device_id: str, mqtt_broker: str = "broker.hivemq.com", mqtt_port: int = 1883):
        """
        Initialize the tester.
        
        Args:
            device_id (str): Target device identifier
            mqtt_broker (str): MQTT broker address
            mqtt_port (int): MQTT broker port
        """
        self.device_id = device_id
        self.mqtt_broker = mqtt_broker
        self.mqtt_port = mqtt_port
        self.mqtt_keepalive = 60
        self.mqtt_connected = False
        
        # MQTT topics
        self.command_topic = f"catiline/devices/{self.device_id}/command"
        self.response_topic = f"catiline/devices/{self.device_id}/response"
        self.status_topic = f"catiline/devices/{self.device_id}/status"
        
        # Response storage
        self.received_responses = []
        self.received_statuses = []
        
        # MQTT client
        self.mqtt_client = None
        
        logger.info(f"Initialized tester for device {self.device_id}")
    
    def setup_mqtt(self):
        """Initialize and configure MQTT client."""
        try:
            client_id = f"catiline_tester_{self.device_id}_{int(time.time())}"
            self.mqtt_client = mqtt.Client(client_id=client_id)
            
            # Set callbacks
            self.mqtt_client.on_connect = self._on_mqtt_connect
            self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
            self.mqtt_client.on_message = self._on_mqtt_message
            
            # Connect to broker
            logger.info(f"Connecting to MQTT broker: {self.mqtt_broker}:{self.mqtt_port}")
            self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, self.mqtt_keepalive)
            
            # Start MQTT loop in background
            self.mqtt_client.loop_start()
            
            return True
        except Exception as e:
            logger.error(f"MQTT setup failed: {e}")
            return False
    
    def _on_mqtt_connect(self, client, userdata, flags, rc):
        """Handle MQTT connection event."""
        if rc == 0:
            self.mqtt_connected = True
            logger.info(f"Connected to MQTT broker with result code {rc}")
            
            # Subscribe to response and status topics
            client.subscribe(self.response_topic, qos=1)
            client.subscribe(self.status_topic, qos=1)
            logger.info(f"Subscribed to topics: {self.response_topic}, {self.status_topic}")
        else:
            self.mqtt_connected = False
            logger.error(f"Failed to connect to MQTT broker with result code {rc}")
    
    def _on_mqtt_disconnect(self, client, userdata, rc):
        """Handle MQTT disconnection event."""
        self.mqtt_connected = False
        logger.warning(f"Disconnected from MQTT broker with result code {rc}")
        if rc != 0:
            logger.info("Attempting to reconnect...")
    
    def _on_mqtt_message(self, client, userdata, msg):
        """Handle incoming MQTT messages."""
        try:
            topic = msg.topic
            payload = msg.payload.decode('utf-8')
            logger.info(f"Received message on topic {topic}: {payload}")
            
            try:
                message = json.loads(payload)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON message: {e}")
                return
            
            if topic == self.response_topic:
                self.received_responses.append(message)
                logger.info(f"Stored response: {message}")
            elif topic == self.status_topic:
                self.received_statuses.append(message)
                logger.info(f"Stored status: {message}")
                
        except Exception as e:
            logger.error(f"Error processing MQTT message: {e}")
    
    def send_scheduled_command(self, ad_url: str, ad_name: str, content_type: str = "video/mp4"):
        """Send a scheduled command to the device."""
        try:
            tomorrow = datetime.now() + timedelta(days=1)
            command = {
                "Action": "Scheduled",
                "ContentType": content_type,
                "AdUrl": "https://drive.google.com/file/d/1r9LahFttE1Z0QgWs2LngmC3ZKEzroW5j/view?usp=sharing",
                "AdName": ad_name,
                "BookedSlots": [
                    {
                        "StartDate": tomorrow.strftime("%Y-%m-%d"),
                        "StartTime": "14:00",
                        "StopDate": tomorrow.strftime("%Y-%m-%d"),
                        "StopTime": "18:00"
                    }
                ]
            }
            
            return self._send_command(command)
        except Exception as e:
            logger.error(f"Error sending scheduled command: {e}")
            return False
    
    def send_main_command(self, ad_url: str, file_name: str, content_type: str = "video/mp4"):
        """Send a main content command to the device."""
        try:
            command = {
                "Action": "main",
                "ContentType": content_type,
                "AdUrl": "https://drive.google.com/file/d/1r9LahFttE1Z0QgWs2LngmC3ZKEzroW5j/view?usp=sharing",
                "FileName": file_name
            }
            
            return self._send_command(command)
        except Exception as e:
            logger.error(f"Error sending main command: {e}")
            return False
    
    def send_delete_command(self, ad_file_name: str):
        """Send a delete command to the device."""
        try:
            command = {
                "Action": "Delete",
                "AdFileName": ad_file_name
            }
            
            return self._send_command(command)
        except Exception as e:
            logger.error(f"Error sending delete command: {e}")
            return False
    
    def send_reload_command(self):
        """Send a reload command to the device."""
        try:
            command = {
                "Action": "Reload"
            }
            
            return self._send_command(command)
        except Exception as e:
            logger.error(f"Error sending reload command: {e}")
            return False
    
    def send_status_command(self):
        """Send a status request command to the device."""
        try:
            command = {
                "Action": "DeviceStatus"
            }
            
            return self._send_command(command)
        except Exception as e:
            logger.error(f"Error sending status command: {e}")
            return False
    
    def _send_command(self, command: Dict[str, Any]) -> bool:
        """Send a command to the device via MQTT."""
        try:
            if not self.mqtt_connected:
                logger.error("Cannot send command: MQTT not connected")
                return False
            
            command_json = json.dumps(command)
            result = self.mqtt_client.publish(
                self.command_topic,
                command_json,
                qos=1
            )
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                logger.info(f"Command sent: {command_json}")
                return True
            else:
                logger.error(f"Failed to send command: {result.rc}")
                return False
                
        except Exception as e:
            logger.error(f"Error sending command: {e}")
            return False
    
    def wait_for_response(self, action: str, timeout: int = 10) -> Dict[str, Any]:
        """Wait for a specific response type from the device."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            for response in self.received_responses:
                if response.get("Action") == action:
                    self.received_responses.remove(response)
                    return response
            time.sleep(0.5)
        logger.warning(f"Timeout waiting for response with action: {action}")
        return {}
    
    def wait_for_status(self, status_type: str = "heartbeat", timeout: int = 10) -> Dict[str, Any]:
        """Wait for a specific status update from the device."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            for status in self.received_statuses:
                if status.get("Status") == status_type:
                    self.received_statuses.remove(status)
                    return status
            time.sleep(0.5)
        logger.warning(f"Timeout waiting for status: {status_type}")
        return {}
    
    def run_tests(self):
        """Run a series of tests to verify device functionality."""
        logger.info("Starting Catiline IoT Device tests...")
        
        # Test 1: Check MQTT connectivity
        logger.info("Test 1: Checking MQTT connectivity")
        if not self.setup_mqtt():
            logger.error("Test 1 failed: MQTT connection failed")
            return False
        
        # Wait for connection
        time.sleep(2)
        if not self.mqtt_connected:
            logger.error("Test 1 failed: MQTT connection not established")
            return False
        logger.info("Test 1 passed: MQTT connection established")
        
        # Test 2: Send and verify scheduled command
        logger.info("Test 2: Testing scheduled command")
        test_url = "https://drive.google.com/file/d/1r9LahFttE1Z0QgWs2LngmC3ZKEzroW5j/view?usp=sharing"
        test_file = "test_schedule.mp4"
        if not self.send_scheduled_command(test_url, test_file):
            logger.error("Test 2 failed: Could not send scheduled command")
            return False
        
        response = self.wait_for_response("AcknowledgeScheduled")
        if response.get("Status") != "Downloaded":
            logger.error(f"Test 2 failed: Invalid response - {response}")
            return False
        logger.info("Test 2 passed: Scheduled command acknowledged")
        
        # Test 3: Send and verify main command
        logger.info("Test 3: Testing main command")
        test_main_file = "test_main.mp4"
        if not self.send_main_command(test_url, test_main_file):
            logger.error("Test 3 failed: Could not send main command")
            return False
        
        response = self.wait_for_response("AcknowledgeMain")
        if response.get("Status") != "Downloaded":
            logger.error(f"Test 3 failed: Invalid response - {response}")
            return False
        logger.info("Test 3 passed: Main command acknowledged")
        
        # Test 4: Send and verify reload command
        logger.info("Test 4: Testing reload command")
        if not self.send_reload_command():
            logger.error("Test 4 failed: Could not send reload command")
            return False
        
        response = self.wait_for_response("AllFiles")
        if not response.get("AllFiles"):
            logger.error(f"Test 4 failed: Invalid response - {response}")
            return False
        logger.info("Test 4 passed: Reload command acknowledged")
        
        # Test 5: Send and verify status command
        logger.info("Test 5: Testing status command")
        if not self.send_status_command():
            logger.error("Test 5 failed: Could not send status command")
            return False
        
        response = self.wait_for_response("DeviceStatus")
        if not response.get("DeviceInfo"):
            logger.error(f"Test 5 failed: Invalid response - {response}")
            return False
        logger.info("Test 5 passed: Status command acknowledged")
        
        # Test 6: Send and verify delete command
        logger.info("Test 6: Testing delete command")
        if not self.send_delete_command(test_file):
            logger.error("Test 6 failed: Could not send delete command")
            return False
        
        response = self.wait_for_response("AcknowledgeDelete")
        if response.get("Status") not in ["Deleted", "Not Found"]:
            logger.error(f"Test 6 failed: Invalid response - {response}")
            return False
        logger.info("Test 6 passed: Delete command acknowledged")
        
        # Test 7: Verify heartbeat
        logger.info("Test 7: Testing heartbeat")
        status = self.wait_for_status("heartbeat")
        if not status.get("Status") == "heartbeat":
            logger.error(f"Test 7 failed: No heartbeat received - {status}")
            return False
        logger.info("Test 7 passed: Heartbeat received")
        
        logger.info("All tests passed successfully!")
        return True
    
    def shutdown(self):
        """Clean up and disconnect."""
        try:
            if self.mqtt_client:
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
            logger.info("Tester shutdown completed")
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")


def main():
    """Main entry point for the test script."""
    import argparse
    
    parser = argparse.ArgumentParser(description='Catiline IoT Device Tester')
    parser.add_argument('--device-id', required=True, 
                       help='Target device identifier')
    parser.add_argument('--mqtt-broker', default='broker.hivemq.com',
                       help='MQTT broker address')
    parser.add_argument('--mqtt-port', type=int, default=1883,
                       help='MQTT broker port')
    parser.add_argument('--debug', action='store_true',
                       help='Enable debug logging')
    
    args = parser.parse_args()
    
    # Set debug logging if requested
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Create and run tester
    try:
        tester = CatilineDeviceTester(
            device_id=args.device_id,
            mqtt_broker=args.mqtt_broker,
            mqtt_port=args.mqtt_port
        )
        success = tester.run_tests()
        tester.shutdown()
        
        import sys
        sys.exit(0 if success else 1)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import sys
        sys.exit(1)


if __name__ == "__main__":
    main()

