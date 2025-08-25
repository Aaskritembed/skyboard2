#!/usr/bin/env python3
"""
Catiline IoT Device Management System - Raspberry Pi Client
===========================================================

This module implements the device-side functionality for the Catiline IoT 
Device Management System. It handles MQTT communication, file downloads,
and file placement in appropriate folders with proper scheduling support.

Requirements:
- Python 3.8+
- paho-mqtt
- requests
- psutil
- RPi.GPIO (for Raspberry Pi hardware)

Installation:
pip install paho-mqtt requests psutil RPi.GPIO

Author: Catiline IoT Team
Version: 1.1.0
"""

import json
import os
import time
import logging
import threading
import requests
import psutil
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from pathlib import Path
import hashlib
import subprocess
import uuid
import shutil
import tempfile

try:
    import paho.mqtt.client as mqtt
except ImportError:
    print("Error: paho-mqtt not installed. Run: pip install paho-mqtt")
    exit(1)

try:
    import RPi.GPIO as GPIO
except ImportError:
    print("Warning: RPi.GPIO not available. LED status indicators disabled.")
    GPIO = None

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/home/vcs/Downloads/test_catiline_device.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class CatilineIoTDevice:
    """
    Main IoT Device class for Catiline system integration.
    
    Handles MQTT communication and file management for Raspberry Pi devices.
    Compatible with the video player system that expects specific file naming.
    """
    
    def __init__(self, device_id: str, config_file: str = "device_config.json"):
        """
        Initialize the IoT device.
        
        Args:
            device_id (str): Unique device identifier
            config_file (str): Path to device configuration file
        """
        self.device_id = device_id
        self.config = self._load_config(config_file)
        
        # Device information
        self.unique_identity = self._get_mac_address()
        self.device_name = self.config.get('device_name', f'{device_id}')
        
        # File management directories
        self.main_dir = Path("/home/vcs/Desktop/main")
        self.schedule_dir = Path("/home/vcs/Desktop/timescheduling")
        self.main_dir.mkdir(parents=True, exist_ok=True)
        self.schedule_dir.mkdir(parents=True, exist_ok=True)
        
        # Mapping of ad names to file paths for deletion
        self.ad_files: Dict[str, List[str]] = {}
        
        # MQTT configuration
        self.mqtt_broker = self.config.get('mqtt_broker', 'broker.hivemq.com')
        self.mqtt_port = self.config.get('mqtt_port', 1883)
        self.mqtt_keepalive = self.config.get('mqtt_keepalive', 60)
        
        # Topics
        self.command_topic = f"catiline/devices/{self.device_id}/command"
        self.response_topic = f"catiline/devices/{self.device_id}/response"
        self.status_topic = f"catiline/devices/{self.device_id}/status"
        
        # Status tracking
        self.last_heartbeat = time.time()
        
        # GPIO setup for status LEDs (if available)
        self._setup_gpio()
        
        # MQTT client
        self.mqtt_client = None
        self.mqtt_connected = False
        
        # Download tracking
        self.download_progress = {}
        
        logger.info(f"Device {self.device_id} initialized with MAC: {self.unique_identity}")
    
    def _load_config(self, config_file: str) -> Dict[str, Any]:
        """Load device configuration from JSON file."""
        try:
            with open(config_file, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning(f"Config file {config_file} not found. Using defaults.")
            return {}
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in config file: {e}")
            return {}
    
    def _get_mac_address(self) -> str:
        """Get the MAC address of the primary network interface."""
        try:
            interfaces = ['eth0', 'wlan0']
            for interface in interfaces:
                try:
                    with open(f'/sys/class/net/{interface}/address', 'r') as f:
                        return f.read().strip().upper()
                except FileNotFoundError:
                    continue
            
            mac = ':'.join(['{:02x}'.format((uuid.getnode() >> elements) & 0xff) 
                           for elements in range(0,2*6,2)][::-1])
            return mac.upper()
        except Exception as e:
            logger.error(f"Error getting MAC address: {e}")
            return "00:00:00:00:00:00"
    
    def _setup_gpio(self):
        """Setup GPIO pins for status LEDs."""
        if GPIO is None:
            return
            
        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)
            
            self.status_led_pin = self.config.get('status_led_pin', 18)
            self.error_led_pin = self.config.get('error_led_pin', 19)
            
            GPIO.setup(self.status_led_pin, GPIO.OUT)
            GPIO.setup(self.error_led_pin, GPIO.OUT)
            
            GPIO.output(self.status_led_pin, GPIO.HIGH)
            GPIO.output(self.error_led_pin, GPIO.LOW)
            
            logger.info("GPIO setup completed for status LEDs")
        except Exception as e:
            logger.error(f"GPIO setup failed: {e}")
    
    def _set_status_led(self, status: bool):
        """Control status LED."""
        if GPIO is None:
            return
        try:
            GPIO.output(self.status_led_pin, GPIO.HIGH if status else GPIO.LOW)
        except:
            pass
    
    def _set_error_led(self, error: bool):
        """Control error LED."""
        if GPIO is None:
            return
        try:
            GPIO.output(self.error_led_pin, GPIO.HIGH if error else GPIO.LOW)
        except:
            pass
    
    def setup_mqtt(self):
        """Initialize and configure MQTT client."""
        try:
            client_id = f"catiline_device_{self.device_id}_{int(time.time())}"
            self.mqtt_client = mqtt.Client(client_id=client_id)
            
            self.mqtt_client.on_connect = self._on_mqtt_connect
            self.mqtt_client.on_disconnect = self._on_mqtt_disconnect
            self.mqtt_client.on_message = self._on_mqtt_message
            
            logger.info(f"Connecting to MQTT broker: {self.mqtt_broker}:{self.mqtt_port}")
            self.mqtt_client.connect(self.mqtt_broker, self.mqtt_port, self.mqtt_keepalive)
            
            self.mqtt_client.loop_start()
            
            return True
        except Exception as e:
            logger.error(f"MQTT setup failed: {e}")
            self._set_error_led(True)
            return False
    
    def _on_mqtt_connect(self, client, userdata, flags, rc):
        """Handle MQTT connection event."""
        if rc == 0:
            self.mqtt_connected = True
            logger.info(f"Connected to MQTT broker with result code {rc}")
            
            client.subscribe(self.command_topic, qos=1)
            logger.info(f"Subscribed to topic: {self.command_topic}")
            
            self._send_status_update("online")
            self._set_status_led(True)
            self._set_error_led(False)
            
        else:
            self.mqtt_connected = False
            logger.error(f"Failed to connect to MQTT broker with result code {rc}")
            self._set_error_led(True)
    
    def _on_mqtt_disconnect(self, client, userdata, rc):
        """Handle MQTT disconnection event."""
        self.mqtt_connected = False
        logger.warning(f"Disconnected from MQTT broker with result code {rc}")
        self._set_status_led(False)
        
        if rc != 0:
            logger.info("Attempting to reconnect...")
            self._set_error_led(True)
    
    def _on_mqtt_message(self, client, userdata, msg):
        """Handle incoming MQTT messages."""
        try:
            topic = msg.topic
            payload = msg.payload.decode('utf-8')
            logger.info(f"Received message on topic {topic}: {payload}")
            
            try:
                command = json.loads(payload)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON command: {e}")
                self._send_error_response("Invalid JSON format")
                return
            
            action = command.get('Action', '').lower()
            
            if action == 'scheduled':
                self._handle_scheduled_command(command)
            elif action == 'main':
                self._handle_main_command(command)
            elif action == 'delete':
                self._handle_delete_command(command)
            elif action == 'reload':
                self._handle_reload_command(command)
            elif action == 'devicestatus':
                self._handle_status_command(command)
            else:
                logger.warning(f"Unknown command action: {action}")
                self._send_error_response(f"Unknown action: {action}")
                
        except Exception as e:
            logger.error(f"Error processing MQTT message: {e}")
            self._send_error_response(f"Message processing error: {str(e)}")
    
    def _parse_datetime_string(self, date_str: str, time_str: str) -> Optional[datetime]:
        """
        Parse date and time strings into datetime object.
        
        Args:
            date_str (str): Date in format 'YYYY-MM-DD'
            time_str (str): Time in format 'HH:MM' or 'HH:MM:SS'
            
        Returns:
            datetime: Parsed datetime object or None if parsing fails
        """
        try:
            # Handle both HH:MM and HH:MM:SS formats
            if len(time_str.split(':')) == 2:
                time_str += ':00'
                
            datetime_str = f"{date_str} {time_str}"
            return datetime.strptime(datetime_str, "%Y-%m-%d %H:%M:%S")
        except ValueError as e:
            logger.error(f"Error parsing datetime '{date_str} {time_str}': {e}")
            return None
    
    def _generate_scheduled_filename(self, start_dt: datetime, duration_minutes: int, original_ext: str) -> str:
        """
        Generate filename for scheduled video following the expected format:
        YY_MM_DD_HH_MM_plDURATION.ext
        
        Args:
            start_dt (datetime): Start datetime
            duration_minutes (int): Duration in minutes
            original_ext (str): Original file extension
            
        Returns:
            str: Generated filename
        """
        yy = str(start_dt.year % 100).zfill(2)
        mm = str(start_dt.month).zfill(2)
        dd = str(start_dt.day).zfill(2)
        hr = str(start_dt.hour).zfill(2)
        mn = str(start_dt.minute).zfill(2)
        dur_str = f"pl{duration_minutes}"
        
        return f"{yy}_{mm}_{dd}_{hr}_{mn}_{dur_str}{original_ext}"
    
    def _handle_scheduled_command(self, command: Dict[str, Any]):
        """
        Handle scheduled advertisement command.
        Downloads file and places it in schedule directory with proper naming.
        """
        try:
            ad_url = command.get('AdUrl')
            ad_name = command.get('AdName')
            content_type = command.get('ContentType')
            booked_slots = command.get('BookedSlots', [])
            
            if not all([ad_url, ad_name, booked_slots]):
                self._send_error_response("Missing required fields for scheduled command")
                return
            
            logger.info(f"Processing scheduled command for {ad_name} with {len(booked_slots)} slots")
            
            # Download to temporary file first
            with tempfile.NamedTemporaryFile(delete=False) as temp_file:
                if not self._download_file(ad_url, temp_file.name):
                    self._send_error_response(f"Failed to download file: {ad_name}")
                    os.unlink(temp_file.name)
                    return
            
            # Get file extension from original name
            ext = os.path.splitext(ad_name)[1] or '.mp4'
            added_files = []
            successful_slots = 0
            
            for i, slot in enumerate(booked_slots):
                try:
                    start_date = slot.get('StartDate')
                    start_time = slot.get('StartTime')
                    stop_date = slot.get('StopDate')
                    stop_time = slot.get('StopTime')
                    
                    if not all([start_date, start_time, stop_date, stop_time]):
                        logger.warning(f"Slot {i+1}: Incomplete slot data, skipping")
                        continue
                    
                    # Parse start and end datetime
                    start_dt = self._parse_datetime_string(start_date, start_time)
                    stop_dt = self._parse_datetime_string(stop_date, stop_time)
                    
                    if not start_dt or not stop_dt:
                        logger.warning(f"Slot {i+1}: Invalid date/time format, skipping")
                        continue
                    
                    # Calculate duration
                    delta = stop_dt - start_dt
                    if delta.total_seconds() <= 0:
                        logger.warning(f"Slot {i+1}: Invalid duration (negative or zero), skipping")
                        continue
                    
                    duration_minutes = int(delta.total_seconds() / 60)
                    
                    # Check if this is a past slot
                    current_time = datetime.now()
                    if stop_dt < current_time:
                        logger.warning(f"Slot {i+1}: Past slot detected ({stop_dt}), skipping")
                        continue
                    
                    # Generate scheduled filename
                    sched_filename = self._generate_scheduled_filename(start_dt, duration_minutes, ext)
                    sched_path = str(self.schedule_dir / sched_filename)
                    
                    # Check if file already exists
                    if os.path.exists(sched_path):
                        logger.warning(f"Slot {i+1}: File already exists: {sched_filename}, overwriting")
                    
                    # Copy file to scheduled location
                    shutil.copy(temp_file.name, sched_path)
                    added_files.append(sched_path)
                    successful_slots += 1
                    
                    logger.info(f"Slot {i+1}: Created scheduled file: {sched_filename} "
                              f"(Start: {start_dt}, Duration: {duration_minutes}min)")
                    
                except Exception as slot_error:
                    logger.error(f"Slot {i+1}: Error processing slot: {slot_error}")
                    continue
            
            # Clean up temporary file
            os.unlink(temp_file.name)
            
            if added_files:
                # Store file mapping for potential deletion
                self.ad_files[ad_name] = added_files
                
                response = {
                    "Action": "AcknowledgeScheduled",
                    "ContentType": content_type,
                    "FileName": ad_name,
                    "Status": "Downloaded",
                    "SlotsProcessed": len(booked_slots),
                    "SlotsSuccessful": successful_slots,
                    "FilesCreated": len(added_files)
                }
                self._send_response(response)
                logger.info(f"Successfully processed {successful_slots}/{len(booked_slots)} slots for {ad_name}")
            else:
                self._send_error_response(f"No valid slots processed for {ad_name}")
            
        except Exception as e:
            logger.error(f"Error handling scheduled command: {e}")
            self._send_error_response(f"Scheduled command error: {str(e)}")
    
    def _handle_main_command(self, command: Dict[str, Any]):
        """Handle main advertisement command."""
        try:
            ad_url = command.get('AdUrl')
            file_name = command.get('FileName')
            content_type = command.get('ContentType')
            
            if not all([ad_url, file_name]):
                self._send_error_response("Missing required fields for main command")
                return
            
            logger.info(f"Processing main command for {file_name}")
            
            file_path = str(self.main_dir / file_name)
            
            if not self._download_file(ad_url, file_path):
                self._send_error_response(f"Failed to download file: {file_name}")
                return
            
            # Store file mapping for potential deletion
            self.ad_files[file_name] = [file_path]
            
            response = {
                "Action": "AcknowledgeMain",
                "ContentType": content_type,
                "FileName": file_name,
                "Status": "Downloaded"
            }
            self._send_response(response)
            logger.info(f"Successfully processed main command for {file_name}")
            
        except Exception as e:
            logger.error(f"Error handling main command: {e}")
            self._send_error_response(f"Main command error: {str(e)}")
    
    def _handle_delete_command(self, command: Dict[str, Any]):
        """Handle delete advertisement command."""
        try:
            ad_file_name = command.get('AdFileName')
            
            if not ad_file_name:
                self._send_error_response("Missing AdFileName for delete command")
                return
            
            logger.info(f"Processing delete command for {ad_file_name}")
            
            status = "Not Found"
            deleted_count = 0
            
            if ad_file_name in self.ad_files:
                for file_path in self.ad_files[ad_file_name]:
                    path = Path(file_path)
                    if path.exists():
                        try:
                            path.unlink()
                            deleted_count += 1
                            logger.info(f"Deleted file: {file_path}")
                        except Exception as e:
                            logger.error(f"Error deleting file {file_path}: {e}")
                
                del self.ad_files[ad_file_name]
                status = "Deleted" if deleted_count > 0 else "Failed"
            
            response = {
                "Action": "AcknowledgeDelete",
                "AdFileName": ad_file_name,
                "Status": status,
                "FilesDeleted": deleted_count
            }
            self._send_response(response)
            logger.info(f"Delete command processed: {ad_file_name} - {status} ({deleted_count} files)")
            
        except Exception as e:
            logger.error(f"Error handling delete command: {e}")
            self._send_error_response(f"Delete command error: {str(e)}")
    
    def _handle_reload_command(self, command: Dict[str, Any]):
        """Handle reload command - report current file inventory."""
        try:
            logger.info("Processing reload command")
            
            main_files = []
            schedule_files = []
            
            # Get main directory files
            if self.main_dir.exists():
                main_files = [f.name for f in self.main_dir.iterdir() if f.is_file()]
            
            # Get schedule directory files
            if self.schedule_dir.exists():
                schedule_files = [f.name for f in self.schedule_dir.iterdir() if f.is_file()]
            
            response = {
                "Action": "ReloadResponse",
                "AllFiles": {
                    "Main": sorted(main_files),
                    "Schedule": sorted(schedule_files)
                },
                "MainCount": len(main_files),
                "ScheduleCount": len(schedule_files),
                "TotalFiles": len(main_files) + len(schedule_files)
            }
            self._send_response(response)
            logger.info(f"Reload response sent: {len(main_files)} main files, {len(schedule_files)} scheduled files")
            
        except Exception as e:
            logger.error(f"Error handling reload command: {e}")
            self._send_error_response(f"Reload command error: {str(e)}")
    
    def _handle_status_command(self, command: Dict[str, Any]):
        """Handle device status command."""
        try:
            logger.info("Processing status command")
            status_data = self._get_device_status()
            response = {
                "Action": "DeviceStatus",
                **status_data
            }
            self._send_response(response)
            logger.info("Device status response sent")
            
        except Exception as e:
            logger.error(f"Error handling status command: {e}")
            self._send_error_response(f"Status command error: {str(e)}")
    
    def _download_file(self, url: str, target_path: str) -> bool:
        """
        Download file from Google Drive URL to target path with progress tracking.
        
        Args:
            url (str): Google Drive share URL
            target_path (str): Local path to save
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            # Handle Google Drive URLs
            if 'drive.google.com' in url:
                file_id = self._extract_drive_file_id(url)
                if file_id:
                    download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
                else:
                    download_url = url
            else:
                download_url = url
            
            logger.info(f"Starting download: {os.path.basename(target_path)} from {download_url}")
            
            # Make request with stream=True for large files
            response = requests.get(download_url, stream=True, timeout=30)
            response.raise_for_status()
            
            # Get file size if available
            total_size = int(response.headers.get('content-length', 0))
            downloaded_size = 0
            
            # Create directory if it doesn't exist
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            
            # Download with progress tracking
            with open(target_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded_size += len(chunk)
                        
                        # Log progress every MB
                        if downloaded_size % (1024 * 1024) == 0 or downloaded_size == total_size:
                            if total_size > 0:
                                progress = (downloaded_size / total_size) * 100
                                logger.info(f"Download progress: {progress:.1f}% ({downloaded_size:,}/{total_size:,} bytes)")
                            else:
                                logger.info(f"Downloaded: {downloaded_size:,} bytes")
            
            # Verify file was created and has content
            if os.path.exists(target_path) and os.path.getsize(target_path) > 0:
                logger.info(f"Download completed: {os.path.basename(target_path)} ({downloaded_size:,} bytes)")
                return True
            else:
                logger.error(f"Download failed: File not created or empty")
                return False
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Download request failed: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error during download: {e}")
            return False
    
    def _extract_drive_file_id(self, url: str) -> Optional[str]:
        """Extract file ID from Google Drive URL."""
        try:
            if '/file/d/' in url:
                return url.split('/file/d/')[1].split('/')[0]
            elif 'id=' in url:
                return url.split('id=')[1].split('&')[0]
            return None
        except Exception as e:
            logger.error(f"Error extracting Drive file ID from {url}: {e}")
            return None
    
    def _get_device_status(self) -> Dict[str, Any]:
        """Get comprehensive device status."""
        try:
            # System uptime
            uptime_seconds = time.time() - psutil.boot_time()
            
            # CPU information
            cpu_usage = psutil.cpu_percent(interval=1)
            cpu_freq = psutil.cpu_freq()
            
            # Memory information
            memory = psutil.virtual_memory()
            
            # Storage information
            storage = []
            for part in psutil.disk_partitions():
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    storage.append({
                        "Mountpoint": part.mountpoint,
                        "TotalGB": round(usage.total / (1024**3), 2),
                        "UsedGB": round(usage.used / (1024**3), 2),
                        "FreeGB": round(usage.free / (1024**3), 2),
                        "UsagePercent": round((usage.used / usage.total) * 100, 1)
                    })
                except Exception:
                    continue
            
            # Network information
            network = []
            try:
                for name, addrs in psutil.net_if_addrs().items():
                    for addr in addrs:
                        if addr.family == 2:  # IPv4
                            net_stats = psutil.net_if_stats().get(name, None)
                            network.append({
                                "Interface": name,
                                "IPAddress": addr.address,
                                "MACAddress": getattr(addr, 'address', '') if addr.family == 17 else '',
                                "Status": "Connected" if net_stats and net_stats.isup else "Disconnected"
                            })
            except Exception:
                pass
            
            # File inventory
            main_files = []
            schedule_files = []
            try:
                if self.main_dir.exists():
                    main_files = [f.name for f in self.main_dir.iterdir() if f.is_file()]
                if self.schedule_dir.exists():
                    schedule_files = [f.name for f in self.schedule_dir.iterdir() if f.is_file()]
            except Exception:
                pass
            
            return {
                "DeviceInfo": {
                    "DeviceID": self.device_id,
                    "DeviceName": self.device_name,
                    "UniqueIdentity": self.unique_identity,
                    "Uptime": str(timedelta(seconds=int(uptime_seconds)))
                },
                "CPU": {
                    "UsagePercent": cpu_usage,
                    "FrequencyMHz": cpu_freq.current if cpu_freq else 0,
                    "CoreCount": psutil.cpu_count(),
                    "TemperatureC": 0  # Placeholder - requires specific hardware monitoring
                },
                "Memory": {
                    "TotalMB": round(memory.total / (1024**2)),
                    "UsedMB": round(memory.used / (1024**2)),
                    "FreeMB": round(memory.available / (1024**2)),
                    "UsagePercent": round(memory.percent, 1)
                },
                "Storage": storage,
                "Network": network,
                "GPU": {
                    "TemperatureC": 0,  # Placeholder
                    "MemoryTotalMB": 0,  # Placeholder
                    "MemoryUsedMB": 0   # Placeholder
                },
                "USBDevices": [],  # Placeholder
                "Peripherals": {
                    "Keyboard": True,
                    "Mouse": True,
                    "DisplayConnected": True
                },
                "FileInventory": {
                    "MainFiles": main_files,
                    "ScheduleFiles": schedule_files,
                    "MainCount": len(main_files),
                    "ScheduleCount": len(schedule_files)
                },
                "MQTT": {
                    "Connected": self.mqtt_connected,
                    "Broker": self.mqtt_broker,
                    "LastHeartbeat": datetime.fromtimestamp(self.last_heartbeat).isoformat()
                }
            }
            
        except Exception as e:
            logger.error(f"Error getting device status: {e}")
            return {
                "Error": f"Status collection failed: {str(e)}",
                "DeviceInfo": {
                    "DeviceID": self.device_id,
                    "DeviceName": self.device_name,
                    "UniqueIdentity": self.unique_identity
                }
            }
    
    def _send_response(self, data: Dict[str, Any]):
        """Send MQTT response."""
        if self.mqtt_connected and self.mqtt_client:
            try:
                payload = json.dumps(data, indent=2)
                result = self.mqtt_client.publish(self.response_topic, payload, qos=1)
                if result.rc == mqtt.MQTT_ERR_SUCCESS:
                    logger.info(f"Response sent successfully to {self.response_topic}")
                    logger.debug(f"Response payload: {payload}")
                else:
                    logger.error(f"Failed to send response: {result.rc}")
            except Exception as e:
                logger.error(f"Error sending MQTT response: {e}")
        else:
            logger.warning("Cannot send response: MQTT not connected")
    
    def _send_error_response(self, message: str):
        """Send error response."""
        error_response = {
            "Action": "Error",
            "Message": message,
            "Timestamp": datetime.now().isoformat(),
            "DeviceID": self.device_id
        }
        self._send_response(error_response)
    
    def _send_status_update(self, status: str):
        """Send status update."""
        status_response = {
            "Action": "StatusUpdate",
            "Status": status,
            "Timestamp": datetime.now().isoformat(),
            "DeviceID": self.device_id
        }
        self._send_response(status_response)
    
    def _heartbeat_loop(self):
        """Periodic heartbeat sender."""
        while True:
            try:
                if self.mqtt_connected:
                    self._send_status_update("heartbeat")
                    self.last_heartbeat = time.time()
                time.sleep(self.config.get('heartbeat_interval', 30))
            except Exception as e:
                logger.error(f"Error in heartbeat loop: {e}")
                time.sleep(5)
    
    def _system_health_check(self):
        """Perform system health checks."""
        try:
            # Check disk space
            storage_usage = psutil.disk_usage('/')
            free_percent = (storage_usage.free / storage_usage.total) * 100
            
            if free_percent < 10:
                logger.warning(f"Low disk space: {free_percent:.1f}% free")
                self._send_status_update(f"warning:low_disk_space:{free_percent:.1f}%")
            
            # Check memory usage
            memory = psutil.virtual_memory()
            if memory.percent > 90:
                logger.warning(f"High memory usage: {memory.percent}%")
                self._send_status_update(f"warning:high_memory:{memory.percent}%")
            
            # Check MQTT connection
            if not self.mqtt_connected:
                logger.warning("MQTT connection lost, attempting reconnection")
                self._set_error_led(True)
                self.setup_mqtt()
            
            # Clean up old scheduled files
            self._cleanup_expired_scheduled_files()
            
        except Exception as e:
            logger.error(f"Error in system health check: {e}")
    
    def _cleanup_expired_scheduled_files(self):
        """Remove expired scheduled video files."""
        try:
            if not self.schedule_dir.exists():
                return
            
            current_time = datetime.now()
            cleaned_count = 0
            
            for file_path in self.schedule_dir.iterdir():
                if not file_path.is_file():
                    continue
                
                try:
                    # Parse filename to extract end time
                    name = file_path.stem
                    parts = name.split('_')
                    
                    if len(parts) >= 6:
                        yy, mm, dd, hr, mn = parts[:5]
                        duration_part = parts[5]
                        
                        if duration_part.startswith('pl'):
                            year = int(yy) + 2000
                            start_time = datetime(year, int(mm), int(dd), int(hr), int(mn))
                            duration = int(duration_part[2:])
                            end_time = start_time + timedelta(minutes=duration)
                            
                            # Remove if expired
                            if current_time > end_time:
                                file_path.unlink()
                                cleaned_count += 1
                                logger.info(f"Cleaned expired scheduled file: {file_path.name}")
                
                except (ValueError, IndexError) as e:
                    logger.warning(f"Could not parse scheduled file {file_path.name}: {e}")
                    continue
            
            if cleaned_count > 0:
                logger.info(f"Cleaned up {cleaned_count} expired scheduled files")
                
        except Exception as e:
            logger.error(f"Error cleaning up expired files: {e}")
    
    def start_background_services(self):
        """Start all background service threads."""
        try:
            # Start heartbeat thread
            heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop, 
                daemon=True, 
                name="HeartbeatThread"
            )
            heartbeat_thread.start()
            logger.info("Started heartbeat thread")
            
            # Start system health monitoring
            try:
                import schedule
                schedule.every(5).minutes.do(self._system_health_check)
                
                def schedule_loop():
                    while True:
                        try:
                            schedule.run_pending()
                            time.sleep(1)
                        except Exception as e:
                            logger.error(f"Error in schedule loop: {e}")
                            time.sleep(5)
                
                schedule_thread = threading.Thread(
                    target=schedule_loop, 
                    daemon=True, 
                    name="ScheduleThread"
                )
                schedule_thread.start()
                logger.info("Started system health monitoring thread")
                
            except ImportError:
                logger.warning("Schedule module not available, using simple timer for health checks")
                
                def simple_health_loop():
                    while True:
                        try:
                            time.sleep(300)  # 5 minutes
                            self._system_health_check()
                        except Exception as e:
                            logger.error(f"Error in health check loop: {e}")
                            time.sleep(30)
                
                health_thread = threading.Thread(
                    target=simple_health_loop,
                    daemon=True,
                    name="HealthCheckThread"
                )
                health_thread.start()
            
            logger.info("All background services started successfully")
            
        except Exception as e:
            logger.error(f"Error starting background services: {e}")
    
    def run(self):
        """Main device execution loop."""
        try:
            logger.info(f"Starting Catiline IoT Device: {self.device_id}")
            logger.info(f"Device Name: {self.device_name}")
            logger.info(f"MAC Address: {self.unique_identity}")
            logger.info(f"Main Directory: {self.main_dir}")
            logger.info(f"Schedule Directory: {self.schedule_dir}")
            
            if not self.setup_mqtt():
                logger.error("Failed to setup MQTT connection")
                return False
            
            self.start_background_services()
            
            # Wait for MQTT connection
            timeout = 10
            while not self.mqtt_connected and timeout > 0:
                time.sleep(1)
                timeout -= 1
            
            if not self.mqtt_connected:
                logger.error("MQTT connection timeout")
                return False
            
            # Send device registration
            self._send_device_registration()
            
            logger.info("Device is running. Press Ctrl+C to stop.")
            try:
                while True:
                    time.sleep(1)
                    
            except KeyboardInterrupt:
                logger.info("Shutdown signal received")
                self._shutdown()
                return True
                
        except Exception as e:
            logger.error(f"Error in main run loop: {e}")
            self._set_error_led(True)
            return False
    
    def _send_device_registration(self):
        """Send device registration information to server."""
        try:
            registration_data = {
                "Action": "DeviceRegistration",
                "DeviceID": self.device_id,
                "DeviceName": self.device_name,
                "UniqueIdentity": self.unique_identity,
                "Directories": {
                    "Main": str(self.main_dir),
                    "Schedule": str(self.schedule_dir)
                },
                "Capabilities": {
                    "VideoPlayback": True,
                    "ImageDisplay": True,
                    "AudioPlayback": True,
                    "ScheduledPlayback": True,
                    "RemoteControl": True,
                    "FileManagement": True,
                    "StatusReporting": True
                },
                "Status": "Online",
                "Version": "1.1.0",
                "Timestamp": datetime.now().isoformat()
            }
            
            self._send_response(registration_data)
            logger.info("Device registration sent to server")
            
        except Exception as e:
            logger.error(f"Error sending device registration: {e}")
    
    def _shutdown(self):
        """Graceful shutdown procedure."""
        try:
            logger.info("Initiating graceful shutdown...")
            
            # Send offline status
            if self.mqtt_connected:
                self._send_status_update("offline")
                time.sleep(1)
            
            # Stop MQTT client
            if self.mqtt_client:
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
                logger.info("MQTT client disconnected")
            
            # Cleanup GPIO
            if GPIO:
                GPIO.cleanup()
                logger.info("GPIO cleaned up")
            
            logger.info("Graceful shutdown completed")
            
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")


class DeviceConfigManager:
    """Manage device configuration and settings."""
    
    @staticmethod
    def create_default_config(config_file: str = "device_config.json"):
        """Create default configuration file."""
        default_config = {
            "device_name": "RaspberryPi_Display",
            "mqtt_broker": "broker.hivemq.com",
            "mqtt_port": 1883,
            "mqtt_keepalive": 60,
            "status_led_pin": 18,
            "error_led_pin": 19,
            "log_level": "INFO",
            "heartbeat_interval": 30,
            "health_check_interval": 300,
            "auto_cleanup_expired": true,
            "max_download_retries": 3,
            "download_timeout": 300
        }
        
        try:
            with open(config_file, 'w') as f:
                json.dump(default_config, f, indent=4)
            print(f"Default configuration created: {config_file}")
            return True
        except Exception as e:
            print(f"Error creating config file: {e}")
            return False


def main():
    """Main entry point for the device application."""
    import sys
    import argparse
    
    parser = argparse.ArgumentParser(description='Catiline IoT Device Client v1.1.0')
    parser.add_argument('--device-id', required=True, 
                       help='Unique device identifier')
    parser.add_argument('--config', default='device_config.json',
                       help='Configuration file path')
    parser.add_argument('--create-config', action='store_true',
                       help='Create default configuration file and exit')
    parser.add_argument('--test-mqtt', action='store_true',
                       help='Test MQTT connectivity and exit')
    parser.add_argument('--debug', action='store_true',
                       help='Enable debug logging')
    parser.add_argument('--check-dirs', action='store_true',
                       help='Check and create required directories')
    
    args = parser.parse_args()
    
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
        logger.info("Debug logging enabled")
    
    if args.create_config:
        DeviceConfigManager.create_default_config(args.config)
        return
    
    if args.check_dirs:
        check_directories()
        return
    
    if args.test_mqtt:
        test_mqtt_connection(args.config)
        return
    
    try:
        device = CatilineIoTDevice(args.device_id, args.config)
        success = device.run()
        sys.exit(0 if success else 1)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)


def check_directories():
    """Check and create required directories."""
    directories = [
        "/home/vcs/Desktop/main",
        "/home/vcs/Desktop/timescheduling",
        "/home/vcs/Downloads"
    ]
    
    print("Checking required directories...")
    for directory in directories:
        path = Path(directory)
        if path.exists():
            print(f"✓ {directory} exists")
        else:
            try:
                path.mkdir(parents=True, exist_ok=True)
                print(f"✓ Created {directory}")
            except Exception as e:
                print(f"✗ Failed to create {directory}: {e}")


def test_mqtt_connection(config_file: str = "device_config.json"):
    """Test MQTT broker connectivity."""
    print("Testing MQTT connectivity...")
    
    try:
        # Load configuration
        try:
            with open(config_file, 'r') as f:
                config = json.load(f)
        except:
            config = {}
        
        broker = config.get('mqtt_broker', 'broker.hivemq.com')
        port = config.get('mqtt_port', 1883)
        
        client = mqtt.Client(client_id=f"test_client_{int(time.time())}")
        connected = False
        
        def on_connect(client, userdata, flags, rc):
            nonlocal connected
            if rc == 0:
                connected = True
                print(f"✓ Successfully connected to {broker}:{port}")
                client.publish("catiline/test", json.dumps({
                    "action": "connectivity_test",
                    "timestamp": datetime.now().isoformat(),
                    "client_id": client._client_id.decode()
                }), qos=1)
            else:
                print(f"✗ Connection failed with code {rc}")
        
        def on_message(client, userdata, msg):
            print(f"✓ Message received: {msg.topic} - {msg.payload.decode()}")
        
        def on_publish(client, userdata, mid):
            print("✓ Test message published successfully")
        
        client.on_connect = on_connect
        client.on_message = on_message
        client.on_publish = on_publish
        
        client.subscribe("catiline/test", qos=1)
        
        print(f"Connecting to {broker}:{port}...")
        client.connect(broker, port, 60)
        
        client.loop_start()
        time.sleep(5)
        client.loop_stop()
        client.disconnect()
        
        if connected:
            print("✓ MQTT connectivity test completed successfully")
        else:
            print("✗ MQTT connectivity test failed")
        
    except Exception as e:
        print(f"✗ MQTT test failed: {e}")


class SystemMonitor:
    """System monitoring and health checking utilities."""
    
    @staticmethod
    def get_system_info() -> Dict[str, Any]:
        """Get comprehensive system information."""
        try:
            boot_time = psutil.boot_time()
            uptime_seconds = time.time() - boot_time
            
            cpu_percent = psutil.cpu_percent(interval=1)
            cpu_freq = psutil.cpu_freq()
            
            memory = psutil.virtual_memory()
            swap = psutil.swap_memory()
            
            disk_usage = psutil.disk_usage('/')
            
            net_io = psutil.net_io_counters()
            
            process_count = len(psutil.pids())
            
            load_avg = os.getloadavg() if hasattr(os, 'getloadavg') else (0, 0, 0)
            
            return {
                "uptime_seconds": int(uptime_seconds),
                "uptime_string": str(timedelta(seconds=int(uptime_seconds))),
                "cpu": {
                    "usage_percent": cpu_percent,
                    "frequency_mhz": cpu_freq.current if cpu_freq else 0,
                    "core_count": psutil.cpu_count(),
                    "load_average": list(load_avg)
                },
                "memory": {
                    "total_mb": round(memory.total / (1024**2)),
                    "used_mb": round(memory.used / (1024**2)),
                    "free_mb": round(memory.available / (1024**2)),
                    "usage_percent": memory.percent,
                    "swap_used_mb": round(swap.used / (1024**2)),
                    "swap_total_mb": round(swap.total / (1024**2))
                },
                "disk": {
                    "total_gb": round(disk_usage.total / (1024**3), 2),
                    "used_gb": round(disk_usage.used / (1024**3), 2),
                    "free_gb": round(disk_usage.free / (1024**3), 2),
                    "usage_percent": round((disk_usage.used / disk_usage.total) * 100, 1)
                },
                "network": {
                    "bytes_sent": net_io.bytes_sent,
                    "bytes_recv": net_io.bytes_recv,
                    "packets_sent": net_io.packets_sent,
                    "packets_recv": net_io.packets_recv
                },
                "processes": process_count,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error getting system info: {e}")
            return {"error": str(e)}


class WatchdogService:
    """Watchdog service for automatic recovery and monitoring."""
    
    def __init__(self, device: CatilineIoTDevice):
        self.device = device
        self.running = True
        self.check_interval = 30  # seconds
        self.recovery_attempts = 0
        self.max_recovery_attempts = 5
        
    def start(self):
        """Start watchdog monitoring."""
        thread = threading.Thread(target=self._monitor_loop, daemon=True, name="WatchdogThread")
        thread.start()
        logger.info("Watchdog service started")
    
    def _monitor_loop(self):
        """Main watchdog monitoring loop."""
        while self.running:
            try:
                # Check MQTT connection
                if not self.device.mqtt_connected:
                    logger.warning("Watchdog: MQTT connection lost")
                    if self.recovery_attempts < self.max_recovery_attempts:
                        logger.info(f"Watchdog: Attempting MQTT recovery ({self.recovery_attempts + 1}/{self.max_recovery_attempts})")
                        if self.device.setup_mqtt():
                            self.recovery_attempts = 0
                            logger.info("Watchdog: MQTT recovery successful")
                        else:
                            self.recovery_attempts += 1
                    else:
                        logger.error("Watchdog: Maximum recovery attempts reached")
                        self.device._send_status_update("error:mqtt_recovery_failed")
                
                # Check system resources
                self._check_system_resources()
                
                time.sleep(self.check_interval)
                
            except Exception as e:
                logger.error(f"Watchdog error: {e}")
                time.sleep(5)
    
    def _check_system_resources(self):
        """Check system resource usage."""
        try:
            # Check memory
            memory = psutil.virtual_memory()
            if memory.percent > 95:
                logger.critical(f"Critical memory usage: {memory.percent}%")
                self.device._send_status_update(f"critical:memory:{memory.percent}%")
            
            # Check disk space
            disk = psutil.disk_usage('/')
            free_percent = (disk.free / disk.total) * 100
            if free_percent < 5:
                logger.critical(f"Critical disk space: {free_percent:.1f}% free")
                self.device._send_status_update(f"critical:disk:{free_percent:.1f}%")
            
        except Exception as e:
            logger.error(f"Error checking system resources: {e}")
    
    def stop(self):
        """Stop watchdog service."""
        self.running = False
        logger.info("Watchdog service stopped")


if __name__ == "__main__":
    main()